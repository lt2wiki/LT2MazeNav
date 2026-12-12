"""macOS: real Liquid Glass (NSGlassEffectView, macOS 26; NSVisualEffectView before) behind a Qt window, for the
Liquid Glass theme. The window is made translucent when it's created (MainWindow), so this only adds or removes the
glass view under Qt's content."""
import sys


def set_glass(widget, on):
    if sys.platform != "darwin":
        return False
    try:
        import AppKit
        import objc
        win = objc.objc_object(c_void_p=int(widget.winId())).window()
        if win is None:
            return False
        fx = getattr(widget, "_glass_view", None)
        if on and fx is None:
            win.setOpaque_(False)
            win.setBackgroundColor_(AppKit.NSColor.clearColor())
            cv = win.contentView()
            frame = cv.superview()
            Glass = getattr(AppKit, "NSGlassEffectView", None)
            if Glass is not None:
                fx = Glass.alloc().initWithFrame_(frame.bounds())
            else:
                fx = AppKit.NSVisualEffectView.alloc().initWithFrame_(frame.bounds())
                fx.setMaterial_(AppKit.NSVisualEffectMaterialUnderWindowBackground)
                fx.setBlendingMode_(AppKit.NSVisualEffectBlendingModeBehindWindow)
                fx.setState_(AppKit.NSVisualEffectStateActive)
            fx.setAutoresizingMask_(AppKit.NSViewWidthSizable | AppKit.NSViewHeightSizable)
            frame.addSubview_positioned_relativeTo_(fx, AppKit.NSWindowBelow, cv)
            win.setTitlebarAppearsTransparent_(True)
            widget._glass_view = fx
        elif not on and fx is not None:
            fx.removeFromSuperview()
            win.setTitlebarAppearsTransparent_(False)
            widget._glass_view = None
        win.invalidateShadow()
        return True
    except Exception:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        return False
