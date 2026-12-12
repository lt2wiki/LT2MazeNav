"""macOS overlay windows (Cocoa), driven by lt2nav/controller.py from the app's Qt event loop.

A transparent, click-through window follows the Roblox game window and draws the AR arrows and the status box. A
second, small non-activating panel draws the HUD (turn-by-turn box, minimap, big map; lt2nav/hud.py): it takes clicks
without activating the app, so Roblox keeps keyboard focus. A global key monitor reports F8, Esc and the driving keys
(the player taking over from the autopilot). Qt runs NSApplication on macOS, so these windows live in its loop.
"""
import threading
import traceback

import AppKit
import numpy as np
import objc
from AppKit import (NSEvent, NSEventMaskKeyDown, NSWindow, NSPanel, NSView, NSColor, NSBezierPath, NSFont,
                    NSScreen, NSImage, NSGraphicsContext, NSAffineTransform, NSAttributedString, NSFontAttributeName,
                    NSForegroundColorAttributeName, NSBackingStoreBuffered, NSWindowStyleMaskBorderless,
                    NSFloatingWindowLevel, NSWindowCollectionBehaviorCanJoinAllSpaces,
                    NSWindowCollectionBehaviorFullScreenAuxiliary, NSWindowCollectionBehaviorStationary,
                    NSCompositingOperationSourceOver, NSCursor, NSTrackingArea)
from Foundation import NSMakeRect, NSMakePoint, NSData

from .backends import mac as backend

NSWindowStyleMaskNonactivatingPanel = 1 << 7
NSImageInterpolationHigh = 3


# --------------------------------------------------------------------------------------------- drawing

_fonts = {}


def _font(size, bold):
    """Arial, the app's typeface (the system font if Arial is missing)."""
    key = (size, bold)
    if key not in _fonts:
        f = NSFont.fontWithName_size_("Arial-BoldMT" if bold else "ArialMT", size)
        _fonts[key] = f or (NSFont.boldSystemFontOfSize_(size) if bold else NSFont.systemFontOfSize_(size))
    return _fonts[key]


def ns_color(rgba):
    r, g, b, a = rgba
    return NSColor.colorWithCalibratedRed_green_blue_alpha_(r, g, b, a)


def draw_text(s, x, y, size=13, color=(1, 1, 1, 1), bold=False):
    font = _font(size, bold)
    a = NSAttributedString.alloc().initWithString_attributes_(s, {NSFontAttributeName: font, NSForegroundColorAttributeName: ns_color(color)})
    a.drawAtPoint_(NSMakePoint(x, y))
    return a.size()


def text_size(s, size=13, bold=False):
    font = _font(size, bold)
    return NSAttributedString.alloc().initWithString_attributes_(s, {NSFontAttributeName: font}).size()


_text_cache = {}


def _attr_string(s, size, bold, color):
    key = (s, round(size * 2), bold, color)
    a = _text_cache.get(key)
    if a is None:
        font = _font(size, bold)
        a = NSAttributedString.alloc().initWithString_attributes_(
            s, {NSFontAttributeName: font, NSForegroundColorAttributeName: ns_color(color)})
        if len(_text_cache) > 400:
            _text_cache.clear()
        _text_cache[key] = a
    return a


def _path_from(pts, close):
    path = NSBezierPath.bezierPath()
    path.moveToPoint_(NSMakePoint(float(pts[0][0]), float(pts[0][1])))
    for q in pts[1:]:
        path.lineToPoint_(NSMakePoint(float(q[0]), float(q[1])))
    if close:
        path.closePath()
    return path


def _fill_stroke(path, fill, stroke, sw):
    if fill:
        if fill[0] == "grad":               # vertical gradient, top colour first (the view is flipped)
            from AppKit import NSGradient
            NSGradient.alloc().initWithStartingColor_endingColor_(ns_color(fill[1]), ns_color(fill[2])) \
                .drawInBezierPath_angle_(path, 90.0)
        else:
            ns_color(fill).set()
            path.fill()
    if stroke:
        ns_color(stroke).set()
        path.setLineWidth_(sw)
        path.stroke()


