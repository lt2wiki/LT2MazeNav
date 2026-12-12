"""Windows / Linux overlay windows (Qt), driven by lt2nav/controller.py.

Same behaviour as the macOS overlay (mac_overlay.py): a transparent, click-through, always-on-top window follows
the Roblox game area and draws the AR arrows; a second small window draws the HUD (turn-by-turn box, minimap, big
map; lt2nav/hud.py) and takes clicks without ever taking focus from Roblox. KeyWatcher polls F8, Esc and the
driving keys (the overlay never has keyboard focus).
"""
import sys
import threading
import time

import numpy as np
from PySide6.QtCore import Qt, QPointF, QRectF
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

TAKEOVER_KEYS = ("w", "a", "s", "d", "up", "down", "left", "right", "space")


def qcolor(rgba, fade=1.0):
    r, g, b, a = rgba
    return QColor.fromRgbF(r, g, b, a * fade)


class KeyWatcher(threading.Thread):
    """Polls F8 and the driving keys (the overlay never has keyboard focus). Edges are queued for the UI timer.
    Keys the autopilot itself is pressing (or just changed) aren't counted as the player taking over."""

    def __init__(self, backend, autopilot):
        super().__init__(daemon=True)
        self.be, self.ap = backend, autopilot
        self.events = []
        self.lock = threading.Lock()

    def run(self):
        prev = {}
        while True:
            time.sleep(0.02)
            try:
                now = time.time()
                for name in ("f8", "esc") + TAKEOVER_KEYS:
                    d = self.be.key_down(name)
                    if d and not prev.get(name):
                        own = False
                        k = self.ap.keys
                        if k is not None and name in ("w", "a", "s", "d"):
                            own = name in k.down or now - k.t_change.get(name, 0.0) < 0.25
                        if not own:
                            with self.lock:
                                self.events.append(name)
                    prev[name] = d
            except Exception:  # noqa: BLE001
                time.sleep(0.5)

    def take(self):
        with self.lock:
            ev, self.events = self.events, []
        return ev


class Overlay(QWidget):
    def __init__(self, worker, backend):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowTransparentForInput
                         | Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.worker, self.be = worker, backend
        self.state = None
        self.show_arrows = True
        self.fade = 0.0
        self.autopilot_status = ""
        self.debug_text = ""
        self._native_done = False
        self._capture_visible = None
        self.rect_native = None

    def place(self, rect, capture_visible):
        """rect: game area in the backend's native pixels."""
        if rect == self.rect_native and self.isVisible() and capture_visible == self._capture_visible:
            return
        self.rect_native = rect
        if not self.isVisible():
            self.show()
        if sys.platform == "win32":
            if not self._native_done:
                self.be.make_click_through(int(self.winId()))
                self._native_done = True
            if capture_visible != self._capture_visible:
                if not self.be.set_capture_visible(int(self.winId()), capture_visible) and not capture_visible:
                    print("warning: couldn't exclude the overlay from screen capture (Windows 10 2004+ needed)", flush=True)
            self.be.place_window(int(self.winId()), rect)
        else:
            dpr = 1.0 if getattr(self.be, "LOGICAL_COORDS", False) else (self.devicePixelRatioF() or 1.0)
            x, y, w, h = (int(round(v / dpr)) for v in rect)
            self.setGeometry(x, y, w, h)
        self._capture_visible = capture_visible

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setCompositionMode(QPainter.CompositionMode_Source)
        p.fillRect(self.rect(), Qt.transparent)
        p.setCompositionMode(QPainter.CompositionMode_SourceOver)
        W, H = self.width(), self.height()
        st = self.state
        self.fade = min(1.0, self.fade + 0.12) if st is not None and st.get("shapes") else 0.0
        if st is not None and self.show_arrows:
            # shapes come in native pixels of the game area: map them onto this widget
            nw = self.rect_native[2] if self.rect_native else W
            k = W / max(1.0, nw)
            p.save()
            p.scale(k, k)
            for sh in st["shapes"]:
                pts = sh["poly"]
                if not np.all(np.isfinite(pts)):
                    continue
                poly = QPolygonF([QPointF(float(a), float(b)) for a, b in pts])
                path = QPainterPath()
                path.addPolygon(poly)
                path.closeSubpath()
                p.fillPath(path, qcolor(sh["fill"], self.fade))
                if "stroke" in sh:
                    p.setPen(QPen(qcolor(sh["stroke"]), 1.5 / k))
                    p.drawPath(path)
            pin = st.get("pin")
            if pin is not None:
                (tx, ty), (bx, by) = pin["top"], pin["base"]
                c = qcolor((1.0, 0.78, 0.15, 0.9))
                p.setPen(QPen(c, 3 / k))
                p.drawLine(QPointF(bx, by), QPointF(tx, ty))
                p.setPen(Qt.NoPen)
                p.setBrush(c)
                p.drawEllipse(QPointF(tx, ty), 11 / k, 11 / k)
            p.restore()
        self.draw_hud(p, W, H, st)
        p.end()

    def draw_hud(self, p, W, H, st):
        lines = self.worker.hud_lines(st, self.autopilot_status, self.debug_text)
        if not lines:
            return
        fonts = []
        for t, s, b, _ in lines:
            f = QFont("Arial")
            f.setPixelSize(int(s * 1.1))
            f.setBold(b)
            fonts.append((f, QFontMetricsF(f)))
        sizes = [(fm.horizontalAdvance(t), fm.height()) for (t, *_), (_, fm) in zip(lines, fonts)]
        w = max(s[0] for s in sizes) + 34
        h = sum(s[1] for s in sizes) + 20
        x0, y0 = (W - w) / 2, 70
        p.setPen(QPen(qcolor((1, 1, 1, 0.18)), 1.0))
        p.setBrush(qcolor((0.04, 0.06, 0.08, 0.86)))
        p.drawRoundedRect(QRectF(x0, y0, w, h), 10, 10)
        y = y0 + 10
        for (t, s, b, c), (f, fm), (tw, th) in zip(lines, fonts, sizes):
            p.setFont(f)
            p.setPen(qcolor(c))
            p.drawText(QPointF((W - tw) / 2, y + fm.ascent()), t)
            y += th


