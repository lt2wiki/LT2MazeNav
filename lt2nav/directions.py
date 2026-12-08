"""Turn-by-turn directions ("Turn right · 60 studs") from the route the engine plans.

Outside the cave (the planner's route info says which part that is) the route follows roads and open ground:
announced are turns at road junctions, leaving / joining a road (with the side), clear turns across open ground,
and what the route itself needs done there (pay the bridge toll, dynamite a boulder, drive off a ledge, the
Rock Bridge, the ferry), each with a "then" for the next one if it comes soon after. Bends in a road aren't.

In the cave, a turn is announced where the route's heading changes by more than STRAIGHT_DEG AND the player has a choice
there: a junction (three or more ways out within a few car lengths) or an open cave room. Bends in a corridor
with only one way on aren't announced, like a sat-nav doesn't announce every curve in the road.

Ways out are counted on the drivable navigation graph (not by straight-line distance, so a parallel corridor
behind a wall doesn't count): the nodes JUNCTION_R1..R2 studs away along the floor, grouped into connected runs.
"""
import math

import numpy as np

STRAIGHT_DEG = 35.0      # heading changes smaller than this (through a bend) count as "continue"
WINDOW = 14.0            # studs over which a turn's heading change is measured
MIN_AHEAD = 3.0          # manoeuvres closer than this are treated as already under way
JUNCTION_R1, JUNCTION_R2 = 11.0, 15.0


def _headings(xz):
    d = np.diff(xz, axis=0)
    return np.arctan2(d[:, 0], -d[:, 1])        # 0 = north (-z), clockwise positive (east = +90°)


def _wrap(a):
    return (a + math.pi) % (2 * math.pi) - math.pi


def classify(deg):
    """Signed heading change (deg, + = right) -> (kind, text)."""
    a = abs(deg)
    side = "right" if deg > 0 else "left"
    if a < STRAIGHT_DEG:
        return "straight", "Continue straight"
    if a < 60:
        return f"slight_{side}", f"Keep {side}"
    if a < 135:
        return side, f"Turn {side}"
    if a < 165:
        return f"sharp_{side}", f"Sharp {side}"
    return f"uturn_{side}", "Turn around"


# outside the cave
W_WINDOW = 16.0          # studs over which a turn's heading change is measured
W_ROAD_TURN = 30.0       # smallest turn announced at a road junction
W_OPEN_TURN = 50.0       # ... across open ground
W_JUNCTION_R = 30.0      # a junction this close to the turn: it's at the junction
W_MIN_ROAD = 90.0        # a stretch of road shorter than this doesn't count as one (crossing a road, a stub)
W_MIN_OPEN = 60.0        # ... of open ground between roads (a gap between road parts, cutting a corner)
W_CLUSTER = 40.0         # turns across open ground closer together than this are one (their net turn)
START_QUIET = 20.0       # studs at the start of the route without turns (getting onto it from where you are)
THEN_WITHIN = 80.0       # a manoeuvre this soon after the next one is shown with it ("then ...")
EVENT_KIND = {"toll": "toll", "gate": "dynamite", "rockbridge": "dynamite", "drop": "drop", "walk": "walk"}