def paint_cmds(cmds, images, glass=False):
    """Paint lt2nav.hud drawing commands in the current (flipped) view, already offset to overlay coordinates.
    glass=True: the "glass" panels are real glass views behind this one (HudView), so they aren't painted."""
    ctx = NSGraphicsContext.currentContext()
    clips = 0
    for c in cmds:
        op = c[0]
        if op == "rect":
            _, x, y, w, h, r, fill, stroke, sw = c
            _fill_stroke(NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(NSMakeRect(x, y, w, h), r, r), fill, stroke, sw)
        elif op == "clip":
            _, x, y, w, h, r = c
            NSGraphicsContext.saveGraphicsState(); clips += 1
            NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(NSMakeRect(x, y, w, h), r, r).addClip()
        elif op == "unclip":
            if clips:
                NSGraphicsContext.restoreGraphicsState(); clips -= 1
        elif op == "image":
            _, key, (u0, v0, u1, v1), m, alpha = c
            img = images.get(key)
            if img is None or u1 <= u0 or v1 <= v0:
                continue
            NSGraphicsContext.saveGraphicsState()
            ctx.setImageInterpolation_(NSImageInterpolationHigh)
            t = NSAffineTransform.transform()
            t.setTransformStruct_(tuple(float(v) for v in m))
            t.concat()
            ih = img.size().height                     # NSImage source rects count from the bottom
            img.drawInRect_fromRect_operation_fraction_respectFlipped_hints_(
                NSMakeRect(u0, v0, u1 - u0, v1 - v0), NSMakeRect(u0, ih - v1, u1 - u0, v1 - v0),
                NSCompositingOperationSourceOver, alpha, True, None)
            NSGraphicsContext.restoreGraphicsState()
        elif op == "line":
            _, pts, col, w = c
            if len(pts) < 2:
                continue
            path = _path_from(pts, False)
            path.setLineCapStyle_(1); path.setLineJoinStyle_(1)          # round
            ns_color(col).set(); path.setLineWidth_(w); path.stroke()
        elif op == "poly":
            _, pts, fill, stroke, sw = c
            _fill_stroke(_path_from(pts, True), fill, stroke, sw)
        elif op == "circle":
            _, cx, cy, r, fill, stroke, sw = c
            _fill_stroke(NSBezierPath.bezierPathWithOvalInRect_(NSMakeRect(cx - r, cy - r, 2 * r, 2 * r)), fill, stroke, sw)
        elif op == "text":
            _, t, x, y, size, bold, col, align = c
            a = _attr_string(t, size, bold, tuple(col))
            w = a.size().width
            x0 = x if align == "l" else x - w / 2 if align == "c" else x - w
            a.drawAtPoint_(NSMakePoint(x0, y))
        elif op == "textcaret":
            _, t, x, y, size, col, caret = c
            a = _attr_string(t, size, False, tuple(col))
            a.drawAtPoint_(NSMakePoint(x, y))
            if caret:
                cx = x + a.size().width + 1.5
                ns_color(caret).set()
                NSBezierPath.fillRect_(NSMakeRect(cx, y + size * 0.05, 1.5, size * 1.12))
        elif op == "glass":
            if not glass:                   # no system glass here: a translucent panel instead
                _, x, y, w, h, r, fill = c
                _fill_stroke(NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(NSMakeRect(x, y, w, h), r, r),
                             fill, None, 0)
    while clips:
        NSGraphicsContext.restoreGraphicsState(); clips -= 1


