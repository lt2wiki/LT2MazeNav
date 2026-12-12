"""The GPS feature's engine room, independent of any window: the worker thread, the HUD model, the overlay over the
Roblox window (Cocoa on macOS, Qt elsewhere) and every action the UI offers. The app's Qt timer calls tick() at
30 Hz; the GPS tab (lt2toolkit/features/gps.py) and the Dock menu call the actions and read status().
"""
import sys
import time
import traceback

from .backends import current
from .hud import Hud
from .paths import LOGS
from .worker import Worker
from .world import DESTINATIONS, WAYPOINT

DEFAULTS = {
    "show_arrows": True,        # AR arrows on the road
    "show_minimap": True,
    "show_directions": True,    # turn-by-turn box above the minimap
    "gps_enabled": True,        # the whole feature on / off (off: nothing over Roblox, no screen reading)
    "minimap_zoom": 240,        # minimap width in studs (hud.ZOOM_STEPS), 0 = the whole map
    "hud_corner": "tr",         # the corner the map / directions were dragged to: tr, tl, br, bl
    "hud_size": 1.0,            # their scale, set by dragging the minimap's inner edges
    "hud_opacity": 0.55,        # map / directions background opacity (debug-stats text shows through)
    "camera_zoom": "normal",    # how far Roblox's camera sits behind the car (lt2nav/vehcam.py ZOOMS)
    "camera_sensitivity": 1.0,  # Roblox's own Camera Sensitivity setting: how far a mouse drag turns its camera
    "auto_stats_panel": True,   # open Roblox's debug stats (Shift+F3) when it isn't showing: exact position from it
    "dest": "fineart",          # the destination picked last
}
DRIVE_KEYS = ("w", "a", "s", "d", "up", "down", "left", "right", "space")


