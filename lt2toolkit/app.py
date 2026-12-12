"""LT2 Toolkit: the main window (a tab per feature) and the 30 Hz tick features use.

  python -m lt2toolkit [--dest KEY] [--door N] [--fps 15] [--debug] [--hidden]

A normal desktop app: a Dock icon on macOS, a taskbar button on Windows and Linux, no menu-bar / tray icon. macOS:
closing the window keeps the app (and its overlays over Roblox) running, like any Mac app; the Dock icon brings it
back, and its menu has the GPS switches; Cmd-Q quits. Windows / Linux: closing the window quits; minimise it to keep
the GPS running.
"""
import argparse
import os
import sys
import traceback

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QApplication, QMainWindow, QMenu, QMessageBox, QVBoxLayout

from . import NAME, icons
from .feature import Context
from .features import FEATURES
from .settings import Settings
from .tabs import TabView
from .ui import Backdrop, T, apply_theme
from .version import VERSION

def parse_args(argv=None):
    from lt2nav.world import DESTINATIONS
    ap = argparse.ArgumentParser(prog="lt2toolkit")
    ap.add_argument("--dest", default=None, choices=list(DESTINATIONS), help="GPS destination (default: the last one)")
    ap.add_argument("--door", type=int, default=None, help="override today's maze door slot (0-7)")
    ap.add_argument("--fps", type=float, default=15.0, help="max capture rate")
    ap.add_argument("--debug", action="store_true", help="show update rate / tracker info in the HUD")
    ap.add_argument("--hidden", action="store_true", help="start with the window minimised (hidden on macOS)")
    args = ap.parse_args(argv)
    args.debug = args.debug or os.environ.get("LT2_DEBUG") == "1"     # (the dev launcher app can't pass arguments)
    return args




class MainWindow(QMainWindow):
    def __init__(self, app):
        super().__init__()
        self.app = app
        if sys.platform == "darwin":
            self.setAttribute(Qt.WA_TranslucentBackground)       # so the Liquid Glass theme can show through
        self.setWindowTitle(NAME)
        self.setWindowIcon(icons.app_icon())
        back = Backdrop()
        self.tabs = TabView()
        lay = QVBoxLayout(back)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.tabs)
        self.setCentralWidget(back)
        self.resize(860, 660)
        self.setMinimumSize(380, 440)

    def closeEvent(self, ev):
        if sys.platform != "darwin":         # Windows / Linux: closing the window quits
            ev.accept()
            self.app.quit()
            return
        # macOS: the app stays open in the Dock (and the GPS over Roblox); hiding the app too means a click on the
        # Dock icon reactivates it, which brings the window back
        ev.ignore()
        self.hide()
        try:
            from AppKit import NSApp
            NSApp.hide_(None)
        except Exception:  # noqa: BLE001
            pass


