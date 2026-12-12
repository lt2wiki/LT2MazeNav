"""The look: four themes (Frutiger Aero by day and by night, the GPS's own dark map look, and Liquid Glass on macOS),
Arial throughout, and the few building blocks the pages share: centred section headings, an occasional glass panel,
an on / off switch, and a page that lays its sections out in one column or two."""
import tempfile
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPalette, QPen, QRadialGradient
from PySide6.QtWidgets import (QAbstractButton, QBoxLayout, QFrame, QLabel, QScrollArea, QSizePolicy, QVBoxLayout,
                               QWidget)

from . import icons

FONT = "Arial"

TWO_COLUMNS = 780        # px of page width from which a page goes to two columns ...
ONE_COLUMN = 720         # ... and back to one below this (so it doesn't flip back and forth at one width)


def _gloss(a, b, c, d):
    return ("qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 %s, stop:0.48 %s, stop:0.52 %s, stop:1 %s)" % (a, b, c, d))


def _vgrad(a, b):
    return "qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 %s, stop:1 %s)" % (a, b)


# Each theme's colours. The in-game HUD has the same themes (lt2nav/hudtheme.py), so the map over Roblox matches.
THEMES = {
    "day": dict(
        ink="#173f57", dim="#4a7189", accent="#1f8fd6", heading="#0f4c70", emboss="rgba(255,255,255,200)",
        rule=(31, 143, 214), tip_bg="#f4fbff", tip_edge="#9ccbe6",
        panel="rgba(255,255,255,150)", panel_edge="rgba(255,255,255,230)", panel_radius=18,
        strip=_gloss("rgba(255,255,255,235)", "rgba(255,255,255,150)", "rgba(225,243,255,120)",
                     "rgba(235,248,255,170)"), strip_edge="rgba(255,255,255,240)",
        tab_hover="rgba(255,255,255,140)", tab_hover_edge="rgba(255,255,255,220)",
        on=_gloss("#a9e2ff", "#5cc0f5", "#2b9de4", "#58c1f4"), on_hover=_gloss("#bde9ff", "#71cbf8", "#3aa9ec", "#6ccbf7"),
        on_edge="#2a86c4", on_text="#ffffff",
        btn=_gloss("#ffffff", "#eef8ff", "#d6eefc", "#e9f7ff"), btn_hover=_gloss("#ffffff", "#f6fcff", "#e2f4ff", "#f2fbff"),
        btn_down=_gloss("#d3ebf9", "#c4e3f6", "#b6dbf2", "#cbe7f8"), btn_edge="#91c3e0", btn_edge_hover="#6fb3dc",
        radius=15, off_text="#93adbd", off_bg="rgba(255,255,255,110)", off_edge="#c3dbe9",
        primary=_gloss("#c6f3b1", "#7fd36d", "#49b544", "#7ad66c"),
        primary_hover=_gloss("#d4f7c4", "#8fdc7e", "#56c051", "#8ade7c"), primary_edge="#3a9a3d",
        popup="#f7fcff", popup_edge="#9ccbe6", edit="rgba(255,255,255,230)", edit_focus="#ffffff",
        edit_edge="#9ccbe6", list="rgba(255,255,255,185)", list_edge="rgba(255,255,255,240)",
        item_hover="rgba(120,200,245,60)", warn="#b26a00", good="#237a2c", big="#0f3750",
        scroll="rgba(40,140,200,90)", scroll_hover="rgba(40,140,200,150)",
        bar="rgba(255,255,255,170)", bar_edge="#a9d2ea", bar_fill=_gloss("#c6f3b1", "#7fd36d", "#49b544", "#7ad66c"),
        icon="#2d6f91", icon_on="#ffffff", window="#dff2fd", placeholder="#7d9db0", link="#0f74b8",
        switch_off="#c9dfec", switch_on="#2b9de4", knob="#ffffff",
        back=("#a8dcf8", "#e3f5ff", "#eaf9f0", "#cdeed2"), glow=(255, 255, 255, 190), bubbles=1.0),
    "night": dict(
        ink="#e3f1fc", dim="#9cbad0", accent="#3aa8f0", heading="#eaf6ff", emboss="rgba(0,0,0,140)",
        rule=(90, 180, 245), tip_bg="#10263a", tip_edge="#2f5f85",
        panel="rgba(255,255,255,20)", panel_edge="rgba(140,200,255,70)", panel_radius=18,
        strip=_gloss("rgba(255,255,255,46)", "rgba(255,255,255,22)", "rgba(160,210,255,10)", "rgba(160,210,255,20)"),
        strip_edge="rgba(150,210,255,80)",
        tab_hover="rgba(255,255,255,28)", tab_hover_edge="rgba(150,210,255,70)",
        on=_gloss("#7cc8ff", "#2f95e0", "#1672c0", "#2a8ad6"), on_hover=_gloss("#90d2ff", "#3fa2e8", "#2080c8", "#389ae0"),
        on_edge="#0f5fa0", on_text="#ffffff",
        btn=_gloss("#33536f", "#26445f", "#1b3651", "#21405b"), btn_hover=_gloss("#3c5e7c", "#2e4f6c", "#22405d", "#294a67"),
        btn_down=_gloss("#1a3048", "#172b42", "#14263b", "#182d44"), btn_edge="rgba(130,190,240,110)",
        btn_edge_hover="rgba(150,210,255,170)",
        radius=15, off_text="#5f7d94", off_bg="rgba(255,255,255,10)", off_edge="rgba(255,255,255,30)",
        primary=_gloss("#8fe07a", "#4cbc45", "#2f9a2f", "#46b442"),
        primary_hover=_gloss("#9fe88b", "#5ac653", "#3aa63a", "#53be4f"), primary_edge="#2a7f2c",
        popup="#0f2538", popup_edge="#2f5f85", edit="rgba(0,0,0,70)", edit_focus="rgba(0,0,0,100)",
        edit_edge="rgba(130,190,240,110)", list="rgba(0,0,0,45)", list_edge="rgba(150,210,255,60)",
        item_hover="rgba(90,180,245,45)", warn="#ffb35c", good="#7ee08a", big="#f2f9ff",
        scroll="rgba(120,190,240,90)", scroll_hover="rgba(120,190,240,150)",
        bar="rgba(0,0,0,60)", bar_edge="rgba(130,190,240,90)", bar_fill=_gloss("#8fe07a", "#4cbc45", "#2f9a2f", "#46b442"),
        icon="#9cc6e6", icon_on="#ffffff", window="#0d2236", placeholder="#6f8ea6", link="#6cc4ff",
        switch_off="#2a4560", switch_on="#2f95e0", knob="#eef7ff",
        back=("#0a1828", "#0f2940", "#0d2f36", "#0b2820"), glow=(90, 170, 255, 70), bubbles=0.45),
    "map": dict(
        ink="#ffffff", dim="#b6c0ca", accent="#1a9eff", heading="#ffffff", emboss="",
        rule=(26, 158, 255), tip_bg="#1b1d22", tip_edge="#3a3d45",
        panel="rgba(255,255,255,10)", panel_edge="rgba(255,255,255,30)", panel_radius=14,
        strip="#1b1d22", strip_edge="rgba(255,255,255,30)",
        tab_hover="rgba(255,255,255,16)", tab_hover_edge="rgba(255,255,255,30)",
        on="#1a9eff", on_hover="#38abff", on_edge="#1a9eff", on_text="#ffffff",
        btn="#292b33", btn_hover="#31343d", btn_down="#22242a", btn_edge="rgba(255,255,255,40)",
        btn_edge_hover="rgba(255,255,255,70)",
        radius=10, off_text="#6b7280", off_bg="#1e2026", off_edge="rgba(255,255,255,20)",
        primary="#1a9eff", primary_hover="#38abff", primary_edge="#1a9eff",
        popup="#1b1d22", popup_edge="#3a3d45", edit="#15171b", edit_focus="#101114",
        edit_edge="rgba(255,255,255,40)", list="rgba(255,255,255,6)", list_edge="rgba(255,255,255,24)",
        item_hover="rgba(255,255,255,14)", warn="#ff9c6b", good="#6fdc8c", big="#ffffff",
        scroll="rgba(255,255,255,50)", scroll_hover="rgba(255,255,255,90)",
        bar="#15171b", bar_edge="rgba(255,255,255,40)", bar_fill="#1a9eff",
        icon="#a5afba", icon_on="#ffffff", window="#121417", placeholder="#6b7280", link="#5cb8ff",
        switch_off="#3a3d45", switch_on="#1a9eff", knob="#ffffff",
        back=("#17191d", "#131519", "#111216", "#0e0f12"), glow=None, bubbles=0.0),
    "glass_dark": dict(
        ink="#ffffff", dim="#b9bbc2", accent="#0a84ff", heading="#ffffff", emboss="",
        rule=(255, 255, 255), tip_bg="#2a2a2e", tip_edge="rgba(255,255,255,40)",
        panel="rgba(255,255,255,16)", panel_edge="rgba(255,255,255,45)", panel_radius=20,
        strip="rgba(255,255,255,22)", strip_edge="rgba(255,255,255,55)",
        tab_hover="rgba(255,255,255,28)", tab_hover_edge="rgba(255,255,255,40)",
        on="rgba(255,255,255,62)", on_hover="rgba(255,255,255,76)", on_edge="rgba(255,255,255,90)", on_text="#ffffff",
        btn="rgba(255,255,255,26)", btn_hover="rgba(255,255,255,40)", btn_down="rgba(255,255,255,16)",
        btn_edge="rgba(255,255,255,55)", btn_edge_hover="rgba(255,255,255,90)",
        radius=16, off_text="rgba(255,255,255,90)", off_bg="rgba(255,255,255,10)", off_edge="rgba(255,255,255,25)",
        primary="#0a84ff", primary_hover="#2b95ff", primary_edge="#0a84ff",
        popup="#2a2a2e", popup_edge="rgba(255,255,255,40)", edit="rgba(0,0,0,55)", edit_focus="rgba(0,0,0,80)",
        edit_edge="rgba(255,255,255,50)", list="rgba(0,0,0,30)", list_edge="rgba(255,255,255,40)",
        item_hover="rgba(255,255,255,22)", warn="#ffb340", good="#32d74b", big="#ffffff",
        scroll="rgba(255,255,255,60)", scroll_hover="rgba(255,255,255,110)",
        bar="rgba(0,0,0,55)", bar_edge="rgba(255,255,255,45)", bar_fill="#0a84ff",
        icon="#d0d2d8", icon_on="#ffffff", window="#1e1e22", placeholder="rgba(255,255,255,100)", link="#4ea8ff",
        switch_off="rgba(255,255,255,60)", switch_on="#30d158", knob="#ffffff",
        back=None, glow=None, bubbles=0.0, glass=True),
    "glass_light": dict(
        ink="#1d1d1f", dim="#5d5d66", accent="#007aff", heading="#1d1d1f", emboss="",
        rule=(0, 0, 0), tip_bg="#f5f5f7", tip_edge="rgba(0,0,0,30)",
        panel="rgba(255,255,255,105)", panel_edge="rgba(255,255,255,210)", panel_radius=20,
        strip="rgba(255,255,255,120)", strip_edge="rgba(255,255,255,220)",
        tab_hover="rgba(255,255,255,140)", tab_hover_edge="rgba(255,255,255,230)",
        on="rgba(255,255,255,235)", on_hover="rgba(255,255,255,250)", on_edge="rgba(0,0,0,22)", on_text="#007aff",
        btn="rgba(255,255,255,150)", btn_hover="rgba(255,255,255,200)", btn_down="rgba(255,255,255,100)",
        btn_edge="rgba(0,0,0,28)", btn_edge_hover="rgba(0,0,0,45)",
        radius=16, off_text="rgba(0,0,0,80)", off_bg="rgba(255,255,255,70)", off_edge="rgba(0,0,0,15)",
        primary="#007aff", primary_hover="#1a88ff", primary_edge="#007aff",
        popup="#f5f5f7", popup_edge="rgba(0,0,0,30)", edit="rgba(255,255,255,170)", edit_focus="#ffffff",
        edit_edge="rgba(0,0,0,30)", list="rgba(255,255,255,120)", list_edge="rgba(255,255,255,220)",
        item_hover="rgba(0,122,255,30)", warn="#c56a00", good="#1f8a34", big="#1d1d1f",
        scroll="rgba(0,0,0,60)", scroll_hover="rgba(0,0,0,110)",
        bar="rgba(255,255,255,150)", bar_edge="rgba(0,0,0,25)", bar_fill="#007aff",
        icon="#3a3a40", icon_on="#007aff", window="#ececef", placeholder="rgba(0,0,0,90)", link="#0066d6",
        switch_off="rgba(0,0,0,40)", switch_on="#34c759", knob="#ffffff",
        back=None, glow=None, bubbles=0.0, glass=True),
}
T = dict(THEMES["day"])          # the theme in use (apply_theme)
_listeners = []                  # fn() called after the theme changes (widgets that paint themselves, icons)


