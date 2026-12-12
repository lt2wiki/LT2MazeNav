"""Settings: the theme (the app and the overlays over Roblox), updates (check at launch / now, install the new
version), the logs folder, and the licences and credits. Always the last tab."""
import sys
import threading
import traceback

from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QCheckBox, QComboBox, QProgressBar, QPushButton, QTextBrowser

from lt2nav.hudtheme import NAMES as THEME_NAMES
from lt2nav.paths import LOGS

from .. import NAME, updater
from ..feature import Feature
from ..ui import Page, T, centered, label, on_theme, section

LAUNCH_CHECK_DELAY = 4000      # ms after launch: let the app settle first


class _Bridge(QObject):
    """Worker threads -> UI thread."""
    found = Signal(object, str)          # Release or None, error text
    progress = Signal(int, int)
    staged = Signal(object, str)         # unpacked path or None, error text


class SettingsFeature(Feature):
    id = "settings"
    title = "Settings"
    icon = "settings"

    def __init__(self, ctx):
        super().__init__(ctx)
        self.release = None
        self.busy = False
        self.cancelled = False
        self.br = _Bridge()
        self.br.found.connect(self._found)
        self.br.progress.connect(self._progress)
        self.br.staged.connect(self._staged)

    # ------------------------------------------------------------------------------------------------ page
    def page(self):
        s = self.ctx.settings
        look, lk = section("Appearance")
        self.theme = QComboBox()
        self.theme.setMinimumWidth(220)
        for key in ("day", "night", "map") + (("glass",) if sys.platform == "darwin" else ()):
            self.theme.addItem(THEME_NAMES[key], key)
        i = self.theme.findData(s["theme"])
        self.theme.setCurrentIndex(max(0, i))
        self.theme.setToolTip("The app and the GPS over Roblox (map, minimap, directions) change together")
        self.theme.currentIndexChanged.connect(lambda _i: self.ctx.set_theme and
                                               self.ctx.set_theme(self.theme.currentData()))
        lk.addLayout(centered(self.theme))

        upd, up = section("Updates")
        self.l_ver = label(f"You have version {self.ctx.version}" if self.ctx.version != "dev"
                           else "Running from source: update with git pull", center=True)
        up.addWidget(self.l_ver)
        self.c_launch = QCheckBox("Check when the app starts")
        self.c_launch.setChecked(bool(s["check_updates"]))
        self.c_launch.toggled.connect(lambda on: s.__setitem__("check_updates", bool(on)))
        self.b_check = QPushButton("Check now")
        self.b_check.clicked.connect(lambda: self.check(manual=True))
        up.addLayout(centered(self.c_launch))
        up.addLayout(centered(self.b_check))
        self.l_state = label("", "dim", center=True)
        up.addWidget(self.l_state)
        # a new version: a panel of its own, shown when there is one
        self.new_panel, nb = section("", glass=True)
        self.l_new = label("", "good", center=True)
        self.notes = QTextBrowser()
        self.notes.setOpenExternalLinks(True)
        self.notes.setMinimumHeight(170)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.hide()
        self.b_install = QPushButton("Update and restart")
        self.b_install.setObjectName("primary")
        self.b_install.clicked.connect(self.install)
        self.b_skip = QPushButton("Skip this version")
        self.b_skip.clicked.connect(self.skip)
        self.b_page = QPushButton("Release page")
        self.b_page.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(self.release.page if self.release
                                                                          else updater.RELEASES_PAGE)))
        for w in (self.l_new, self.notes, self.bar):
            nb.addWidget(w)
        nb.addLayout(centered(self.b_install))
        nb.addLayout(centered(self.b_skip, self.b_page))
        up.addWidget(self.new_panel)
        self._show_new(False)

        about, ab = section("About")
        b_logs = QPushButton("Logs folder")
        b_logs.clicked.connect(lambda: (LOGS.mkdir(parents=True, exist_ok=True),
                                        QDesktopServices.openUrl(QUrl.fromLocalFile(str(LOGS)))))
        b_quit = QPushButton(f"Quit {NAME}")
        b_quit.clicked.connect(lambda: self.ctx.quit())
        txt = label("", "dim", center=True)
        txt.setTextFormat(Qt.RichText)
        txt.setOpenExternalLinks(True)
        txt.setTextInteractionFlags(Qt.TextBrowserInteraction)
        def about_text():
            a = f'style="color: {T["link"]}"'
            txt.setText(f'Open source (MIT) on <a {a} href="https://github.com/{updater.REPO}">GitHub</a>.<br>'
                        f'Map and places from the <a {a} href="https://lumber-tycoon-2.fandom.com/wiki/Map:Lumberland">'
                        'Lumber Tycoon 2 Wiki</a> (CC BY-SA 3.0).<br>'
                        'The app only looks at the picture of the Roblox window: it never reads or changes the game. '
                        'Not made by or affiliated with Roblox or Defaultio.')
        about_text()
        on_theme(about_text)
        ab.addWidget(txt)
        ab.addSpacing(4)
        if sys.platform != "darwin":                   # closing the window quits there
            b_quit.hide()
        ab.addLayout(centered(b_logs, b_quit))

        self._page = Page([look, upd], [about])
        if s["check_updates"] and self.ctx.version != "dev":
            QTimer.singleShot(LAUNCH_CHECK_DELAY, lambda: self.check(manual=False))
        return self._page

    def _show_new(self, on):
        self.new_panel.setVisible(on)

    # ------------------------------------------------------------------------------------------------ updates
    def check(self, manual):
        if self.busy:
            return
        if self.ctx.version == "dev":
            self.l_state.setText("Running from source: update with git pull.")
            return
        self.busy = True
        self.b_check.setEnabled(False)
        self.l_state.setText("Checking…")

        def run():
            try:
                r = updater.check(self.ctx.version)
                self.br.found.emit((r, manual), "")
            except updater.UpdateError as e:
                self.br.found.emit((None, manual), str(e))
            except Exception as e:  # noqa: BLE001
                traceback.print_exc()
                self.br.found.emit((None, manual), f"Update check failed ({e})")
        threading.Thread(target=run, daemon=True).start()

    def _found(self, res, err):
        r, manual = res
        self.busy = False
        self.b_check.setEnabled(True)
        if err:
            self.l_state.setText(err)
            return
        if r is None:
            self.l_state.setText("You have the latest version.")
            self._show_new(False)
            self.ctx.set_badge(self.id, False)
            return
        if not manual and r.version == self.ctx.settings["skip_version"]:
            self.l_state.setText(f"Version {r.version} is out (skipped). Check now to see it again.")
            return
        self.release = r
        self.l_state.setText("")
        self.l_new.setText(f"Version {r.version} is out")
        self.notes.setMarkdown(r.notes or "")
        self.b_install.setEnabled(updater.install_target() is not None)
        self._show_new(True)
        self.ctx.set_badge(self.id, True)
        if not manual:
            self.ctx.notify(NAME, f"Version {r.version} is available: Settings > Update and restart.")

    def skip(self):
        if self.release is not None:
            self.ctx.settings["skip_version"] = self.release.version
        self._show_new(False)
        self.ctx.set_badge(self.id, False)
        self.l_state.setText("Skipped. Check now to see it again.")

    def install(self):
        r = self.release
        target = updater.install_target()
        if r is None or target is None or self.busy:
            return
        self.busy = True
        self.cancelled = False
        for b in (self.b_install, self.b_skip, self.b_check):
            b.setEnabled(False)
        self.bar.setRange(0, 0)
        self.bar.show()
        self.l_state.setText(f"Downloading {r.asset_name}…")

        def run():
            try:
                new = updater.stage(r, target, progress=lambda d, t: self.br.progress.emit(d, t),
                                    cancel=lambda: self.cancelled)
                self.br.staged.emit((new, target), "")
            except updater.UpdateError as e:
                self.br.staged.emit(None, str(e))
            except Exception as e:  # noqa: BLE001
                traceback.print_exc()
                self.br.staged.emit(None, f"The update failed ({e})")
        threading.Thread(target=run, daemon=True).start()

    def _progress(self, done, total):
        if total > 0:
            self.bar.setRange(0, 1000)
            self.bar.setValue(int(1000 * done / total))
            self.l_state.setText(f"Downloading… {done / 1e6:.0f} of {total / 1e6:.0f} MB")

    def _staged(self, res, err):
        self.busy = False
        if err or res is None:
            self.bar.hide()
            self.l_state.setText(err or "The update failed.")
            for b in (self.b_install, self.b_skip, self.b_check):
                b.setEnabled(True)
            return
        new, target = res
        self.l_state.setText("Restarting…")
        try:
            updater.restart_into(new, target)
        except OSError as e:
            self.l_state.setText(f"Couldn't start the update ({e})")
            return
        QTimer.singleShot(300, self.ctx.quit)

    def stop(self):
        self.cancelled = True
