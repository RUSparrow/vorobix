"""VLC Modern — современная оболочка над движком VLC (libVLC)."""
import ctypes
import os
import sys
from pathlib import Path

IS_WIN = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"
if IS_WIN:
    from ctypes import wintypes

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QCursor, QGuiApplication, QKeySequence, QPainter, QPalette, QShortcut
from PySide6.QtWidgets import (QApplication, QComboBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
                               QPushButton, QStackedWidget, QVBoxLayout, QWidget)

import theme as T
from engine import SUB_EXT, VIDEO_EXT, AUDIO_EXT, PLAYLIST_EXT, Engine, Store, data_dir, display_name, is_media, natural_key
from library import SECTION_ICON, SECTION_TITLE, HomePage, LibraryPanel, Rail, styled_menu
from widgets import (FramelessDialog, IconButton, OptionRow, PlayButton, Popover, SeekBar, Segmented, Toggle,
                     VolumeBar, fmt_time, hline, section_label)

APP = "VLC Modern"
WM_NCHITTEST = 0x0084
HTCAPTION, HTLEFT, HTRIGHT, HTTOP, HTTOPLEFT, HTTOPRIGHT, HTBOTTOM, HTBOTTOMLEFT, HTBOTTOMRIGHT = 2, 10, 11, 12, 13, 14, 15, 16, 17
HTTRANSPARENT = -1
EDGE = 7
FRAME = 5   # ширина рамки, за которую тянут окно


# ── Видео ────────────────────────────────────────────────────────────────
class VideoSurface(QWidget):
    clicked = Signal()
    doubleClicked = Signal()

    def __init__(self, window):
        super().__init__()
        self._win = window
        self.setAttribute(Qt.WA_NativeWindow)
        self.setAttribute(Qt.WA_DontCreateNativeAncestors)
        pal = self.palette()
        pal.setColor(QPalette.Window, QColor("#000000"))
        self.setPalette(pal)
        self.setAutoFillBackground(True)
        self.setMouseTracking(True)
        self._click = QTimer(self, singleShot=True, interval=QApplication.doubleClickInterval())
        self._click.timeout.connect(self.clicked.emit)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._click.start()
        elif e.button() == Qt.RightButton:
            self._win.context_menu(e.globalPosition().toPoint())

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.LeftButton:
            self._click.stop()
            self.doubleClicked.emit()

    def nativeEvent(self, et, message):
        # Края окна над видео отдаём родителю, чтобы за них можно было тянуть.
        if bytes(et) == b"windows_generic_MSG":
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == WM_NCHITTEST and self._win.edge_at(QCursor.pos()):
                return True, HTTRANSPARENT
        return super().nativeEvent(et, message)


# ── Шапка ────────────────────────────────────────────────────────────────
class TitleBar(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.setFixedHeight(38)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 0, 4, 0)
        lay.setSpacing(2)
        self.logo = IconButton("logo", APP, 30, 20)
        self.logo.clicked.connect(win.show_main_menu_at_logo)
        self.more = IconButton("more", "Меню", 30, 18)
        self.more.clicked.connect(win.show_main_menu)
        self.side = IconButton("sidebar", "Библиотека (Ctrl+L)", 30, 18)
        self.side.setCheckable(True)
        self.side.clicked.connect(win.toggle_library)
        for w in (self.logo, self.more, self.side):
            lay.addWidget(w)
        sep = QWidget()
        sep.setFixedSize(1, 18)
        sep.setStyleSheet(f"background:{T.BORDER};")
        lay.addSpacing(6)
        lay.addWidget(sep)
        lay.addSpacing(8)
        self.crumb_icon = QLabel()
        self.crumb = QLabel("")
        self.crumb.setObjectName("title")
        lay.addWidget(self.crumb_icon)
        lay.addSpacing(4)
        lay.addWidget(self.crumb)
        lay.addStretch(1)
        self.btn_min = IconButton("minimize", "Свернуть", 40, 16)
        self.btn_max = IconButton("maximize", "Развернуть", 40, 15)
        self.btn_fs = IconButton("fullscreen", "Во весь экран (F)", 40, 16)
        self.btn_close = IconButton("close", "Закрыть", 40, 16)
        self.btn_close.danger = True
        self.btn_min.clicked.connect(win.showMinimized)
        self.btn_max.clicked.connect(win.toggle_maximize)
        self.btn_fs.clicked.connect(win.toggle_fullscreen)
        self.btn_close.clicked.connect(win.close)
        for b in (self.btn_min, self.btn_max, self.btn_fs, self.btn_close):
            lay.addWidget(b)
        self.title = QLabel("", self)
        self.title.setObjectName("title")
        self.title.setAlignment(Qt.AlignCenter)
        self.title.setAttribute(Qt.WA_TransparentForMouseEvents)

    def set_crumb(self, icon, text):
        self.crumb_icon.setPixmap(T.icon_pixmap(icon, T.ICON, 16, self.devicePixelRatioF()))
        self.crumb.setText(text)

    def set_title(self, text):
        self.title.setText(text)
        self._place_title()

    def _place_title(self):
        self.title.setVisible(self.width() >= 720)
        w = min(self.width() - 2 * 340, 700)
        w = max(w, 120)
        fm = self.title.fontMetrics()
        self.title.setText(fm.elidedText(self.win.engine.title if self.win.engine.current() else APP, Qt.ElideMiddle, w))
        self.title.setGeometry((self.width() - w) // 2, 0, w, self.height())

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._place_title()

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(T.SURFACE))

    def is_drag_area(self, w):
        return w in (self, self.title, self.crumb, self.crumb_icon) or w is None

    # На Windows шапку обрабатывает nativeEvent (WM_NCHITTEST); на Linux и macOS — средствами Qt.
    def mousePressEvent(self, e):
        if not IS_WIN and e.button() == Qt.LeftButton and self.is_drag_area(self.childAt(e.position().toPoint())):
            if self.win._maxed:
                self.win.toggle_maximize()
            h = self.window().windowHandle()
            if h is not None:
                h.startSystemMove()
            return
        super().mousePressEvent(e)

    def mouseDoubleClickEvent(self, e):
        if not IS_WIN and e.button() == Qt.LeftButton and self.is_drag_area(self.childAt(e.position().toPoint())):
            self.win.toggle_maximize()
            return
        super().mouseDoubleClickEvent(e)