# --------------------------------------------------------------------------------------------- HUD painting
_fonts = {}


def _font(size, bold):
    key = (round(size * 2), bold)
    if key not in _fonts:
        f = QFont("Arial")
        f.setPixelSize(max(1, int(round(size * 1.08))))
        f.setBold(bold)
        _fonts[key] = (f, QFontMetricsF(f))
    return _fonts[key]


def _brush(fill, y, h):
    """A QBrush for a HUD fill: a colour, or ("grad", top, bottom) over y .. y + h."""
    from PySide6.QtGui import QBrush, QLinearGradient
    if fill[0] == "grad":
        g = QLinearGradient(0, y, 0, y + h)
        g.setColorAt(0.0, qcolor(fill[1]))
        g.setColorAt(1.0, qcolor(fill[2]))
        return QBrush(g)
    return QBrush(qcolor(fill))


def paint_cmds(p, cmds, images):
    """Paint lt2nav.hud drawing commands with a QPainter (already translated to overlay coordinates)."""
    from PySide6.QtCore import Qt as _Qt
    from PySide6.QtGui import QTransform
    clips = 0
    for c in cmds:
        op = c[0]
        if op in ("rect", "glass"):
            if op == "glass":                  # no system glass here: the panel's fill
                _, x, y, w, h, r, fill = c
                stroke, sw = None, 0
            else:
                _, x, y, w, h, r, fill, stroke, sw = c
            p.setBrush(_brush(fill, y, h) if fill else _Qt.NoBrush)
            p.setPen(QPen(qcolor(stroke), sw) if stroke else _Qt.NoPen)
            p.drawRoundedRect(QRectF(x, y, w, h), r, r)
        elif op == "clip":
            _, x, y, w, h, r = c
            p.save(); clips += 1
            path = QPainterPath(); path.addRoundedRect(QRectF(x, y, w, h), r, r)
            p.setClipPath(path, _Qt.IntersectClip)
        elif op == "unclip":
            if clips:
                p.restore(); clips -= 1
        elif op == "image":
            _, key, (u0, v0, u1, v1), m, alpha = c
            img = images.get(key)
            if img is None or img.isNull() or u1 <= u0 or v1 <= v0:
                continue
            p.save()
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            a, b, cc, d, tx, ty = m
            p.setTransform(QTransform(a, b, cc, d, tx, ty), True)
            p.setOpacity(alpha)
            src = QRectF(u0, v0, u1 - u0, v1 - v0)
            p.drawImage(src, img, src)
            p.restore()
        elif op == "line":
            _, pts, col, w = c
            pen = QPen(qcolor(col), w)
            pen.setCapStyle(_Qt.RoundCap); pen.setJoinStyle(_Qt.RoundJoin)
            p.setPen(pen); p.setBrush(_Qt.NoBrush)
            p.drawPolyline(QPolygonF([QPointF(float(a), float(b)) for a, b in pts]))
        elif op == "poly":
            _, pts, fill, stroke, sw = c
            p.setBrush(_brush(fill, float(np.min(pts[:, 1])), float(np.ptp(pts[:, 1]))) if fill else _Qt.NoBrush)
            p.setPen(QPen(qcolor(stroke), sw) if stroke else _Qt.NoPen)
            p.drawPolygon(QPolygonF([QPointF(float(a), float(b)) for a, b in pts]))
        elif op == "circle":
            _, cx, cy, r, fill, stroke, sw = c
            p.setBrush(_brush(fill, cy - r, 2 * r) if fill else _Qt.NoBrush)
            p.setPen(QPen(qcolor(stroke), sw) if stroke else _Qt.NoPen)
            p.drawEllipse(QPointF(cx, cy), r, r)
        elif op == "text":
            _, t, x, y, size, bold, col, align = c
            f, fm = _font(size, bold)
            w = fm.horizontalAdvance(t)
            x0 = x if align == "l" else x - w / 2 if align == "c" else x - w
            p.setFont(f); p.setPen(qcolor(col))
            p.drawText(QPointF(x0, y + fm.ascent()), t)
        elif op == "textcaret":
            _, t, x, y, size, col, caret = c
            f, fm = _font(size, False)
            p.setFont(f); p.setPen(qcolor(col))
            p.drawText(QPointF(x, y + fm.ascent()), t)
            if caret:
                p.fillRect(QRectF(x + fm.horizontalAdvance(t) + 1.5, y + size * 0.05, 1.5, size * 1.12), qcolor(caret))
    while clips:
        p.restore(); clips -= 1