def on_theme(fn):
    _listeners.append(fn)


STYLE = """
* {{ font-family: "{font}"; }}
QWidget {{ color: {ink}; font-size: 14px; }}
QToolTip {{ color: {ink}; background: {tip_bg}; border: 1px solid {tip_edge}; padding: 4px 6px; }}
QScrollArea, QScrollArea > QWidget > QWidget, #transparent {{ background: transparent; border: none; }}
QLabel#dim {{ color: {dim}; font-size: 13px; }}
QLabel#big {{ font-size: 22px; font-weight: bold; color: {big}; }}
QLabel#warn {{ color: {warn}; font-weight: bold; }}
QLabel#good {{ color: {good}; font-weight: bold; }}
QFrame#glass {{ background: {panel}; border: 1px solid {panel_edge}; border-radius: {panel_radius}px; }}
#tabstrip {{ background: {strip}; border: 1px solid {strip_edge}; border-radius: 22px; }}
QToolButton#tab {{ background: transparent; border: 1px solid transparent; border-radius: 17px; }}
QToolButton#tab:hover {{ background: {tab_hover}; border-color: {tab_hover_edge}; }}
QToolButton#tab:checked {{ background: {on}; border: 1px solid {on_edge}; }}
QPushButton, QComboBox {{ background: {btn}; border: 1px solid {btn_edge}; border-radius: {radius}px;
                          padding: 7px 18px; color: {ink}; min-height: 16px; }}
QPushButton:hover, QComboBox:hover {{ background: {btn_hover}; border-color: {btn_edge_hover}; }}
QPushButton:pressed {{ background: {btn_down}; }}
QPushButton:checked {{ background: {on}; border-color: {on_edge}; color: {on_text}; font-weight: bold; }}
QPushButton:checked:hover {{ background: {on_hover}; }}
QPushButton:disabled {{ color: {off_text}; background: {off_bg}; border-color: {off_edge}; }}
QPushButton#primary {{ background: {primary}; border-color: {primary_edge}; color: white; font-weight: bold; }}
QPushButton#primary:hover {{ background: {primary_hover}; }}
QPushButton#primary:disabled {{ color: {off_text}; background: {off_bg}; border-color: {off_edge}; }}
QComboBox {{ padding: 6px 14px; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox QAbstractItemView {{ background: {popup}; border: 1px solid {popup_edge}; color: {ink};
                               selection-background-color: {accent}; selection-color: white; outline: none; }}
QLineEdit, QDoubleSpinBox {{ background: {edit}; border: 1px solid {edit_edge}; border-radius: {radius}px;
                            padding: 7px 14px; selection-background-color: {accent}; }}
QLineEdit:focus, QDoubleSpinBox:focus {{ border: 1px solid {accent}; background: {edit_focus}; }}
QTextBrowser {{ background: {list}; border: 1px solid {list_edge}; border-radius: 14px; padding: 6px; }}
QCheckBox {{ spacing: 10px; }}
QCheckBox::indicator {{ width: 18px; height: 18px; border-radius: 6px; border: 1px solid {btn_edge}; background: {btn}; }}
QCheckBox::indicator:hover {{ border-color: {accent}; }}
QCheckBox::indicator:checked {{ background: {on}; border-color: {on_edge}; }}
QCheckBox:disabled {{ color: {off_text}; }}
QLabel:disabled {{ color: {off_text}; }}
QProgressBar {{ background: {bar}; border: 1px solid {bar_edge}; border-radius: 7px; height: 14px; }}
QProgressBar::chunk {{ background: {bar_fill}; border-radius: 6px; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 4px 2px; }}
QScrollBar::handle:vertical {{ background: {scroll}; border-radius: 3px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {scroll_hover}; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ height: 0; background: none; }}
"""