# ── Нижняя панель ────────────────────────────────────────────────────────
class ControlBar(QWidget):
    """Нижняя панель: полоса перемотки сверху, кнопки управления — по центру, как в «Медиаплеере» Windows."""
    HEIGHT = 92

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.floating = False
        self.setFixedHeight(self.HEIGHT)
        self.setMinimumWidth(0)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 4, 14, 6)
        outer.setSpacing(0)
        e = win.engine

        top = QHBoxLayout()
        top.setSpacing(10)
        self.t_cur = QLabel("00:00:00")
        self.t_cur.setObjectName("time")
        self.seek = SeekBar()
        self.seek.seek.connect(lambda v: e.mp.set_position(v))
        self.t_len = QLabel("00:00:00")
        self.t_len.setObjectName("time")
        top.addWidget(self.t_cur)
        top.addWidget(self.seek, 1)
        top.addWidget(self.t_len)
        outer.addLayout(top)

        row = QHBoxLayout()
        row.setSpacing(0)
        # слева — громкость
        left = QHBoxLayout()
        left.setSpacing(2)
        self.mute = IconButton("volume", "Без звука (M)", 36, 19)
        self.mute.clicked.connect(win.toggle_mute)
        self.vol = VolumeBar()
        self.vol.set_value(e.volume)
        self.vol.muted = e.muted
        self.vol.changed.connect(win.set_volume)
        left.addWidget(self.mute)
        left.addWidget(self.vol)
        left.addStretch(1)
        # по центру — воспроизведение
        mid = QHBoxLayout()
        mid.setSpacing(6)
        self.shuffle = IconButton("shuffle", "Перемешать очередь", 36, 18)
        self.prev = IconButton("prev", "Предыдущий (P)", 36, 16)
        self.back = IconButton("skip-back", "Назад на 10 секунд", 38, 24)
        self.play = PlayButton()
        self.fwd = IconButton("skip-fwd", "Вперёд на 30 секунд", 38, 24)
        self.next = IconButton("next", "Следующий (N)", 36, 16)
        self.repeat = IconButton("repeat", "Повтор", 36, 18)
        self.repeat.setCheckable(True)
        self.shuffle.clicked.connect(win.shuffle_queue)
        self.prev.clicked.connect(e.prev)
        self.back.clicked.connect(lambda: win.skip(-10))
        self.play.clicked.connect(win.toggle_play)
        self.fwd.clicked.connect(lambda: win.skip(30))
        self.next.clicked.connect(e.next)
        self.repeat.clicked.connect(win.cycle_repeat)
        for b in (self.shuffle, self.prev, self.back, self.play, self.fwd, self.next, self.repeat):
            mid.addWidget(b, 0, Qt.AlignVCenter)
        # справа — дорожки, настройки, очередь, полный экран
        right = QHBoxLayout()
        right.setSpacing(2)
        right.addStretch(1)
        self.tracks = IconButton("subtitles", "Субтитры и аудио", 36, 19)
        self.gear = IconButton("settings", "Воспроизведение", 36, 19)
        self.listb = IconButton("list", "Очередь", 36, 19)
        self.fs = IconButton("fullscreen", "Во весь экран (F)", 36, 18)
        self.tracks.clicked.connect(lambda: win.show_tracks(self.tracks))
        self.gear.clicked.connect(lambda: win.show_playback(self.gear))
        self.listb.clicked.connect(win.show_queue)
        self.fs.clicked.connect(win.toggle_fullscreen)
        for b in (self.tracks, self.gear, self.listb, self.fs):
            right.addWidget(b)
        # равные боковые колонки — центр всегда ровно посередине
        self.lw, self.rw = QWidget(), QWidget()
        self.lw.setLayout(left)
        self.rw.setLayout(right)
        left.setContentsMargins(0, 0, 0, 0)
        right.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.lw, 1)
        row.addLayout(mid)
        row.addWidget(self.rw, 1)
        outer.addLayout(row, 1)
        self.sync_repeat()

    def sync_repeat(self):
        r = self.win.engine.repeat
        self.repeat.setChecked(r > 0)
        self.repeat.set_icon("repeat-one" if r == 1 else "repeat")
        self.repeat.setToolTip(("Повтор: выкл.", "Повтор: один файл", "Повтор: вся очередь")[r])

    def resizeEvent(self, e):
        super().resizeEvent(e)
        w = self.width()
        # в узком окне (вертикальное видео) прячем второстепенное
        self.vol.setVisible(w >= 640)
        self.shuffle.setVisible(w >= 560)
        self.repeat.setVisible(w >= 560)
        self.gear.setVisible(w >= 470)
        self.listb.setVisible(w >= 520)
        m = max(self.lw.sizeHint().width(), self.rw.sizeHint().width())
        self.lw.setMinimumWidth(m)
        self.rw.setMinimumWidth(m)

    def paintEvent(self, _):
        if self.floating:
            return
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(T.SURFACE))


class FloatingHost(QWidget):
    """Плавающая подложка для нижней панели в полноэкранном режиме."""

    def __init__(self, parent):
        super().__init__(parent, Qt.Tool | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(10, 4, 10, 4)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QColor(255, 255, 255, 22))
        p.setBrush(QColor(20, 20, 20, 235))
        p.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 14, 14)


class OsdWindow(QWidget):
    """Подсказка поверх видео (громкость, перемотка, скорость)."""

    def __init__(self, parent):
        super().__init__(parent, Qt.Tool | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.text = ""
        self._hide = QTimer(self, singleShot=True)
        self._hide.timeout.connect(self.hide)
        f = self.font()
        f.setPointSizeF(12.5)
        f.setWeight(f.Weight.DemiBold)
        self.setFont(f)

    def show_text(self, text, ms, video: QWidget):
        self.text = text
        fm = self.fontMetrics()
        w, h = fm.horizontalAdvance(text) + 36, fm.height() + 20
        self.setFixedSize(w, h)
        g = video.mapToGlobal(QPoint(video.width() - w - 24, 22))
        self.move(g)
        self.update()
        self.show()
        self.raise_()
        self._hide.start(ms)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(18, 18, 18, 215))
        p.drawRoundedRect(self.rect(), 10, 10)
        p.setBrush(QColor(T.ACCENT))
        p.drawRoundedRect(QRect(0, 8, 3, self.height() - 16), 1.5, 1.5)
        p.setPen(QColor(T.TEXT))
        p.drawText(self.rect().adjusted(6, 0, 0, 0), Qt.AlignCenter, self.text)


# ── Всплывающие панели ───────────────────────────────────────────────────
class TracksPopover(Popover):
    """Субтитры и аудио в одном меню, как в «Медиаплеере» Windows."""

    def __init__(self, win):
        super().__init__(win, 300)
        self.win = win
        self.content = QVBoxLayout()
        self.content.setSpacing(1)
        self.body.addLayout(self.content)

    def _clear(self):
        while self.content.count():
            it = self.content.takeAt(0)
            if it.widget():
                it.widget().deleteLater()

    def _row(self, text, checked, fn, icon=None):
        r = OptionRow(text, checked, icon=icon)
        r.clicked.connect(lambda _=False: (fn(), QTimer.singleShot(0, self.rebuild)))
        self.content.addWidget(r)

    def rebuild(self):
        self._clear()
        e = self.win.engine
        # ── субтитры
        self.content.addWidget(section_label("Субтитры"))
        cur = e.mp.video_get_spu()
        spu = [(t, n) for t, n in e.spu_tracks() if t != -1]
        self._row("Выкл.", cur == -1 or not spu, lambda: e.mp.video_set_spu(-1))
        for tid, name in spu:
            self._row(name or f"Субтитры {tid}", tid == cur, lambda t=tid: e.mp.video_set_spu(t))
        r = OptionRow("Выберите файл субтитров…", icon="plus")
        r.clicked.connect(self._add_sub)
        self.content.addWidget(r)
        if spu and cur != -1:
            row = QHBoxLayout()
            row.setContentsMargins(8, 2, 8, 4)
            minus = QPushButton("−0.1 с")
            plus = QPushButton("+0.1 с")
            self.delay = QLabel()
            self.delay.setAlignment(Qt.AlignCenter)
            self._upd_delay()
            minus.clicked.connect(lambda: self._shift(-100000))
            plus.clicked.connect(lambda: self._shift(100000))
            row.addWidget(minus)
            row.addWidget(self.delay, 1)
            row.addWidget(plus)
            w = QWidget()
            w.setLayout(row)
            self.content.addWidget(w)
        self.content.addSpacing(4)
        self.content.addWidget(hline())
        # ── аудио
        self.content.addWidget(section_label("Аудио"))
        active = e.active_audio()
        tracks = [(t, n) for t, n in e.audio_tracks() if t != -1]
        if not tracks:
            self.content.addWidget(OptionRow("Нет дорожек"))
        for tid, name in tracks:
            self._row(name or f"Дорожка {tid}", tid in active, lambda t=tid: e.toggle_audio(t))
        if e.can_mix():
            self.content.addWidget(self._mix_row(e.mix))
        devs = e.audio_devices()[:8]
        if len(devs) > 1:
            self.content.addSpacing(4)
            self.content.addWidget(hline())
            self.content.addWidget(section_label("Устройство вывода"))
            cur_dev = e.current_audio_device()
            for dev, desc in devs:
                self._row(desc or "По умолчанию", dev == cur_dev or (not cur_dev and not dev),
                          lambda d=dev: e.set_audio_device(d))
        self.adjustSize()

    def _mix_row(self, on):
        """«Все дорожки вместе»: например, голос и звук ПК из записи — только на время просмотра."""
        e = self.win.engine
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(8, 6, 6, 4)
        lay.setSpacing(10)
        text = QVBoxLayout()
        text.setSpacing(0)
        title = QLabel("Все дорожки вместе")
        hint = QLabel("Выберите выше, какие дорожки слушать. Файл не меняется.")
        hint.setObjectName("muted")
        hint.setStyleSheet(f"color: {T.MUTED}; font-size: 11px;")
        hint.setWordWrap(True)
        text.addWidget(title)
        text.addWidget(hint)
        lay.addLayout(text, 1)
        t = Toggle(on)
        t.toggled.connect(lambda v: (e.set_mix(v), e.osd("Все аудиодорожки вместе" if v else "Одна аудиодорожка", 1200),
                                     QTimer.singleShot(0, self.rebuild)))
        lay.addWidget(t, 0, Qt.AlignVCenter)
        return w

    def _shift(self, us):
        mp = self.win.engine.mp
        mp.video_set_spu_delay(mp.video_get_spu_delay() + us)
        self._upd_delay()

    def _upd_delay(self):
        d = self.win.engine.mp.video_get_spu_delay() / 1e6
        self.delay.setText(f"Задержка {d:+.1f} с")

    def _add_sub(self):
        self.hide()
        self.win.add_subtitle()