class App:
    def __init__(self, qapp, args, settings=None):
        self.qapp, self.args = qapp, args
        self.settings = settings or Settings()
        self.win = MainWindow(self)
        ctx = Context(self.settings, VERSION, self.notify, self.show_tab, self.win.tabs.set_badge, self.quit, args,
                      set_theme=self.set_theme)
        self.features = [cls(ctx) for cls in FEATURES]
        for f in self.features:
            self.win.tabs.add(f.id, f.title, f.icon, f.page())
        last = self.settings["tab"]
        if last in self.win.tabs.buttons:
            self.win.tabs.show_tab(last)
        self.win.tabs.changed.connect(lambda fid: self.settings.__setitem__("tab", fid))
        self.menu = None
        if sys.platform == "darwin":         # the Dock icon's menu: the features' quick switches
            self.menu = QMenu()
            self.menu.aboutToShow.connect(self.build_dock_menu)
            self.build_dock_menu()
            self.menu.setAsDockMenu()
        for f in self.features:
            try:
                f.start()
            except Exception:  # noqa: BLE001
                traceback.print_exc()
        self.timer = QTimer()
        self.timer.timeout.connect(self.tick)
        self.timer.start(33)
        self._t_tick = None
        self._stalls = None
        if args.debug:                       # log the UI thread's stalls (logs/ui_stalls.txt)
            from lt2nav.paths import LOGS
            LOGS.mkdir(parents=True, exist_ok=True)
            self._stalls = open(LOGS / "ui_stalls.txt", "a", buffering=1)
        qapp.applicationStateChanged.connect(self._app_state)
        try:                                 # Liquid Glass follows the system's light / dark appearance
            qapp.styleHints().colorSchemeChanged.connect(lambda _s: self.set_theme(self.settings["theme"]))
        except AttributeError:
            pass
        if args.hidden:
            if sys.platform != "darwin":
                self.win.showMinimized()     # in the taskbar
        else:
            self.show_window()
            cur = self.win.tabs.buttons.get(self.win.tabs.current())
            if cur is not None:
                cur.setFocus()          # not a control lower down the page

    def build_dock_menu(self):
        m = self.menu
        m.clear()
        for f in self.features:
            try:
                f.dock_actions(m)
            except Exception:  # noqa: BLE001
                traceback.print_exc()

    def _app_state(self, state):
        # macOS: clicking the Dock icon (or Cmd-Tab) to the app brings the window back
        if sys.platform == "darwin" and state == Qt.ApplicationActive and not self.win.isVisible():
            self.show_window()

    def tick(self):
        if self._stalls is not None:
            import time
            now = time.perf_counter()
            if self._t_tick is not None and now - self._t_tick > 0.1:
                self._stalls.write(f"{time.strftime('%H:%M:%S')} UI thread stalled {(now - self._t_tick) * 1e3:.0f} ms"
                                   f" (window {'open' if self.win.isVisible() else 'closed'})\n")
            self._t_tick = now
        for f in self.features:
            try:
                f.tick()
            except Exception:  # noqa: BLE001
                traceback.print_exc()

    def show_window(self):
        if self.win.isMinimized():
            self.win.showNormal()
        self.win.show()
        self.win.raise_()
        self.win.activateWindow()
        self._glass()

    def set_theme(self, name):
        """Restyle the window and (through the shared setting) the overlays over Roblox."""
        if self.settings["theme"] != name:
            self.settings["theme"] = name
        apply_theme(self.qapp, name)
        self._glass()

    def _glass(self):
        if sys.platform == "darwin" and self.win.isVisible():
            from .macglass import set_glass
            set_glass(self.win, bool(T.get("glass")))

    def show_tab(self, fid):
        self.win.tabs.show_tab(fid)
        self.show_window()

    def notify(self, title, text):
        """Something to look at (an update): bounce the Dock icon / flash the taskbar button."""
        QApplication.alert(self.win, 0)

    def quit(self, code=0):
        """Stop every feature, then leave without the interpreter's teardown (worker threads are still running;
        lt2nav.worker.shutdown_and_exit explains)."""
        for f in self.features:
            try:
                f.stop()
            except Exception:  # noqa: BLE001
                traceback.print_exc()
        from lt2nav.worker import shutdown_and_exit
        shutdown_and_exit(None, code)


def _mac_app_identity(after=False):
    """macOS: always a regular app with a Dock icon, named LT2 Toolkit in the menu bar, whatever started it (a source
    run is "Python"; an old launcher may ask to be menu-bar only)."""
    try:
        from AppKit import NSApplication, NSBundle
        if not after:
            info = NSBundle.mainBundle().infoDictionary()
            if info is not None:
                info["CFBundleName"] = NAME       # read when the menu bar is built
            return
        NSApplication.sharedApplication().setActivationPolicy_(0)     # NSApplicationActivationPolicyRegular
    except Exception:  # noqa: BLE001
        pass


def main(argv=None):
    args = parse_args(argv)
    # The UI thread waits for Python's lock whenever it runs Python code (resizing, painting); hand it over sooner
    # than the default 5 ms while the GPS works in its threads.
    sys.setswitchinterval(0.002)
    if sys.platform == "darwin":
        _mac_app_identity()
    qapp = QApplication(sys.argv[:1])
    qapp.setQuitOnLastWindowClosed(False)
    qapp.setApplicationName(NAME)
    qapp.setApplicationDisplayName(NAME)
    qapp.setWindowIcon(icons.app_icon())
    settings = Settings()
    apply_theme(qapp, settings.get("theme", "day"))
    from lt2nav.backends import current
    problem = getattr(current(), "session_problem", lambda: None)()
    if problem:
        QMessageBox.critical(None, NAME, problem)
        return 1
    app = App(qapp, args, settings)
    if sys.platform == "darwin":
        _mac_app_identity(after=True)
    qapp.aboutToQuit.connect(app.quit)          # Cmd-Q, logout and other quit paths
    code = qapp.exec()
    app.quit(code)
    return code


if __name__ == "__main__":
    sys.exit(main())