class HudWindow(QWidget):
    """The minimap / turn-by-turn / big map window. Clickable, but never takes focus from the game."""

    def __init__(self, hud, worker, backend):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus
                         | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setFocusPolicy(Qt.NoFocus)
        self.hud, self.worker, self.be = hud, worker, backend
        self.cmds = []
        self.origin = (0.0, 0.0)          # this window's top-left in overlay coordinates
        self.images = {}
        self._img_src = {}
        self._native_done = False
        self._capture_visible = None
        self.redraw = None            # rebuilds the HUD right after a mouse / key event (QtOverlay._place_hud)
        self.setMouseTracking(True)   # for the resize pointer on the minimap's edges

    def nativeEvent(self, event_type, message):
        # Windows: a click must not activate this window (Roblox keeps keyboard focus, the autopilot keeps working)
        if sys.platform == "win32" and event_type == b"windows_generic_MSG":
            try:
                from ctypes import wintypes
                msg = wintypes.MSG.from_address(int(message))
                if msg.message == self.be.WM_MOUSEACTIVATE:
                    return True, self.be.MA_NOACTIVATE
            except Exception:  # noqa: BLE001
                pass
        return False, 0

    def update_images(self):
        for k, png in self.worker.images.items():
            if self._img_src.get(k) is not png:
                self._img_src[k] = png
                self.images[k] = QImage.fromData(png)        # PNG or JPEG

    def place(self, game_native, game_logical_w, region, capture_visible):
        """game_native: game area (native px); region: HUD rect in overlay (logical) coordinates."""
        gx, gy, gw, gh = game_native
        k = gw / max(1.0, game_logical_w)          # native px per overlay unit
        rx, ry, rw, rh = region
        self.origin = (rx, ry)
        if not self.isVisible():
            self.show()
        if sys.platform == "win32":
            if not self._native_done:
                self.be.make_no_activate(int(self.winId()))
                self._native_done = True
            if capture_visible != self._capture_visible:
                self.be.set_capture_visible(int(self.winId()), capture_visible)
                self._capture_visible = capture_visible
            self.be.place_window(int(self.winId()), (gx + rx * k, gy + ry * k, rw * k, rh * k))
        else:
            dpr = 1.0 if getattr(self.be, "LOGICAL_COORDS", False) else (self.devicePixelRatioF() or 1.0)
            x, y = (gx + rx * k) / dpr, (gy + ry * k) / dpr
            self.setGeometry(int(round(x)), int(round(y)), int(round(rw * k / dpr)), int(round(rh * k / dpr)))
        self.scale_k = self.width() / max(1.0, rw)

    def _hud_point(self, ev):
        k = getattr(self, "scale_k", 1.0)
        pos = ev.position()
        return self.origin[0] + pos.x() / k, self.origin[1] + pos.y() / k

    def _after(self):
        if self.redraw is not None:
            self.redraw()
        self.update()

    def mousePressEvent(self, ev):
        if ev.button() != Qt.LeftButton:
            return
        self.hud.press(*self._hud_point(ev))
        self._after()

    def mouseMoveEvent(self, ev):
        if ev.buttons() & Qt.LeftButton:
            self.hud.drag(*self._hud_point(ev))
            self._after()
            return
        c = self.hud.cursor(*self._hud_point(ev))
        shape = {"h": Qt.SizeHorCursor, "v": Qt.SizeVerCursor, "d1": Qt.SizeFDiagCursor,
                 "d2": Qt.SizeBDiagCursor}.get(c, Qt.ArrowCursor)
        if self.cursor().shape() != shape:
            self.setCursor(shape)

    def mouseReleaseEvent(self, ev):
        if ev.button() != Qt.LeftButton:
            return
        self.hud.release(*self._hud_point(ev))
        self._after()

    KEYS = {Qt.Key_Escape: "esc", Qt.Key_Return: "enter", Qt.Key_Enter: "enter", Qt.Key_Backspace: "backspace",
            Qt.Key_Up: "up", Qt.Key_Down: "down", Qt.Key_Tab: "tab"}

    def keyPressEvent(self, ev):
        name = self.KEYS.get(ev.key(), "")
        if self.hud.key(name, "" if name else ev.text()):
            self._after()
        else:
            super().keyPressEvent(ev)

    def focusOutEvent(self, ev):
        super().focusOutEvent(ev)
        if self.hud.search_on and not self.isActiveWindow():      # clicked back into the game
            self.hud.set_search(False, refocus=False)
            if sys.platform == "win32":
                self.be.end_focus(int(self.winId()))

    def wheelEvent(self, ev):
        d = ev.angleDelta().y() / 120.0 or ev.pixelDelta().y() / 30.0       # wheel notches (or trackpad pixels)
        if d:
            self.hud.scroll(*self._hud_point(ev), float(d))
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setCompositionMode(QPainter.CompositionMode_Source)
        p.fillRect(self.rect(), Qt.transparent)
        p.setCompositionMode(QPainter.CompositionMode_SourceOver)
        k = getattr(self, "scale_k", 1.0)
        p.scale(k, k)
        p.translate(-self.origin[0], -self.origin[1])
        paint_cmds(p, self.cmds, self.images)
        p.end()