class PlaybackPopover(Popover):
    def __init__(self, win):
        super().__init__(win, 330)
        self.win = win
        e = win.engine
        self.body.addWidget(section_label("Скорость"))
        self.rates = [0.5, 0.75, 1.0, 1.25, 1.5, 2.0]
        self.rate = Segmented(["0.5", "0.75", "1×", "1.25", "1.5", "2"], 2)
        self.rate.changed.connect(lambda i: win.set_rate(self.rates[i]))
        self.body.addWidget(self.rate)
        self.body.addWidget(section_label("Соотношение сторон"))
        self.ratios = [None, "16:9", "4:3", "21:9", "1:1"]
        self.aspect = Segmented(["Авто", "16:9", "4:3", "21:9", "1:1"], 0)
        self.aspect.changed.connect(lambda i: e.mp.video_set_aspect_ratio(self.ratios[i]))
        self.body.addWidget(self.aspect)
        self.body.addWidget(section_label("Повтор"))
        self.rep = Segmented(["Нет", "Один файл", "Вся очередь"], e.repeat)
        self.rep.changed.connect(lambda i: (setattr(e, "repeat", i), win.controls.sync_repeat()))
        self.body.addWidget(self.rep)
        self.body.addWidget(section_label("Эквалайзер"))
        self.eq = QComboBox()
        self.eq.addItem("Выключен")
        self.eq.addItems(e.eq_presets())
        self.eq.currentIndexChanged.connect(lambda i: e.set_eq(i - 1))
        self.body.addWidget(self.eq)
        self.body.addSpacing(8)
        self.body.addWidget(hline())
        snap = OptionRow("Снимок кадра  (Shift+S)", icon="camera")
        snap.clicked.connect(lambda: (self.hide(), win.snapshot()))
        sett = OptionRow("Все настройки…  (Ctrl+P)", icon="sliders")
        sett.clicked.connect(lambda: (self.hide(), win.open_settings()))
        self.body.addWidget(snap)
        self.body.addWidget(sett)

    def sync(self):
        e = self.win.engine
        if e.rate in self.rates:
            self.rate.set_index(self.rates.index(e.rate))
        self.rep.set_index(e.repeat)


# ── Диалоги ──────────────────────────────────────────────────────────────
class SettingsDialog(FramelessDialog):
    def __init__(self, win):
        super().__init__("Настройки", win)
        self.win = win
        s = win.store
        self.resize(720, 470)
        lay = QHBoxLayout(self.content)
        lay.setContentsMargins(12, 0, 18, 18)
        lay.setSpacing(18)
        nav = QVBoxLayout()
        nav.setSpacing(2)
        self.pages = QStackedWidget()
        cats = [("Общие", "sliders"), ("Воспроизведение", "play"), ("Субтитры", "subtitles"), ("Интерфейс", "sidebar")]
        self.cat_btns = []
        for i, (name, icon) in enumerate(cats):
            b = QPushButton("  " + name)
            b.setObjectName("cat")
            b.setCheckable(True)
            b.setAutoExclusive(True)
            b.setIcon(T.qicon(icon, T.ICON, 16))
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=i: self.pages.setCurrentIndex(k))
            nav.addWidget(b)
            self.cat_btns.append(b)
        nav.addStretch(1)
        navw = QWidget()
        navw.setFixedWidth(190)
        navw.setLayout(nav)
        lay.addWidget(navw)
        lay.addWidget(self.pages, 1)
        self.cat_btns[0].setChecked(True)

        def page(title):
            w = QWidget()
            v = QVBoxLayout(w)
            v.setContentsMargins(0, 0, 0, 0)
            v.setSpacing(6)
            h = QLabel(title)
            h.setObjectName("section")
            v.addWidget(h)
            self.pages.addWidget(w)
            return v

        def row(v, text, widget, hint=None):
            r = QHBoxLayout()
            r.setContentsMargins(0, 4, 0, 4)
            col = QVBoxLayout()
            col.setSpacing(0)
            col.addWidget(QLabel(text))
            if hint:
                hl = QLabel(hint)
                hl.setObjectName("muted")
                hl.setStyleSheet("font-size: 8.5pt;")
                col.addWidget(hl)
            r.addLayout(col, 1)
            r.addWidget(widget)
            v.addLayout(r)

        def toggle(key, restart=False):
            t = Toggle(s.get(key))
            t.toggled.connect(lambda v: (s.set(key, v), restart and self._restart_note()))
            return t

        v = page("ОБЩИЕ")
        row(v, "Продолжать с места остановки", toggle("resume"), "Файл откроется там, где вы закончили")
        row(v, "Вести историю просмотра", toggle("history"))
        clr = QPushButton("Очистить")
        clr.clicked.connect(lambda: (win.engine.clear_history(), clr.setText("Очищено")))
        row(v, "История и миниатюры", clr)
        v.addStretch(1)

        v = page("ВОСПРОИЗВЕДЕНИЕ")
        hw = Toggle(s.get("hw_decoding"))
        hw.toggled.connect(lambda on: (s.set("hw_decoding", on), win.engine.reset_video_mode()))
        row(v, "Аппаратное декодирование", hw, "Меньше нагрузка на процессор")
        mode = QPushButton("Подобрать заново")
        mode.clicked.connect(lambda: (win.engine.reset_video_mode(), mode.setText("Подбираю…")))
        mode_hint = QLabel()

        def show_mode(name=None):
            mode_hint.setText(f"Сейчас: {name or win.engine.video_mode()[1]}")
        show_mode()
        win.engine.videoModeChanged.connect(show_mode)
        self.finished.connect(lambda *_: win.engine.videoModeChanged.disconnect(show_mode))
        row(v, "Режим вывода видео", mode, "Если по краям видео появятся голубые полосы, плеер сам выберет другой режим")
        mode_hint.setObjectName("muted")
        mode_hint.setStyleSheet("font-size: 8.5pt;")
        v.addWidget(mode_hint)
        row(v, "Проверять края видео", toggle("video_check"), "Отключите, если режим меняется без причины")
        row(v, "Автоматически играть следующий файл", toggle("autoplay_next"))
        steps = [5, 10, 30]
        sg = Segmented(["5 с", "10 с", "30 с"], steps.index(s.get("seek_step")) if s.get("seek_step") in steps else 1)
        sg.changed.connect(lambda i: s.set("seek_step", steps[i]))
        row(v, "Шаг перемотки стрелками", sg)
        v.addStretch(1)

        v = page("СУБТИТРЫ")
        scales = [80, 100, 130, 170]
        sc = Segmented(["S", "M", "L", "XL"], scales.index(s.get("sub_scale")) if s.get("sub_scale") in scales else 1)
        sc.changed.connect(lambda i: (s.set("sub_scale", scales[i]), self._restart_note()))
        row(v, "Размер шрифта", sc)
        row(v, "Подхватывать субтитры рядом с файлом", toggle("sub_autodetect", True))
        v.addStretch(1)

        v = page("ИНТЕРФЕЙС")
        row(v, "Показывать библиотеку при запуске", toggle("show_library"))
        row(v, "Скрывать библиотеку при воспроизведении", toggle("hide_library_on_play"))
        row(v, "Подгонять окно под видео", toggle("fit_window"), "Вертикальное видео — узкое окно, фильм — без чёрных полос")
        v.addStretch(1)

        self.note = QLabel("Некоторые изменения вступят в силу после перезапуска.")
        self.note.setStyleSheet(f"color:{T.ACCENT};")
        self.note.hide()
        lay_parent = self.layout()
        foot = QHBoxLayout()
        foot.setContentsMargins(20, 0, 18, 16)
        foot.addWidget(self.note)
        foot.addStretch(1)
        done = QPushButton("Готово")
        done.setObjectName("accent")
        done.clicked.connect(self.accept)
        foot.addWidget(done)
        lay_parent.addLayout(foot)

    def _restart_note(self):
        self.note.show()


