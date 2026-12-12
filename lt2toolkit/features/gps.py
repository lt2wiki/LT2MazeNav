"""GPS: AR arrows, minimap and turn-by-turn over the Roblox window, routes across Lumberland and through the Tropics
cave maze, and the autopilot (lt2nav/). This tab is its control panel: on / off, where you are and where you're going,
the autopilot, and the display options. Destinations are picked on the big map over Roblox (search box or click)."""
import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QAbstractSpinBox, QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from lt2nav.controller import DEFAULTS, NavController
from lt2nav.hud import OPACITIES

from ..feature import Feature
from ..ui import Page, Switch, centered, label, section

ZOOM_NAMES = (("close", "Close"), ("normal", "Normal"), ("far", "Far (Roblox's default)"))


class GPS(Feature):
    id = "gps"
    title = "GPS"
    icon = "pin"
    defaults = DEFAULTS

    def __init__(self, ctx):
        super().__init__(ctx)
        a = ctx.args
        self.nav = NavController(ctx.settings, door=getattr(a, "door", None), fps=getattr(a, "fps", 15.0),
                                 debug=getattr(a, "debug", False), dest=getattr(a, "dest", None))
        self.nav.listeners.append(self.refresh)
        self._ui = None
        self._n = 0

    # ------------------------------------------------------------------------------------------------ page
    def page(self):
        s = self.ctx.settings
        # on / off, where you are and where you're going, and the main controls: the one panel on the page
        now, st = section("", glass=True)
        top = QHBoxLayout()
        title = QLabel("GPS")
        title.setObjectName("big")
        self.sw = Switch(self.nav.enabled, "GPS on or off")
        self.sw.toggled.connect(self.nav.set_enabled)
        top.addStretch(1)
        top.addWidget(title)
        top.addSpacing(12)
        top.addWidget(self.sw)
        top.addStretch(1)
        st.addLayout(top)
        self.l_off = label("Off: nothing over Roblox, and the screen isn't read", "dim", center=True)
        st.addWidget(self.l_off)
        self.live = QWidget()
        self.live.setObjectName("transparent")
        ll = QVBoxLayout(self.live)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(8)
        self.l_dest = label("", center=True)
        f = self.l_dest.font()
        f.setPixelSize(17)
        f.setBold(True)
        self.l_dest.setFont(f)
        self.l_next = label("", center=True)
        self.l_msg = label("", "warn", center=True)
        self.l_ap = label("", "good", center=True)
        self.l_pos = label("", "dim", center=True)
        for w in (self.l_dest, self.l_next, self.l_msg, self.l_ap, self.l_pos):
            ll.addWidget(w)
        ll.addSpacing(4)
        self.b_map = QPushButton("Open map")
        self.b_map.setToolTip("The big map over Roblox: search for a place, click a spot for a waypoint")
        self.b_map.clicked.connect(self.nav.open_map)
        self.b_ap = QPushButton("Autopilot (F8)")
        self.b_ap.setCheckable(True)
        self.b_ap.setToolTip("Drives along the route. Press F8, or W A S D yourself, to take over. "
                             "Tested in the maze only so far.")
        self.b_ap.clicked.connect(lambda _=False: self.nav.toggle_autopilot())
        self.b_clear = QPushButton("Clear waypoint")
        self.b_clear.clicked.connect(self.nav.clear_waypoint)
        ll.addLayout(centered(self.b_map, self.b_ap, self.b_clear))
        st.addWidget(self.live)

        # display
        self.disp, outer = section("Display")
        block = QWidget()                     # the options as one block, centred under the heading
        block.setObjectName("transparent")
        dsl = QVBoxLayout(block)
        dsl.setContentsMargins(0, 0, 0, 0)
        dsl.setSpacing(10)
        self.checks = {}
        for key, text in (("show_arrows", "Arrows on the road"), ("show_minimap", "Minimap"),
                          ("show_directions", "Turn-by-turn directions"),
                          ("auto_stats_panel", "Open Roblox's debug stats by itself"),
                          ("stream_visible", "Show in screen sharing and streams")):
            c = QCheckBox(text)
            c.setChecked(bool(s[key]))
            c.toggled.connect(lambda on, key=key: self.nav.set_option(key, bool(on)))
            dsl.addWidget(c)
            self.checks[key] = c
        self.checks["auto_stats_panel"].setToolTip("The GPS reads your exact position from Roblox's debug stats "
                                                   "(Shift+F3, then Shift+1 to the coordinates page)")
        self.checks["stream_visible"].setToolTip("Discord, OBS and other capture see the GPS over Roblox")
        if sys.platform.startswith("linux"):
            c = self.checks.pop("stream_visible")
            c.setChecked(True)
            c.setEnabled(False)
            c.setText("Show in screen sharing and streams (always, on Linux)")
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(10)
        form.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)
        self.combos = {}
        for key, text, choices, conv in (
                ("hud_opacity", "Map opacity", list(OPACITIES), float),
                ("camera_zoom", "Camera distance", list(ZOOM_NAMES), str)):
            cb = QComboBox()
            cb.setMinimumWidth(200)
            for val, name in choices:
                cb.addItem(name, val)
            cb.currentIndexChanged.connect(lambda _i, key=key, cb=cb, conv=conv:
                                           self.nav.set_option(key, conv(cb.currentData())))
            form.addRow(QLabel(text), cb)
            self.combos[key] = cb
        if sys.platform == "darwin":          # (mouse drags are followed on macOS only so far)
            sb = self.sens = QDoubleSpinBox()
            sb.setRange(0.1, 10.0)
            sb.setSingleStep(0.05)
            sb.setDecimals(2)
            sb.setMinimumWidth(200)
            sb.setButtonSymbols(QAbstractSpinBox.NoButtons)
            sb.setValue(float(s["camera_sensitivity"]))
            sb.setToolTip("The same number as Camera Sensitivity in Roblox's settings, so the arrows turn with "
                          "the camera when you drag it with the right mouse button. If they turn too little, "
                          "raise it; too much, lower it.")
            sb.valueChanged.connect(lambda v: self.nav.set_option("camera_sensitivity", float(v)))
            form.addRow(QLabel("Camera sensitivity"), sb)
        self.combos["camera_zoom"].setToolTip("How far you've scrolled Roblox's camera out: the arrows need it "
                                              "to sit on the road")
        dsl.addSpacing(6)
        dsl.addLayout(form)
        outer.addLayout(centered(block))
        tip = label("Drag the minimap to any corner, or its inner edges to resize it.", "dim", center=True)
        outer.addWidget(tip)

        self._ui = Page([now], [self.disp])
        self.refresh()
        return self._ui

    # ------------------------------------------------------------------------------------------------ live
    def refresh(self):
        if self._ui is None:
            return
        nav, s = self.nav, self.ctx.settings
        on = nav.enabled
        if self.sw.isChecked() != on:
            self.sw.blockSignals(True)
            self.sw.setChecked(on)
            self.sw.blockSignals(False)
        self.sw.update()
        if self.l_off.isVisibleTo(self._ui) == on:
            self.l_off.setVisible(not on)
            self.live.setVisible(on)
        self.disp.setEnabled(on)
        if not on:
            return
        info = nav.status()
        dest = info["dest"]
        rem = info["remaining"]
        self._set(self.l_dest, f"{dest}  ·  {rem:.0f} studs" if rem is not None else dest)
        self._set(self.l_next, info["next"] or "")
        self._set(self.l_msg, info["message"] or info["status"] or "")
        p = info["position"]
        self._set(self.l_pos, f"Position {p[0]:.0f}, {p[1]:.0f}, {p[2]:.0f}" if p is not None
                  else "Open Roblox's debug stats (Shift+F3) for your position")
        self._set(self.l_ap, info["autopilot"])
        self.b_clear.setVisible(nav.has_waypoint())
        if self.b_ap.isChecked() != nav.autopilot.enabled:
            self.b_ap.setChecked(nav.autopilot.enabled)
        for key, c in self.checks.items():
            if c.isChecked() != bool(s[key]):
                c.blockSignals(True)
                c.setChecked(bool(s[key]))
                c.blockSignals(False)
        for key, cb in self.combos.items():
            v = s[key]
            i = next((i for i in range(cb.count()) if (abs(cb.itemData(i) - v) < 0.01 if isinstance(v, float)
                                                       else cb.itemData(i) == v)), -1)
            if i >= 0 and cb.currentIndex() != i:
                cb.blockSignals(True)
                cb.setCurrentIndex(i)
                cb.blockSignals(False)

    @staticmethod
    def _set(lb, text):
        """Change a label only when its text changes (each change lays the page out again)."""
        if lb.text() != text:
            lb.setText(text)
        if lb.isVisibleTo(lb.parentWidget()) != bool(text):
            lb.setVisible(bool(text))

    # ------------------------------------------------------------------------------------------------ app hooks
    def start(self):
        self.nav.start()

    def tick(self):
        self.nav.tick()
        self._n += 1
        if self._n % 8 == 0 and self._ui is not None and self._ui.isVisible():     # ~4 Hz while the tab shows
            self.refresh()

    def stop(self):
        self.nav.stop()

    def dock_actions(self, menu):
        from PySide6.QtGui import QAction
        b = QAction("GPS", menu, checkable=True)
        b.setChecked(self.nav.enabled)
        b.triggered.connect(lambda on: (self.nav.set_enabled(on), self.refresh()))
        menu.addAction(b)
        a = QAction("GPS: Autopilot (F8)", menu, checkable=True)
        a.setChecked(self.nav.autopilot.enabled)
        a.triggered.connect(lambda _=False: self.nav.toggle_autopilot())
        menu.addAction(a)
