"""Driving routes across Lumberland, on the ground itself: roads where there are roads, open ground where there
aren't, never through water, up cliffs or under too-low ceilings.

Built (tools/build_ground.py) from a ray-cast scan of the map (tools/export_ground.luau): every floor on a 4-stud
grid (caves and tunnels too, not just the top surface), with its headroom, slope and what it is (road, the lift bridge
deck). The routing graph samples that every 8 studs; two neighbouring samples are joined if a car can drive between
them through the 4-stud cell in between: a gentle enough step for the slope, enough headroom, dry. A drop of up to
DROP studs is one way (down). Each step costs its length, more off-road, on a slope or along a cliff edge.

Things the scan can't see are added from data/world_access.json: the toll bridge (Seranok / Merely lower it for $100),
boulders that dynamite clears (the Lost Cave, the rocks that pile up at the Taiga entrance, the Swamp Rock), the drop
off the Volcano to the Rock Bridge and the Rock Bridge itself (pushed into the valley with dynamite, the way into the
Swamp), plus the ferry between the Main Dock and the Tropics (its own numbered route).

A destination's tree (every node's next step towards it) is built once, so replanning while driving is instant.
"""
import json
import math
from collections import OrderedDict

import numpy as np

from .paths import RES

GRAPH_VERSION = 3      # bump when build()'s output changes
COARSE = 2             # graph nodes every COARSE scan cells (8 studs)
HEAD_MIN = 4.5         # studs of headroom a car needs
NY_MIN = 0.5           # steepest drivable slope (normal.y; 60 degrees)
WATER_DEPTH = 1.5      # deeper water than this is impassable
DROP = 6.0             # studs a car may drive down off a ledge (one way)
OFFROAD = 1.7          # an off-road stud costs this much more than a road stud
SLOPE_K = 1.2          # extra cost per unit of slope (rise / run)
EDGE_K = (1.6, 1.25)   # extra cost next to a drop-off / wall, and one step further in
DROP_COST = 40.0
TOLL_COST = 150.0      # studs-equivalent of stopping to pay the bridge toll
DYNAMITE_COST = 500.0  # ... of blowing something up (buying dynamite first)
FERRY_COST = 2500.0    # ... of the ferry (ticket, wait, crossing)
HOME = (302.0, 3.0, 58.0)  # Wood R Us: "drivable to" means reachable from here
SAMPLE_OUT = 4.0       # spacing of the returned route polyline (the AR arrows are built from it)

# route point tags
ROAD, LIFT, FERRY, GATE, LINK = 1, 2, 4, 8, 16
# edge kinds
E_NORMAL, E_DROP, E_FERRY, E_LINK = 0, 1, 2, 3


def _access():
    return json.loads((RES / "data" / "world_access.json").read_text())