def theme_key(name, dark=False):
    """The THEMES entry for a theme name ("glass" follows the system's light / dark appearance)."""
    if name == "glass":
        return "glass_dark" if dark else "glass_light"
    return name if name in THEMES else "day"


def system_dark(qapp):
    try:
        return qapp.styleHints().colorScheme() == Qt.ColorScheme.Dark
    except AttributeError:
        return False


def apply_theme(qapp, name="day"):
    """Style the whole app in theme name: "day", "night", "map" or "glass" (macOS)."""
    import sys
    from lt2nav import hudtheme
    if name == "glass" and sys.platform != "darwin":
        name = "day"
    dark = system_dark(qapp)
    hudtheme.SYSTEM_DARK = dark
    T.clear()
    T.update(THEMES[theme_key(name, dark)])
    T["name"] = name
    qapp.setStyle("Fusion")
    f = QFont(FONT)
    f.setPixelSize(14)
    qapp.setFont(f)
    pal = QPalette()
    for role, c in ((QPalette.Window, T["window"]), (QPalette.Base, T["popup"]), (QPalette.AlternateBase, T["popup"]),
                    (QPalette.Text, T["ink"]), (QPalette.WindowText, T["ink"]), (QPalette.Button, T["window"]),
                    (QPalette.ButtonText, T["ink"]), (QPalette.Highlight, T["accent"]),
                    (QPalette.HighlightedText, "#ffffff"), (QPalette.ToolTipBase, T["tip_bg"]),
                    (QPalette.ToolTipText, T["ink"]), (QPalette.Link, T["link"]),
                    (QPalette.PlaceholderText, T["placeholder"])):
        pal.setColor(role, QColor(c))
    qapp.setPalette(pal)
    extra = ""
    try:
        tick = Path(tempfile.gettempdir()) / "lt2toolkit-tick.svg"
        tick.write_text(icons.SVG["tick"].replace("currentColor", T["on_text"] if T.get("glass") else "#ffffff"))
        extra += "QCheckBox::indicator:checked { image: url(%s); }" % tick.as_posix()
        arrow = Path(tempfile.gettempdir()) / f"lt2toolkit-down-{theme_key(name, dark)}.svg"
        arrow.write_text(icons.SVG["down"].replace("currentColor", QColor(T["ink"]).name()))
        extra += "QComboBox::down-arrow { image: url(%s); width: 12px; height: 12px; }" % arrow.as_posix()
    except OSError:
        pass
    qapp.setStyleSheet(STYLE.format(font=FONT, **T) + extra)
    for fn in list(_listeners):
        try:
            fn()
        except Exception:  # noqa: BLE001
            import traceback
            traceback.print_exc()