class HudPanel(NSPanel):
    """Never becomes main, and key only while the big map's search box is being typed in: clicking it otherwise
    leaves Roblox focused."""

    def canBecomeKeyWindow(self):
        hud = getattr(self, "hud", None)
        return bool(hud is not None and hud.search_on)

    def canBecomeMainWindow(self):
        return False

    def resignKeyWindow(self):
        objc.super(HudPanel, self).resignKeyWindow()
        hud = getattr(self, "hud", None)
        if hud is not None and hud.search_on:          # clicked back into the game: stop typing in the search
            hud.set_search(False, refocus=False)


KEYNAMES = {53: "esc", 36: "enter", 76: "enter", 51: "backspace", 117: "backspace", 125: "down", 126: "up",
            48: "tab"}


class HudView(NSView):
    def initWithFrame_(self, frame):
        self = objc.super(HudView, self).initWithFrame_(frame)
        if self is None:
            return None
        self.hud = None
        self.cmds = []
        self.origin = (0.0, 0.0)
        self.images = {}
        self._img_src = {}
        self.redraw = None             # rebuilds the HUD right after a mouse / key event (MacOverlay._place_hud)
        self.glass = False
        self._tracking = None
        return self

    def isFlipped(self):
        return True

    def acceptsFirstMouse_(self, ev):
        return True

    def acceptsFirstResponder(self):
        return True

    def update_images(self, worker):
        for k, png in worker.images.items():
            if self._img_src.get(k) is not png:
                self._img_src[k] = png
                self.images[k] = NSImage.alloc().initWithData_(NSData.dataWithBytes_length_(png, len(png)))

    @objc.python_method
    def _hud_point(self, ev):
        p = self.convertPoint_fromView_(ev.locationInWindow(), None)
        return self.origin[0] + p.x, self.origin[1] + p.y

    @objc.python_method
    def _after(self):
        if self.redraw is not None:
            self.redraw()
        self.setNeedsDisplay_(True)

    @objc.python_method
    def _send(self, fn, ev, *args):
        try:
            if self.hud is not None:
                x, y = self._hud_point(ev)
                getattr(self.hud, fn)(x, y, *args)
                self._after()
        except Exception:  # noqa: BLE001
            traceback.print_exc()

    def mouseDown_(self, ev):
        self._send("press", ev)

    def mouseDragged_(self, ev):
        self._send("drag", ev)

    def mouseUp_(self, ev):
        self._send("release", ev)
        self._cursor(ev)

    def updateTrackingAreas(self):
        objc.super(HudView, self).updateTrackingAreas()
        if self._tracking is not None:
            self.removeTrackingArea_(self._tracking)
        # mouse moves while the app isn't active: for the resize pointer on the minimap's edges
        self._tracking = NSTrackingArea.alloc().initWithRect_options_owner_userInfo_(
            self.bounds(), 0x02 | 0x80 | 0x200 | 0x01, self, None)   # MouseMoved | ActiveAlways | InVisibleRect | EnteredAndExited
        self.addTrackingArea_(self._tracking)

    @objc.python_method
    def _cursor(self, ev):
        try:
            x, y = self._hud_point(ev)
            c = self.hud.cursor(x, y) if self.hud is not None else None
        except Exception:  # noqa: BLE001
            c = None
        if c == "h":
            NSCursor.resizeLeftRightCursor().set()
        elif c == "v":
            NSCursor.resizeUpDownCursor().set()
        elif c in ("d1", "d2"):
            try:
                pos = 12 if c == "d1" else 9       # NSCursorFrameResizePosition bottomRight / topRight
                NSCursor.frameResizeCursorFromPosition_inDirections_(pos, 3).set()
            except Exception:  # noqa: BLE001
                NSCursor.crosshairCursor().set()
        else:
            NSCursor.arrowCursor().set()

    def mouseMoved_(self, ev):
        self._cursor(ev)

    def mouseExited_(self, ev):
        NSCursor.arrowCursor().set()

    def keyDown_(self, ev):
        try:
            name = KEYNAMES.get(int(ev.keyCode()), "")
            if self.hud is not None and self.hud.key(name, "" if name else (ev.characters() or "")):
                self._after()
                return
        except Exception:  # noqa: BLE001
            traceback.print_exc()
        objc.super(HudView, self).keyDown_(ev)

    def scrollWheel_(self, ev):
        # a wheel notch is ~1 line; a trackpad gives precise pixel deltas (scale them down to notches)
        dy = ev.scrollingDeltaY() / 30.0 if ev.hasPreciseScrollingDeltas() else ev.deltaY()
        if dy:
            self._send("scroll", ev, float(dy))

    def magnifyWithEvent_(self, ev):                    # trackpad pinch
        self._send("zoom_big", ev, 1.0 + float(ev.magnification()))

    def drawRect_(self, rect):
        NSColor.clearColor().set()
        NSBezierPath.fillRect_(rect)
        t = NSAffineTransform.transform()
        t.translateXBy_yBy_(-self.origin[0], -self.origin[1])
        NSGraphicsContext.saveGraphicsState()
        t.concat()
        try:
            paint_cmds(self.cmds, self.images, glass=self.glass)
        except Exception:  # noqa: BLE001
            traceback.print_exc()
        NSGraphicsContext.restoreGraphicsState()