class StreamDialog(FramelessDialog):
    def __init__(self, win, text=""):
        super().__init__("Открыть сетевой поток", win)
        self.resize(520, 170)
        v = QVBoxLayout(self.content)
        v.setContentsMargins(18, 0, 18, 18)
        self.edit = QLineEdit(text)
        self.edit.setPlaceholderText("https://…, rtsp://…, udp://@…")
        v.addWidget(self.edit)
        v.addStretch(1)
        h = QHBoxLayout()
        h.addStretch(1)
        c = QPushButton("Отмена")
        c.clicked.connect(self.reject)
        o = QPushButton("Открыть")
        o.setObjectName("accent")
        o.clicked.connect(self.accept)
        o.setDefault(True)
        h.addWidget(c)
        h.addWidget(o)
        v.addLayout(h)


class AboutDialog(FramelessDialog):
    def __init__(self, win):
        super().__init__("О программе", win)
        self.resize(420, 220)
        v = QVBoxLayout(self.content)
        v.setContentsMargins(18, 0, 18, 18)
        h = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(T.icon_pixmap("logo", T.ACCENT, 56, 2.0))
        h.addWidget(logo)
        h.addSpacing(12)
        import vlc
        t = QLabel(f"<b style='font-size:13pt'>{APP}</b><br>"
                   f"<span style='color:{T.MUTED}'>Современный интерфейс поверх движка VLC<br>"
                   f"libVLC {vlc.libvlc_get_version().decode()}</span>")
        h.addWidget(t, 1)
        v.addLayout(h)
        v.addStretch(1)
        ok = QPushButton("Закрыть")
        ok.clicked.connect(self.accept)
        v.addWidget(ok, 0, Qt.AlignRight)


