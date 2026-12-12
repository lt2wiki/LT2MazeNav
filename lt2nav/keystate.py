"""Which driving keys are held, and for how long: a cheap motion cue for the AR pose filter.

A background thread samples the key state at ~200 Hz (CGEventSourceKeyState, combined session state, so both
the player's own key presses and the autopilot's synthetic ones count) and accumulates, per key, the time it was
held since the last take(). The autopilot presses keys with pulse-width modulation, so a duty fraction over the
frame interval is the meaningful quantity, not the instantaneous state.

On foot the player also turns Roblox's camera by dragging with the right mouse button: a listen-only event tap (it
sees mouse drags, it can't change or block them, and it never sees keys) adds up how far the mouse moved while
the right button was held.
"""
import threading
import time

try:
    import Quartz
except Exception:            # not on macOS (offline tools): no key input
    Quartz = None

# macOS virtual key codes: W A S D and the arrow keys (LT2 also drives with arrows)
CODES = {"w": (13, 126), "s": (1, 125), "a": (0, 123), "d": (2, 124),
         # on foot A / D walk sideways and the left / right arrows turn the camera: counted apart too
         "ka": (0,), "kd": (2,), "kl": (123,), "kr": (124,)}


class KeySampler(threading.Thread):
    def __init__(self, rate=200.0):
        super().__init__(daemon=True)
        self.dt = 1.0 / rate
        self.lock = threading.Lock()
        self.acc = {k: 0.0 for k in CODES}
        self.t_last = time.time()
        self._stop = False
        self.mdx = self.mdy = 0.0            # right-button drag since the last take(), in points
        if Quartz is not None:
            threading.Thread(target=self._mouse_tap, daemon=True).start()

    def _mouse_tap(self):
        def cb(proxy, etype, ev, refcon):
            if etype == Quartz.kCGEventRightMouseDragged:
                dx = Quartz.CGEventGetIntegerValueField(ev, Quartz.kCGMouseEventDeltaX)
                dy = Quartz.CGEventGetIntegerValueField(ev, Quartz.kCGMouseEventDeltaY)
                with self.lock:
                    self.mdx += dx
                    self.mdy += dy
            elif etype in (Quartz.kCGEventTapDisabledByTimeout, Quartz.kCGEventTapDisabledByUserInput):
                Quartz.CGEventTapEnable(tap, True)
            return ev
        try:
            tap = Quartz.CGEventTapCreate(Quartz.kCGSessionEventTap, Quartz.kCGTailAppendEventTap,
                                          Quartz.kCGEventTapOptionListenOnly,
                                          Quartz.CGEventMaskBit(Quartz.kCGEventRightMouseDragged), cb, None)
            if not tap:
                return
            src = Quartz.CFMachPortCreateRunLoopSource(None, tap, 0)
            Quartz.CFRunLoopAddSource(Quartz.CFRunLoopGetCurrent(), src, Quartz.kCFRunLoopCommonModes)
            Quartz.CGEventTapEnable(tap, True)
            Quartz.CFRunLoopRun()
        except Exception:  # noqa: BLE001
            pass

    def _down(self, k):
        st = Quartz.kCGEventSourceStateCombinedSessionState
        return any(Quartz.CGEventSourceKeyState(st, c) for c in CODES[k])

    def run(self):
        if Quartz is None:
            return
        prev = time.time()
        while not self._stop:
            time.sleep(self.dt)
            now = time.time()
            h = now - prev
            prev = now
            downs = {k: self._down(k) for k in CODES}
            with self.lock:
                for k, d in downs.items():
                    if d:
                        self.acc[k] += h

    def take(self):
        """{'thr': W-S duty in [-1, 1], 'steer': D-A duty in [-1, 1] (letters and arrows), 'strafe': D-A letters only,
        'turn': right-left arrows only, 'mdx' / 'mdy': right-button mouse drag in points, 'dt': interval} since the
        previous call."""
        now = time.time()
        with self.lock:
            dt = max(1e-3, now - self.t_last)
            a = {k: min(1.0, v / dt) for k, v in self.acc.items()}
            self.acc = {k: 0.0 for k in CODES}
            self.t_last = now
            # (a long gap: nobody was asking, e.g. Roblox wasn't in front, so drags were in some other app)
            mdx, mdy = (self.mdx, self.mdy) if dt < 0.5 else (0.0, 0.0)
            self.mdx = self.mdy = 0.0
        return {"thr": a["w"] - a["s"], "steer": a["d"] - a["a"], "strafe": a["kd"] - a["ka"],
                "turn": a["kr"] - a["kl"], "mdx": mdx, "mdy": mdy, "dt": dt, "t": now}

    def stop(self):
        self._stop = True