def qc(c):
    """A QColor from a theme colour ("#rrggbb" or "rgba(r,g,b,a)")."""
    if c.startswith("rgba"):
        r, g, b, a = (int(float(v)) for v in c[5:-1].split(","))
        return QColor(r, g, b, a)
    return QColor(c)


class Backdrop(QWidget):
    """The window's background: the theme's sky (into water-green by day, deep blue by night, the GPS's charcoal), a
    soft light from the top left and a few bubbles. Under Liquid Glass it paints nothing: the system glass shows."""
    BUBBLES = ((0.93, 0.80, 0.10), (0.84, 0.92, 0.05), (0.97, 0.55, 0.04), (0.06, 0.94, 0.07), (0.70, 0.97, 0.03),
               (0.16, 0.82, 0.03))

    def __init__(self):
        super().__init__()
        on_theme(self._themed)
        self._themed()

    def _themed(self):
        # paints every pixel (nothing behind it to draw first), except under glass
        self.setAttribute(Qt.WA_OpaquePaintEvent, T.get("back") is not None)
        self.update()

    def paintEvent(self, ev):
        back = T.get("back")
        if back is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        g = QLinearGradient(0, 0, 0, h)
        for at, c in zip((0.0, 0.42, 0.80, 1.0), back):
            g.setColorAt(at, QColor(c))
        p.fillRect(self.rect(), g)
        if T.get("glow"):
            glow = QRadialGradient(QPointF(w * 0.15, -h * 0.05), max(w, h) * 0.75)
            glow.setColorAt(0.0, QColor(*T["glow"]))
            glow.setColorAt(1.0, QColor(T["glow"][0], T["glow"][1], T["glow"][2], 0))
            p.fillRect(self.rect(), glow)
        a = T.get("bubbles", 0.0)
        if a > 0:
            s = min(w, h)
            p.setPen(Qt.NoPen)
            for fx, fy, fr in self.BUBBLES:
                c, r = QPointF(w * fx, h * fy), s * fr
                b = QRadialGradient(c, r)
                b.setColorAt(0.0, QColor(255, 255, 255, int(10 * a)))
                b.setColorAt(0.80, QColor(255, 255, 255, int(40 * a)))
                b.setColorAt(0.97, QColor(255, 255, 255, int(130 * a)))
                b.setColorAt(1.0, QColor(255, 255, 255, 0))
                p.setBrush(b)
                p.drawEllipse(c, r, r)
                hl = QRadialGradient(QPointF(c.x() - r * 0.4, c.y() - r * 0.45), r * 0.35)
                hl.setColorAt(0.0, QColor(255, 255, 255, int(150 * a)))
                hl.setColorAt(1.0, QColor(255, 255, 255, 0))
                p.setBrush(hl)
                p.drawEllipse(QPointF(c.x() - r * 0.4, c.y() - r * 0.45), r * 0.35, r * 0.35)
        p.end()


