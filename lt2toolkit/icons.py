"""Icons as inline SVG (24 x 24, stroked in currentColor), drawn with QtSvg in whatever colour the theme asks."""
from PySide6.QtCore import QByteArray, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap, QPolygonF
from PySide6.QtSvg import QSvgRenderer

_S = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
      'stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{}</svg>')
SVG = {
    "pin": _S.format('<path d="M12 21.5s-6.5-6.1-6.5-11.5a6.5 6.5 0 0 1 13 0c0 5.4-6.5 11.5-6.5 11.5z"/>'
                     '<circle cx="12" cy="10" r="2.4"/>'),
    "settings": _S.format('<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83'
                          ' 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65'
                          ' 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06A1.65 1.65 0 0'
                          ' 0 4.68 15a1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0'
                          ' 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06A1.65 1.65 0 0 0 9 4.68a1.65 1.65 0 0 0'
                          ' 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1'
                          ' 2.83 2.83l-.06.06A1.65 1.65 0 0 0 19.4 9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65'
                          ' 1.65 0 0 0-1.51 1z"/>'),
    "tick": _S.format('<path d="M5 12.5l4.5 4.5L19 7.5"/>').replace('stroke-width="2"', 'stroke-width="3"'),
    "down": _S.format('<path d="M6 9l6 6 6-6"/>').replace('stroke-width="2"', 'stroke-width="3"'),
    "download": _S.format('<path d="M12 3v12"/><path d="M7 10l5 5 5-5"/><path d="M5 21h14"/>'),
    "map": _S.format('<path d="M9 4 3 6v14l6-2 6 2 6-2V4l-6 2-6-2z"/><path d="M9 4v14"/><path d="M15 6v14"/>'),
}


def pixmap(name, size, color, dpr=2.0):
    svg = SVG[name].replace("currentColor", QColor(color).name())
    pm = QPixmap(int(size * dpr), int(size * dpr))
    pm.fill(Qt.transparent)
    pm.setDevicePixelRatio(dpr)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(0, 0, size, size))
    p.end()
    return pm


def icon(name, color="#e6e9ef", active="#ffffff", size=20):
    ic = QIcon()
    ic.addPixmap(pixmap(name, size, color), QIcon.Normal, QIcon.Off)
    ic.addPixmap(pixmap(name, size, active), QIcon.Normal, QIcon.On)
    ic.addPixmap(pixmap(name, size, active), QIcon.Active, QIcon.On)
    return ic


def app_icon():
    """The app's icon: a white arrow on a blue disc (window, Dock / taskbar)."""
    pm = QPixmap(128, 128)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor(40, 120, 255))
    p.setPen(Qt.NoPen)
    p.drawEllipse(4, 4, 120, 120)
    p.setBrush(Qt.white)
    p.drawPolygon(QPolygonF([QPointF(64, 20), QPointF(100, 92), QPointF(64, 76), QPointF(28, 92)]))
    p.end()
    return QIcon(pm)
