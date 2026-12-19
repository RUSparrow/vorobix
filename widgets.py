"""Reusable hand-drawn widgets."""
import time

from PySide6.QtCore import QPoint, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import (QAbstractButton, QButtonGroup, QDialog, QFrame, QHBoxLayout, QLabel,
                               QPushButton, QSizePolicy, QToolTip, QVBoxLayout, QWidget)

import theme as T
from i18n import tr


def fmt_time(ms):
    if ms is None or ms < 0:
        ms = 0
    s = int(ms // 1000)
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


class IconButton(QAbstractButton):
    def __init__(self, icon, tip="", size=30, icon_size=18, parent=None, color=T.ICON):
        super().__init__(parent)
        self._icon = icon
        self._isz = icon_size
        self.color = color
        self.hover_color = T.TEXT
        self.danger = False
        self.setFixedSize(size, size)
        if tip:
            self.setToolTip(tip)
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover)
        self.setFocusPolicy(Qt.NoFocus)

    def set_icon(self, name):
        self._icon = name
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        hov = self.underMouse()
        bg = None
        if self.danger and hov:
            bg = QColor("#c42b1c")
        elif self.isDown():
            bg = QColor(255, 255, 255, 30)
        elif hov:
            bg = QColor(255, 255, 255, 16)
        if bg is not None:
            p.setPen(Qt.NoPen)
            p.setBrush(bg)
            p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 6, 6)
        if self.isCheckable() and self.isChecked():
            col = T.ACCENT
        elif self.danger and hov:
            col = "#ffffff"
        else:
            col = self.hover_color if hov else self.color
        pm = T.icon_pixmap(self._icon, col, self._isz, self.devicePixelRatioF())
        p.drawPixmap(QPointF((self.width() - self._isz) / 2, (self.height() - self._isz) / 2), pm)


class PlayButton(QAbstractButton):
    """Round play/pause button in the middle of the bar."""

    def __init__(self, parent=None, size=44):
        super().__init__(parent)
        self.playing = False
        self.setFixedSize(size, size)
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover)
        self.setFocusPolicy(Qt.NoFocus)
        self.setToolTip(tr("Play / pause") + " (" + tr("Space") + ")")

    def set_playing(self, v):
        if v != self.playing:
            self.playing = v
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.ACCENT_HI if self.underMouse() else T.ACCENT))
        p.drawEllipse(r)
        isz = round(self.width() * 0.4)
        pm = T.icon_pixmap("pause" if self.playing else "play", T.ON_ACCENT, isz, self.devicePixelRatioF())
        dx = 0 if self.playing else 1.5   # the triangle looks centered
        p.drawPixmap(QPointF((self.width() - isz) / 2 + dx, (self.height() - isz) / 2), pm)


class SeekBar(QWidget):
    seek = Signal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setFixedHeight(26)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)
        self._v = 0.0
        self._drag = False
        self._hover = None
        self.length_ms = 0
        self.enabled_seek = False

    def set_value(self, v):
        if not self._drag:
            self._v = max(0.0, min(1.0, v))
            self.update()

    def _x2v(self, x):
        return max(0.0, min(1.0, x / max(1, self.width())))

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        th = 12 if (self.underMouse() or self._drag) else 10
        track_r = QRectF(0, (h - th) / 2, w, th)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.TRACK))
        p.drawRoundedRect(track_r, 3, 3)
        x = self._v * w
        if x > 0:
            g = QLinearGradient(0, 0, w, 0)
            g.setColorAt(0, QColor("#4a2a0b"))
            g.setColorAt(1, QColor(T.ACCENT_DIM))
            p.setBrush(g)
            path = QPainterPath()
            path.addRoundedRect(QRectF(0, track_r.top(), x, th), 3, 3)
            p.drawPath(path)
        if self._hover is not None and not self._drag:
            p.setBrush(QColor(255, 255, 255, 70))
            p.drawRect(QRectF(self._hover - 0.75, track_r.top(), 1.5, th))
        if self.enabled_seek:
            hw, hh = 6, th + 6
            hx = max(0, min(w - hw, x - hw / 2))
            p.setBrush(QColor(T.ACCENT_HI if self._drag else T.ACCENT))
            p.drawRoundedRect(QRectF(hx, (h - hh) / 2, hw, hh), 2, 2)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and self.enabled_seek:
            self._drag = True
            self._v = self._x2v(e.position().x())
            self.update()
            self.seek.emit(self._v)

    def mouseMoveEvent(self, e):
        x = e.position().x()
        if self._drag:
            self._v = self._x2v(x)
            self.seek.emit(self._v)
        self._hover = x
        if self.length_ms > 0:
            QToolTip.showText(self.mapToGlobal(QPoint(int(x) - 24, -36)),
                              fmt_time(self._x2v(x) * self.length_ms), self)
        self.update()

    def mouseReleaseEvent(self, e):
        if self._drag:
            self._drag = False
            self.seek.emit(self._v)
            self.update()

    def leaveEvent(self, _):
        self._hover = None
        QToolTip.hideText()
        self.update()


