"""The clickable HUD: turn-by-turn box, minimap with zoom buttons, and the big map for picking a waypoint.

Toolkit-neutral: Hud.build() returns a list of drawing commands in overlay coordinates (logical pixels of the game
area), and Hud.press() / drag() / release() / key() handle the mouse and keyboard. The macOS (Cocoa) and Windows / Linux (Qt) front ends paint the
commands in a small window of their own that takes clicks without taking focus from Roblox (see Hud.region).

Commands (colours are (r, g, b, a) floats):
    ("rect", x, y, w, h, radius, fill, stroke, stroke_w)
    ("clip", x, y, w, h, radius)        ("unclip",)
    ("image", key, (u0, v0, u1, v1), m, alpha)   image key's pixels u0..u1 x v0..v1 drawn with the affine map
                                                 m = (a, b, c, d, tx, ty): screen = (a*u + c*v + tx, b*u + d*v + ty)
    ("line", pts, colour, width)        open polyline, round joins / caps (pts: (N, 2))
    ("poly", pts, fill, stroke, stroke_w)
    ("circle", cx, cy, r, fill, stroke, stroke_w)
    ("text", s, x, y, size, bold, colour, align)   y = top of the text; align "l" / "c" / "r" (x = left / centre / right)
    ("textcaret", s, x, y, size, colour, caret)    left-aligned text with a text cursor after it (caret: colour/None)
    ("glass", x, y, w, h, radius, fill)  a Liquid Glass panel (macOS); painters without it fill the rect instead
Fills may be a colour or a vertical gradient ("grad", top, bottom) (lt2nav/hudtheme.py).
"""
import math
import time

import numpy as np

from .directions import fmt_dist
from . import minimap, worldmap
from .hudtheme import palette, with_alpha
from .world import DESTINATIONS, ENTRANCE, WAYPOINT

CORNERS = ("br", "bl", "tr", "tl")
OPACITIES = ((1.0, "Solid"), (0.75, "75%"), (0.55, "55%"), (0.35, "35%"))
# minimap widths in studs, each about 1.7x the last; 0 = the whole map, north up. A map only offers the steps well
# short of its own width (zoom_levels), so the last step in from "whole map" isn't a sudden jump.
ZOOM_STEPS = (80, 140, 240, 400, 700, 1200, 2000, 3400)
SIZE_MIN, SIZE_MAX = 0.6, 2.2           # how far the minimap can be scaled from its edges
MAP_BG = {"world": (0.02, 0.57, 0.67, 1.0)}      # the wiki map's sea
LABEL_CATS = ("Maze", "Shops", "Regions")        # destinations named on the big map at any zoom
# the rest are named once zoomed in this far (zoom 1 = the whole map)
LABEL_ZOOM = {"Caves": 2.0, "Landforms": 2.0, "Structures": 2.0, "Oddities": 3.5, "People": 3.5}
BIG_ZOOM_MAX = {"world": 16.0, "map": 6.0}
MAZE_OUTLINE = (1.0, 0.85, 0.35, 0.95)
WHITE = (1, 1, 1, 1)
DIM = (0.90, 0.93, 0.96, 1)
ROUTE = (0.10, 0.62, 1.00, 1.0)          # the AR arrows' blue
ROUTE_EDGE = (0.02, 0.18, 0.40, 0.9)
WAYPOINT_COL = (0.86, 0.30, 0.92, 1.0)
DEST_COL = (0.20, 0.80, 0.70, 1.0)
ENTRANCE_COL = (0.45, 0.85, 0.45, 1.0)
FERRY_COL = (0.95, 0.97, 1.0, 1.0)
EVENT_COL = (1.0, 0.80, 0.20, 1.0)
EVENT_ICON = {"toll": "toll", "gate": "dynamite", "rockbridge": "dynamite", "drop": "drop", "walk": "walk"}


def _runs(mask):
    """[(start, end, value)] runs of equal values in a bool array (end inclusive)."""
    out, i, n = [], 0, len(mask)
    while i < n:
        j = i
        while j + 1 < n and mask[j + 1] == mask[i]:
            j += 1
        out.append((i, j, bool(mask[i])))
        i = j + 1
    return out


def _dashes(pts, on, off):
    """A screen polyline cut into dashes (on px drawn, off px gap)."""
    pts = np.asarray(pts, float)
    seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    s = np.concatenate([[0], np.cumsum(seg)])
    out, t = [], 0.0
    while t < s[-1]:
        u = np.linspace(t, min(t + on, s[-1]), 4)
        out.append(np.stack([np.interp(u, s, pts[:, 0]), np.interp(u, s, pts[:, 1])], 1))
        t += on + off
    return out


def _rot(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s], [s, c]])


class MapFrame:
    """A map picture: image key (worker.images) and the world area it covers; pixel (u, v) shows world point
    (x0 + u / scale, z0 + v / scale)."""

    def __init__(self, key, mod):
        self.key = key
        self.x0, self.x1, self.z0, self.z1, self.scale = mod.X0, mod.X1, mod.Z0, mod.Z1, mod.SCALE
        self.center = ((self.x0 + self.x1) / 2, (self.z0 + self.z1) / 2)
        self.w, self.h = self.x1 - self.x0, self.z1 - self.z0


MAZE = MapFrame("map", minimap)          # inside the cave
WORLD = MapFrame("world", worldmap)      # the rest of Lumberland (the wiki's map)


class MapView:
    """world (x, z) <-> screen, for a map drawn in rect (x, y, w, h)."""

    def __init__(self, rect, center_xz, px_per_stud, angle, anchor=(0.5, 0.5), frame=MAZE):
        self.frame = frame
        self.rect = rect
        x, y, w, h = rect
        self.c = np.asarray(center_xz, float)
        self.k = px_per_stud
        self.R = _rot(angle)                      # rotates map axes (x east, z south) into screen axes
        self.o = np.array([x + w * anchor[0], y + h * anchor[1]])

    def to_screen(self, xz):
        return (np.atleast_2d(xz) - self.c) @ self.R.T * self.k + self.o

    def to_world(self, pt):
        return (np.atleast_2d(pt) - self.o) / self.k @ self.R + self.c

    def image_matrix(self):
        """Affine map from base-map image pixels to the screen."""
        # world = (x0, z0) + uv / scale ; screen = R (world - c) k + o
        f = self.frame
        A = self.R * (self.k / f.scale)
        t = self.o + self.R @ (np.array([f.x0, f.z0]) - self.c) * self.k
        return (A[0, 0], A[1, 0], A[0, 1], A[1, 1], t[0], t[1])

    def visible_image_rect(self, pad=4):
        x, y, w, h = self.rect
        corners = self.to_world(np.array([[x, y], [x + w, y], [x, y + h], [x + w, y + h]], float))
        f = self.frame
        uv = (corners - [f.x0, f.z0]) * f.scale
        u0, v0 = np.floor(uv.min(0)) - pad
        u1, v1 = np.ceil(uv.max(0)) + pad
        W, H = f.w * f.scale, f.h * f.scale
        return (max(0.0, u0), max(0.0, v0), min(W, u1), min(H, v1))