# ------------------------------------------------------------------------------------------------ the scanned floors
class Floors:
    """The scan's floors: per 4-stud cell, top down, height / drivable / road / lift deck."""

    def __init__(self, count, y4, okf, ny8, gate, x0, z0, step):
        self.count = np.asarray(count, np.uint8)
        self.nz, self.nx = self.count.shape
        cnt = self.count.ravel().astype(np.int64)
        self.off = (np.cumsum(cnt) - cnt).astype(np.int32).reshape(self.count.shape)
        self.y = np.asarray(y4, np.int16).astype(np.float32) / 4
        self.okf = np.asarray(okf, np.uint8)            # bit 0 drivable, 1 road, 2 lift bridge deck
        ny = np.asarray(ny8, np.float32) / 255
        self.tan = (np.sqrt(np.maximum(1 - ny * ny, 0)) / np.maximum(ny, 1e-3)).astype(np.float32)
        self.gate = np.asarray(gate, np.uint8)          # per cell
        self.x0, self.z0, self.step = float(x0), float(z0), float(step)

    @classmethod
    def from_scan(cls, path=None):
        """From the raw scan (data/world_layers.npz): works out which floors are drivable."""
        z = np.load(path or RES / "data" / "world_layers.npz")
        count = z["count"]
        cnt = count.ravel().astype(np.int64)
        cell = np.repeat(np.arange(cnt.size), cnt)
        y = z["floor"].astype(np.float32) / 4
        first = np.ones(len(y), bool)
        first[1:] = cell[1:] != cell[:-1]
        gap = np.where(first, 255.0, np.concatenate([[255.0], y[:-1] - y[1:]]))    # to the floor above in the cell
        raw = z["head"].astype(np.float32)
        head = np.minimum(raw, gap)
        # a floor inside a part (the ground under a rock, a hill laid over another): the ray up started inside the
        # part above and so went straight through it, instead of stopping at its underside
        inside = ~first & (raw >= gap - 0.3)
        w = z["water"].ravel()[cell]
        under = (w != -32768) & (w / 4 > y + WATER_DEPTH)
        ny = z["ny"].astype(np.float32) / 255
        ok = (head >= HEAD_MIN) & (ny >= NY_MIN) & ~under & ~inside
        fl = z["flags"]
        okf = ok.astype(np.uint8) | ((fl & 1) << 1).astype(np.uint8) | ((fl & 2) << 1).astype(np.uint8)
        return cls(count, z["floor"], okf, z["ny"], z["gate"], z["x0"], z["z0"], z["step"]), head

    def ij(self, x, z):
        return (np.floor((np.asarray(z) - self.z0) / self.step).astype(np.int64),
                np.floor((np.asarray(x) - self.x0) / self.step).astype(np.int64))

    def xz(self, i, j):
        return self.x0 + (j + 0.5) * self.step, self.z0 + (i + 0.5) * self.step

    def nearest_floor(self, pts, max_dy=6.0):
        """Per point (N, 3): index of the drivable floor in its cell nearest its height (-1 if none within max_dy)."""
        pts = np.asarray(pts, float)
        i, j = self.ij(pts[:, 0], pts[:, 2])
        inb = (i >= 0) & (i < self.nz) & (j >= 0) & (j < self.nx)
        i, j = np.clip(i, 0, self.nz - 1), np.clip(j, 0, self.nx - 1)
        n = np.where(inb, self.count[i, j], 0).astype(np.int64)
        o = self.off[i, j].astype(np.int64)
        best = np.full(len(pts), -1, np.int64)
        bd = np.full(len(pts), np.inf)
        for k in range(int(n.max()) if len(n) else 0):
            has = n > k
            f = np.where(has, o + k, 0)
            d = np.abs(self.y[f] - pts[:, 1])
            good = has & ((self.okf[f] & 1) > 0) & (d < bd) & (d <= max_dy)
            best[good], bd[good] = f[good], d[good]
        return best


# ------------------------------------------------------------------------------------------------ building the graph
def _step_rule(F, a, b, dist):
    """Neighbouring floors a, b (dist apart): (two_way, a_down_to_b, b_down_to_a)."""
    dz = F.y[b] - F.y[a]
    allow = np.minimum(1.0 + dist * np.maximum(F.tan[a], F.tan[b]) * 1.1, 0.8 * dist)
    both = ((F.okf[a] & 1) > 0) & ((F.okf[b] & 1) > 0)
    two = both & (np.abs(dz) <= allow)
    down = both & ~two & (-dz <= DROP) & (dz < 0)
    up = both & ~two & (dz <= DROP) & (dz > 0)
    return two, down, up


def _junctions(F):
    """Road junctions: road points where the road leaves in three or more directions (a ring of 28 studs round each
    road cell, cut into runs of road)."""
    top_road = np.zeros(F.count.shape, bool)
    has = F.count > 0
    f0 = F.off[has]
    top_road[has] = (F.okf[f0] & 2) > 0
    ii, jj = np.nonzero(top_road)
    R = 7
    ang = np.linspace(0, 2 * math.pi, 32, endpoint=False)
    di, dj = np.round(R * np.cos(ang)).astype(int), np.round(R * np.sin(ang)).astype(int)
    ri = np.clip(ii[:, None] + di[None], 0, F.nz - 1)
    rj = np.clip(jj[:, None] + dj[None], 0, F.nx - 1)
    ring = top_road[ri, rj]
    runs = (ring & ~np.roll(ring, 1, axis=1)).sum(1)
    sel = runs >= 3
    if not sel.any():
        return np.zeros((0, 2), np.float32)
    x, z = F.xz(ii[sel], jj[sel])
    pts = np.stack([x, z], 1)
    # one point per junction: greedy clustering within 30 studs
    out = []
    used = np.zeros(len(pts), bool)
    from scipy.spatial import cKDTree
    t = cKDTree(pts)
    for k in range(len(pts)):
        if used[k]:
            continue
        grp = [g for g in t.query_ball_point(pts[k], 30.0) if not used[g]]
        used[grp] = True
        out.append(pts[grp].mean(0))
    return np.array(out, np.float32)