class NavController:
    def __init__(self, settings, door=None, fps=15.0, debug=False, dest=None):
        self.settings = settings
        self.be = current()
        self.debug = debug
        d = dest or settings["dest"]
        self.worker = Worker(self.be, d if d in DESTINATIONS else "fineart", door, fps, debug=debug,
                             stream_visible=settings["stream_visible"])
        self.worker.auto_panel = settings["auto_stats_panel"]
        self.worker.zoom = settings["camera_zoom"]
        self.worker.sensitivity = float(settings["camera_sensitivity"])
        self.hud = Hud(self.worker, settings)
        self.hud.on_dest = self.set_dest            # destinations picked on the big map are remembered too
        self.worker.paused = not settings["gps_enabled"]
        self.overlay = None
        self.last_state = None
        self._rlog = None
        self.listeners = []           # called after any action changes something the UI shows

    def start(self):
        self.worker.start()
        if sys.platform == "darwin":
            from .mac_overlay import MacOverlay
            self.overlay = MacOverlay(self.worker, self.hud)
        else:
            from .qt_overlay import QtOverlay
            self.overlay = QtOverlay(self.worker, self.hud, self.be)
        self.overlay.show_arrows = self.settings["show_arrows"]
        self.apply_sharing()

    def stop(self):
        try:
            self.worker.paused = True
            self.worker.autopilot.shutdown()          # releases any key the autopilot is holding
        except Exception:  # noqa: BLE001
            traceback.print_exc()

    def _changed(self):
        for f in self.listeners:
            try:
                f()
            except Exception:  # noqa: BLE001
                traceback.print_exc()

    # ------------------------------------------------------------------------------------------------ actions
    def set_dest(self, key):
        if key not in DESTINATIONS:
            return
        self.worker.set_dest(key)
        if key != WAYPOINT:
            self.settings["dest"] = key
        self._changed()

    def has_waypoint(self):
        return WAYPOINT in DESTINATIONS

    def clear_waypoint(self):
        self.worker.clear_waypoint()
        self._changed()

    def open_map(self):
        self.hud.big_open = True

    @property
    def paused(self):
        return self.worker.paused

    def set_paused(self, on):
        self.worker.paused = bool(on)
        self._changed()

    @property
    def enabled(self):
        return bool(self.settings["gps_enabled"])

    def set_enabled(self, on):
        """Turn the whole GPS on or off (off: the autopilot lets go, nothing is drawn or read)."""
        on = bool(on)
        self.settings["gps_enabled"] = on
        if not on:
            if self.worker.autopilot.enabled:
                self.worker.autopilot.disengage("GPS off")
            self.hud.big_open = False
        self.set_paused(not on)

    @property
    def autopilot(self):
        return self.worker.autopilot

    def toggle_autopilot(self):
        ap = self.worker.autopilot
        if not ap.enabled and not self.be.post_access_ok(prompt=True):
            ap.status = ("Autopilot needs Accessibility permission (System Settings > Privacy & Security)"
                         if sys.platform == "darwin" else "Autopilot can't send keys in this session")
            ap.t_status = time.time()
        else:
            ap.toggle()
        self._changed()

    def set_option(self, key, val):
        """A GPS display / behaviour setting (the keys in DEFAULTS, plus stream_visible)."""
        self.settings[key] = val
        if key == "show_arrows" and self.overlay is not None:
            self.overlay.show_arrows = bool(val)
        elif key == "stream_visible":
            self.worker.set_stream_visible(bool(val))
            self.apply_sharing()
        elif key == "auto_stats_panel":
            self.worker.auto_panel = bool(val)
        elif key == "camera_zoom":
            self.worker.set_zoom(val)
        elif key == "camera_sensitivity":
            self.worker.set_sensitivity(val)
        self._changed()

    def apply_sharing(self):
        """May our windows show up in screen capture? Only if the user wants that and our own frames can't see them."""
        if self.overlay is not None:
            self.overlay.set_sharing(bool(self.settings["stream_visible"]) and self.worker.capture_isolated())

    # ------------------------------------------------------------------------------------------------ status
    def status(self):
        """What the GPS tab shows: {"message", "position", "dest", "remaining", "next", "autopilot", "door"}."""
        w, st = self.worker, self.last_state
        fix = w.last_fix if w.last_fix is not None and time.time() - getattr(w, "t_fix", 0.0) < 2.0 else None
        out = {"message": w.message, "position": fix, "dest": DESTINATIONS.get(w.dest, {}).get("label", w.dest),
               "remaining": None, "next": None, "status": "", "door": None,
               "autopilot": w.autopilot.status if (w.autopilot.enabled or time.time() - w.autopilot.t_status < 4.0) else ""}
        if st is not None:
            out["remaining"] = st.get("remaining")
            out["status"] = st.get("status") or ""
            man = st.get("maneuver")
            if man:
                out["next"] = man.get("text")
            if st.get("door_until") is not None:
                out["door"] = (st.get("door"), st["door_until"])
        return out

    # ------------------------------------------------------------------------------------------------ 30 Hz
    def tick(self):
        if self.overlay is None:
            return
        w = self.worker
        try:
            for ev in self.overlay.take_keys():
                if ev == "f8":
                    self.toggle_autopilot()
                elif ev == "esc":
                    self.hud.big_open = False
                elif ev in DRIVE_KEYS and w.autopilot.enabled:
                    w.autopilot.disengage("Autopilot off (you took over)")
                    self._changed()
            with w.lock:
                latest = w.latest
            win = w.win
            if win is None and sys.platform == "darwin" and not w.paused and self.be.frontmost(None):
                win = self.be.find_roblox()          # (2 ms: only once Roblox is known to be in front)
            # (the map window itself is in front while its search box is typed in: Windows / Linux)
            if w.paused or win is None or not (self.be.frontmost(win) or self.hud.search_on):
                self.overlay.hide()
                return
            if latest is None:
                rect, st = win["content"], None
            else:
                if self.debug and self._rlog is None:
                    LOGS.mkdir(parents=True, exist_ok=True)
                    self._rlog = open(LOGS / "render_debug.jsonl", "a")
                try:
                    rect, st = w.frame_shapes(latest, self._rlog)
                except Exception:  # noqa: BLE001
                    traceback.print_exc()
                    rect, st = latest
                    st = dict(st, shapes=[], pin=None)
            self.last_state = st
            ap = w.autopilot
            self.overlay.show(rect, st, ap.status if (ap.enabled or time.time() - ap.t_status < 4.0) else "",
                              w.debug_text(st) if self.debug and st is not None else "")
        except Exception:  # noqa: BLE001
            traceback.print_exc()