class Directions:
    def __init__(self, router, nav=None):
        self.router = router
        self.nav = nav                 # outside the cave: the ground router (worldnav.WorldNav), for its junctions
        self._ways = {}
        self._A = None
        self._plan = None

    # -------------------------------------------------------------------------------- junctions
    def _length_matrix(self):
        if self._A is None:
            from scipy import sparse
            g, mc = self.router.g, self.router.min_clear
            r, c, d = g.edges
            keep = np.minimum(g.clearance[r], g.clearance[c]) >= mc
            r, c, d = r[keep], c[keep], d[keep]
            n = len(g.coords)
            self._A = sparse.coo_matrix((np.concatenate([d, d]), (np.concatenate([r, c]), np.concatenate([c, r]))),
                                        shape=(n, n)).tocsr()
        return self._A

    def ways_out(self, node):
        """Number of separate ways out of the area around a graph node (0 = open room, i.e. one ring all round)."""
        if node in self._ways:
            return self._ways[node]
        from scipy.sparse.csgraph import connected_components, dijkstra
        A = self._length_matrix()
        d = dijkstra(A, directed=False, indices=node, limit=JUNCTION_R2)
        ring = np.flatnonzero((d >= JUNCTION_R1) & (d <= JUNCTION_R2))
        if len(ring) == 0:
            n = 1
        else:
            k, lab = connected_components(A[ring][:, ring], directed=False)
            sizes = np.bincount(lab)
            k = int((sizes >= 3).sum())             # ignore single-voxel specks
            # one run that goes all the way round = an open room
            xz = self.router.xyz[ring][:, [0, 2]] - self.router.xyz[node, [0, 2]]
            ang = np.arctan2(xz[:, 0], -xz[:, 1])
            cover = len(np.unique(((ang + math.pi) / (2 * math.pi) * 24).astype(int) % 24)) / 24
            n = 0 if (k <= 1 and cover > 0.8) else k
        if len(self._ways) > 20000:
            self._ways.clear()
        self._ways[node] = n
        return n

    def is_choice(self, p, turn_deg):
        """Worth announcing in the cave: a junction, or a clear turn (60°+) in an open room."""
        node = self.router.nearest_node(np.asarray(p, float), max_dist=8.0)
        if node is None:
            return True
        w = self.ways_out(node)
        return w >= 3 or (w == 0 and abs(turn_deg) >= 60)

    # -------------------------------------------------------------------------------- manoeuvres
    def next_maneuver(self, route, remaining=None, dest_label="destination", ferry=None, info=None, at=0):
        """{"kind", "text", "dist", "then"} for the next manoeuvre on the route from its point `at` on (dist = studs
        to it; then = the one after it, {"kind", "text"}, when that follows within THEN_WITHIN studs), or None.
        The manoeuvres are worked out once per route (plan), so they stay put while you drive it. info: the
        planner's description of the route (Planner.info); without it the route is all in the cave, except for a
        ferry crossing at route indices ferry = (i0, i1)."""
        if route is None or len(route) - at < 2:
            return None
        p = np.asarray(route, float)
        plan, s = self.plan(p, info, ferry)
        at = int(min(max(at, 0), len(p) - 1))
        here = float(s[at])
        total = float(remaining) if remaining is not None else float(s[-1] - here)
        arrive = {"kind": "arrive", "text": f"Arrive at {dest_label}", "dist": total, "then": None}
        fe = (info or {}).get("ferry", ferry)
        if fe is not None and fe[0] <= at < fe[1]:                    # on board
            return {"kind": "ferry", "text": "Ride the ferry across", "dist": float(s[min(fe[1], len(s) - 1)] - here),
                    "then": None}
        ahead = [m for m in plan if m[0] - here >= MIN_AHEAD]
        if not ahead:
            return arrive
        d, kind, text = ahead[0]
        nxt = ahead[1] if len(ahead) > 1 else (here + total, "arrive", f"Arrive at {dest_label}")
        then = {"kind": nxt[1], "text": nxt[2]} if nxt[0] - d <= THEN_WITHIN else None
        return {"kind": kind, "text": text, "dist": float(d - here), "then": then}

    def plan(self, p, info=None, ferry=None):
        """The route's manoeuvres, [(studs from its start, kind, text)] in order, and its cumulative lengths.
        Cached for the last route."""
        key = (len(p), p[0].tobytes(), p[-1].tobytes(), id(info))
        if self._plan is not None and self._plan[0] == key:
            return self._plan[1], self._plan[2]
        seg = np.linalg.norm(np.diff(p[:, [0, 2]], axis=0), axis=1)
        s = np.concatenate([[0.0], np.cumsum(seg)])
        n = len(p)
        if info is None:
            info = {"tags": np.zeros(n, np.uint8), "events": [], "ferry": ferry, "world": (0, 0)}
            if ferry is not None:
                info["world"] = (max(ferry[0] - 1, 0), min(ferry[1] + 1, n))
        cands = []                                       # (dist, priority, kind, text): 0 = must do, 1 = road, 2 = turn
        w0, w1 = max(0, info["world"][0]), min(n, info["world"][1])
        if w0 > 0:                                       # the cave before / after the part outside
            cands += [(d, 2, k, t) for d, k, t in self._cave_turns(p[:w0 + 1], s[:w0 + 1])]
        if w1 < n and w1 - 1 >= 0:
            cands += [(d + s[w1 - 1], 2, k, t) for d, k, t in self._cave_turns(p[w1 - 1:], s[w1 - 1:] - s[w1 - 1])]
        fe = info.get("ferry")
        if fe is not None:
            cands.append((float(s[min(max(fe[0], 0), n - 1)]), 0, "ferry", "Drive onto the ferry"))
        for e in info.get("events", []):
            i = min(max(e["i"], 0), n - 1)
            cands.append((float(s[i]), 0, EVENT_KIND.get(e["kind"], "pin"), e["text"]))
        if w1 - w0 >= 3:
            tags = np.asarray(info["tags"])[:n]
            skip = np.zeros(n, bool)
            if fe is not None:
                skip[max(fe[0], 0):min(fe[1] + 1, n)] = True
            # the first stretch: from where you are onto the route proper, not worth a word
            skip[w0:int(np.searchsorted(s, s[w0] + START_QUIET))] = True
            cands += self._world_turns(p, s, tags, w0, w1, skip)
        cands = [c for c in cands if c[0] < s[-1] - 25 or c[1] == 0]         # turns at the very end: just arrive
        cands.sort(key=lambda c: (c[0], c[1]))
        # one manoeuvre per spot: what has to be done there (or the road change) says it all
        out = []
        for c in cands:
            if out and c[0] - out[-1][0] < 15:
                if c[1] < out[-1][1]:
                    out[-1] = c
                continue
            out.append(c)
        plan = [(d, k, t) for d, _, k, t in out]
        self._plan = (key, plan, s)
        return plan, s

    # -------------------------------------------------------------------------------- in the cave
    def _cave_turns(self, p, s):
        """[(dist, kind, text)] of the turns worth announcing along a stretch of route in the cave."""
        out = []
        if len(p) < 3:
            return out
        h = _headings(p[:, [0, 2]])
        n = len(h)
        i = 1
        while i < n:
            if s[i] < MIN_AHEAD:
                i += 1
                continue
            j = min(int(np.searchsorted(s, s[i] + WINDOW)), n - 1)
            if j <= i:
                break
            if abs(math.degrees(_wrap(h[j] - h[i - 1]))) >= STRAIGHT_DEG:
                # apex = where the heading changes fastest; the turn = heading before the bend vs after it
                k = i + int(np.argmax(np.abs(_wrap(np.diff(h[i - 1:j + 1])))))
                a = h[max(int(np.searchsorted(s, s[k] - WINDOW)), 0)]
                b = h[min(int(np.searchsorted(s, s[k] + WINDOW)), n - 1)]
                turn = math.degrees(_wrap(b - a))
                kind, text = classify(turn)
                if kind != "straight" and self.is_choice(p[k], turn):
                    out.append((float(s[k]), kind, text))
                i = j                                   # past this bend
                continue
            i += 1
        return out

    # -------------------------------------------------------------------------------- outside
    def _junction_near(self, xz):
        nav = self.nav
        return nav is not None and nav.jtree is not None and bool(nav.jtree.query_ball_point(xz, W_JUNCTION_R))

    def _world_turns(self, p, s, tags, w0, w1, skip):
        """[(dist, priority, kind, text)] for the part outside the cave (route indices w0..w1): turns at junctions,
        leaving / joining the road, clear turns across open ground."""
        from .worldnav import LIFT, ROAD
        out = []
        h = _headings(p[:, [0, 2]])                      # h[i]: heading from point i to i + 1
        n = len(p)

        def heading_at(dist):
            return h[min(max(int(np.searchsorted(s, dist)) - 1, 0), len(h) - 1)]

        def turn_at(i):
            return math.degrees(_wrap(heading_at(s[i] + W_WINDOW) - heading_at(s[i] - W_WINDOW)))

        # road / open ground, with stretches shorter than W_MIN_RUN merged into what's around them
        road = (tags & (ROAD | LIFT)) > 0                # the lift bridge's deck is road too
        runs = []                                        # [start, end) index runs of equal road-ness
        i = w0
        while i < w1:
            j = i
            while j < w1 and road[j] == road[i]:
                j += 1
            runs.append([i, j, bool(road[i])])
            i = j
        changed = True
        while changed and len(runs) > 1:
            changed = False
            for k, (a, b, r) in enumerate(runs):
                if s[min(b, n - 1)] - s[a] < (W_MIN_ROAD if r else W_MIN_OPEN):
                    if k > 0:
                        runs[k - 1][1] = b
                    else:
                        runs[k + 1][0] = a
                    del runs[k]
                    changed = True
                    break
            m = []
            for r in runs:                               # join neighbours that now match
                if m and m[-1][2] == r[2]:
                    m[-1][1] = r[1]
                else:
                    m.append(r)
            runs = m
        on_road = np.zeros(n, bool)
        for a, b, r in runs:
            on_road[a:b] = r
        # leaving / joining the road
        for (a, b, r), (a2, b2, r2) in zip(runs[:-1], runs[1:]):
            i = a2
            if skip[max(i - 1, 0):i + 1].any():
                continue
            t = turn_at(i)
            side = "right" if t > 0 else "left"
            if r and not r2:
                kind, text = (side, f"Turn {side} off the road") if abs(t) >= W_ROAD_TURN else \
                    ("straight", "Leave the road, straight on")
            else:
                kind, text = (side, f"Turn {side} onto the road") if abs(t) >= W_ROAD_TURN else \
                    ("straight", "Join the road ahead")
            out.append((float(s[i]), 1, kind, text))
        # turns: at junctions on the road; across open ground, the net turn of each bunch of bends
        apex = []                                        # (index, on road)
        i = max(w0, 1)
        while i < w1 - 1:
            if skip[i]:
                i += 1
                continue
            t = turn_at(i)
            if abs(t) >= (W_ROAD_TURN if on_road[i] else 25.0):
                j_hi = min(int(np.searchsorted(s, s[i] + W_WINDOW)), w1 - 1)
                ks = np.arange(i, max(j_hi, i + 1))
                k = int(ks[np.argmax([abs(turn_at(q)) for q in ks])])
                apex.append(k)
                i = max(k + 1, int(np.searchsorted(s, s[k] + W_WINDOW)))
                continue
            i += 1
        g = 0
        while g < len(apex):
            k0 = apex[g]
            if on_road[k0]:
                t = turn_at(k0)
                if self._junction_near(p[k0, [0, 2]]):
                    kind, text = classify(t)
                    if kind != "straight":
                        out.append((float(s[k0]), 2, kind, text))
                g += 1
                continue
            h_ = g
            while h_ + 1 < len(apex) and not on_road[apex[h_ + 1]] and s[apex[h_ + 1]] - s[apex[h_]] < W_CLUSTER:
                h_ += 1
            k1 = apex[h_]
            t = math.degrees(_wrap(heading_at(s[k1] + W_WINDOW) - heading_at(s[k0] - W_WINDOW)))
            if abs(t) >= W_OPEN_TURN:
                kind, text = classify(min(abs(t), 160.0) * (1 if t > 0 else -1))     # a hairpin, not a U-turn
                if kind != "straight":
                    out.append((float(s[k0]), 2, kind, text))
            g = h_ + 1
        return out


def fmt_dist(studs):
    """'60 studs', rounded the way a sat-nav does: to 5 below 100, to 10 below 500, to 50 above."""
    if studs is None:
        return ""
    v = max(0.0, float(studs))
    step = 5 if v < 100 else 10 if v < 500 else 50
    return f"{int(round(v / step) * step)} studs"