class OverlayView(NSView):
    def initWithFrame_(self, frame):
        self = objc.super(OverlayView, self).initWithFrame_(frame)
        if self is None:
            return None
        self.state = None
        self.message = ""
        self.show_arrows = True
        self.fade = 0.0
        self.autopilot_status = ""
        self.debug_text = ""
        self.worker = None
        return self

    def isFlipped(self):
        return True

    def drawRect_(self, rect):
        NSColor.clearColor().set()
        NSBezierPath.fillRect_(rect)
        W = self.frame().size.width
        H = self.frame().size.height
        st = self.state
        self.fade = min(1.0, self.fade + 0.12) if st is not None and st.get("shapes") else 0.0
        if st is not None and self.show_arrows:
            for sh in st["shapes"]:
                p = sh["poly"]
                if not np.all(np.isfinite(p)):
                    continue
                path = NSBezierPath.bezierPath()
                path.moveToPoint_(NSMakePoint(*p[0]))
                for q in p[1:]:
                    path.lineToPoint_(NSMakePoint(*q))
                path.closePath()
                r_, g_, b_, a_ = sh["fill"]
                ns_color((r_, g_, b_, a_ * self.fade)).set()
                path.fill()
                if "stroke" in sh:
                    ns_color(sh["stroke"]).set()
                    path.setLineWidth_(1.5)
                    path.stroke()
            pin = st.get("pin")
            if pin is not None:
                (tx, ty), (bx, by) = pin["top"], pin["base"]
                ln = NSBezierPath.bezierPath(); ln.moveToPoint_(NSMakePoint(bx, by)); ln.lineToPoint_(NSMakePoint(tx, ty))
                ns_color((1.0, 0.78, 0.15, 0.9)).set(); ln.setLineWidth_(3); ln.stroke()
                NSBezierPath.bezierPathWithOvalInRect_(NSMakeRect(tx - 11, ty - 11, 22, 22)).fill()
        self.draw_hud(W, H, st)

    def draw_hud(self, W, H, st):
        lines = self.worker.hud_lines(st, self.autopilot_status, self.debug_text)
        if not lines:
            return
        sizes = [text_size(t, s, b) for t, s, b, _ in lines]
        w = max(s.width for s in sizes) + 34
        h = sum(s.height for s in sizes) + 20
        x0, y0 = (W - w) / 2, 70  # under Roblox's top bar
        ns_color((0.04, 0.06, 0.08, 0.86)).set()
        NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(NSMakeRect(x0, y0, w, h), 10, 10).fill()
        ns_color((1, 1, 1, 0.18)).set()
        border = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(NSMakeRect(x0, y0, w, h), 10, 10)
        border.setLineWidth_(1.0)
        border.stroke()
        y = y0 + 10
        for (t, s, b, c), sz in zip(lines, sizes):
            draw_text(t, (W - sz.width) / 2, y, s, c, b)
            y += sz.height