class VolumeBar(QWidget):
    changed = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(58, 26)
        self.setCursor(Qt.PointingHandCursor)
        self.value = 80
        self.muted = False
        self.setToolTip(tr("Volume (mouse wheel)"))

    def set_value(self, v, emit=False):
        v = max(0, min(100, int(round(v))))
        if v != self.value:
            self.value = v
            self.update()
            if emit:
                self.changed.emit(v)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width() - 2, self.height()
        top, bot = 6, h - 6
        poly = QPolygonF([QPointF(1, bot), QPointF(w, bot), QPointF(w, top)])
        path = QPainterPath()
        path.addPolygon(poly)
        path.closeSubpath()
        p.setPen(Qt.NoPen)
        p.fillPath(path, QColor("#303030"))
        fx = 1 + (w - 1) * self.value / 100
        p.save()
        p.setClipRect(QRectF(0, 0, fx, h))
        if self.muted:
            p.fillPath(path, QColor("#5a5a5a"))
        else:
            g = QLinearGradient(0, 0, w, 0)
            g.setColorAt(0, QColor("#7cbf1e"))
            g.setColorAt(1, QColor("#e5d21c"))
            p.fillPath(path, g)
        p.restore()

    def _from_x(self, x):
        self.set_value(100 * (x - 1) / (self.width() - 3), emit=True)

    def mousePressEvent(self, e):
        self._from_x(e.position().x())

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.LeftButton:
            self._from_x(e.position().x())

    def wheelEvent(self, e):
        self.set_value(self.value + (5 if e.angleDelta().y() > 0 else -5), emit=True)


class Toggle(QAbstractButton):
    def __init__(self, checked=False, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(checked)
        self.setFixedSize(38, 22)
        self.setCursor(Qt.PointingHandCursor)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 2, -1, -2)
        on = self.isChecked()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.ACCENT if on else "#3a3a3a"))
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        d = r.height() - 6
        x = r.right() - d - 3 if on else r.left() + 3
        p.setBrush(QColor("#ffffff" if on else "#9a9a9a"))
        p.drawEllipse(QRectF(x, r.top() + 3, d, d))


class Segmented(QFrame):
    changed = Signal(int)

    def __init__(self, labels, current=0, parent=None):
        super().__init__(parent)
        self.setObjectName("segwrap")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        lay.setSpacing(2)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        for i, lab in enumerate(labels):
            b = QPushButton(lab)
            b.setObjectName("seg")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setFocusPolicy(Qt.NoFocus)
            self.group.addButton(b, i)
            lay.addWidget(b)
        self.set_index(current)
        self.group.idClicked.connect(self.changed.emit)

    def set_index(self, i):
        b = self.group.button(i)
        if b:
            b.setChecked(True)

    def index(self):
        return self.group.checkedId()