class Switch(QAbstractButton):
    """An on / off slider (checkable), drawn in the theme's colours."""

    def __init__(self, checked=False, tip=""):
        super().__init__()
        self.setCheckable(True)
        self.setChecked(checked)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(52, 30)
        if tip:
            self.setToolTip(tip)
            self.setAccessibleName(tip)
        on_theme(self.update)

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        on = self.isChecked()
        r = QRectF(1, 1, self.width() - 2, self.height() - 2)
        track = qc(T["switch_on"] if on else T["switch_off"])
        if not self.isEnabled():
            track.setAlpha(track.alpha() // 2)
        p.setPen(QPen(qc(T["btn_edge"]), 1))
        p.setBrush(track)
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        if not T.get("glass") and T["name"] != "map":        # glossy themes: a shine on the top half
            g = QLinearGradient(0, r.top(), 0, r.center().y())
            g.setColorAt(0, QColor(255, 255, 255, 120))
            g.setColorAt(1, QColor(255, 255, 255, 10))
            p.setPen(Qt.NoPen)
            p.setBrush(g)
            p.drawRoundedRect(r.adjusted(2, 1, -2, -r.height() / 2), r.height() / 4, r.height() / 4)
        d = r.height() - 6
        x = r.right() - 3 - d if on else r.left() + 3
        p.setPen(QPen(QColor(0, 0, 0, 40), 1))
        p.setBrush(qc(T["knob"]))
        p.drawEllipse(QRectF(x, r.top() + 3, d, d))
        p.end()

    def sizeHint(self):
        return QSize(52, 30)


class Heading(QWidget):
    """A section heading: centred, in sentence case, with a thin line under it that fades out at both ends."""

    def __init__(self, text):
        super().__init__()
        self.text = text
        self.font = QFont(FONT)
        self.font.setPixelSize(20)            # pixels, like the style sheet (points differ between systems)
        self.font.setBold(True)
        self.setFixedHeight(34)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        on_theme(self.update)

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setFont(self.font)
        r = QRectF(0, 0, self.width(), 26)
        if T["emboss"]:                                      # an edge under the letters (embossed)
            p.setPen(qc(T["emboss"]))
            p.drawText(r.translated(0, 1), Qt.AlignCenter, self.text)
        p.setPen(qc(T["heading"]))
        p.drawText(r, Qt.AlignCenter, self.text)
        g = QLinearGradient(0, 0, self.width(), 0)
        rc = T["rule"]
        g.setColorAt(0.0, QColor(*rc, 0))
        g.setColorAt(0.5, QColor(*rc, 150 if not T.get("glass") else 70))
        g.setColorAt(1.0, QColor(*rc, 0))
        p.setPen(QPen(g, 1.2))
        y = 31.5
        p.drawLine(QPointF(self.width() * 0.12, y), QPointF(self.width() * 0.88, y))
        p.end()


def section(title, glass=False):
    """(widget, layout): a centred heading over the section's content; glass=True for a panel round it."""
    w = QFrame()
    w.setObjectName("glass" if glass else "transparent")
    lay = QVBoxLayout(w)
    lay.setContentsMargins(18, 12, 18, 18) if glass else lay.setContentsMargins(4, 0, 4, 0)
    lay.setSpacing(10)
    if title:
        lay.addWidget(Heading(title))
    return w, lay


def label(text="", name=None, wrap=True, center=False):
    lb = QLabel(text)
    lb.setWordWrap(wrap)
    lb.setTextInteractionFlags(Qt.TextSelectableByMouse)
    if center:
        lb.setAlignment(Qt.AlignHCenter)
    if name:
        lb.setObjectName(name)
    return lb


def centered(*widgets, spacing=10):
    """A row of widgets centred horizontally."""
    from PySide6.QtWidgets import QHBoxLayout
    row = QHBoxLayout()
    row.setSpacing(spacing)
    row.addStretch(1)
    for w in widgets:
        row.addWidget(w)
    row.addStretch(1)
    return row


class Page(QWidget):
    """A tab's page: its sections in one column, or two side by side when there's room; scrolls when it's small."""

    def __init__(self, left, right):
        super().__init__()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        outer.addWidget(self.scroll)
        inner = QWidget()
        inner.setObjectName("transparent")
        self.scroll.setWidget(inner)
        self.box = QBoxLayout(QBoxLayout.TopToBottom, inner)
        self.box.setContentsMargins(22, 18, 22, 22)
        self.box.setSpacing(26)
        for parts in (left, right):
            col = QVBoxLayout()
            col.setSpacing(26)
            for c in parts:
                col.addWidget(c)
            col.addStretch(1)
            self.box.addLayout(col, 1)
        self._shown = False

    def showEvent(self, ev):
        super().showEvent(ev)
        if not self._shown:            # open at the top (focus landing on a control lower down scrolls it)
            self._shown = True
            from PySide6.QtCore import QTimer
            QTimer.singleShot(0, lambda: self.scroll.verticalScrollBar().setValue(0))

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        w = self.width()
        cur = self.box.direction()
        if cur == QBoxLayout.TopToBottom and w >= TWO_COLUMNS:
            self.box.setDirection(QBoxLayout.LeftToRight)
        elif cur == QBoxLayout.LeftToRight and w < ONE_COLUMN:
            self.box.setDirection(QBoxLayout.TopToBottom)