def turn_icon(kind, cx, cy, s, col):
    """Commands for a sat-nav manoeuvre arrow centred at (cx, cy), about s px tall."""
    w = max(2.0, s * 0.13)
    out = []

    def arrow(pts):
        pts = np.asarray(pts, float) * s + [cx, cy]
        out.append(("line", pts[:-1] if len(pts) > 2 else pts, col, w))
        a, b = pts[-2], pts[-1]
        d = b - a
        d = d / max(np.linalg.norm(d), 1e-6)
        n = np.array([-d[1], d[0]])
        hs = s * 0.2
        tip = b + d * hs * 0.55
        out.append(("poly", np.array([tip, b - d * hs * 0.45 + n * hs, b - d * hs * 0.45 - n * hs]), col, None, 0))

    side = 1 if kind.endswith("right") else -1
    if kind == "straight":
        arrow([(0, 0.42), (0, -0.25), (0, -0.28)])
    elif kind in ("left", "right"):
        arrow([(-0.12 * side, 0.42), (-0.12 * side, -0.08), (0.18 * side, -0.08), (0.22 * side, -0.08)])
    elif kind.startswith("slight"):
        arrow([(-0.08 * side, 0.42), (-0.08 * side, 0.05), (0.16 * side, -0.22), (0.19 * side, -0.25)])
    elif kind.startswith("sharp"):
        arrow([(-0.1 * side, 0.42), (-0.1 * side, -0.22), (0.16 * side, 0.12), (0.18 * side, 0.15)])
    elif kind.startswith("uturn"):
        t = np.linspace(0, math.pi, 14)
        arc = [(-0.14 * side * math.cos(a), -0.1 - 0.14 * math.sin(a)) for a in t]
        arrow([(-0.14 * side, 0.42)] + arc + [(0.14 * side, 0.22), (0.14 * side, 0.25)])
    elif kind == "ferry":                                       # a boat
        hull = np.array([[-0.36, 0.05], [0.36, 0.05], [0.24, 0.26], [-0.24, 0.26]]) * s + [cx, cy]
        out.append(("poly", hull, col, None, 0))
        out.append(("poly", np.array([[-0.16, -0.02], [0.16, -0.02], [0.16, -0.24], [-0.16, -0.24]]) * s + [cx, cy],
                    col, None, 0))
        out.append(("line", np.array([[-0.4, 0.36], [-0.2, 0.32], [0.0, 0.36], [0.2, 0.32], [0.4, 0.36]]) * s + [cx, cy],
                    col, w * 0.7))
    elif kind == "toll":                                        # a coin with a $
        out.append(("circle", cx, cy, s * 0.3, None, col, w * 0.8))
        out.append(("text", "$", cx, cy - s * 0.22, s * 0.42, True, col, "c"))
    elif kind == "dynamite":                                    # a stick with a lit fuse
        out.append(("poly", np.array([[-0.1, -0.12], [0.1, -0.12], [0.1, 0.34], [-0.1, 0.34]]) * s + [cx, cy],
                    col, None, 0))
        out.append(("line", np.array([[0.0, -0.12], [0.04, -0.24], [0.14, -0.3]]) * s + [cx, cy], col, w * 0.6))
        for a in range(0, 360, 60):
            r = math.radians(a)
            out.append(("line", np.array([[0.18 + 0.06 * math.cos(r), -0.34 + 0.06 * math.sin(r)],
                                          [0.18 + 0.13 * math.cos(r), -0.34 + 0.13 * math.sin(r)]]) * s + [cx, cy],
                        col, w * 0.4))
    elif kind == "drop":                                        # off a ledge, down
        out.append(("line", np.array([[-0.38, -0.1], [-0.05, -0.1], [-0.05, 0.38]]) * s + [cx, cy], col, w * 0.7))
        arrow([(0.05, -0.32), (0.25, -0.3), (0.3, -0.05), (0.3, 0.28)])
    elif kind == "walk":                                        # a person
        out.append(("circle", cx, cy - s * 0.28, s * 0.09, col, None, 0))
        out.append(("line", np.array([[0, -0.17], [0, 0.1]]) * s + [cx, cy], col, w * 0.8))
        out.append(("line", np.array([[-0.14, 0.38], [0, 0.1], [0.14, 0.38]]) * s + [cx, cy], col, w * 0.8))
        out.append(("line", np.array([[-0.16, 0.02], [0, -0.1], [0.16, 0.02]]) * s + [cx, cy], col, w * 0.7))
    else:                                                       # arrive: a map pin
        out.append(("circle", cx, cy - s * 0.12, s * 0.22, col, None, 0))
        out.append(("poly", np.array([[cx - s * 0.19, cy - s * 0.02], [cx + s * 0.19, cy - s * 0.02], [cx, cy + s * 0.4]]),
                    col, None, 0))
        out.append(("circle", cx, cy - s * 0.12, s * 0.09, (0, 0, 0, 0.55), None, 0))
    return out


def zoom_levels(frame):
    """The minimap zoom steps for a map picture: the ones well short of its width, then the whole map (0)."""
    return [z for z in ZOOM_STEPS if z < frame.w * 0.55] + [0]


def _ease(t):
    t = min(1.0, max(0.0, t))
    return 1 - (1 - t) ** 3


SLIDE_TIME = 0.2           # s: the minimap gliding into its corner after a drag


