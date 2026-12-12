"""The tab strip: a glass bar with one centred icon per feature, all sharing its width equally (so each gets narrower
as features are added), over a stack of the feature pages. Names show as tooltips."""
from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QKeySequence, QPainter, QShortcut
from PySide6.QtWidgets import QButtonGroup, QHBoxLayout, QSizePolicy, QStackedWidget, QToolButton, QVBoxLayout, QWidget

from . import icons
from .ui import T, on_theme


class TabButton(QToolButton):
    def __init__(self, fid, title, icon_name):
        super().__init__()
        self.fid, self.title, self.icon_name = fid, title, icon_name
        self.setObjectName("tab")
        self.setCheckable(True)
        self.setAutoExclusive(True)
        self._themed()
        on_theme(self._themed)
        self.setIconSize(QSize(24, 24))
        self.setText(title)                     # not shown; read by screen readers
        self.setToolTip(title)
        self.setAccessibleName(title)
        self.setToolButtonStyle(Qt.ToolButtonIconOnly)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMinimumWidth(40)
        self.setFixedHeight(36)
        self.setCursor(Qt.PointingHandCursor)
        self.badge = False

    def _themed(self):
        self.setIcon(icons.icon(self.icon_name, T["icon"], T["icon_on"], size=24))

    def paintEvent(self, ev):
        super().paintEvent(ev)
        if self.badge:                          # something new on this tab (an update, ...)
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(QColor(255, 255, 255))
            p.setBrush(QColor("#ff7a3d"))
            p.drawEllipse(int(self.width() / 2 + 9), 5, 9, 9)
            p.end()


class TabView(QWidget):
    changed = Signal(str)

    def __init__(self):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 0)
        lay.setSpacing(4)
        self.strip = QWidget()
        self.strip.setObjectName("tabstrip")
        self.strip.setAttribute(Qt.WA_StyledBackground)
        self.row = QHBoxLayout(self.strip)
        self.row.setContentsMargins(4, 4, 4, 4)
        self.row.setSpacing(4)
        self.stack = QStackedWidget()
        lay.addWidget(self.strip)
        lay.addWidget(self.stack, 1)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons, self.pages = {}, {}

    def add(self, fid, title, icon_name, page):
        b = TabButton(fid, title, icon_name)
        b.clicked.connect(lambda _=False, fid=fid: self.show_tab(fid))
        b.toggled.connect(lambda on, fid=fid: on and self.show_tab(fid))     # also an accessibility "press"
        self.group.addButton(b)
        self.row.addWidget(b, 1)                    # equal stretch: every tab the same share of the width
        self.buttons[fid] = b
        self.pages[fid] = page
        self.stack.addWidget(page)
        n = len(self.buttons)
        if n <= 9:
            sc = QShortcut(QKeySequence(f"Ctrl+{n}"), self)
            sc.activated.connect(lambda fid=fid: self.show_tab(fid))
        if n == 1:
            self.show_tab(fid)
        return b

    def show_tab(self, fid):
        if fid not in self.buttons:
            return
        self.buttons[fid].setChecked(True)
        if self.stack.currentWidget() is not self.pages[fid]:
            self.stack.setCurrentWidget(self.pages[fid])
            self.changed.emit(fid)

    def current(self):
        for fid, page in self.pages.items():
            if self.stack.currentWidget() is page:
                return fid
        return None

    def set_badge(self, fid, on):
        b = self.buttons.get(fid)
        if b is not None and b.badge != bool(on):
            b.badge = bool(on)
            b.update()