# --------------------------------------------------------------------------------------------- overlay
KEYCODES = {100: "f8", 53: "esc", 13: "w", 0: "a", 1: "s", 2: "d", 49: "space", 123: "left", 124: "right",
            125: "down", 126: "up"}


class MacOverlay:
    """The arrows window and the HUD panel over the Roblox window. Same interface as qt_overlay.QtOverlay."""

    def __init__(self, worker, hud):
        self.worker, self.hud = worker, hud
        behaviour = (NSWindowCollectionBehaviorCanJoinAllSpaces | NSWindowCollectionBehaviorFullScreenAuxiliary
                     | NSWindowCollectionBehaviorStationary)
        self.win = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(0, 0, 400, 300), NSWindowStyleMaskBorderless, NSBackingStoreBuffered, False)
        self.win.setOpaque_(False)
        self.win.setBackgroundColor_(NSColor.clearColor())
        self.win.setHasShadow_(False)
        self.win.setIgnoresMouseEvents_(True)
        self.win.setLevel_(NSFloatingWindowLevel)
        self.win.setCollectionBehavior_(behaviour)
        self.win.setReleasedWhenClosed_(False)
        self.view = OverlayView.alloc().initWithFrame_(NSMakeRect(0, 0, 400, 300))
        self.view.worker = worker
        self.win.setContentView_(self.view)
        # the HUD: a non-activating panel, so clicking the minimap / map never takes focus from Roblox
        self.panel = HudPanel.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(0, 0, 300, 200), NSWindowStyleMaskBorderless | NSWindowStyleMaskNonactivatingPanel,
            NSBackingStoreBuffered, False)
        self.panel.setOpaque_(False)
        self.panel.setBackgroundColor_(NSColor.clearColor())
        self.panel.setHasShadow_(False)
        self.panel.setIgnoresMouseEvents_(False)
        self.panel.setHidesOnDeactivate_(False)
        self.panel.setBecomesKeyOnlyIfNeeded_(True)
        self.panel.setFloatingPanel_(True)
        self.panel.setLevel_(NSFloatingWindowLevel + 1)
        self.panel.setCollectionBehavior_(behaviour)
        self.panel.setReleasedWhenClosed_(False)
        # the panel's content: Liquid Glass panels (when that theme is on) under the view that draws the HUD
        self.container = NSView.alloc().initWithFrame_(NSMakeRect(0, 0, 300, 200))
        self.hudview = HudView.alloc().initWithFrame_(NSMakeRect(0, 0, 300, 200))
        self.hudview.hud = hud
        self.hudview.redraw = self._redraw
        self.container.addSubview_(self.hudview)
        self.panel.setContentView_(self.container)
        self.panel.hud = hud
        self._glass_views = []
        self._last = None
        hud.on_focus = self._focus
        self._keys, self._lock = [], threading.Lock()
        self.monitor = NSEvent.addGlobalMonitorForEventsMatchingMask_handler_(NSEventMaskKeyDown, self._key)

    @property
    def show_arrows(self):
        return self.view.show_arrows

    @show_arrows.setter
    def show_arrows(self, on):
        self.view.show_arrows = bool(on)

    def _key(self, ev):
        try:
            if backend.is_own_event(ev.CGEvent()):
                return
            name = KEYCODES.get(int(ev.keyCode()))
            if name and not ev.isARepeat():
                with self._lock:
                    self._keys.append(name)
        except Exception:  # noqa: BLE001
            traceback.print_exc()

    def take_keys(self):
        """Key presses seen since the last call (F8, Esc, driving keys), oldest first."""
        with self._lock:
            k, self._keys = self._keys, []
        return k

    def set_sharing(self, visible):
        """Screen sharing / streams see our windows only if the user wants that. (Our own capture reads the Roblox
        window's picture alone, so it never contains them either way.)"""
        t = 1 if visible else 0          # NSWindowSharingReadOnly / NSWindowSharingNone
        self.win.setSharingType_(t)
        self.panel.setSharingType_(t)

    def hide(self):
        self.win.orderOut_(None)
        self.panel.orderOut_(None)

    def show(self, rect, st, autopilot_status, debug_text):
        """rect: the game area (x, y, w, h) in screen points, top-left origin; st: worker state with shapes."""
        x, y, cw, ch = rect
        self.view.debug_text = debug_text
        self.view.autopilot_status = autopilot_status
        primary_h = NSScreen.screens()[0].frame().size.height
        frame = NSMakeRect(x, primary_h - (y + ch), cw, ch)
        if self.win.frame() != frame:
            self.win.setFrame_display_(frame, False)
            self.view.setFrame_(NSMakeRect(0, 0, cw, ch))
        self.view.state = st
        self.view.setNeedsDisplay_(True)
        if not self.win.isVisible():
            self.win.orderFrontRegardless()
        self._last = (x, y, cw, ch, st, primary_h)
        self._place_hud()

    def _redraw(self):
        """Rebuild the HUD now (after a mouse or key event), not at the next tick."""
        if self._last is not None and self.panel.isVisible():
            self._place_hud()

    def _place_hud(self):
        # HUD panel over the HUD's own rect only: the rest of the game keeps getting its clicks
        x, y, cw, ch, st, primary_h = self._last
        region = self.hud.region(cw, ch, st)
        if region is None:
            self.panel.orderOut_(None)
            return
        rx, ry, rw, rh = region
        self.hudview.update_images(self.worker)
        cmds = self.hud.build(cw, ch, st)
        self.hudview.cmds = cmds
        self.hudview.origin = (rx, ry)
        pf = NSMakeRect(x + rx, primary_h - (y + ry + rh), rw, rh)
        if self.panel.frame() != pf:
            self.panel.setFrame_display_(pf, False)
            self.container.setFrame_(NSMakeRect(0, 0, rw, rh))
            self.hudview.setFrame_(NSMakeRect(0, 0, rw, rh))
        self._place_glass([c for c in cmds if c[0] == "glass"], rx, ry, rh)
        self.hudview.setNeedsDisplay_(True)
        if not self.panel.isVisible():
            self.panel.orderFrontRegardless()

    def _place_glass(self, panels, rx, ry, rh):
        """Real Liquid Glass behind the HUD's panels (macOS 26+); else the painter fills them."""
        GlassView = getattr(AppKit, "NSGlassEffectView", None)
        self.hudview.glass = GlassView is not None and bool(panels)
        if GlassView is None:
            return
        while len(self._glass_views) < len(panels):
            g = GlassView.alloc().initWithFrame_(NSMakeRect(0, 0, 10, 10))
            self.container.addSubview_positioned_relativeTo_(g, AppKit.NSWindowBelow, self.hudview)
            self._glass_views.append(g)
        for i, g in enumerate(self._glass_views):
            if i < len(panels):
                _, gx, gy, gw, gh, r, _fill = panels[i]
                f = NSMakeRect(gx - rx, rh - (gy - ry) - gh, gw, gh)        # the container counts y from the bottom
                if g.frame() != f:
                    g.setFrame_(f)
                if abs(g.cornerRadius() - r) > 0.5:
                    g.setCornerRadius_(r)
                g.setHidden_(False)
            elif not g.isHidden():
                g.setHidden_(True)

    def _focus(self, on):
        """The big map's search box wants the keyboard (on), or is done with it: give it back to Roblox."""
        if on:
            self.panel.makeKeyWindow()
            self.panel.makeFirstResponder_(self.hudview)
            return
        try:
            for app in AppKit.NSWorkspace.sharedWorkspace().runningApplications():
                if (app.localizedName() or "").startswith("Roblox") and not app.isTerminated():
                    app.activateWithOptions_(0)
                    break
        except Exception:  # noqa: BLE001
            traceback.print_exc()