# ── Главное окно ─────────────────────────────────────────────────────────
class MainWindow(QWidget):
    def __init__(self, files):
        super().__init__(None, Qt.FramelessWindowHint | Qt.Window)
        self.setWindowTitle(APP)
        self.setWindowIcon(T.qicon("logo", T.ACCENT, 64))
        self.setAcceptDrops(True)
        self.setMinimumSize(480, 360)
        self.store = Store()
        self.engine = Engine(self.store)
        self._maxed = False
        self._normal_geo = None
        self._fs = False
        self._lib_before_fs = False

        root = QVBoxLayout(self)
        # Поля по краям — «ручки» для изменения размера: видео (окно libVLC) их не перекрывает.
        root.setContentsMargins(FRAME, FRAME, FRAME, FRAME)
        root.setSpacing(0)
        self.titlebar = TitleBar(self)
        root.addWidget(self.titlebar)
        body = QHBoxLayout()
        body.setSpacing(0)
        self.rail = Rail()
        self.library = LibraryPanel(self.engine, self.store)
        self.stack = QStackedWidget()
        self.home = HomePage(self.store)
        self.video = VideoSurface(self)
        self.stack.addWidget(self.home)
        self.stack.addWidget(self.video)
        body.addWidget(self.rail)
        body.addWidget(self.library)
        body.addWidget(self.stack, 1)
        root.addLayout(body, 1)
        self.controls = ControlBar(self)
        root.addWidget(self.controls)
        self.root_layout = root
        self.floating = FloatingHost(self)
        self.osd = OsdWindow(self)
        self.engine.osdRequested.connect(self._show_osd)

        self._attach_video()
        self.engine.playerRecreated.connect(self._attach_video)
        self.engine.grab_video = self._grab_video
        self.setMouseTracking(True)

        self.tracks_pop = TracksPopover(self)
        self.play_pop = PlaybackPopover(self)

        # сигналы
        e = self.engine
        e.currentChanged.connect(self._on_current)
        e.stopped.connect(self._on_stopped)
        e.recentChanged.connect(lambda: self.stack.currentWidget() is self.home and self.home.refresh())
        e.error.connect(self.toast)
        self.rail.sectionClicked.connect(self._rail_clicked)
        self.library.sectionChanged.connect(self._section_changed)
        self.library.playFiles.connect(self.play_files)
        self.library.enqueueFiles.connect(self.engine.enqueue)
        self.library.playQueueIndex.connect(self.engine.play_index)
        self.library.openUrl.connect(self.open_url)
        self.home.openFile.connect(self.open_file)
        self.home.openFolder.connect(self.open_folder)
        self.home.openStream.connect(self.open_stream)
        self.home.playPath.connect(lambda p: self.play_files([p], 0))
        self.video.clicked.connect(self.toggle_play)
        self.video.doubleClicked.connect(self.toggle_fullscreen)

        self._build_actions()

        self._fit_key = None
        self.timer = QTimer(self, interval=200)
        self.timer.timeout.connect(self._tick)
        self.timer.start()
        self._last_cursor = QPoint()
        self._idle = 0

        self.rail.set_current("videos")
        self.library.setVisible(self.store.get("show_library"))
        self.titlebar.side.setChecked(self.library.isVisible())
        self._section_changed("videos")
        self.stack.setCurrentWidget(self.home)
        self.home.refresh()
        self.resize(1240, 760)

        if files:
            QTimer.singleShot(100, lambda: self.open_paths(files))
        if os.environ.get("VLCMODERN_SELFTEST"):
            QTimer.singleShot(int(os.environ.get("VLCMODERN_SELFTEST_DELAY", "8000")), self._selftest)

    def _attach_video(self):
        wid = int(self.video.winId())
        if IS_WIN:
            self.engine.mp.set_hwnd(wid)
        elif IS_MAC:
            self.engine.mp.set_nsobject(wid)
        else:
            self.engine.mp.set_xwindow(wid)

    def _grab_video(self):
        """Снимок области видео с экрана и где в нём лежит картинка — для проверки краёв."""
        import videocheck
        v = self.video
        if not v.isVisible() or self.isMinimized():
            return None, None
        top_left = v.mapToGlobal(QPoint(0, 0))
        scr = QGuiApplication.screenAt(top_left) or QGuiApplication.primaryScreen()
        g = scr.geometry()
        dpr = scr.devicePixelRatio()
        img = scr.grabWindow(0, top_left.x() - g.x(), top_left.y() - g.y(), v.width(), v.height()).toImage()
        try:
            vw, vh = self.engine.mp.video_get_size(0) or (0, 0)
        except Exception:
            vw = vh = 0
        return img, videocheck.picture_rect(img.width() or round(v.width() * dpr),
                                            img.height() or round(v.height() * dpr), vw, vh)

    # ── самопроверка для сборок на GitHub Actions (Linux/macOS) ──────────────
    def _selftest(self):
        e = self.engine
        self._st = {"platform": sys.platform, "state": str(e.mp.get_state()), "has_vout": e.mp.has_vout(),
                    "time_ms": e.mp.get_time(), "audio_tracks": e.audio_tracks(), "can_mix": e.can_mix(),
                    "window": [self.width(), self.height()], "video_area": [self.stack.width(), self.stack.height()]}
        try:
            self._st["video_size"] = list(e.mp.video_get_size(0))
        except Exception as ex:
            self._st["video_size"] = str(ex)
        if e.can_mix():
            e.set_mix(True)
        QTimer.singleShot(3000, self._selftest_done)

    def _selftest_done(self):
        import json
        e = self.engine
        out = os.environ["VLCMODERN_SELFTEST"]
        self._st["mix_active"] = e.active_audio()
        self._st["companions_playing"] = [str(c["mp"].get_state()) for c in e._comps]
        self._st["time_ms_after"] = e.mp.get_time()
        self._st["video_mode"] = e.video_mode()[0]
        self._st["edge_check"] = e.last_edge_check
        try:
            QGuiApplication.primaryScreen().grabWindow(0).save(out + ".png")
        except Exception as ex:
            self._st["screenshot_error"] = str(ex)
        Path(out).write_text(json.dumps(self._st, ensure_ascii=False, indent=1), encoding="utf-8")
        self.close()   # выход тем же путём, что и по кнопке «Закрыть»

    # ── оконная механика (рамка нарисована нами) ───────────────────────────
    def showEvent(self, e):
        super().showEvent(e)
        if not IS_WIN:
            return
        # кнопки свёртывания у безрамочного окна — чтобы клик по панели задач сворачивал его
        hwnd = int(self.winId())
        GWL_STYLE = -16
        style = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_STYLE)
        ctypes.windll.user32.SetWindowLongW(hwnd, GWL_STYLE, style | 0x00020000)  # WS_MINIMIZEBOX
        # скруглённые углы Windows 11
        try:
            pref = ctypes.c_int(2)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(pref), 4)
        except Exception:
            pass

    _EDGE_CURSOR = {}

    def _qt_edges(self, ht):
        E = Qt.Edge
        return {HTLEFT: E.LeftEdge, HTRIGHT: E.RightEdge, HTTOP: E.TopEdge, HTBOTTOM: E.BottomEdge,
                HTTOPLEFT: E.TopEdge | E.LeftEdge, HTTOPRIGHT: E.TopEdge | E.RightEdge,
                HTBOTTOMLEFT: E.BottomEdge | E.LeftEdge, HTBOTTOMRIGHT: E.BottomEdge | E.RightEdge}[ht]

    # Linux/macOS: края окна тянем через Qt (на Windows — WM_NCHITTEST ниже)
    def mouseMoveEvent(self, e):
        if not IS_WIN and not e.buttons():
            ht = self.edge_at(e.globalPosition().toPoint())
            shape = {HTLEFT: Qt.SizeHorCursor, HTRIGHT: Qt.SizeHorCursor, HTTOP: Qt.SizeVerCursor,
                     HTBOTTOM: Qt.SizeVerCursor, HTTOPLEFT: Qt.SizeFDiagCursor, HTBOTTOMRIGHT: Qt.SizeFDiagCursor,
                     HTTOPRIGHT: Qt.SizeBDiagCursor, HTBOTTOMLEFT: Qt.SizeBDiagCursor}.get(ht)
            if shape is None:
                self.unsetCursor()
            else:
                self.setCursor(shape)
        super().mouseMoveEvent(e)

    def mousePressEvent(self, e):
        if not IS_WIN and e.button() == Qt.LeftButton:
            ht = self.edge_at(e.globalPosition().toPoint())
            h = self.windowHandle()
            if ht and h is not None:
                h.startSystemResize(self._qt_edges(ht))
                return
        super().mousePressEvent(e)

    def edge_at(self, gpos):
        if self._fs or self._maxed:
            return 0
        p = self.mapFromGlobal(gpos)
        w, h = self.width(), self.height()
        l, r, t, b = p.x() < EDGE, p.x() >= w - EDGE, p.y() < EDGE, p.y() >= h - EDGE
        if t and l: return HTTOPLEFT
        if t and r: return HTTOPRIGHT
        if b and l: return HTBOTTOMLEFT
        if b and r: return HTBOTTOMRIGHT
        if l: return HTLEFT
        if r: return HTRIGHT
        if t: return HTTOP
        if b: return HTBOTTOM
        return 0

    def nativeEvent(self, et, message):
        if bytes(et) == b"windows_generic_MSG":
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == WM_NCHITTEST:
                gpos = QCursor.pos()
                edge = self.edge_at(gpos)
                if edge:
                    return True, edge
                if not self._fs and self.titlebar.isVisible():
                    lp = self.titlebar.mapFromGlobal(gpos)
                    if self.titlebar.rect().contains(lp) and self.titlebar.is_drag_area(self.titlebar.childAt(lp)):
                        return True, HTCAPTION
            elif msg.message == 0x00A3:  # WM_NCLBUTTONDBLCLK по шапке
                self.toggle_maximize()
                return True, 0
            elif msg.message == 0x00A1 and msg.wParam == HTCAPTION and self._maxed:  # тянем развернутое окно
                gp = QCursor.pos()
                geo = self._normal_geo or QRect(0, 0, 1240, 760)
                frac = (gp.x() - self.x()) / max(1, self.width())
                self._maxed = False
                self.titlebar.btn_max.set_icon("maximize")
                self._update_frame()
                self.setGeometry(int(gp.x() - geo.width() * frac), gp.y() - 18, geo.width(), geo.height())
        return super().nativeEvent(et, message)

    def _update_frame(self):
        m = 0 if (self._fs or self._maxed) else FRAME
        self.root_layout.setContentsMargins(m, m, m, m)

    def toggle_maximize(self):
        if self._fs:
            return
        if self._maxed:
            self._maxed = False
            if self._normal_geo:
                self.setGeometry(self._normal_geo)
            self.titlebar.btn_max.set_icon("maximize")
        else:
            self._normal_geo = self.geometry()
            self._maxed = True
            self.setGeometry(self.screen().availableGeometry())
            self.titlebar.btn_max.set_icon("restore")
        self._update_frame()

    def fit_to_video(self, vw, vh):
        """Окно под форму видео: вертикальное — узкое и высокое, фильм — без чёрных полос."""
        if self._fs or self._maxed or self.isMinimized() or not self.store.get("fit_window"):
            return
        a = vw / vh
        scr = self.screen().availableGeometry()
        cw = self.width() - self.stack.width()     # шапка, панели и рамка вокруг видео
        ch = self.height() - self.stack.height()
        maxw = int(scr.width() * 0.92) - cw
        maxh = int(scr.height() * 0.92) - ch
        h = max(self.stack.height(), 360)          # размер, который выбрал пользователь, сохраняем по высоте
        w = h * a
        minw = self.minimumWidth() - cw
        if w < minw:
            w, h = minw, minw / a
        if w > maxw:
            w, h = maxw, maxw / a
        if h > maxh:
            h, w = maxh, maxh * a
        W, H = max(self.minimumWidth(), round(w) + cw), max(self.minimumHeight(), round(h) + ch)
        c = self.geometry().center()
        x = min(max(scr.left(), c.x() - W // 2), scr.right() + 1 - W)
        y = min(max(scr.top(), c.y() - H // 2), scr.bottom() + 1 - H)
        self.setGeometry(x, y, W, H)

    def toggle_fullscreen(self):
        if not self._fs:
            self._fs = True
            self._pre_fs_geo = self.geometry()
            self._lib_before_fs = self.library.isVisible()
            self.titlebar.hide()
            self.rail.hide()
            self.library.hide()
            self.root_layout.removeWidget(self.controls)
            self.controls.floating = True
            self.floating.lay.addWidget(self.controls)
            self._update_frame()
            self.showFullScreen()
            self.titlebar.btn_fs.set_icon("exit-fullscreen")
            self.controls.fs.set_icon("exit-fullscreen")
            QTimer.singleShot(50, self._show_floating)
        else:
            self._fs = False
            self.floating.hide()
            self.floating.lay.removeWidget(self.controls)
            self.controls.floating = False
            self.root_layout.addWidget(self.controls)
            self.controls.show()
            self.titlebar.show()
            self.rail.show()
            self.library.setVisible(self._lib_before_fs)
            self._update_frame()
            self.showNormal()
            self.controls.fs.set_icon("fullscreen")
            if self._maxed:
                self.setGeometry(self.screen().availableGeometry())
            else:
                self.setGeometry(self._pre_fs_geo)
            self.titlebar.btn_fs.set_icon("fullscreen")
            self.unsetCursor()
            self.video.unsetCursor()

    def _show_floating(self):
        if not self._fs:
            return
        scr = self.screen().geometry()
        w = min(scr.width() - 120, 1180)
        h = ControlBar.HEIGHT + 8
        self.floating.setFixedSize(w, h)
        self.floating.move(scr.center().x() - w // 2, scr.bottom() - h - 28)
        self.floating.show()
        self.floating.raise_()
        self._idle = 0
        self.video.unsetCursor()

    # ── действия, меню, горячие клавиши ──────────────────────────────────
    def _act(self, text, icon, shortcut, slot):
        a = QAction(T.qicon(icon), text, self)
        if shortcut:
            a.setShortcut(QKeySequence(shortcut))
            a.setShortcutContext(Qt.WindowShortcut)
        a.triggered.connect(slot)
        self.addAction(a)
        return a

    def _build_actions(self):
        A = self._act
        self.a_open = A("Открыть файл", "file", "Ctrl+O", self.open_file)
        self.a_multi = A("Открыть несколько файлов", "files", "Ctrl+Shift+O", lambda: self.open_file(True))
        self.a_dir = A("Открыть папку", "folder", "Ctrl+F", self.open_folder)
        self.a_disc = A("Открыть диск", "disc", "Ctrl+D", self.open_disc)
        self.a_net = A("Открыть сетевой поток", "network", "Ctrl+N", self.open_stream)
        self.a_clip = A("Открыть ссылку из буфера", "link", "Ctrl+V", self.open_clipboard)
        self.a_save = A("Сохранить очередь в файл", "save", "Ctrl+Y", self.save_playlist)
        self.a_snap = A("Снимок кадра", "camera", "Shift+S", self.snapshot)
        self.a_sub = A("Добавить субтитры", "subtitles", "", self.add_subtitle)
        self.a_set = A("Настройки", "settings", "Ctrl+P", self.open_settings)
        self.a_about = A("О программе", "info", "Shift+F1", lambda: AboutDialog(self).exec())
        self.a_quit = A("Выход", "close", "Ctrl+Q", self.close)
        A("Библиотека", "sidebar", "Ctrl+L", self.toggle_library)
        A("Стоп", "close", "S", self.engine.stop)

        keys = {
            "Space": self.toggle_play, "K": self.toggle_play, "Media Play": self.toggle_play,
            "F": self.toggle_fullscreen, "F11": self.toggle_fullscreen, "Esc": self._esc,
            "Right": lambda: self._seek(1), "Left": lambda: self._seek(-1),
            "Shift+Right": lambda: self._seek(1, 3), "Shift+Left": lambda: self._seek(-1, 3),
            "L": lambda: self._seek(1), "J": lambda: self._seek(-1),
            "Up": lambda: self.set_volume(self.engine.volume + 5, osd=True),
            "Down": lambda: self.set_volume(self.engine.volume - 5, osd=True),
            "M": self.toggle_mute, "N": self.engine.next, "P": self.engine.prev,
            "Media Next": self.engine.next, "Media Previous": self.engine.prev,
            "]": lambda: self.set_rate(min(4.0, round(self.engine.rate + 0.25, 2))),
            "[": lambda: self.set_rate(max(0.25, round(self.engine.rate - 0.25, 2))),
            "=": lambda: self.set_rate(1.0),
            "V": self.cycle_subs, "B": self.cycle_audio,
            ".": lambda: self.engine.mp.next_frame(),
        }
        for k, fn in keys.items():
            sc = QShortcut(QKeySequence(k), self)
            sc.setContext(Qt.WindowShortcut)
            sc.activated.connect(fn)

    def _menu(self):
        m = styled_menu(self)
        for a in (self.a_open, self.a_multi, self.a_dir, self.a_disc, self.a_net, self.a_clip):
            m.addAction(a)
        rec = m.addMenu(T.qicon("recent"), "Недавние")
        rec.setWindowFlags(rec.windowFlags() | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        rec.setAttribute(Qt.WA_TranslucentBackground)
        items = self.store.recent()[:12]
        for r in items:
            rec.addAction(r.get("title") or display_name(r["path"]), lambda p=r["path"]: self.play_files([p], 0))
        if not items:
            rec.addAction("Пусто").setEnabled(False)
        m.addSeparator()
        for a in (self.a_save, self.a_snap, self.a_sub):
            m.addAction(a)
        m.addSeparator()
        for a in (self.a_set, self.a_about, self.a_quit):
            m.addAction(a)
        return m

    def show_main_menu(self):
        b = self.titlebar.more
        self._menu().exec(b.mapToGlobal(QPoint(0, b.height() + 4)))

    def show_main_menu_at_logo(self):
        b = self.titlebar.logo
        self._menu().exec(b.mapToGlobal(QPoint(0, b.height() + 4)))

    def context_menu(self, gpos):
        e = self.engine
        m = styled_menu(self)
        m.addAction(T.qicon("pause" if e.is_playing() else "play"), "Пауза" if e.is_playing() else "Воспроизвести", self.toggle_play)
        m.addAction(T.qicon("prev"), "Предыдущий", e.prev)
        m.addAction(T.qicon("next"), "Следующий", e.next)
        m.addSeparator()
        m.addAction(T.qicon("fullscreen"), "Выйти из полноэкранного" if self._fs else "Во весь экран", self.toggle_fullscreen)
        m.addAction(self.a_snap)
        m.addAction(self.a_sub)
        m.addSeparator()
        m.addAction(self.a_open)
        m.addAction(self.a_set)
        m.exec(gpos)

    # ── открытие ─────────────────────────────────────────────────────────
    def _media_filter(self):
        v = " ".join("*" + x for x in sorted(VIDEO_EXT))
        a = " ".join("*" + x for x in sorted(AUDIO_EXT))
        pl = " ".join("*" + x for x in sorted(PLAYLIST_EXT))
        return f"Медиафайлы ({v} {a} {pl});;Видео ({v});;Аудио ({a});;Все файлы (*)"

    def open_file(self, multi=False):
        start = self.store.s.value("last_dir", os.path.expanduser("~"))
        if multi:
            files, _ = QFileDialog.getOpenFileNames(self, "Открыть файлы", start, self._media_filter())
        else:
            f, _ = QFileDialog.getOpenFileName(self, "Открыть файл", start, self._media_filter())
            files = [f] if f else []
        if files:
            self.store.s.setValue("last_dir", str(Path(files[0]).parent))
            if multi:
                self.play_files(files, 0)
            else:
                self.play_with_siblings(files[0])

    def play_with_siblings(self, path):
        """Открыть файл и поставить в очередь остальные из той же папки — как серии сезона."""
        folder = Path(path).parent
        try:
            sib = sorted((str(p) for p in folder.iterdir() if p.is_file() and is_media(p.name)
                          and p.suffix.lower() not in PLAYLIST_EXT), key=lambda s: natural_key(Path(s).name))
        except OSError:
            sib = []
        path = str(Path(path))
        if path in sib:
            self.play_files(sib, sib.index(path))
        else:
            self.play_files([path], 0)

    def open_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Открыть папку", self.store.s.value("last_dir", ""))
        if d:
            self.store.s.setValue("last_dir", d)
            self.library._play_folder(d)

    def open_disc(self):
        d = QFileDialog.getExistingDirectory(self, "Выберите привод или папку DVD/Blu-ray", "")
        if d:
            self.play_files([f"dvd:///{d}"], 0)

    def open_stream(self):
        dlg = StreamDialog(self)
        if dlg.exec() and dlg.edit.text().strip():
            self.open_url(dlg.edit.text().strip())

    def open_url(self, url):
        self.store.add_stream(url)
        self.play_files([url], 0)

    def open_clipboard(self):
        t = QGuiApplication.clipboard().text().strip()
        if t:
            if os.path.exists(t):
                self.play_with_siblings(t)
            else:
                self.open_url(t)

    def play_files(self, files, start=0):
        files = [str(f) for f in files if f]
        if files:
            self.engine.set_queue(files, start)

    def add_subtitle(self):
        cur = self.engine.current()
        start = str(Path(cur).parent) if cur and os.path.exists(cur) else ""
        exts = " ".join("*" + x for x in sorted(SUB_EXT))
        f, _ = QFileDialog.getOpenFileName(self, "Файл субтитров", start, f"Субтитры ({exts});;Все файлы (*)")
        if f and self.engine.add_subtitle(f):
            self.engine.osd("Субтитры добавлены")

    def save_playlist(self):
        if not self.engine.queue:
            self.toast("Очередь пуста")
            return
        f, _ = QFileDialog.getSaveFileName(self, "Сохранить очередь", "playlist.m3u8", "Плейлист (*.m3u8)")
        if f:
            Path(f).write_text("#EXTM3U\n" + "\n".join(self.engine.queue) + "\n", encoding="utf-8")

    def snapshot(self):
        if not self.engine.mp.has_vout():
            return
        out = self.engine.snapshot()
        if out:
            self.engine.osd("Снимок сохранён в «Изображения»")

    def open_settings(self):
        SettingsDialog(self).exec()

    # ── управление воспроизведением ──────────────────────────────────────
    def toggle_play(self):
        if self.engine.current() is None:
            self.open_file()
        else:
            self.engine.toggle()

    def _seek(self, direction, mult=1):
        step = self.store.get("seek_step") * 1000 * mult
        self.engine.seek_rel(direction * step)
        t = max(0, self.engine.mp.get_time())
        ln = self.engine.mp.get_length()
        self.engine.osd(f"{'»' if direction > 0 else '«'}  {fmt_time(t)} / {fmt_time(ln)}", 900)

    def set_volume(self, v, osd=False):
        self.engine.set_volume(v)
        if self.engine.muted and v > 0:
            self.toggle_mute()
        self.controls.vol.set_value(self.engine.volume)
        if osd:
            self.engine.osd(f"Громкость {self.engine.volume}%", 900)

    def toggle_mute(self):
        self.engine.set_muted(not self.engine.muted)
        self.controls.vol.muted = self.engine.muted
        self.controls.vol.update()
        self.controls.mute.set_icon("mute" if self.engine.muted else "volume")
        self.engine.osd("Звук выключен" if self.engine.muted else f"Громкость {self.engine.volume}%", 900)

    def set_rate(self, r):
        self.engine.set_rate(r)
        self.engine.osd(f"Скорость {r:g}×", 900)
        self.play_pop.sync()

    def cycle_subs(self):
        tr = self.engine.spu_tracks()
        if not tr:
            return
        ids = [t for t, _ in tr]
        cur = self.engine.mp.video_get_spu()
        nxt = ids[(ids.index(cur) + 1) % len(ids)] if cur in ids else ids[0]
        self.engine.mp.video_set_spu(nxt)
        name = dict(tr).get(nxt, "")
        self.engine.osd("Субтитры: выкл" if nxt == -1 else f"Субтитры: {name}", 1200)

    def cycle_audio(self):
        tr = self.engine.audio_tracks()
        ids = [t for t, _ in tr if t != -1]
        if not ids:
            return
        cur = self.engine.mp.audio_get_track()
        nxt = ids[(ids.index(cur) + 1) % len(ids)] if cur in ids else ids[0]
        if self.engine.mix:
            self.engine.set_mix(False)   # клавиша B — перебор по одной дорожке
        self.engine.set_active_audio([nxt])
        self.engine.osd(f"Аудио: {dict(tr).get(nxt, '')}", 1200)

    def show_tracks(self, anchor):
        if self.tracks_pop.just_closed():
            return
        self.tracks_pop.rebuild()
        self.tracks_pop.popup_above(anchor)

    def skip(self, sec):
        if self.engine.current() is None:
            return
        self.engine.seek_rel(sec * 1000)
        t = max(0, self.engine.mp.get_time())
        self.engine.osd(f"{'»' if sec > 0 else '«'}  {fmt_time(t)} / {fmt_time(self.engine.mp.get_length())}", 900)

    def shuffle_queue(self):
        if len(self.engine.queue) > 1:
            self.engine.shuffle()
            self.engine.osd("Очередь перемешана", 1000)

    def cycle_repeat(self):
        e = self.engine
        e.repeat = {0: 2, 2: 1, 1: 0}[e.repeat]     # выкл. → вся очередь → один файл
        self.controls.sync_repeat()
        self.play_pop.sync()
        e.osd(("Повтор выключен", "Повтор: один файл", "Повтор: вся очередь")[e.repeat], 1000)

    def show_playback(self, anchor):
        if self.play_pop.just_closed():
            return
        self.play_pop.sync()
        self.play_pop.popup_above(anchor)

    def show_queue(self):
        if self._fs:
            self.toggle_fullscreen()
        if self.library.isVisible() and self.library.section == "queue":
            self.toggle_library()
            return
        self.library.show()
        self.titlebar.side.setChecked(True)
        self.rail.set_current("queue")
        self.library.set_section("queue")

    def _esc(self):
        if self._fs:
            self.toggle_fullscreen()

    def toggle_library(self):
        if self._fs:
            return
        self.library.setVisible(not self.library.isVisible())
        self.titlebar.side.setChecked(self.library.isVisible())

    def _rail_clicked(self, key):
        if self.library.isVisible() and self.library.section == key:
            self.toggle_library()
            return
        self.library.show()
        self.titlebar.side.setChecked(True)
        self.library.set_section(key)

    def _section_changed(self, key):
        self.rail.set_current(key)
        self.titlebar.set_crumb(SECTION_ICON[key], SECTION_TITLE[key])

    def _show_osd(self, text, ms):
        if self.stack.currentWidget() is self.video and self.isVisible() and not self.isMinimized():
            self.osd.show_text(text, ms, self.video)

    def moveEvent(self, e):
        super().moveEvent(e)
        self.osd.hide()

    def toast(self, text):
        if self.stack.currentWidget() is self.video:
            self.engine.osd(text, 2500)
        else:
            m = QMessageBox(QMessageBox.Warning, APP, text, QMessageBox.Ok, self)
            m.exec()

    # ── состояние ────────────────────────────────────────────────────────
    def _on_current(self):
        self.stack.setCurrentWidget(self.video)
        self.titlebar.set_title(self.engine.title)
        if self.store.get("hide_library_on_play") and self.library.isVisible() and self.library.section != "queue":
            self.library.hide()
            self.titlebar.side.setChecked(False)
        if self.tracks_pop.isVisible():
            self.tracks_pop.rebuild()

    def _on_stopped(self):
        if self._fs:
            self.toggle_fullscreen()
        self.stack.setCurrentWidget(self.home)
        self.home.refresh()
        self.titlebar.set_title(APP)
        self.controls.seek.set_value(0)
        self.controls.seek.enabled_seek = False
        self.controls.t_cur.setText("00:00:00")
        self.controls.t_len.setText("00:00:00")
        self.controls.play.set_playing(False)

    def _tick(self):
        e = self.engine
        c = self.controls
        c.play.set_playing(e.is_playing())
        if e.current() is not None:
            ln = e.mp.get_length()
            t = e.mp.get_time()
            c.seek.length_ms = max(0, ln)
            c.seek.enabled_seek = ln > 0
            c.seek.set_value(e.mp.get_position() if ln > 0 else 0)
            c.t_cur.setText(fmt_time(t))
            c.t_len.setText(fmt_time(ln) if ln > 0 else "--:--:--")
            key = (e.index, e.current())
            if key != self._fit_key and e.mp.has_vout():
                try:
                    vw, vh = e.mp.video_get_size(0) or (0, 0)
                except Exception:
                    vw = vh = 0
                if vw and vh:
                    self._fit_key = key
                    self.fit_to_video(vw, vh)
        if self._fs:
            pos = QCursor.pos()
            over = self.floating.isVisible() and self.floating.geometry().contains(pos)
            popup = self.tracks_pop.isVisible() or self.play_pop.isVisible()
            if pos != self._last_cursor:
                self._last_cursor = pos
                if not self.floating.isVisible():
                    self._show_floating()
                self._idle = 0
                self.video.unsetCursor()
            elif not over and not popup and e.is_playing():
                self._idle += 1
                if self._idle >= 13 and self.floating.isVisible():
                    self.floating.hide()
                    self.video.setCursor(Qt.BlankCursor)

    # ── перетаскивание файлов ────────────────────────────────────────────
    def dragEnterEvent(self, ev):
        if ev.mimeData().hasUrls() or ev.mimeData().hasText():
            ev.acceptProposedAction()

    def dropEvent(self, ev):
        md = ev.mimeData()
        paths = []
        for u in md.urls():
            if u.isLocalFile():
                paths.append(u.toLocalFile())
            else:
                paths.append(u.toString())
        if not paths and md.hasText():
            paths = [md.text().strip()]
        local = [p for p in paths if os.path.exists(p)]
        subs = [p for p in local if Path(p).suffix.lower() in SUB_EXT]
        if subs and self.engine.current():
            for s in subs:
                self.engine.add_subtitle(s)
            self.engine.osd("Субтитры добавлены")
            return
        self.open_paths(paths)

    def open_paths(self, paths):
        """Файлы/папки из перетаскивания или командной строки («Открыть с помощью»)."""
        files = []
        for p in paths:
            if os.path.isdir(p):
                for dp, dn, fn in os.walk(p):
                    dn.sort(key=natural_key)
                    files += [os.path.join(dp, f) for f in sorted(fn, key=natural_key) if is_media(f)]
            elif not os.path.exists(p) or is_media(p):
                files.append(p)
        if len(files) == 1 and os.path.isfile(files[0]):
            self.play_with_siblings(files[0])
        elif files:
            self.play_files(files, 0)

    def closeEvent(self, ev):
        self.engine.save_progress()
        self.engine._sync.stop()
        for mp in self.engine._players():
            mp.audio_set_mute(True)   # сам процесс завершится в main() сразу после выхода из цикла
        self.floating.close()
        super().closeEvent(ev)

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(T.SURFACE))   # рамка того же цвета, что шапка и панель


class _FileOpenFilter(QObject):
    """macOS: «Открыть с помощью» и перетаскивание на значок в Dock приходят событием FileOpen."""

    def __init__(self, app, win):
        super().__init__(app)
        self.win = win

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.FileOpen:
            path = ev.file() or ev.url().toString()
            if path:
                self.win.open_paths([path])
                self.win.raise_()
                self.win.activateWindow()
            return True
        return False


def linux_integrate():
    """AppImage: значок в меню приложений и пункт «Открыть с помощью» для видео и музыки."""
    try:
        import install
        from engine import AUDIO_EXT, VIDEO_EXT  # noqa: F401
        home = Path.home()
        apps = home / ".local" / "share" / "applications"
        icons = home / ".local" / "share" / "icons" / "hicolor" / "256x256" / "apps"
        apps.mkdir(parents=True, exist_ok=True)
        icons.mkdir(parents=True, exist_ok=True)
        icon = icons / "vlc-modern.png"
        if not icon.exists():
            icon.write_bytes(install._png(256))
        mimes = ("video/mp4;video/x-matroska;video/webm;video/quicktime;video/x-msvideo;video/mpeg;video/x-flv;"
                 "video/x-ms-wmv;video/mp2t;video/3gpp;video/ogg;audio/mpeg;audio/flac;audio/x-wav;audio/ogg;"
                 "audio/mp4;audio/aac;audio/x-matroska;audio/opus;")
        text = "\n".join([
            "[Desktop Entry]", "Type=Application", "Name=VLC Modern", "Comment=Современный медиаплеер",
            f"Exec=\"{os.environ['APPIMAGE']}\" %F", "Icon=vlc-modern", "Terminal=false",
            "Categories=AudioVideo;Player;Video;", f"MimeType={mimes}", ""])
        f = apps / "vlc-modern.desktop"
        if not f.exists() or f.read_text(encoding="utf-8") != text:
            f.write_text(text, encoding="utf-8")
    except Exception:
        pass


def setup_command(app) -> int:
    """--register (вызывает установщик) и --uninstall («Удалить» в Параметрах Windows)."""
    import install
    if "--register" in sys.argv:
        install.install(desktop_shortcut="--no-desktop" not in sys.argv)
        # Прогрев: первый запуск движка после установки медленный (Windows проверяет новые файлы).
        # Пусть это случится сейчас, под полоской установщика, а не когда человек открывает видео.
        try:
            Engine(Store())
        except Exception:
            pass
        return 0
    quiet = "--quiet" in sys.argv
    if not quiet:
        box = QMessageBox(QMessageBox.Question, "Удаление VLC Modern",
                          "Удалить VLC Modern с этого компьютера?\n\n"
                          "История просмотра и настройки сохранятся — на случай, если вы установите плеер снова.",
                          QMessageBox.Yes | QMessageBox.No)
        box.setWindowIcon(T.qicon("logo", T.ACCENT, 64))
        box.button(QMessageBox.Yes).setText("Удалить")
        box.button(QMessageBox.No).setText("Отмена")
        if box.exec() != QMessageBox.Yes:
            return 1
    install.uninstall()
    if install.FROZEN:
        install.remove_folder_after_exit()
    if not quiet:
        done = QMessageBox(QMessageBox.Information, "Удаление VLC Modern", "VLC Modern удалён.", QMessageBox.Ok)
        done.setWindowIcon(T.qicon("logo", T.ACCENT, 64))
        done.exec()
    return 0


def main():
    if IS_WIN:
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("VLCModern.Player")
        except Exception:
            pass
    elif not IS_MAC:
        # libVLC рисует видео только в окно X11; в сеансе Wayland Qt пойдёт через XWayland.
        os.environ.setdefault("QT_QPA_PLATFORM", "xcb")
    # Видео живёт в отдельном системном окне. Без этого флага Qt делает «родными» и соседние виджеты,
    # и шапка перестаёт отвечать Windows, что за неё можно тянуть окно.
    QApplication.setAttribute(Qt.AA_DontCreateNativeWidgetSiblings)
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName("VLCModern")
    app.setOrganizationName("VLCModern")
    app.setStyle("Fusion")
    pal = QPalette()
    for role, col in ((QPalette.Window, T.SURFACE), (QPalette.Base, T.ELEV), (QPalette.Text, T.TEXT),
                      (QPalette.WindowText, T.TEXT), (QPalette.Button, "#262626"), (QPalette.ButtonText, T.TEXT),
                      (QPalette.Highlight, T.ACCENT), (QPalette.HighlightedText, T.ON_ACCENT),
                      (QPalette.ToolTipBase, "#1f1f1f"), (QPalette.ToolTipText, T.TEXT)):
        pal.setColor(role, QColor(col))
    app.setPalette(pal)
    chevron = T.write_asset_icons(data_dir() / "assets")
    app.setStyleSheet(T.stylesheet(chevron))
    if IS_WIN and ("--register" in sys.argv or "--uninstall" in sys.argv):
        os._exit(setup_command(app))
    if os.environ.get("APPIMAGE"):
        linux_integrate()
    files = [a for a in sys.argv[1:] if not a.startswith("-")]
    w = MainWindow(files)
    if IS_MAC:
        app.installEventFilter(_FileOpenFilter(app, w))
    w.show()
    code = app.exec()
    # libVLC иногда подвисает при сборке мусора на выходе — завершаемся сразу.
    # (В собранной версии консоли нет и sys.stdout == None.)
    for stream in (sys.stdout, sys.stderr):
        if stream is not None:
            try:
                stream.flush()
            except Exception:
                pass
    if IS_WIN:
        # os._exit на Windows всё равно выгружает библиотеки (DLL_PROCESS_DETACH), пока потоки
        # libVLC ещё работают, — отсюда падение при закрытии. TerminateProcess этого не делает.
        k32 = ctypes.windll.kernel32
        k32.TerminateProcess(ctypes.c_void_p(k32.GetCurrentProcess()), code)
    os._exit(code)


if __name__ == "__main__":
    main()
