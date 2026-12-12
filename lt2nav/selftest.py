"""Smoke test for packaged builds:  <app> --selftest   (prints SELFTEST OK and exits 0 on success).

Checks the parts a broken bundle usually lacks: the map data loads (maze, Lumberland roads, world map, places), the
camera tracker fits, routes plan across the map and into the maze, the HUD builds both maps, the OS backend imports,
the Qt overlay paints (offscreen), and the app shell: tabs, settings, the update path (lt2toolkit/selftest_app.py).
"""
import os
import sys
import time


def _ahead(info, k):
    """Planner.info for the route from its index k on (as NavEngine.route_info_ahead gives it)."""
    out = {"tags": info["tags"][k:], "events": [dict(e, i=e["i"] - k) for e in info["events"] if e["i"] >= k],
           "world": (info["world"][0] - k, info["world"][1] - k), "ferry": None}
    if info["ferry"] is not None and info["ferry"][1] > k:
        out["ferry"] = (max(info["ferry"][0] - k, 0), info["ferry"][1] - k)
    return out


def _hud_shots(hud, settings, W, hst, wst, images, out):
    """Pictures of the HUD in every theme over a stand-in for the game (LT2_HUD_SHOTS=folder; for looking at)."""
    from pathlib import Path
    from PySide6.QtGui import QImage, QLinearGradient, QColor, QPainter
    from .qt_overlay import paint_cmds
    from .hudtheme import THEMES
    Path(out).mkdir(parents=True, exist_ok=True)
    imgs = {k: QImage.fromData(v) for k, v in images.items()}

    def shot(name, st):
        img = QImage(1280, 720, QImage.Format_ARGB32)
        p = QPainter(img)
        g = QLinearGradient(0, 0, 0, 720)
        g.setColorAt(0, QColor("#9cc6e8")); g.setColorAt(0.45, QColor("#d7e7f0"))
        g.setColorAt(0.5, QColor("#6f8f4e")); g.setColorAt(1, QColor("#4d6a35"))
        p.fillRect(img.rect(), g)
        p.setRenderHint(QPainter.Antialiasing)
        hud.build(1280, 720, st)
        paint_cmds(p, hud.build(1280, 720, st), imgs)
        p.end()
        img.save(str(Path(out) / f"{name}.png"))

    for t in THEMES:
        settings["theme"] = t
        W.maze = True
        hud.big_open = False
        shot(f"{t}-minimap", hst)
        W.maze = False
        hud.big_open = True
        hud.show_big(hud.frame())
        shot(f"{t}-bigmap", wst)
        hud.set_search(True)
        for ch in "sh":
            hud.key("", ch)
        shot(f"{t}-search", wst)
        hud.set_search(False)
        hud.show_big(MAZE_FRAME())
        shot(f"{t}-maze", hst)
        hud.big_open = False
    settings["theme"] = "day"
    W.maze = True


def MAZE_FRAME():
    from .hud import MAZE
    return MAZE


def _test_statspanel():
    """Read a real capture of Roblox's debug stats (8 px characters: 100 % Windows / non-Retina Mac) at the text sizes
    of other displays (Windows display scaling 125..300 %, Retina). Source checkouts only (tests/data)."""
    from pathlib import Path
    import numpy as np
    from .imgops import resize_area
    from .statspanel import PanelFeed
    f = Path(__file__).resolve().parents[1] / "tests" / "data" / "stats_streaming_8px.npz"
    if not f.exists():
        return
    z = np.load(f)
    crop, xyz = z["bgr"], tuple(z["xyz"])
    for k in (1.0, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0):
        c = crop if k == 1 else resize_area(crop, round(crop.shape[1] * k), round(crop.shape[0] * k))
        frame = np.zeros((c.shape[0] * 3 + 40, c.shape[1] * 2 + 60, 3), np.uint8)
        frame[:] = (40, 70, 40)
        y0, x0 = frame.shape[0] - c.shape[0] - 20, frame.shape[1] - c.shape[1] - 30      # bottom right, like the game
        frame[y0:y0 + c.shape[0], x0:x0 + c.shape[1]] = c
        r = PanelFeed()(frame, 0.0)
        assert r is not None and np.allclose(r, xyz, atol=0.006), f"stats panel at {k * 100:.0f} %: read {r}"
    print("stats panel: read at 100-300 % text size", flush=True)