class OptionRow(QAbstractButton):
    """Option row with a check mark, as in the tracks panel."""

    def __init__(self, text, checked=False, parent=None, icon=None):
        super().__init__(parent)
        self.setText(text)
        self.setCheckable(True)
        self.setChecked(checked)
        self._icon = icon
        self.setFixedHeight(34)
        self.setMinimumWidth(220)
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover)
        self.setFocusPolicy(Qt.NoFocus)

    def sizeHint(self):
        return QSize(max(220, self.fontMetrics().horizontalAdvance(self.text()) + 50), 34)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self.underMouse():
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 14))
            p.drawRoundedRect(QRectF(self.rect()), 6, 6)
        dpr = self.devicePixelRatioF()
        on = self.isChecked() and not self._icon
        if on:   # selected item: highlight and an orange stripe on the left, like Windows Media Player
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 18))
            p.drawRoundedRect(QRectF(self.rect()), 6, 6)
            p.setBrush(QColor(T.ACCENT))
            p.drawRoundedRect(QRectF(0, 8, 3, self.height() - 16), 1.5, 1.5)
        x = 12
        if self._icon:
            p.drawPixmap(QPointF(9, 7), T.icon_pixmap(self._icon, T.ACCENT, 16, dpr))
            x = 34
        p.setPen(QColor(T.TEXT if on or self.underMouse() else T.TEXT2))
        r = self.rect().adjusted(x, 0, -8, 0)
        txt = self.fontMetrics().elidedText(self.text(), Qt.ElideRight, r.width())
        p.drawText(r, Qt.AlignVCenter | Qt.AlignLeft, txt)


def section_label(text):
    lab = QLabel(text)
    lab.setObjectName("section")
    lab.setContentsMargins(8, 8, 0, 2)
    return lab


def hline():
    f = QFrame()
    f.setFixedHeight(1)
    f.setStyleSheet(f"background: {T.BORDER};")
    return f


class Popover(QWidget):
    """Popover above a bottom bar button."""

    def __init__(self, parent=None, width=None):
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(10, 10, 10, 10)
        self.body.setSpacing(2)
        if width:
            self.setFixedWidth(width)
        self.closed_at = 0.0

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor("#2e2e2e"), 1))
        p.setBrush(QColor(T.PANEL))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 11, 11)

    def hideEvent(self, e):
        self.closed_at = time.monotonic()
        super().hideEvent(e)

    def just_closed(self):
        return time.monotonic() - self.closed_at < 0.25

    def popup_above(self, anchor: QWidget):
        self.adjustSize()
        g = anchor.mapToGlobal(QPoint(anchor.width(), 0))
        scr = anchor.screen().availableGeometry()
        x = min(max(scr.left() + 6, g.x() - self.width() + 6), scr.right() - self.width() - 6)
        y = max(scr.top() + 6, g.y() - self.height() - 10)
        self.move(x, y)
        self.show()
        self.raise_()


class FramelessDialog(QDialog):
    """Dark dialog with rounded corners and its own title bar."""

    def __init__(self, title, parent=None):
        super().__init__(parent, Qt.Dialog | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setModal(True)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(1, 1, 1, 1)
        outer.setSpacing(0)
        head = QWidget()
        head.setFixedHeight(46)
        hl = QHBoxLayout(head)
        hl.setContentsMargins(18, 0, 10, 0)
        self.title_label = QLabel(title)
        self.title_label.setObjectName("h2")
        hl.addWidget(self.title_label)
        hl.addStretch(1)
        x = IconButton("close", tr("Close"), 30, 16)
        x.clicked.connect(self.reject)
        hl.addWidget(x)
        outer.addWidget(head)
        self.content = QWidget()
        outer.addWidget(self.content, 1)
        self._drag = None
        self._head = head

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor("#303030"), 1))
        p.setBrush(QColor(T.PANEL))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 12, 12)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and e.position().y() < 46:
            self._drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e):
        if self._drag is not None and e.buttons() & Qt.LeftButton:
            self.move(e.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, _):
        self._drag = None

    def showEvent(self, e):
        super().showEvent(e)
        par = self.parentWidget()
        if par is not None:
            c = par.window().frameGeometry().center()
            self.move(c.x() - self.width() // 2, c.y() - self.height() // 2)