def build(layers_path=None, gates_path=None):
    """The routing graph from the scan: returns a dict of arrays for np.savez_compressed (data/world_nav.npz)."""
    F, head = Floors.from_scan(layers_path)
    acc = _access()
    scan_gates = json.loads(open(gates_path or RES / "data" / "world_gates.json").read())
    cnt = F.count.astype(np.int64)
    # roads made of other parts than "Road" (the toll bridge's spans)
    cell_all = np.repeat(np.arange(cnt.size), cnt.ravel())
    fx, fz = F.xz(cell_all // F.nx, cell_all % F.nx)
    for rb in acc.get("road_boxes", []):
        x0, x1, y0, y1, z0, z1 = rb["box"]
        inb = (fx >= x0) & (fx <= x1) & (F.y >= y0) & (F.y <= y1) & (fz >= z0) & (fz <= z1)
        F.okf[inb & ((F.okf & 1) > 0)] |= 2
    del cell_all, fx, fz
    # graph nodes: drivable floors of every COARSE-th cell
    ii, jj = np.meshgrid(np.arange(0, F.nz, COARSE), np.arange(0, F.nx, COARSE), indexing="ij")
    ii, jj = ii.ravel(), jj.ravel()
    nodes = []
    for k in range(int(cnt.max())):
        has = cnt[ii, jj] > k
        f = F.off[ii[has], jj[has]].astype(np.int64) + k
        nodes.append(f[(F.okf[f] & 1) > 0])
    nf = np.sort(np.concatenate(nodes))                     # floor index of each node
    nid = np.full(len(F.y), -1, np.int64)
    nid[nf] = np.arange(len(nf))
    cell_of = np.repeat(np.arange(cnt.size), cnt.ravel())
    ni, nj = cell_of[nf] // F.nx, cell_of[nf] % F.nx
    x, z = F.xz(ni, nj)
    P = np.stack([x, F.y[nf], z], 1).astype(np.float32)

    def floors_of(i, j):
        n = np.where((i >= 0) & (i < F.nz) & (j >= 0) & (j < F.nx), cnt[np.clip(i, 0, F.nz - 1), np.clip(j, 0, F.nx - 1)], 0)
        return n, F.off[np.clip(i, 0, F.nz - 1), np.clip(j, 0, F.nx - 1)].astype(np.int64)

    R, C, KIND = [], [], []
    for di, dj in ((0, 1), (1, 0), (1, 1), (1, -1)):
        d1 = F.step * math.hypot(di, dj)
        mi, mj = ni + di, nj + dj
        ti, tj = ni + 2 * di, nj + 2 * dj
        nm, om = floors_of(mi, mj)
        nt, ot = floors_of(ti, tj)
        for km in range(int(nm.max())):
            hm = nm > km
            for kt in range(int(nt.max())):
                h = hm & (nt > kt)
                a = np.flatnonzero(h)
                fa, fm, fb = nf[a], om[a] + km, ot[a] + kt
                good = nid[fb] >= 0
                a, fa, fm, fb = a[good], fa[good], fm[good], fb[good]
                two1, dn1, up1 = _step_rule(F, fa, fm, d1)
                two2, dn2, up2 = _step_rule(F, fm, fb, d1)
                two = two1 & two2
                fwd = (two1 | dn1) & (two2 | dn2) & ~two
                bwd = (two1 | up1) & (two2 | up2) & ~two
                b = nid[fb]
                for sel, s, t, kind in ((two, a, b, E_NORMAL), (two, b, a, E_NORMAL), (fwd, a, b, E_DROP),
                                        (bwd, b, a, E_DROP)):
                    R.append(s[sel]); C.append(t[sel]); KIND.append(np.full(int(sel.sum()), kind, np.uint8))
    R, C, KIND = np.concatenate(R), np.concatenate(C), np.concatenate(KIND)
    key = R * len(nf) + C
    key, first = np.unique(key, return_index=True)          # several cells in between: one edge
    R, C, KIND = R[first], C[first], KIND[first]
    n = len(nf)

    # node attributes
    road = (F.okf[nf] & 2) > 0
    lift = (F.okf[nf] & 4) > 0
    gate = np.zeros(n, np.uint8)
    cg = F.gate.ravel()[cell_of[nf]]
    for k, g in enumerate(scan_gates["gates"], start=1):
        near = (cg == k) & (np.abs(P[:, 1] - (g["c"][1] - g["s"][1] / 2)) < 12)
        gate[near] = k
    for g in acc["gates"]:
        if "box" in g:
            x0, x1, y0, y1, z0, z1 = g["box"]
            inb = (P[:, 0] >= x0) & (P[:, 0] <= x1) & (P[:, 1] >= y0) & (P[:, 1] <= y1) & (P[:, 2] >= z0) & (P[:, 2] <= z1)
            gate[inb] = g["id"]
    # how far each node is from an edge (fewer than 8 two-way neighbours = at a drop-off or wall)
    two = KIND == E_NORMAL
    deg = np.bincount(R[two], minlength=n)
    edge0 = deg < 8
    edge1 = np.zeros(n, bool)
    edge1[C[two & edge0[R]]] = True
    edge1 &= ~edge0
    tan = F.tan[nf]
    fac = np.where(road, 1.0, OFFROAD) * (1 + SLOPE_K * np.minimum(tan, 1.5))
    fac *= np.where(edge0, EDGE_K[0], np.where(edge1, EDGE_K[1], 1.0))
    fac = np.where(road & ~edge0, np.where(road, 1.0, fac), fac)       # roads: no penalty for their own verges
    dist = np.linalg.norm(P[R] - P[C], axis=1)
    W = dist * (fac[R] + fac[C]) / 2
    W += np.where(KIND == E_DROP, DROP_COST + 3 * np.abs(P[R, 1] - P[C, 1]), 0)
    W += np.where(lift[C] & ~lift[R], TOLL_COST, 0)
    W += np.where((gate[C] > 0) & (gate[R] != gate[C]), DYNAMITE_COST, 0)

    # hand-placed links (the Volcano drop, the Rock Bridge) and the ferry
    from scipy.spatial import cKDTree
    tree = cKDTree(P[:, [0, 2]])

    def node_near(p, max_d=24.0):
        idx = tree.query_ball_point([p[0], p[2]], max_d)
        if not idx:
            return -1
        idx = np.array(idx)
        d = np.hypot(P[idx, 0] - p[0], P[idx, 2] - p[2]) + 2 * np.abs(P[idx, 1] - p[1])
        return int(idx[np.argmin(d)])

    extra = []
    links = []
    for L in acc["links"]:
        a, b = node_near(L["from"]), node_near(L["to"])
        if a < 0 or b < 0:
            raise RuntimeError(f"link {L['id']}: no node near its ends")
        cost = float(np.linalg.norm(P[a] - P[b])) * OFFROAD + (DYNAMITE_COST if L["kind"] == "rockbridge" else DROP_COST)
        extra.append((a, b, E_LINK, cost))
        if L.get("two_way"):
            extra.append((b, a, E_LINK, cost))
        links.append({"id": L["id"], "kind": L["kind"], "a": a, "b": b, "text": L["text"], "two_way": bool(L.get("two_way"))})
    for a, b, kind, cost in extra:
        R = np.append(R, a); C = np.append(C, b); KIND = np.append(KIND, np.uint8(kind)); W = np.append(W, cost)
    # the ferry: from the dock you can drive onto at each end (the boat's own path ends out on the water)
    from scipy import sparse
    from scipy.sparse.csgraph import breadth_first_order, connected_components
    A = sparse.csr_matrix((np.ones(len(R)), (R, C)), shape=(n, n))
    home = node_near(HOME)
    reach = np.zeros(n, bool)
    reach[breadth_first_order(A, home, directed=True, return_predecessors=False)] = True
    _, wlab = connected_components(A, directed=True, connection="weak")
    wsize = np.bincount(wlab)
    ferry = scan_gates["ferry"]
    over = np.array([q["p"] for q in ferry["TripOver"]], float)
    back = np.array([q["p"] for q in ferry["TripBack"]], float)
    docks = []
    for p, want in ((over[0], reach), (over[-1], None)):
        idx = np.array(tree.query_ball_point([p[0], p[2]], 160.0))
        if want is not None:
            idx = idx[want[idx]]
        else:
            idx = idx[wsize[wlab[idx]] == wsize[wlab[idx]].max()]
        if not len(idx):
            raise RuntimeError(f"no ground near the ferry dock at {p}")
        docks.append(int(idx[np.argmin(np.hypot(P[idx, 0] - p[0], P[idx, 2] - p[2]))]))
    for a, b in ((docks[0], docks[1]), (docks[1], docks[0])):
        R = np.append(R, a); C = np.append(C, b); KIND = np.append(KIND, np.uint8(E_FERRY)); W = np.append(W, FERRY_COST)
    A = sparse.csr_matrix((np.ones(len(R)), (R, C)), shape=(n, n))
    reach[:] = False
    reach[breadth_first_order(A, home, directed=True, return_predecessors=False)] = True

    nflag = road.astype(np.uint8) | (lift.astype(np.uint8) << 1) | (reach.astype(np.uint8) << 2)
    return dict(P=P, nf=nf.astype(np.int32), nflag=nflag, gate=gate, r=R.astype(np.int32), c=C.astype(np.int32),
                w=W.astype(np.float32), kind=KIND, docks=np.array(docks, np.int32), ferry_over=over.astype(np.float32),
                ferry_back=back.astype(np.float32), junctions=_junctions(F),
                links=np.array(json.dumps(links)),
                f_count=F.count, f_y4=np.round(F.y * 4).astype(np.int16), f_okf=F.okf,
                f_ny=np.round(1 / np.sqrt(1 + F.tan ** 2) * 255).astype(np.uint8), f_gate=F.gate,
                f_grid=np.array([F.x0, F.z0, F.step], np.float32))


def cached_graph():
    """The routing graph's file in the user's cache, built from the scan the first time (a few seconds)."""
    import hashlib
    from .paths import CACHE
    h = hashlib.sha1()
    for f in ("world_layers.npz", "world_gates.json", "world_access.json"):
        h.update((RES / "data" / f).read_bytes())
    h.update(repr((GRAPH_VERSION, COARSE, HEAD_MIN, NY_MIN, WATER_DEPTH, DROP, OFFROAD, SLOPE_K, EDGE_K, DROP_COST,
                   TOLL_COST, DYNAMITE_COST, FERRY_COST, HOME)).encode())
    f = CACHE / f"worldnav_{h.hexdigest()[:10]}.npz"
    if not f.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        for old in CACHE.glob("worldnav_*.npz"):
            old.unlink()
        tmp = f.with_suffix(".tmp.npz")
        np.savez_compressed(tmp, **build())
        tmp.replace(f)
    return f


# ------------------------------------------------------------------------------------------------ routing
class WorldNav:
    def __init__(self, path=None):
        from scipy import sparse
        from scipy.spatial import cKDTree
        z = np.load(path or cached_graph())
        self.P = z["P"].astype(np.float64)
        self.nflag, self.gate = z["nflag"], z["gate"]
        r, c, w, kind = z["r"], z["c"], z["w"], z["kind"]
        n = len(self.P)
        self.n = n
        self.A = sparse.csr_matrix((w.astype(np.float64), (r, c)), shape=(n, n))
        self.AT = self.A.T.tocsr()
        self.special = {(int(a), int(b)): int(k) for a, b, k in zip(r, c, kind) if k in (E_FERRY, E_LINK)}
        self.docks = [int(d) for d in z["docks"]]
        self.ferry_over, self.ferry_back = z["ferry_over"].astype(np.float64), z["ferry_back"].astype(np.float64)
        self.links = json.loads(str(z["links"]))
        self.junctions = z["junctions"].astype(np.float64)
        self.jtree = cKDTree(self.junctions) if len(self.junctions) else None
        g = z["f_grid"]
        self.F = Floors(z["f_count"], z["f_y4"], z["f_okf"], z["f_ny"], z["f_gate"], g[0], g[1], g[2])
        self.tree = cKDTree(self.P[:, [0, 2]])
        self.access = _access()
        self._trees = OrderedDict()

    # ---------------------------------------------------------------------------------------- nodes
    def node_near(self, p, max_d=40.0, finite=None, reach=False):
        """The graph node for a position: near it on the map, at about its height (a cave below / a ledge above are
        other floors). finite: only nodes with a finite value there (reachable); reach: only nodes you can drive
        to from the main island."""
        p = np.asarray(p, float)
        for rad in (12.0, max_d):
            idx = self.tree.query_ball_point([p[0], p[2]], rad)
            if not idx:
                continue
            idx = np.array(idx)
            if finite is not None:
                idx = idx[np.isfinite(finite[idx])]
            if reach:
                idx = idx[(self.nflag[idx] & 4) > 0]
            if not len(idx):
                continue
            d = np.hypot(self.P[idx, 0] - p[0], self.P[idx, 2] - p[2]) + 2.5 * np.abs(self.P[idx, 1] - p[1])
            return int(idx[np.argmin(d)])
        return None

    def _nearest_of(self, p, mask):
        """Nearest node (in 3D) among mask, or None."""
        idx = np.flatnonzero(mask)
        if not len(idx):
            return None
        d = np.linalg.norm(self.P[idx] - np.asarray(p, float), axis=1)
        return int(idx[np.argmin(d)])

    def drivable_at(self, x, z, radius=10.0):
        """A drivable spot near map point (x, z) (the top one you can drive to, else the top one), or None."""
        idx = self.tree.query_ball_point([x, z], radius)
        if not idx:
            return None
        idx = np.array(idx)
        reach = idx[(self.nflag[idx] & 4) > 0]
        idx = reach if len(reach) else idx
        return self.P[idx[np.argmax(self.P[idx, 1])]].copy()

    def _tree(self, dest):
        """(cost to dest, next node towards dest) for every node; cached per destination node."""
        if dest in self._trees:
            self._trees.move_to_end(dest)
            return self._trees[dest]
        from scipy.sparse.csgraph import dijkstra
        d, pred = dijkstra(self.AT, directed=True, indices=dest, return_predecessors=True)
        self._trees[dest] = (d, pred)
        while len(self._trees) > 3:
            self._trees.popitem(last=False)
        return d, pred

    # ---------------------------------------------------------------------------------------- routes
    def route(self, a, b):
        """Route from a to b: dict(poly (N, 3), tags (N,) uint8, events [...], ferry (i0, i1) or None,
        walk: studs at the end that can't be driven (b is somewhere no car can get to)), or None.
        events: {"i": route index, "kind": "toll" | "gate" | "drop" | "rockbridge" | "walk", "text"}."""
        a, b = np.asarray(a, float), np.asarray(b, float)
        nb = self.node_near(b)
        if nb is None or not self.nflag[nb] & 4:
            # somewhere you can't drive to (a cliff top, under the map): as close as you can drive
            nb = self.node_near(b, reach=True)
            if nb is None:
                nb = self._nearest_of(b, (self.nflag & 4) > 0)
        if nb is None:
            return None
        dist, pred = self._tree(nb)
        na = self.node_near(a, finite=dist)
        if na is None:
            na = self._nearest_of(a, np.isfinite(dist))
            if na is None or np.linalg.norm(self.P[na] - a) > 400:
                return None
        path = [na]
        while path[-1] != nb and len(path) < 100000:
            nxt = pred[path[-1]]
            if nxt < 0:
                return None
            path.append(int(nxt))
        r = self._polyline(a, b, path)
        walk = float(np.hypot(*(self.P[nb, [0, 2]] - b[[0, 2]])))
        r["walk"] = walk if walk > 30 or b[1] - self.P[nb, 1] > 20 else 0.0     # (below the ground: a basement, a bad height)
        if r["walk"]:
            i = int(np.argmin(np.linalg.norm(r["poly"] - self.P[nb], axis=1)))
            r["events"].append({"i": i, "kind": "walk", "text": "Park here: the rest is on foot"})
        return r

    def _polyline(self, a, b, path):
        P = self.P
        # pieces: runs of ordinary steps (smoothed), split at the special steps
        pts, kinds = [a], [0]
        run = [path[0]]
        marks = []                                          # (index into pts, kind, info)

        def flush(run):
            sm = self._smooth(run)
            for k in sm[1:] if len(pts) > 1 and np.allclose(pts[-1], P[sm[0]]) else sm:
                pts.append(P[k]); kinds.append(0)

        for u, v in zip(path[:-1], path[1:]):
            sp = self.special.get((u, v))
            if sp is None:
                run.append(v)
                continue
            flush(run)
            if sp == E_FERRY:
                fp = self.ferry_over if u == self.docks[0] else self.ferry_back
                marks.append((len(pts), "ferry_start", None))
                for q in fp:
                    pts.append(q); kinds.append(FERRY)
                marks.append((len(pts), "ferry_end", None))
            else:
                L = next(L for L in self.links if (L["a"], L["b"]) in ((u, v), (v, u)))
                marks.append((len(pts) - 1, L["kind"], L["text"]))
            run = [v]
        flush(run)
        pts.append(b); kinds.append(0)
        poly = np.array(pts, float)
        kinds = np.array(kinds, np.uint8)
        # resample, carrying the ferry tag and the marks along
        seg = np.linalg.norm(np.diff(poly, axis=0), axis=1)
        s = np.concatenate([[0], np.cumsum(seg)])
        if s[-1] < 1e-6:
            return {"poly": poly[:1].repeat(2, 0), "tags": np.zeros(2, np.uint8), "events": [], "ferry": None}
        ss = np.append(np.arange(0, s[-1], SAMPLE_OUT), s[-1])
        out = np.stack([np.interp(ss, s, poly[:, k]) for k in range(3)], 1)
        src = np.clip(np.searchsorted(s, ss, side="right") - 1, 0, len(poly) - 2)
        tags = np.where((kinds[src] & FERRY) & (kinds[src + 1] & FERRY), FERRY, 0).astype(np.uint8)
        f = self.F.nearest_floor(out)
        hasf = f >= 0
        fl = np.where(hasf, self.F.okf[np.maximum(f, 0)], 0)
        tags |= np.where((fl & 2) > 0, ROAD, 0).astype(np.uint8)
        tags |= np.where((fl & 4) > 0, LIFT, 0).astype(np.uint8)
        gi, gj = self.F.ij(out[:, 0], out[:, 2])
        gi, gj = np.clip(gi, 0, self.F.nz - 1), np.clip(gj, 0, self.F.nx - 1)
        g = self.F.gate[gi, gj]
        for gd in self.access["gates"]:
            if "box" in gd:
                x0, x1, y0, y1, z0, z1 = gd["box"]
                inb = (out[:, 0] >= x0) & (out[:, 0] <= x1) & (out[:, 1] >= y0) & (out[:, 1] <= y1) & \
                      (out[:, 2] >= z0) & (out[:, 2] <= z1)
                g = np.where(inb, gd["id"], g)
        tags[g > 0] |= GATE
        tags[tags & FERRY > 0] &= FERRY
        events, ferry = [], None
        idx = lambda k: int(min(np.searchsorted(ss, s[min(k, len(s) - 1)]), len(ss) - 1))
        fs = [idx(k) for k, kind, _ in marks if kind == "ferry_start"]
        fe = [idx(k) for k, kind, _ in marks if kind == "ferry_end"]
        if fs and fe:
            ferry = (fs[0], fe[0])
        for k, kind, text in marks:
            if kind in ("drop", "rockbridge"):
                events.append({"i": idx(k), "kind": kind, "text": text})
        # dynamite gates: where the route enters one
        gate_ids = np.where(tags & GATE, g, 0)
        for i in np.flatnonzero((gate_ids > 0) & (np.concatenate([[0], gate_ids[:-1]]) != gate_ids)):
            gd = next((x for x in self.access["gates"] if x["id"] == int(gate_ids[i])), None)
            if gd is not None:
                events.append({"i": max(0, int(i) - 3), "kind": "gate", "text": gd["text"], "name": gd["name"]})
        # the toll bridge: pay at the booth on the side you come from
        lift = (tags & LIFT) > 0
        for i in np.flatnonzero(lift & ~np.concatenate([[False], lift[:-1]])):
            booths = self.access["toll"]["booths"]
            bd = [np.hypot(*(out[:i + 1, [0, 2]] - np.array(bb["pos"])[[0, 2]]).T) for bb in booths]
            k = int(np.argmin([d.min() for d in bd]))
            j = int(np.argmin(bd[k]))
            t = self.access["toll"]
            events.append({"i": j, "kind": "toll", "text": f"Pay {booths[k]['npc']} ${t['price']} for the bridge"})
        events.sort(key=lambda e: e["i"])
        return {"poly": out, "tags": tags, "events": events, "ferry": ferry}

    # ---------------------------------------------------------------------------------------- straightening
    def _seg_check(self, p, q, road_frac_min):
        """Straight from p to q: (drivable, cost). Drivable = every 2 studs a dry, roomy floor near the expected
        height with a gentle enough step to the last, and room for the car either side; cost as the graph's."""
        d = q - p
        L = float(math.hypot(d[0], d[2]))
        if L < 1e-6:
            return True, 0.0
        n = max(2, int(L / 2.0) + 1)
        t = np.linspace(0, 1, n)
        line = p[None] + t[:, None] * d[None]
        F = self.F
        side = np.array([-d[2], 0, d[0]]) / L * 4.0
        f = F.nearest_floor(line, max_dy=8.0)
        if (f < 0).any():
            return False, 0.0
        y = F.y[f]
        dy = np.abs(np.diff(y))
        allow = np.minimum(1.0 + 2.0 * np.maximum(F.tan[f[1:]], F.tan[f[:-1]]) * 1.1, 1.6)
        if (dy > allow).any():
            return False, 0.0
        for sgn in (1, -1):
            g = F.nearest_floor(np.column_stack([line[:, 0] + sgn * side[0], y, line[:, 2] + sgn * side[2]]), max_dy=2.0)
            if (g < 0).any():
                return False, 0.0
        road = (F.okf[f] & 2) > 0
        if road.mean() < road_frac_min:
            return False, 0.0
        fac = np.where(road, 1.0, OFFROAD) * (1 + SLOPE_K * np.minimum(F.tan[f], 1.5))
        return True, float(L * fac.mean())

    def _smooth(self, run):
        """String-pull a run of graph nodes: drop corners wherever driving straight is possible and no dearer (and
        keeps to the road as much as the graph's way does)."""
        if len(run) <= 2:
            return list(run)
        P = self.P
        nf = self.nflag
        # the graph's cost along the run, cumulatively
        road = (nf[run] & 1) > 0
        seg = np.linalg.norm(np.diff(P[run], axis=0), axis=1)
        fac = np.where(road[1:] & road[:-1], 1.0, OFFROAD)
        cum = np.concatenate([[0], np.cumsum(seg * fac)])
        roadc = np.concatenate([[0], np.cumsum(road[1:].astype(float))])
        out = [0]
        i = 0
        k = len(run)
        while i < k - 1:
            j = min(k - 1, i + 48)
            best = i + 1
            lo = i + 1
            while j > lo:
                rf = (roadc[j] - roadc[i]) / max(j - i, 1) - 0.15
                ok, cost = self._seg_check(P[run[i]], P[run[j]], rf)
                if ok and cost <= (cum[j] - cum[i]) * 1.02 + 1.0:
                    best = j
                    break
                j = lo + (j - lo) // 2 if j - lo > 6 else j - 1
            out.append(best)
            i = best
        return [run[o] for o in out]