class Hud:
    def __init__(self, worker, settings):
        self.worker = worker
        self.settings = settings
        self._big_open = False
        self.big_frame = None        # the big map's picture (MAZE / WORLD), chosen when it opens
        self.big_zoom = 1.0          # 1 = the whole picture fits
        self.big_center = None       # world (x, z) at the middle of the big map
        self._press = None           # what the mouse button went down on (a dict; see press())
        self._drag = None            # (dx, dy): the minimap being carried by the mouse
        self._slide = None           # (dx, dy, t0): the minimap gliding into its corner
        self._live_size = None       # the minimap's size while it's being resized
        self.flash = None            # (text, until)
        self.hover = None
        self._layout = {}
        self._last = (1280, 720, None)
        self.P = palette(settings)
        # the big map's search box
        self.search_on = False
        self.search_text = ""
        self.search_sel = 0
        self.on_focus = None         # overlay hook: fn(on) gives the HUD window the keyboard (or gives it back)
        self.on_dest = None          # controller hook: fn(key) sets (and remembers) the destination

    # ------------------------------------------------------------------------------------------- big map state
    @property
    def big_open(self):
        return self._big_open

    @big_open.setter
    def big_open(self, on):
        if on and not self._big_open:
            self.show_big(self.frame())
        if not on:
            self.set_search(False)
        self._big_open = bool(on)

    def show_big(self, fr):
        """Show the big map on picture fr (MAZE / WORLD), whole picture in view."""
        self.big_frame = fr
        self.big_zoom = 1.0
        self.big_center = np.array(fr.center, float)

    def _big_fr(self):
        fr = self.big_frame or self.frame()
        if fr is WORLD and WORLD.key not in self.worker.images:
            fr = MAZE
        return fr

    def _clamp_big(self, _fit=None):
        """Keep the picture filling the view: zoom >= 1, centre no further out than the picture's edge allows."""
        fr = self._big_fr()
        self.big_zoom = float(min(BIG_ZOOM_MAX.get(fr.key, 8.0), max(1.0, self.big_zoom)))
        half = fr.w / 2 / self.big_zoom
        half_z = fr.h / 2 / self.big_zoom
        c = np.array(self.big_center if self.big_center is not None else fr.center, float)
        c[0] = min(max(c[0], fr.x0 + half), fr.x1 - half)
        c[1] = min(max(c[1], fr.z0 + half_z), fr.z1 - half_z)
        self.big_center = c

    # ------------------------------------------------------------------------------------------- minimap state
    def size(self):
        if self._live_size is not None:
            return self._live_size
        try:
            return min(SIZE_MAX, max(SIZE_MIN, float(self.settings.get("hud_size", 1.0))))
        except (TypeError, ValueError):
            return 1.0

    def corner(self):
        c = self.settings.get("hud_corner", "tr")
        return c if c in CORNERS else "tr"

    def zoom_index(self, fr):
        """(levels, index of the current minimap zoom among them)."""
        lv = zoom_levels(fr)
        try:
            z = float(self.settings.get("minimap_zoom", 240))
        except (TypeError, ValueError):
            z = 240.0
        if z <= 0:
            return lv, len(lv) - 1
        i = min(range(len(lv) - 1), key=lambda j: abs(math.log(lv[j] / z))) if len(lv) > 1 else 0
        return lv, i

    def moving(self):
        """The minimap is being dragged, resized or is gliding into its corner (the HUD window then covers the
        game, so the map can be drawn anywhere and the mouse stays with it)."""
        if self._slide and time.time() - self._slide[2] >= SLIDE_TIME:
            self._slide = None
        return bool(self._drag or self._slide or self._live_size is not None)

    # ------------------------------------------------------------------------------------------- layout
    def layout(self, W, H, st):
        self._last = (W, H, st)
        self.P = palette(self.settings)
        k0 = min(1.5, max(0.8, W / 1280.0))
        if self.big_open and self.worker.map_ready():
            return self._big_layout(W, H, k0)
        L = self._mini_layout(W, H, st, self.corner(), self.size(), k0)
        dx = dy = 0.0
        if self._drag:
            dx, dy = self._drag
        elif self._slide and time.time() - self._slide[2] < SLIDE_TIME:
            f = 1 - _ease((time.time() - self._slide[2]) / SLIDE_TIME)
            dx, dy = self._slide[0] * f, self._slide[1] * f
        if dx or dy:
            for key in ("map", "gps", "group"):
                if key in L:
                    x, y, w, h = L[key]
                    L[key] = (x + dx, y + dy, w, h)
            for key in ("zoom_in", "zoom_out"):
                if key in L:
                    x, y, r = L[key]
                    L[key] = (x + dx, y + dy, r)
        if "group" in L:
            gx, gy, gw, gh = L["group"]
            L["region"] = (0, 0, W, H) if self.moving() else (gx - 6, gy - 6, gw + 12, gh + 12)
        if self._drag and "group" in L:             # where it will land: a faint outline in that corner
            gx, gy, gw, gh = L["group"]
            tgt = self._corner_at(gx + gw / 2, gy + gh / 2, W, H)
            G = self._mini_layout(W, H, st, tgt, self.size(), k0).get("group")
            if G:
                L["ghost"] = G
        return L

    def _mini_layout(self, W, H, st, corner, size, k0):
        s = self.settings
        k = k0 * size
        k = min(k, W * 0.6 / 300.0, H * 0.55 / (300 * 0.64 + 70))     # never bigger than the game area allows
        M = 14 * k0
        PW = 300 * k
        L = {"k": k, "corner": corner}
        top, left = corner[0] == "t", corner[1] == "l"
        px = M if left else W - M - PW
        # top corners: clear of Roblox's top bar (and, on the right, the start of the player list)
        y0 = max(M, H * (0.075 if left else 0.09)) if top else H - M
        y = y0
        items = []
        if s["show_minimap"] and self.worker.map_ready():
            items.append(("map", PW * 0.64))
        man = st.get("maneuver") if st else None
        if s["show_directions"] and man is not None and st.get("route") is not None and not st.get("arrived"):
            items.append(("gps", 62 * k))
        # the directions box sits on the screen side of the map: above it in the bottom corners, below in the top
        for key, hh in items:
            if top:
                L[key] = (px, y, PW, hh)
                y += hh + 8 * k
            else:
                L[key] = (px, y - hh, PW, hh)
                y -= hh + 8 * k
        if "map" in L:
            mx, my, mw, mh = L["map"]
            r = 13 * k
            zx = mx + mw - 9 * k - r
            L["zoom_in"] = (zx, my + 9 * k + r, r)
            L["zoom_out"] = (zx, my + 9 * k + 3 * r + 6 * k, r)
        if items:
            ya, yb = (y0, y - 8 * k) if top else (y + 8 * k, y0)
            L["group"] = (px, ya, PW, yb - ya)
        return L

    def _big_layout(self, W, H, k):
        fr = self._big_fr()
        bar = 44 * k
        bw = min(W * 0.86, (H * 0.86 - bar) * fr.w / fr.h)
        bh = bw * fr.h / fr.w
        bx, by = (W - bw) / 2, (H - bh - bar) / 2 + bar
        L = {"k": k}
        L["big"] = (bx, by, bw, bh)
        L["big_bar"] = (bx, by - bar, bw, bar)
        r = 14 * k                                         # the X and the zoom buttons: one size, one column
        cx = bx + bw - 8 * k - r
        L["big_close"] = (cx, by - bar / 2, r)
        L["big_zin"] = (cx, by + 8 * k + r, r)
        L["big_zout"] = (cx, by + 8 * k + 3 * r + 8 * k, r)
        right = cx - r - 10 * k
        bt, bh2 = by - bar + 8 * k, 28 * k
        if WAYPOINT in self.worker.router_targets():
            L["big_clear"] = (right - 124 * k, bt, 124 * k, bh2)
            right -= 132 * k
        if fr is MAZE and WORLD.key in self.worker.images:
            L["big_world"] = (right - 116 * k, bt, 116 * k, bh2)
            right -= 124 * k
        title = "Maze" if fr is MAZE else "Lumberland"
        sx = bx + 16 * k + len(title) * 17 * k * 0.6 + 14 * k
        sw = min(340 * k, right - 2 * k - sx)
        if sw >= 110 * k:
            L["big_search"] = (sx, bt, sw, bh2)
            if self.search_on:
                rw = max(sw, 260 * k)
                L["big_results"] = [((sx, bt + bh2 + 6 * k + i * 28 * k, rw, 28 * k), key)
                                    for i, key in enumerate(self.matches(self.search_text)[:8])]
        L["region"] = (bx - 2, by - bar - 2, bw + 4, bh + bar + 4)
        return L

    def region(self, W, H, st):
        """The clickable window's rect (overlay coordinates), or None when nothing is shown."""
        self._layout = self.layout(W, H, st)
        return self._layout.get("region")

    def _opacity(self):
        try:
            return max(0.15, min(1.0, float(self.settings["hud_opacity"])))
        except (KeyError, TypeError, ValueError):
            return 0.55

    def _fill(self, col, extra=0.0):
        """A background (colour or gradient) at the user's HUD opacity (text and the route stay solid)."""
        return with_alpha(col, min(1.0, self._opacity() + extra))

    def _panel(self, cmds, x, y, w, h, r, extra=0.0, edge=True):
        """A theme panel: real glass under Liquid Glass (macOS), else the theme's fill at the HUD opacity."""
        P = self.P
        if P.get("glass"):
            cmds.append(("glass", x, y, w, h, r, self._fill(P["panel"], extra)))
        else:
            cmds.append(("rect", x, y, w, h, r, self._fill(P["panel"], extra), None, 0))
        if edge:
            cmds.append(("rect", x, y, w, h, r, None, P["edge"], 1))

    def _button(self, cmds, cx, cy, r, glyph, on=True):
        """A round button with a drawn glyph ("+", "-", "x"): lines, so it sits exactly in the middle."""
        P = self.P
        cmds.append(("circle", cx, cy, r, P["button"], P["button_edge"], 1))
        col = P["glyph"] if on else P["glyph_off"]
        d = r * 0.40
        w = max(1.6, r * 0.15)
        if glyph == "x":
            d *= 0.85
            cmds.append(("line", np.array([[cx - d, cy - d], [cx + d, cy + d]]), col, w))
            cmds.append(("line", np.array([[cx - d, cy + d], [cx + d, cy - d]]), col, w))
            return
        cmds.append(("line", np.array([[cx - d, cy], [cx + d, cy]]), col, w))
        if glyph == "+":
            cmds.append(("line", np.array([[cx, cy - d], [cx, cy + d]]), col, w))

    @staticmethod
    def _text_mid(cmds, s, x, cy, size, bold, col, align):
        """Text centred vertically on cy."""
        cmds.append(("text", s, x, cy - size * 0.58, size, bold, col, align))

    # ------------------------------------------------------------------------------------------- pose
    def frame(self):
        """The maze map inside the cave, the whole-Lumberland map everywhere else (or the maze map if the other
        picture isn't loaded)."""
        if WORLD.key not in self.worker.images:
            return MAZE
        return MAZE if self.worker.in_maze() else WORLD

    def car_pose(self, st):
        """(x, z, yaw) of the car for the maps, or None."""
        return self.worker.car_pose()

    # ------------------------------------------------------------------------------------------- drawing
    def build(self, W, H, st):
        L = self._layout = self.layout(W, H, st)
        cmds = []
        car = self.car_pose(st)
        if "big" in L:
            self._big_map(cmds, L, st, car)
        else:
            if "ghost" in L:
                k = L["k"]
                x, y, w, h = L["ghost"]
                cmds.append(("rect", x, y, w, h, self.P["radius"] * k, (1, 1, 1, 0.10), (1, 1, 1, 0.55), 2))
            if "gps" in L:
                self._gps(cmds, L, st)
            if "map" in L:
                self._minimap(cmds, L, st, car)
        if self.flash and time.time() < self.flash[1]:
            r = L.get("big") or L.get("map")
            if r:
                k = L["k"]
                x, y, w, h = r
                cmds.append(("rect", x + w / 2 - 110 * k, y + h - 40 * k, 220 * k, 28 * k, 14 * k,
                             (0.55, 0.10, 0.08, 0.92), None, 0))
                self._text_mid(cmds, self.flash[0], x + w / 2, y + h - 26 * k, 13 * k, True, WHITE, "c")
        return cmds

    def _gps(self, cmds, L, st):
        k = L["k"]
        P = self.P
        R = P["radius"] * k * 0.8
        x, y, w, h = L["gps"]
        man = st["maneuver"]
        self._panel(cmds, x, y, w, h, R)
        box = h
        cmds.append(("rect", x + w - box, y, box, h, R, P["accent"], None, 0))
        cmds.append(("rect", x + w - box, y, R + 2, h, 0, P["accent"], None, 0))        # square off its left edge
        cmds += turn_icon(man["kind"], x + w - box / 2, y + h / 2, h * 0.78, P["on_accent"])
        room = w - box - 24 * k                          # text width available: long instructions get smaller
        size = max(12 * k, min(19 * k, room / (0.56 * max(len(man["text"]), 1))))
        cmds.append(("text", man["text"], x + 16 * k, y + 9 * k + (19 * k - size) * 0.6, size, True, P["text"], "l"))
        sub = fmt_dist(man["dist"])
        then = man.get("then")
        if then:
            sub += "  ·  then " + then["text"][:1].lower() + then["text"][1:]
        size2 = max(11 * k, min(15 * k, room / (0.5 * max(len(sub), 1))))
        cmds.append(("text", sub, x + 16 * k, y + 35 * k, size2, False, P["dim"], "l"))

    def _route_and_markers(self, cmds, view, st, car, k, heading_up, clamp, all_places=True):
        P = self.P
        route = st.get("route_full") if st else None
        if route is not None and len(route) > 1:
            pts = view.to_screen(np.asarray(route)[:, [0, 2]])
            tags = st.get("route_tags")
            ferry = np.zeros(len(pts), bool)
            if tags is not None and len(tags) >= len(pts):
                from .worldnav import FERRY
                ferry = (np.asarray(tags[:len(pts)]) & FERRY) > 0
            # the ferry crossing: white dashes over the water; the rest the route's blue
            for a, b, on in _runs(ferry):
                q = pts[max(a - 1, 0):b + 1] if on else pts[a:b + 1]
                if len(q) < 2:
                    continue
                if on:
                    cmds.append(("line", q, ROUTE_EDGE, 6 * k))
                    for d in _dashes(q, 9 * k, 7 * k):
                        cmds.append(("line", d, FERRY_COL, 3.5 * k))
                else:
                    cmds.append(("line", q, ROUTE_EDGE, 7 * k))
                    cmds.append(("line", q, ROUTE, 4.5 * k))
            # what the route needs done on the way (the toll, dynamite, ledges): marked where it is
            for e in st.get("route_events") or []:
                i = int(e["i"])
                if 0 <= i < len(pts):
                    c = pts[i]
                    cmds.append(("circle", c[0], c[1], 7 * k, EVENT_COL, (0, 0, 0, 0.8), 1.2 * k))
                    cmds += turn_icon(EVENT_ICON.get(e["kind"], "pin"), c[0], c[1], 11 * k, (0.1, 0.1, 0.1, 1))
        x, y, w, h = view.rect

        def place(xz):
            p = view.to_screen(xz)[0]
            if not clamp:
                return p, True
            m = 10 * k
            q = np.array([min(max(p[0], x + m), x + w - m), min(max(p[1], y + m), y + h - m)])
            return q, bool(np.allclose(p, q))

        p, _ = place(np.array(ENTRANCE)[[0, 2]])
        cmds.append(("circle", p[0], p[1], 4 * k, ENTRANCE_COL, (0, 0, 0, 0.6), 1))
        dest = st.get("dest") if st else self.worker.dest
        for key, d in DESTINATIONS.items():
            if key == "entrance":
                continue
            wp = key == WAYPOINT
            maze_place = d.get("cat", "Maze") == "Maze"
            if key != dest and not wp:
                if not all_places and not maze_place:
                    continue                               # the minimap: just where you're going (and the maze's)
                if maze_place != (view.frame is MAZE):
                    continue                               # each map shows its own places
            p, inside = place(np.array(d["pos"])[[0, 2]])
            if not inside and key != dest:
                continue                                   # off this map: only the destination sticks to the edge
            r = (7 if (key == dest) else 5 if d.get("cat", "Maze") in LABEL_CATS else 3.5) * k
            col = WAYPOINT_COL if wp else DEST_COL
            if key != dest:
                col = (col[0], col[1], col[2], 0.75)
            cmds.append(("circle", p[0], p[1], r, col, (1, 1, 1, 0.9), 1.5 * k))
            if wp:
                cmds.append(("circle", p[0], p[1], r * 0.35, WHITE, None, 0))
        if car is not None:
            cx, cz, yaw = car
            p = view.to_screen(np.array([cx, cz]))[0]
            cmds.append(("circle", p[0], p[1], 10 * k, P["puck"], P["puck_edge"], 1.5 * k))
            # arrow pointing along the car's heading, in screen space
            f = np.array([-math.sin(yaw), -math.cos(yaw)]) @ view.R.T
            f = f / max(np.linalg.norm(f), 1e-6)
            n = np.array([-f[1], f[0]])
            s = 6.5 * k
            tri = np.array([p + f * s, p - f * s * 0.7 + n * s * 0.75, p - f * s * 0.35, p - f * s * 0.7 - n * s * 0.75])
            cmds.append(("poly", tri, WHITE, None, 0))

    def _minimap(self, cmds, L, st, car):
        k = L["k"]
        P = self.P
        R = P["radius"] * k
        x, y, w, h = r = L["map"]
        fr = self.frame()
        levels, zi = self.zoom_index(fr)
        zoom = levels[zi]
        self._panel(cmds, x, y, w, h, R, edge=False)
        cmds.append(("clip", x, y, w, h, R))
        if zoom == 0 or car is None:
            # the whole map, north up
            kpx = min(w / fr.w, h / fr.h) * 0.98
            view = MapView(r, fr.center, kpx, 0.0, frame=fr)
            heading_up = False
        else:
            cx, cz, yaw = car
            # rotate so the car's heading points up the screen: map forward f -> (0, -1)
            f = np.array([-math.sin(yaw), -math.cos(yaw)])
            ang = math.atan2(-1, 0) - math.atan2(f[1], f[0])
            view = MapView(r, (cx, cz), w / zoom, ang, anchor=(0.5, 0.68), frame=fr)
            heading_up = True
        if view.frame.key in MAP_BG:                    # the sea goes on past the picture's edge
            cmds.append(("rect", x, y, w, h, 0, self._fill(MAP_BG[view.frame.key]), None, 0))
        cmds.append(("image", view.frame.key, view.visible_image_rect(), view.image_matrix(),
                     min(1.0, self._opacity() + 0.25)))
        self._route_and_markers(cmds, view, st, car, k, heading_up, clamp=True, all_places=False)
        cmds.append(("unclip",))
        cmds.append(("rect", x, y, w, h, R, None, P["edge"], 1))
        # north marker on the edge
        if heading_up:
            c = np.array([x + w / 2, y + h / 2])
            nd = np.array([0.0, -1.0]) @ view.R.T
            t = min((w / 2 - 12 * k) / max(abs(nd[0]), 1e-6), (h / 2 - 12 * k) / max(abs(nd[1]), 1e-6))
            q = c + nd * t
            cmds.append(("circle", q[0], q[1], 9 * k, P["puck"], P["puck_edge"], 1))
            self._text_mid(cmds, "N", q[0], q[1], 11 * k, True, WHITE, "c")
        # remaining distance, top left
        rem = st.get("remaining") if st else None
        if rem is not None and st.get("showing"):
            cy = y + 9 * k + 13 * k
            cmds.append(("rect", x + 9 * k, y + 9 * k, 92 * k, 26 * k, 13 * k, P["chip"], None, 0))
            self._text_mid(cmds, fmt_dist(rem), x + 55 * k, cy, 12 * k, True, P["chip_text"], "c")
        # zoom buttons
        for key, glyph in (("zoom_in", "+"), ("zoom_out", "-")):
            bx, by, br = L[key]
            on = zi > 0 if key == "zoom_in" else zi < len(levels) - 1
            self._button(cmds, bx, by, br, glyph, on)

    def _big_map(self, cmds, L, st, car):
        k = L["k"]
        P = self.P
        R = P["radius"] * k
        x, y, w, h = L["big"]
        bx, by, bw, bh = L["big_bar"]
        view = self._big_view(L)
        # one panel: the bar on top, the map filling the rest edge to edge (square where it meets the bar,
        # rounded with the panel at the bottom)
        if P.get("glass"):
            cmds.append(("glass", bx, by, bw, bh + h, R, with_alpha(P["panel"], 0.96)))
        else:
            cmds.append(("rect", bx, by, bw, bh + h, R, with_alpha(P["panel"], 0.97), None, 0))
        title = "Maze" if view.frame is MAZE else "Lumberland"
        self._text_mid(cmds, title, bx + 16 * k, by + bh / 2, 17 * k, True, P["text"], "l")
        for key, label in (("big_clear", "Clear waypoint"), ("big_world", "◂ Lumberland")):
            if key in L:
                cx, cy, cw, ch = L[key]
                cmds.append(("rect", cx, cy, cw, ch, ch / 2, P["button"], P["button_edge"], 1))
                self._text_mid(cmds, label, cx + cw / 2, cy + ch / 2, 12 * k, True, P["glyph"], "c")
        qx, qy, qr = L["big_close"]
        self._button(cmds, qx, qy, qr, "x")
        cmds.append(("clip", bx, by, bw, bh + h, R))
        cmds.append(("clip", x, y, w, h, 0))
        if view.frame.key in MAP_BG:
            cmds.append(("rect", x, y, w, h, 0, MAP_BG[view.frame.key], None, 0))
        cmds.append(("image", view.frame.key, view.visible_image_rect(), view.image_matrix(), 1.0))
        if view.frame is WORLD:                         # the maze: click it to open its own map
            r = self._maze_rect(view)
            cmds.append(("rect", r[0], r[1], r[2], r[3], 6 * k, (1.0, 0.85, 0.35, 0.10), MAZE_OUTLINE, 2 * k))
            cmds.append(("text", "Maze ▸", r[0] + r[2] / 2 + 1, r[1] - 17 * k, 12 * k, True, (0, 0, 0, 0.7), "c"))
            cmds.append(("text", "Maze ▸", r[0] + r[2] / 2, r[1] - 18 * k, 12 * k, True, MAZE_OUTLINE, "c"))
        self._route_and_markers(cmds, view, st, car, k * 1.1, False, clamp=False)
        self._labels(cmds, view, st, k)
        cmds.append(("unclip",))
        cmds.append(("unclip",))
        cmds.append(("rect", bx, by, bw, bh + h, R, None, P["edge"], 1))
        for key, glyph in (("big_zin", "+"), ("big_zout", "-")):
            zx, zy, zr = L[key]
            on = self.big_zoom < BIG_ZOOM_MAX.get(view.frame.key, 8.0) if key == "big_zin" else self.big_zoom > 1.0
            self._button(cmds, zx, zy, zr, glyph, on)
        self._search_box(cmds, L)

    def _search_box(self, cmds, L):
        if "big_search" not in L:
            return
        k = L["k"]
        P = self.P
        sx, sy, sw, sh = L["big_search"]
        cmds.append(("rect", sx, sy, sw, sh, sh / 2, P["field"], P["field_focus"] if self.search_on else P["field_edge"],
                     1.6 if self.search_on else 1))
        # a magnifier
        cx, cy, r = sx + 15 * k, sy + sh / 2 - 1 * k, 5 * k
        cmds.append(("circle", cx, cy, r, None, P["dim"], 1.6 * k))
        cmds.append(("line", np.array([[cx + r * 0.72, cy + r * 0.72], [cx + r * 1.55, cy + r * 1.55]]), P["dim"], 1.8 * k))
        tx = sx + 28 * k
        if self.search_text:
            caret = self.search_on and (time.time() % 1.0) < 0.6
            cmds.append(("textcaret", self.search_text, tx, sy + sh / 2 - 13 * k * 0.58, 13 * k, P["text"],
                         P["field_focus"] if caret else None))
        else:
            if self.search_on and (time.time() % 1.0) < 0.6:
                cmds.append(("line", np.array([[tx, sy + 7 * k], [tx, sy + sh - 7 * k]]), P["field_focus"], 1.5))
            self._text_mid(cmds, "Search places", tx + (4 * k if self.search_on else 0), sy + sh / 2, 13 * k, False,
                           P["dim"], "l")
        rows = L.get("big_results") or []
        if self.search_on and self.search_text:
            if not rows:
                rows_h = 28 * k
                cmds.append(("rect", sx, sy + sh + 6 * k, max(sw, 260 * k), rows_h + 8 * k, 12 * k, P["menu"],
                             P["edge"], 1))
                self._text_mid(cmds, "No places match", sx + 14 * k, sy + sh + 10 * k + rows_h / 2, 13 * k, False,
                               P["dim"], "l")
                return
            (x0, y0, rw, rh), _ = rows[0]
            cmds.append(("rect", x0, y0 - 4 * k, rw, rh * len(rows) + 8 * k, 12 * k, P["menu"], P["edge"], 1))
            for i, ((x, y, w, h), key) in enumerate(rows):
                d = DESTINATIONS[key]
                sel = i == self.search_sel
                if sel:
                    cmds.append(("rect", x + 4 * k, y, w - 8 * k, h, 9 * k, P["menu_sel"], None, 0))
                tc = P["menu_sel_text"] if sel else P["text"]
                self._text_mid(cmds, d["label"], x + 14 * k, y + h / 2, 13 * k, False, tc, "l")
                cat = d.get("cat", "Maze")
                self._text_mid(cmds, "Maze" if cat == "Maze" else cat, x + w - 14 * k, y + h / 2, 11 * k, False,
                               tc if sel else P["dim"], "r")

    def _labels(self, cmds, view, st, k):
        """Place names: the main ones always, the smaller ones as you zoom in; none on top of another."""
        dest = st.get("dest") if st else self.worker.dest
        x, y, w, h = view.rect
        size = 12 * k
        cand = []
        for key, dd in DESTINATIONS.items():
            if key == WAYPOINT:
                continue
            cat = dd.get("cat", "Maze")
            if (cat == "Maze") != (view.frame is MAZE) and key != dest:
                continue                                 # maze places on the maze map, the rest on Lumberland
            need = 1.0 if cat in LABEL_CATS else LABEL_ZOOM.get(cat, 3.5)
            if key != dest and self.big_zoom < need:
                continue
            p = view.to_screen(np.array(dd["pos"])[[0, 2]])[0]
            if not (x - 40 <= p[0] <= x + w + 40 and y - 20 <= p[1] <= y + h + 20):
                continue
            pri = 0 if key == dest else 1 if cat in LABEL_CATS else 2 if need <= 2.0 else 3
            cand.append((pri, dd["label"], p))
        boxes = []
        for pri, label, p in sorted(cand, key=lambda c: c[0]):
            tw = len(label) * size * 0.56 + 6
            b = (p[0] - tw / 2, p[1] + 9 * k, tw, size + 4)
            if pri > 0 and any(_overlap(b, o) for o in boxes):
                continue
            boxes.append(b)
            sz = size if pri <= 1 else size * 0.9
            col = WHITE if pri <= 1 else (0.93, 0.95, 1.0, 1)
            cmds.append(("text", label, p[0] + 1, p[1] + 11 * k, sz, pri <= 1, (0, 0, 0, 0.75), "c"))
            cmds.append(("text", label, p[0], p[1] + 10 * k, sz, pri <= 1, col, "c"))

    def _maze_rect(self, view):
        """Screen rect of the maze's area on the Lumberland map."""
        a = view.to_screen(np.array([[MAZE.x0, MAZE.z0], [MAZE.x1, MAZE.z1]], float))
        x0, y0 = a.min(0)
        x1, y1 = a.max(0)
        return (x0, y0, x1 - x0, y1 - y0)

    def _big_view(self, L):
        r = L["big"]
        fr = self._big_fr()
        fit = r[2] / fr.w
        self._clamp_big(fit)
        return MapView(r, self.big_center, fit * self.big_zoom, 0.0, frame=fr)

    def zoom_big(self, px, py, factor):
        """Zoom the big map by factor, keeping the world point under (px, py) where it is."""
        L = self._layout
        if "big" not in L:
            return False
        view = self._big_view(L)
        if not _in(L["big"], px, py):
            px, py = L["big"][0] + L["big"][2] / 2, L["big"][1] + L["big"][3] / 2
        wpt = view.to_world(np.array([px, py], float))[0]
        self.big_zoom *= factor
        fit = L["big"][2] / view.frame.w
        self._clamp_big(fit)
        k = fit * self.big_zoom
        self.big_center = wpt - (np.array([px, py]) - view.o) / k
        self._clamp_big(fit)
        return True

    def scroll(self, px, py, steps):
        """Mouse wheel / trackpad over the HUD: steps > 0 zooms in (one wheel notch = 1)."""
        if "big" not in self._layout:
            return False
        return self.zoom_big(px, py, 1.25 ** max(-4.0, min(4.0, steps)))

    # ------------------------------------------------------------------------------------------- search
    def matches(self, text):
        """Destination keys whose name (or group) matches text: names starting with it first, then words starting
        with it, then anywhere."""
        t = text.strip().lower()
        if not t:
            return []
        out = []
        for key, d in DESTINATIONS.items():
            if key in (WAYPOINT, "entrance"):
                continue
            name = d["label"].lower()
            cat = d.get("cat", "Maze").lower()
            if name.startswith(t):
                rank = 0
            elif any(w.startswith(t) for w in name.replace("(", " ").replace("-", " ").split()):
                rank = 1
            elif t in name:
                rank = 2
            elif cat.startswith(t):
                rank = 3
            else:
                continue
            out.append((rank, len(name), name, key))
        return [k for *_, k in sorted(out)]

    def set_search(self, on, refocus=True):
        """Start / stop typing in the big map's search box. refocus=False when the keyboard already went
        elsewhere (the player clicked back into Roblox)."""
        on = bool(on)
        if on == self.search_on:
            return
        self.search_on = on
        self.search_text = ""
        self.search_sel = 0
        if self.on_focus is not None and (on or refocus):
            try:
                self.on_focus(on)
            except Exception:  # noqa: BLE001
                import traceback
                traceback.print_exc()

    def pick(self, key):
        """A destination picked from the search: route there and show it on its map."""
        d = DESTINATIONS.get(key)
        if d is None:
            return
        self._set_dest(key)
        self.set_search(False)
        fr = MAZE if d.get("cat", "Maze") == "Maze" or WORLD.key not in self.worker.images else WORLD
        self.show_big(fr)
        self.big_zoom = 2.5 if fr is WORLD else 1.6
        self.big_center = np.array(d["pos"], float)[[0, 2]]
        self._clamp_big()

    def key(self, name, text=""):
        """A key typed while the search box has the keyboard: name is "esc", "enter", "backspace", "up", "down",
        "tab" or "" (then text is what was typed). Returns True if used."""
        if not self.search_on:
            return False
        res = self.matches(self.search_text)[:8]
        if name == "esc":
            if self.search_text:
                self.search_text, self.search_sel = "", 0
            else:
                self.set_search(False)
        elif name == "enter":
            if res:
                self.pick(res[min(self.search_sel, len(res) - 1)])
        elif name == "backspace":
            self.search_text, self.search_sel = self.search_text[:-1], 0
        elif name in ("up", "down", "tab"):
            if res:
                self.search_sel = (self.search_sel + (-1 if name == "up" else 1)) % len(res)
        elif text:
            t = "".join(c for c in text if c.isprintable())
            if t and len(self.search_text) < 40:
                self.search_text, self.search_sel = (self.search_text + t)[:40], 0
        return True

    def _set_dest(self, key):
        (self.on_dest or self.worker.set_dest)(key)

    # ------------------------------------------------------------------------------------------- mouse
    def edge_at(self, px, py):
        """Which inner edge of the minimap (the sides facing the middle of the screen) is at (px, py), for resizing:
        "h" (left / right), "v" (top / bottom), "d" (the corner between them) or None."""
        L = self._layout
        if "big" in L or "group" not in L:
            return None
        gx, gy, gw, gh = L["group"]
        c = L.get("corner", "tr")
        ex = gx + gw if c[1] == "l" else gx
        ey = gy + gh if c[0] == "t" else gy
        B = 8
        near_x = abs(px - ex) <= B and gy - B <= py <= gy + gh + B
        near_y = abs(py - ey) <= B and gx - B <= px <= gx + gw + B
        if near_x and near_y:
            return "d"
        return "h" if near_x else "v" if near_y else None

    def cursor(self, px, py):
        """The pointer to show over (px, py): "h" / "v" / "d" on a resize edge ("d" with the corner's slant:
        "d1" top-left to bottom-right, "d2" the other way), else None."""
        e = self.edge_at(px, py)
        if e == "d":
            c = self._layout.get("corner", "tr")
            return "d1" if c in ("tl", "br") else "d2"
        return e

    def _corner_at(self, cx, cy, W, H):
        return ("t" if cy < H / 2 else "b") + ("l" if cx < W / 2 else "r")

    def press(self, px, py):
        """Mouse down: on the big map it may become a pan, on the minimap a move or (at its inner edges) a resize;
        anything else is a click."""
        L = self._layout
        self._press = None
        if "big" in L:
            if self.search_on and not self._in_search(px, py):
                self.set_search(False)
            if _in(L["big"], px, py) and not self._on_big_button(px, py) and not self._in_search(px, py):
                self._press = {"kind": "pan", "x": px, "y": py, "c": np.array(self.big_center, float), "moved": False}
                return True
            return self.click(px, py)
        for key in ("zoom_in", "zoom_out"):
            if key in L:
                bx, by, br = L[key]
                if math.hypot(px - bx, py - by) <= br + 4:
                    return self.click(px, py)
        e = self.edge_at(px, py)
        if e:
            self._press = {"kind": "resize", "edge": e, "x": px, "y": py, "size": self.size(), "group": L["group"],
                           "corner": L.get("corner", "tr")}
            self._live_size = self.size()
            return True
        if "group" in L and _in(L["group"], px, py):
            self._press = {"kind": "move", "x": px, "y": py, "moved": False}
            return True
        return self.click(px, py)

    def drag(self, px, py):
        pr = self._press
        if pr is None:
            return False
        kind = pr["kind"]
        if kind in ("pan", "move") and not pr["moved"]:
            if math.hypot(px - pr["x"], py - pr["y"]) < 6:
                return True
            pr["moved"] = True
        if kind == "pan":
            if "big" not in self._layout:
                return False
            view = self._big_view(self._layout)
            self.big_center = pr["c"] - np.array([px - pr["x"], py - pr["y"]]) / view.k
            self._clamp_big(None)
        elif kind == "move":
            self._slide = None
            self._drag = (px - pr["x"], py - pr["y"])
        elif kind == "resize":
            gx, gy, gw, gh = pr["group"]
            c = pr["corner"]
            ax = gx if c[1] == "l" else gx + gw            # the corner it's anchored to stays put
            ay = gy if c[0] == "t" else gy + gh
            fx = abs(px - ax) / max(gw, 1.0)
            fy = abs(py - ay) / max(gh, 1.0)
            f = fx if pr["edge"] == "h" else fy if pr["edge"] == "v" else max(fx, fy)
            self._live_size = min(SIZE_MAX, max(SIZE_MIN, pr["size"] * f))
        return True

    def release(self, px, py):
        pr, self._press = self._press, None
        if pr is None:
            return False
        kind = pr["kind"]
        if kind == "resize":
            size, self._live_size = self._live_size, None
            if size is not None:
                self.settings["hud_size"] = round(float(size), 3)
            return True
        if not pr["moved"]:
            self._drag = None
            return self.click(pr["x"], pr["y"])          # didn't move: a click where it was pressed
        if kind == "move":
            # let go: it goes to the nearest corner, gliding there from where it was dropped
            W, H, st = self._last
            L = self._layout
            gx, gy, gw, gh = L.get("group", (0, 0, 0, 0))
            self._drag = None
            tgt = self._corner_at(gx + gw / 2, gy + gh / 2, W, H)
            if tgt != self.corner():
                self.settings["hud_corner"] = tgt
            k0 = min(1.5, max(0.8, W / 1280.0))
            G = self._mini_layout(W, H, st, tgt, self.size(), k0).get("group")
            if G:
                self._slide = (gx - G[0], gy - G[1], time.time())
        return True

    def _in_search(self, px, py):
        L = self._layout
        if "big_search" in L and _in(L["big_search"], px, py):
            return True
        return any(_in(r, px, py) for r, _ in L.get("big_results") or [])

    def _on_big_button(self, px, py):
        L = self._layout
        for key in ("big_zin", "big_zout"):
            zx, zy, zr = L[key]
            if math.hypot(px - zx, py - zy) <= zr + 4:
                return True
        return False

    # ------------------------------------------------------------------------------------------- clicks
    def click(self, px, py):
        """A click at overlay point (px, py). Returns True if the HUD used it."""
        L = self._layout
        if not L:
            return False
        if "big" in L:
            for r, key in L.get("big_results") or []:
                if _in(r, px, py):
                    self.pick(key)
                    return True
            if "big_search" in L and _in(L["big_search"], px, py):
                self.set_search(True)
                return True
            if self.search_on:
                self.set_search(False)
            qx, qy, qr = L["big_close"]
            if math.hypot(px - qx, py - qy) <= qr + 4:
                self.big_open = False
                return True
            if "big_clear" in L and _in(L["big_clear"], px, py):
                self.worker.clear_waypoint()
                return True
            if "big_world" in L and _in(L["big_world"], px, py):
                self.show_big(WORLD)
                return True
            for key, f in (("big_zin", 1.6), ("big_zout", 1 / 1.6)):
                zx, zy, zr = L[key]
                if math.hypot(px - zx, py - zy) <= zr + 4:
                    self.zoom_big(-1, -1, f)               # the buttons zoom about the middle
                    return True
            if _in(L["big"], px, py):
                view = self._big_view(L)
                for key, dd in DESTINATIONS.items():
                    if (dd.get("cat", "Maze") == "Maze") != (view.frame is MAZE) and key != WAYPOINT:
                        continue
                    p = view.to_screen(np.array(dd["pos"])[[0, 2]])[0]
                    if math.hypot(px - p[0], py - p[1]) <= 12 * L["k"]:
                        self._set_dest(key)
                        return True
                if view.frame is WORLD and _in(self._maze_rect(view), px, py):
                    self.show_big(MAZE)
                    return True
                wx, wz = view.to_world(np.array([px, py], float))[0]
                if not self.worker.set_waypoint(wx, wz, radius=max(3.0, 4.0 / view.k), maze=view.frame is MAZE):
                    self.flash = ("Can't drive there", time.time() + 1.5)
                return True
            return _in(L.get("region", (0, 0, 0, 0)), px, py)
        for key in ("zoom_in", "zoom_out"):
            if key in L:
                bx, by, br = L[key]
                if math.hypot(px - bx, py - by) <= br + 4:
                    levels, i = self.zoom_index(self.frame())
                    i = max(0, min(len(levels) - 1, i + (-1 if key == "zoom_in" else 1)))
                    self.settings["minimap_zoom"] = int(levels[i])
                    return True
        if "map" in L and _in(L["map"], px, py):
            self.big_open = True
            return True
        if "gps" in L and _in(L["gps"], px, py):
            self.big_open = True
            return True
        return False


def _overlap(a, b):
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


def _in(r, px, py):
    x, y, w, h = r
    return x <= px <= x + w and y <= py <= y + h