class QtOverlay:
    """The arrows window and the HUD window over the Roblox window. Same interface as mac_overlay.MacOverlay."""

    def __init__(self, worker, hud, backend):
        self.worker, self.hud, self.be = worker, hud, backend
        self.overlay = Overlay(worker, backend)
        self.hudwin = HudWindow(hud, worker, backend)
        self.keys = KeyWatcher(backend, worker.autopilot)
        self.keys.start()
        self.capture_visible = True
        self._last = None
        self.hudwin.redraw = self._redraw
        hud.on_focus = self._focus

    @property
    def show_arrows(self):
        return self.overlay.show_arrows

    @show_arrows.setter
    def show_arrows(self, on):
        self.overlay.show_arrows = bool(on)

    def take_keys(self):
        return self.keys.take()

    def set_sharing(self, visible):
        self.capture_visible = bool(visible)

    def hide(self):
        if self.overlay.isVisible():
            self.overlay.hide()
        if self.hudwin.isVisible():
            self.hudwin.hide()

    def show(self, rect, st, autopilot_status, debug_text):
        """rect: the game area in the backend's native pixels; st: worker state with shapes."""
        ov = self.overlay
        ov.debug_text = debug_text
        ov.autopilot_status = autopilot_status
        ov.place(tuple(rect), self.capture_visible)
        ov.state = st
        ov.update()
        self._last = (tuple(rect), ov.width(), ov.height(), st)
        self._place_hud()

    def _redraw(self):
        if self._last is not None and self.hudwin.isVisible():
            self._place_hud()

    def _place_hud(self):
        # the HUD window: placed over the HUD's own rect only, so the rest of the game still gets clicks
        hw = self.hudwin
        rect, W, H, st = self._last
        region = self.hud.region(W, H, st)
        if region is None:
            if hw.isVisible():
                hw.hide()
            return
        hw.update_images()
        hw.cmds = self.hud.build(W, H, st)
        hw.place(rect, W, region, self.capture_visible)      # Windows: SetWindowPos puts it above the overlay
        if sys.platform != "win32":
            hw.raise_()
        hw.update()

    def _focus(self, on):
        """The big map's search box wants the keyboard (on), or is done with it: give it back to Roblox."""
        hw = self.hudwin
        if on:
            hw.setFocusPolicy(Qt.StrongFocus)
            focus = getattr(self.be, "focus_window", None)
            if focus is not None:
                focus(int(hw.winId()), own=True)
            hw.activateWindow()
            hw.setFocus()
            return
        hw.setFocusPolicy(Qt.NoFocus)
        if sys.platform == "win32":
            self.be.end_focus(int(hw.winId()))
        w = self.worker.win
        focus = getattr(self.be, "focus_window", None)
        if w is not None and focus is not None:
            focus(w["handle"])