def _test_window_capture(app):
    """Windows Graphics Capture of one of our own windows: does window-only capture work on this machine?"""
    from PySide6.QtWidgets import QWidget
    from PySide6.QtCore import Qt
    from .backends.win import WindowCapture
    w = QWidget(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
    w.setStyleSheet("background: rgb(255, 0, 255);")
    w.setGeometry(100, 100, 320, 200)
    w.show()
    for _ in range(20):
        app.processEvents(); time.sleep(0.02)
    try:
        try:
            cap = WindowCapture(int(w.winId()))
        except Exception as e:  # noqa: BLE001   (reported, not fatal: some CI machines have no capture support)
            print("wgc: unavailable:", e, flush=True)
            return
        t0 = time.time()
        img = None
        while img is None and time.time() - t0 < 5:
            app.processEvents(); time.sleep(0.05)
            img = cap.latest()
        cap.stop()
        if img is None:
            print("wgc: no frames", flush=True)
        else:
            c = img[img.shape[0] // 2, img.shape[1] // 2]
            print(f"wgc: {img.shape[1]}x{img.shape[0]} frame, centre BGR {tuple(int(v) for v in c)}", flush=True)
            ok = c[0] > 200 and c[1] < 60 and c[2] > 200
            print("wgc:", "OK" if ok else "WRONG PICTURE", flush=True)
            assert ok, "window capture returned the wrong picture"
    finally:
        w.close()


def run():
    t0 = time.time()
    import numpy as np
    from .paths import FROZEN
    from .engine import NavEngine
    from .imgops import png_bytes
    from .minimap import base_map
    from .directions import Directions
    from .hud import Hud
    from lt2toolkit.settings import Settings
    from .controller import DEFAULTS as NAV_DEFAULTS
    from .world import ENTRANCE, DESTINATIONS, WAYPOINT, parts
    from .worldmap import image_bytes

    print(f"frozen={FROZEN}", flush=True)
    assert len(parts()) > 100
    # The whole pipeline (positions, camera tracker, planner, directions, maps, HUD): a bundle missing a module or a
    # data file fails here.
    eng = NavEngine(dest="fineart")
    # on foot, walking diagonally (W + A held) north (-z, yaw 0): the camera faces 45 degrees right of the travel
    # direction, and stays put when the keys change
    for i in range(10):
        eng.step(np.full((720, 1280, 3), 40, np.uint8), t=i * 0.1, keys={"thr": 1.0, "steer": -1.0, "strafe": -1.0,
                 "turn": 0.0, "t": 0}, fix=np.array([200.0, 5.0, -100.0 - 1.6 * i]))
    assert eng.vcam.mode == "foot" and eng.vcam.ready and abs(eng.vcam.yaw + np.pi / 4) < 0.05, \
        f"on-foot camera heading {eng.vcam.mode} {eng.vcam.yaw}"
    # standing still, dragging the camera round with the right mouse button: 125 points at Camera Sensitivity 2 turn
    # it 90 degrees right; walking (W) afterwards agrees
    eng.set_sensitivity(2.0)
    fix = np.array([200.0, 5.0, -100.0 - 1.6 * 9])
    for i in range(5):
        eng.step(np.full((720, 1280, 3), 40, np.uint8), t=1.0 + i * 0.1, keys={"thr": 0.0, "steer": 0.0, "strafe": 0.0,
                 "turn": 0.0, "mdx": 25.0, "mdy": 0.0, "t": 0}, fix=fix)
    yaw_true = -np.pi / 4 - np.pi / 2
    assert abs(eng.vcam.yaw - yaw_true) < 0.05, f"camera drag not followed {eng.vcam.yaw}"
    for i in range(1, 12):
        p = fix + 1.6 * i * np.array([-np.sin(yaw_true), 0, -np.cos(yaw_true)])
        eng.step(np.full((720, 1280, 3), 40, np.uint8), t=1.5 + i * 0.1, keys={"thr": 1.0, "steer": 0.0, "strafe": 0.0,
                 "turn": 0.0, "mdx": 0.0, "mdy": 0.0, "t": 0}, fix=p)
    assert abs(eng.vcam.yaw - yaw_true) < 0.05, f"walking after a drag {eng.vcam.yaw}"
    eng.set_sensitivity(1.0)
    eng.reset_tracking()
    # drive into the maze from the entrance (heading +z, i.e. yaw pi): the vehicle camera must follow, and the arrows show
    path = [np.array(ENTRANCE, float) + [0, 0, 3.0 * i] for i in range(12)]
    for i, fix in enumerate(path):
        st = eng.step(np.full((720, 1280, 3), 40, np.uint8), t=i * 0.1, keys={"thr": 0.0, "steer": 0.0, "t": i * 0.1},
                      fix=fix)
    assert st.get("fix") and eng.vcam.ready and abs(abs(eng.vcam.yaw) - np.pi) < 0.05, "vehicle camera heading"
    assert st["showing"] and st["shapes"], "no arrows drawn"
    # reversing back out: the car (and the camera) still face into the maze
    for i, fix in enumerate(path[::-1][:6]):
        eng.step(np.full((720, 1280, 3), 40, np.uint8), t=1.2 + i * 0.1, keys={"thr": -1.0, "steer": 0.0, "t": 0}, fix=fix)
    assert eng.vcam.reversing and abs(abs(eng.vcam.yaw) - np.pi) < 0.05, "reversing turned the camera round"
    r = eng.router
    route = r.route(np.array(ENTRANCE, float), 1, "fineart")
    assert route is not None and len(route) > 10
    dirs = Directions(r, eng.nav)
    man = dirs.next_maneuver(route, None, "Fine Arts Shop")
    assert man and man["text"]
    # across Lumberland: Wood R Us -> Link's Logic takes the ferry (along its own route), Safari the toll bridge,
    # the Swamp the drop off the Volcano and the Rock Bridge; Wood R Us -> Fine Arts ends in the maze
    from .worldnav import FERRY, ROAD
    wru = np.array(DESTINATIONS["p:wood_r_us"]["pos"], float)
    wroute = eng.planner.route(wru, 1, "p:link_s_logic")
    info = eng.planner.info
    assert wroute is not None and len(wroute) > 10 and info["ferry"] is not None, "no ferry route"
    assert (info["tags"] & FERRY).sum() > 100 and (info["tags"] & ROAD).mean() > 0.15, "ferry / roads not followed"
    wman = dirs.next_maneuver(wroute, None, "Link's Logic", info=info)
    assert wman and wman["text"]
    i0 = info["ferry"][0]
    fman = dirs.next_maneuver(wroute[i0 - 5:], None, "Link's Logic", info=_ahead(info, i0 - 5))
    assert fman["kind"] == "ferry" and fman["text"] == "Drive onto the ferry", fman
    eng.planner.route(wru, 1, "p:bob_s_shack")
    assert [e["kind"] for e in eng.planner.info["events"]] == ["toll"], eng.planner.info["events"]
    eng.planner.route(wru, 1, "p:swamp")
    assert [e["kind"] for e in eng.planner.info["events"]] == ["rockbridge"], eng.planner.info["events"]
    mroute = eng.planner.route(wru, 1, "fineart")
    assert mroute is not None and np.linalg.norm(mroute[-1] - DESTINATIONS["fineart"]["pos"]) < 30
    img = base_map(r)
    images = {"map": png_bytes(img), "world": image_bytes()}
    assert images["map"][:4] == b"\x89PNG" and images["world"][:2] == b"\xff\xd8"
    # a waypoint picked on the maze map: a spot along the route
    q = route[len(route) // 2]
    node = r.node_at_map_point(q[0], q[2])
    assert node is not None, "map point on the route not accepted"
    DESTINATIONS[WAYPOINT] = {"label": "Waypoint", "pos": tuple(r.xyz[node])}
    r.set_waypoint(node)
    wp_route = r.route(np.array(ENTRANCE, float), 1, WAYPOINT)
    assert wp_route is not None and len(wp_route) > 10
    r.set_waypoint(None)
    del DESTINATIONS[WAYPOINT]

    class _W:                       # the bits of Worker the HUD uses
        dest = "fineart"
        maze = True

        def __init__(self): self.images = images
        def map_ready(self): return True
        def in_maze(self): return _W.maze
        def router_targets(self): return r.targets
        def car_pose(self): return (route[5][0], route[5][2], 0.5) if _W.maze else (wru[0], wru[2], 0.5)
        def set_dest(self, k): pass
        def set_waypoint(self, x, z, radius=3.0, maze=None): return True
        def clear_waypoint(self): pass

    import tempfile
    from pathlib import Path
    _settings = Settings(Path(tempfile.mkdtemp()) / "settings.json")
    _settings.register(NAV_DEFAULTS)
    hud = Hud(_W(), _settings)
    hst = {"route_full": route, "maneuver": man, "remaining": 500.0, "showing": True, "status": "", "dest": "fineart"}
    n_cmds = len(hud.build(1280, 720, hst))
    hud.big_open = True
    n_big = len(hud.build(1280, 720, hst))
    _W.maze = False
    wst = {"route_full": wroute, "maneuver": wman, "remaining": 3000.0, "showing": True, "status": "",
           "dest": "p:link_s_logic"}
    hud.big_open = False
    hud.big_open = True                       # reopened outside the maze: the Lumberland map
    n_world = len(hud.build(1280, 720, wst))
    # big map: zoom about the cursor, pan by dragging, click the maze outline, back with the Lumberland button
    from .hud import MAZE, WORLD
    L = hud._layout
    bx, by, bw, bh = L["big"]
    cx, cy = bx + bw / 2, by + bh / 2
    assert hud.big_frame is WORLD
    c0 = np.array(hud.big_center, float)
    assert hud.scroll(cx, cy, 3) and hud.big_zoom > 1.5, "big map didn't zoom"
    hud.press(cx, cy); hud.drag(cx + 60, cy + 40); hud.release(cx + 60, cy + 40)
    assert np.linalg.norm(np.array(hud.big_center) - c0) > 1, "big map didn't pan"
    hud.big_zoom = 1.0
    hud.build(1280, 720, wst)
    mx, my, mw, mh = hud._maze_rect(hud._big_view(hud._layout))
    hud.press(mx + mw / 2, my + mh / 2); hud.release(mx + mw / 2, my + mh / 2)
    assert hud.big_frame is MAZE, "clicking the maze didn't open the maze map"
    hud.build(1280, 720, wst)
    wx, wy, ww, wh = hud._layout["big_world"]
    hud.press(wx + ww / 2, wy + wh / 2); hud.release(wx + ww / 2, wy + wh / 2)
    assert hud.big_frame is WORLD, "the Lumberland button didn't go back"
    # the search box in the big map's bar: type, pick, and the map goes to the place
    picked = []
    hud.on_dest = picked.append
    sx, sy, sw, sh = hud._layout["big_search"]
    hud.press(sx + 20, sy + sh / 2); hud.release(sx + 20, sy + sh / 2)
    assert hud.search_on, "search box didn't take the click"
    for ch in "wood r":
        hud.key("", ch)
    hud.build(1280, 720, wst)
    assert hud._layout.get("big_results"), "search found nothing"
    hud.key("enter")
    assert picked == ["p:wood_r_us"] and not hud.search_on and hud.big_frame is WORLD, picked
    hud.on_dest = None
    hud.big_open = False
    _W.maze = True
    # the minimap: dragged to the other side it snaps to that corner; its inner edge resizes it
    from .hud import SIZE_MAX, zoom_levels
    _settings["hud_corner"] = "tr"
    hud.build(1280, 720, hst)
    gx, gy, gw, gh = hud._layout["group"]
    hud.press(gx + gw / 2, gy + gh / 2); hud.drag(gx + gw / 2 - 500, gy + gh / 2 + 400)
    hud.build(1280, 720, hst)
    assert "ghost" in hud._layout and hud.moving()
    hud.release(gx + gw / 2 - 500, gy + gh / 2 + 400)
    assert _settings["hud_corner"] == "bl", _settings["hud_corner"]
    hud._slide = None
    hud.build(1280, 720, hst)
    gx, gy, gw, gh = hud._layout["group"]
    ex = gx + gw                                    # bottom left: the right edge faces the middle
    assert hud.edge_at(ex, gy + gh / 2) == "h"
    hud.press(ex, gy + gh / 2); hud.drag(ex + gw * 0.5, gy + gh / 2); hud.release(ex + gw * 0.5, gy + gh / 2)
    assert 1.4 < _settings["hud_size"] <= SIZE_MAX, _settings["hud_size"]
    assert len(zoom_levels(MAZE)) >= 5 and len(zoom_levels(WORLD)) >= 7
    for key in ("hud_corner", "hud_size"):
        _settings[key] = NAV_DEFAULTS[key]
    assert n_cmds > 10 and n_big > 10 and n_world > 10
    print(f"pipeline: {len(st)} state keys, maze route {len(route)} points ({man['text']}), "
          f"world route {len(wroute)} points ({wman['text']}), waypoint route {len(wp_route)} points, "
          f"hud {n_cmds}/{n_big}/{n_world} cmds", flush=True)
    _test_statspanel()
    from .backends import current
    be = current()
    print("backend:", be.NAME, flush=True)
    if sys.platform == "darwin":
        import importlib            # PyObjC checks the view classes' method signatures on import
        importlib.import_module(".mac_overlay", __package__)
    if True:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtGui import QImage
        from PySide6.QtWidgets import QApplication
        from .qt_overlay import Overlay

        class W:                      # minimal stand-in for the worker
            message = ""

            def hud_lines(self, st, a, d):
                from .worker import Worker
                return Worker.hud_lines(self, st, a, d)

        app = QApplication.instance() or QApplication([])
        ov = Overlay(W(), be)
        ov.resize(640, 360)
        ov.rect_native = (0, 0, 640, 360)
        ov.state = {"shapes": [{"poly": np.array([[100, 300], [320, 120], [540, 300]], float), "fill": (0.2, 0.5, 1, 0.6),
                                "stroke": (1, 1, 1, 0.8)}], "pin": None, "status": "", "dest_label": "Fine Arts Shop",
                    "remaining": 123.0, "door": 3, "door_until": None, "inside": 1.0}
        img = QImage(640, 360, QImage.Format_ARGB32)
        img.fill(0)
        ov.render(img)
        assert img.pixelColor(320, 250).alpha() > 0, "overlay didn't paint"
        from .qt_overlay import paint_cmds
        himg = QImage(1280, 720, QImage.Format_ARGB32)
        himg.fill(0)
        from PySide6.QtGui import QPainter
        qp = QPainter(himg)
        paint_cmds(qp, hud.build(1280, 720, hst), {k: QImage.fromData(v) for k, v in images.items()})
        qp.end()
        assert any(himg.pixelColor(x, y).alpha() > 0 for x in range(0, 1280, 16) for y in range(0, 720, 16)), \
            "HUD didn't paint"
        print("qt: overlay and HUD painted", flush=True)
        if os.environ.get("LT2_HUD_SHOTS"):
            _hud_shots(hud, _settings, _W, hst, wst, images, os.environ["LT2_HUD_SHOTS"])
        if sys.platform == "win32" and os.environ.get("LT2_SELFTEST_WGC") == "1":
            _test_window_capture(app)
        from lt2toolkit.selftest_app import run as app_selftest
        app_selftest(app)
        del app
    print(f"SELFTEST OK ({time.time() - t0:.1f}s)", flush=True)
    return 0
