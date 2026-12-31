"""Vorobix: a modern player on top of the VLC engine (libVLC)."""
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

import i18n
import theme as T
import videocheck
from i18n import tr
from engine import SUB_EXT, VIDEO_EXT, AUDIO_EXT, PLAYLIST_EXT, Engine, Store, data_dir, display_name, is_media, natural_key
from library import SECTION_ICON, SECTION_TITLE, HomePage, LibraryPanel, Rail, styled_menu
from widgets import (FramelessDialog, IconButton, OptionRow, PlayButton, Popover, SeekBar, Segmented, Toggle,
                     VolumeBar, fmt_time, hline, section_label)

APP = "Vorobix"
WM_NCHITTEST = 0x0084
HTCAPTION, HTLEFT, HTRIGHT, HTTOP, HTTOPLEFT, HTTOPRIGHT, HTBOTTOM, HTBOTTOMLEFT, HTBOTTOMRIGHT = 2, 10, 11, 12, 13, 14, 15, 16, 17
HTTRANSPARENT = -1
EDGE = 7
FRAME = 5   # width of the border used to resize the window


# ── Video ────────────────────────────────────────────────────────────────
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
        # Window edges over the video go to the parent, so they can be dragged.
        if bytes(et) == b"windows_generic_MSG":
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == WM_NCHITTEST and self._win.edge_at(QCursor.pos()):
                return True, HTTRANSPARENT
        return super().nativeEvent(et, message)


# ── Title bar ────────────────────────────────────────────────────────────────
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
        self.more = IconButton("more", tr("Menu"), 30, 18)
        self.more.clicked.connect(win.show_main_menu)
        self.side = IconButton("sidebar", tr("Library") + " (Ctrl+L)", 30, 18)
        self.side.setCheckable(True)
        self.side.clicked.connect(win.toggle_library)
        # The version and "is it the latest one": a button, because on some laptops F1 is a system key
        from updater import current_version
        self.about = IconButton("info", f"{APP} {current_version()} (Ctrl+I)", 30, 18)
        self.about.clicked.connect(win.show_about)
        for w in (self.logo, self.more, self.side, self.about):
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
        self.btn_min = IconButton("minimize", tr("Minimize"), 40, 16)
        self.btn_max = IconButton("maximize", tr("Maximize"), 40, 15)
        self.btn_fs = IconButton("fullscreen", tr("Full screen") + " (F)", 40, 16)
        self.btn_close = IconButton("close", tr("Close"), 40, 16)
        self.btn_close.danger = True
        self.btn_min.clicked.connect(win.showMinimized)
        self.btn_max.clicked.connect(win.toggle_maximize)
        self.btn_fs.clicked.connect(win.toggle_fullscreen)
        self.btn_close.clicked.connect(win.close)
        for b in (self.btn_min, self.btn_max, self.btn_fs, self.btn_close):
            lay.addWidget(b)
        self.buttons_at = lay.indexOf(self.btn_min)   # the update badge goes right before them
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

    # On Windows the title bar is handled by nativeEvent (WM_NCHITTEST); on Linux and macOS by Qt.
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


# ── Bottom bar ────────────────────────────────────────────────────────
class ControlBar(QWidget):
    """Bottom bar: seek bar on top, controls in the center, like the Windows Media Player app."""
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
        # left: volume
        left = QHBoxLayout()
        left.setSpacing(2)
        self.mute = IconButton("volume", tr("Mute") + " (M)", 36, 19)
        self.mute.clicked.connect(win.toggle_mute)
        self.vol = VolumeBar()
        self.vol.set_value(e.volume)
        self.vol.muted = e.muted
        self.vol.changed.connect(win.set_volume)
        left.addWidget(self.mute)
        left.addWidget(self.vol)
        left.addStretch(1)
        # center: playback
        mid = QHBoxLayout()
        mid.setSpacing(6)
        self.shuffle = IconButton("shuffle", tr("Shuffle queue"), 36, 18)
        self.prev = IconButton("prev", tr("Previous") + " (P)", 36, 16)
        self.back = IconButton("skip-back", tr("Back 10 seconds"), 38, 24)
        self.play = PlayButton()
        self.fwd = IconButton("skip-fwd", tr("Forward 30 seconds"), 38, 24)
        self.next = IconButton("next", tr("Next") + " (N)", 36, 16)
        self.repeat = IconButton("repeat", tr("Repeat"), 36, 18)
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
        # right: tracks, settings, queue, full screen
        right = QHBoxLayout()
        right.setSpacing(2)
        right.addStretch(1)
        self.tracks = IconButton("subtitles", tr("Subtitles and audio"), 36, 19)
        self.gear = IconButton("settings", tr("Playback"), 36, 19)
        self.listb = IconButton("list", tr("Queue"), 36, 19)
        self.fs = IconButton("fullscreen", tr("Full screen") + " (F)", 36, 18)
        self.tracks.clicked.connect(lambda: win.show_tracks(self.tracks))
        self.gear.clicked.connect(lambda: win.show_playback(self.gear))
        self.listb.clicked.connect(win.show_queue)
        self.fs.clicked.connect(win.toggle_fullscreen)
        for b in (self.tracks, self.gear, self.listb, self.fs):
            right.addWidget(b)
        # equal side columns keep the center exactly in the middle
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
        self.repeat.setToolTip((tr("Repeat: off"), tr("Repeat: one file"), tr("Repeat: whole queue"))[r])

    def resizeEvent(self, e):
        super().resizeEvent(e)
        w = self.width()
        # in a narrow window (vertical video) hide the less important buttons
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
    """Floating background for the bottom bar in full screen."""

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
    """Hint over the video (volume, seeking, speed)."""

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


# ── Popovers ───────────────────────────────────────────────────
class TracksPopover(Popover):
    """Subtitles and audio in one menu, like the Windows Media Player app."""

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
        # ── subtitles
        self.content.addWidget(section_label(tr("Subtitles")))
        cur = e.mp.video_get_spu()
        spu = [(t, n) for t, n in e.spu_tracks() if t != -1]
        self._row(tr("Off"), cur == -1 or not spu, lambda: e.mp.video_set_spu(-1))
        for tid, name in spu:
            self._row(name or tr("Subtitles {n}", n=tid), tid == cur, lambda t=tid: e.mp.video_set_spu(t))
        r = OptionRow(tr("Choose a subtitle file…"), icon="plus")
        r.clicked.connect(self._add_sub)
        self.content.addWidget(r)
        if spu and cur != -1:
            row = QHBoxLayout()
            row.setContentsMargins(8, 2, 8, 4)
            minus = QPushButton("−0.1 " + tr("s"))
            plus = QPushButton("+0.1 " + tr("s"))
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
        # ── audio
        self.content.addWidget(section_label(tr("Audio")))
        active = e.active_audio()
        tracks = [(t, n) for t, n in e.audio_tracks() if t != -1]
        if not tracks:
            self.content.addWidget(OptionRow(tr("No tracks")))
        for tid, name in tracks:
            self._row(name or tr("Track {n}", n=tid), tid in active, lambda t=tid: e.toggle_audio(t))
        if e.can_mix():
            self.content.addWidget(self._mix_row(e.mix))
        devs = e.audio_devices()[:8]
        if len(devs) > 1:
            self.content.addSpacing(4)
            self.content.addWidget(hline())
            self.content.addWidget(section_label(tr("Output device")))
            cur_dev = e.current_audio_device()
            for dev, desc in devs:
                self._row(desc or tr("Default"), dev == cur_dev or (not cur_dev and not dev),
                          lambda d=dev: e.set_audio_device(d))
        self.adjustSize()

    def _mix_row(self, on):
        """'All tracks together': for example, voice and PC sound of a recording, only while watching."""
        e = self.win.engine
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setContentsMargins(8, 6, 6, 4)
        lay.setSpacing(10)
        text = QVBoxLayout()
        text.setSpacing(0)
        title = QLabel(tr("All tracks together"))
        hint = QLabel(tr("Choose above which tracks to hear. The file is not changed."))
        hint.setObjectName("muted")
        hint.setStyleSheet(f"color: {T.MUTED}; font-size: 11px;")
        hint.setWordWrap(True)
        text.addWidget(title)
        text.addWidget(hint)
        lay.addLayout(text, 1)
        t = Toggle(on)
        t.toggled.connect(lambda v: (e.set_mix(v), e.osd(tr("All audio tracks together") if v else tr("One audio track"), 1200),
                                     QTimer.singleShot(0, self.rebuild)))
        lay.addWidget(t, 0, Qt.AlignVCenter)
        return w

    def _shift(self, us):
        mp = self.win.engine.mp
        mp.video_set_spu_delay(mp.video_get_spu_delay() + us)
        self._upd_delay()

    def _upd_delay(self):
        d = self.win.engine.mp.video_get_spu_delay() / 1e6
        self.delay.setText(tr("Delay {d} s", d=f"{d:+.1f}"))

    def _add_sub(self):
        self.hide()
        self.win.add_subtitle()


class PlaybackPopover(Popover):
    def __init__(self, win):
        super().__init__(win, 330)
        self.win = win
        e = win.engine
        self.body.addWidget(section_label(tr("Speed")))
        self.rates = [0.5, 0.75, 1.0, 1.25, 1.5, 2.0]
        self.rate = Segmented(["0.5", "0.75", "1×", "1.25", "1.5", "2"], 2)
        self.rate.changed.connect(lambda i: win.set_rate(self.rates[i]))
        self.body.addWidget(self.rate)
        self.body.addWidget(section_label(tr("Aspect ratio")))
        self.ratios = [None, "16:9", "4:3", "21:9", "1:1"]
        self.aspect = Segmented([tr("Auto"), "16:9", "4:3", "21:9", "1:1"], 0)
        self.aspect.changed.connect(lambda i: e.mp.video_set_aspect_ratio(self.ratios[i]))
        self.body.addWidget(self.aspect)
        self.body.addWidget(section_label(tr("Repeat")))
        self.rep = Segmented([tr("Off"), tr("One file"), tr("Whole queue")], e.repeat)
        self.rep.changed.connect(lambda i: (setattr(e, "repeat", i), win.controls.sync_repeat()))
        self.body.addWidget(self.rep)
        self.body.addWidget(section_label(tr("Equalizer")))
        self.eq = QComboBox()
        self.eq.addItem(tr("Off"))
        self.eq.addItems(e.eq_presets())
        self.eq.currentIndexChanged.connect(lambda i: e.set_eq(i - 1))
        self.body.addWidget(self.eq)
        self.body.addSpacing(8)
        self.body.addWidget(hline())
        snap = OptionRow(tr("Snapshot") + "  (Shift+S)", icon="camera")
        snap.clicked.connect(lambda: (self.hide(), win.snapshot()))
        sett = OptionRow(tr("All settings…") + "  (Ctrl+P)", icon="sliders")
        sett.clicked.connect(lambda: (self.hide(), win.open_settings()))
        self.body.addWidget(snap)
        self.body.addWidget(sett)

    def sync(self):
        e = self.win.engine
        if e.rate in self.rates:
            self.rate.set_index(self.rates.index(e.rate))
        self.rep.set_index(e.repeat)


# ── Dialogs ──────────────────────────────────────────────────────────────
class SettingsDialog(FramelessDialog):
    def __init__(self, win):
        super().__init__(tr("Settings"), win)
        self.win = win
        s = win.store
        self.resize(720, 470)
        lay = QHBoxLayout(self.content)
        lay.setContentsMargins(12, 0, 18, 18)
        lay.setSpacing(18)
        nav = QVBoxLayout()
        nav.setSpacing(2)
        self.pages = QStackedWidget()
        cats = [(tr("General"), "sliders"), (tr("Playback"), "play"), (tr("Subtitles"), "subtitles"), (tr("Interface"), "sidebar")]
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

        v = page(tr("General").upper())
        row(v, tr("Resume where you left off"), toggle("resume"), tr("The file opens where you stopped"))
        row(v, tr("Keep watch history"), toggle("history"))
        clr = QPushButton(tr("Clear"))
        clr.clicked.connect(lambda: (win.engine.clear_history(), clr.setText(tr("Cleared"))))
        row(v, tr("History and thumbnails"), clr)
        upd = Toggle(s.get("check_updates"))
        upd.toggled.connect(win.updater.set_enabled)
        row(v, tr("Check for updates"), upd, tr("When a new version is out, a badge shows in the corner"))
        v.addStretch(1)

        v = page(tr("Playback").upper())
        hw = Toggle(s.get("hw_decoding"))
        hw.toggled.connect(lambda on: (s.set("hw_decoding", on), win.engine.reset_video_mode()))
        row(v, tr("Hardware decoding"), hw, tr("Less load on the processor"))
        mode = QPushButton(tr("Pick again"))
        mode.clicked.connect(lambda: win.engine.reset_video_mode())
        mode_hint = QLabel()

        def show_mode(name=None):
            mode_hint.setText(tr("Now: {m}", m=name or videocheck.label(win.engine.video_mode())))
        show_mode()
        win.engine.videoModeChanged.connect(show_mode)
        self.finished.connect(lambda *_: win.engine.videoModeChanged.disconnect(show_mode))
        row(v, tr("Video mode"), mode,
            tr("If blue stripes appear at the edges of the video, the player picks another mode by itself"))
        mode_hint.setObjectName("muted")
        mode_hint.setStyleSheet("font-size: 8.5pt;")
        v.addWidget(mode_hint)
        row(v, tr("Check video edges"), toggle("video_check"), tr("Turn it off if the mode changes for no reason"))
        row(v, tr("Play the next file automatically"), toggle("autoplay_next"))
        steps = [5, 10, 30]
        sg = Segmented([f"{n} " + tr("s") for n in steps], steps.index(s.get("seek_step")) if s.get("seek_step") in steps else 1)
        sg.changed.connect(lambda i: s.set("seek_step", steps[i]))
        row(v, tr("Arrow keys seek by"), sg)
        v.addStretch(1)

        v = page(tr("Subtitles").upper())
        scales = [80, 100, 130, 170]
        sc = Segmented(["S", "M", "L", "XL"], scales.index(s.get("sub_scale")) if s.get("sub_scale") in scales else 1)
        sc.changed.connect(lambda i: (s.set("sub_scale", scales[i]), self._restart_note()))
        row(v, tr("Font size"), sc)
        row(v, tr("Load subtitles found next to the file"), toggle("sub_autodetect", True))
        v.addStretch(1)

        v = page(tr("Interface").upper())
        lang = QComboBox()
        lang.addItem(tr("Same as system"), "auto")
        for code, name in i18n.LANGUAGES:
            lang.addItem(name, code)
        lang.setCurrentIndex(max(0, lang.findData(s.get("language"))))
        lang.currentIndexChanged.connect(lambda i: (s.set("language", lang.itemData(i)), self._restart_note()))
        row(v, tr("Language"), lang)
        row(v, tr("Show the library at start"), toggle("show_library"))
        row(v, tr("Hide the library while playing"), toggle("hide_library_on_play"))
        row(v, tr("Fit the window to the video"), toggle("fit_window"), tr("Vertical video gets a narrow window, movies get no black bars"))
        v.addStretch(1)

        self.note = QLabel(tr("Some changes take effect after a restart."))
        self.note.setStyleSheet(f"color:{T.ACCENT};")
        self.note.hide()
        lay_parent = self.layout()
        foot = QHBoxLayout()
        foot.setContentsMargins(20, 0, 18, 16)
        foot.addWidget(self.note)
        foot.addStretch(1)
        done = QPushButton(tr("Done"))
        done.setObjectName("accent")
        done.clicked.connect(self.accept)
        foot.addWidget(done)
        lay_parent.addLayout(foot)

    def _restart_note(self):
        self.note.show()


class StreamDialog(FramelessDialog):
    def __init__(self, win, text=""):
        super().__init__(tr("Open network stream"), win)
        self.resize(520, 170)
        v = QVBoxLayout(self.content)
        v.setContentsMargins(18, 0, 18, 18)
        self.edit = QLineEdit(text)
        self.edit.setPlaceholderText("https://…, rtsp://…, udp://@…")
        v.addWidget(self.edit)
        v.addStretch(1)
        h = QHBoxLayout()
        h.addStretch(1)
        c = QPushButton(tr("Cancel"))
        c.clicked.connect(self.reject)
        o = QPushButton(tr("Open"))
        o.setObjectName("accent")
        o.clicked.connect(self.accept)
        o.setDefault(True)
        h.addWidget(c)
        h.addWidget(o)
        v.addLayout(h)


class AboutDialog(FramelessDialog):
    def __init__(self, win):
        super().__init__(tr("About"), win)
        self.resize(420, 220)
        v = QVBoxLayout(self.content)
        v.setContentsMargins(18, 0, 18, 18)
        h = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(T.icon_pixmap("logo", T.ACCENT, 56, 2.0))
        h.addWidget(logo)
        h.addSpacing(12)
        import vlc
        from updater import current_version
        t = QLabel(f"<b style='font-size:13pt'>{APP} {current_version()}</b><br>"
                   f"<span style='color:{T.MUTED}'>{tr('A modern media player on the VLC engine')}<br>"
                   f"libVLC {vlc.libvlc_get_version().decode()}</span>")
        h.addWidget(t, 1)
        v.addLayout(h)
        v.addStretch(1)
        # Is this the latest version? Checked when the window opens, or on a click if the automatic check is off.
        self.win = win
        self.up = win.updater
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.action = QPushButton()
        self.action.clicked.connect(self._act)
        ok = QPushButton(tr("Close"))
        ok.clicked.connect(self.accept)
        row = QHBoxLayout()
        row.addWidget(self.status, 1)
        row.addSpacing(12)
        row.addWidget(self.action)
        row.addWidget(ok)
        v.addLayout(row)
        self.up.checked.connect(self._show)
        self.finished.connect(lambda _: self.up.checked.disconnect(self._show))
        if self.up.info:
            self._show("newer")
        elif win.store.get("check_updates"):
            self._check()
        else:
            self._show("off")

    def _check(self):
        self._show("checking")
        self.up.check(asked=True)

    def _show(self, state):
        self.state = state
        self.status.setText({
            "checking": tr("Checking for a new version…"),
            "latest": tr("This is the latest version"),
            "failed": tr("Could not check for a new version"),
            "newer": tr("Vorobix {v} is out", v=(self.up.info or {}).get("version", "")),
        }.get(state, ""))
        self.action.setVisible(state in ("newer", "failed", "off"))
        self.action.setText({"newer": tr("Update"), "failed": tr("Try again")}.get(state, tr("Check now")))
        self.action.setObjectName("accent" if state == "newer" else "")
        self.action.style().unpolish(self.action)
        self.action.style().polish(self.action)

    def _act(self):
        if self.state != "newer":
            self._check()
            return
        self.accept()
        self.win.update_pop.show_info(self.win.update_badge)


# ── Main window ─────────────────────────────────────────────────────────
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
        # Margins at the edges are resize handles: the video (libVLC window) does not cover them.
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

        # signals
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
        import updater
        updater.attach(self, self.titlebar.layout(), self.titlebar.buttons_at)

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
        """The video area on the screen and where the picture is in it, for the edge check."""
        v = self.video
        if IS_MAC:   # macOS would ask for the screen recording permission
            return None, None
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

    # ── self-test for GitHub Actions builds (Linux/macOS) ──────────────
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
        self.close()   # exit the same way as the Close button

    # ── window mechanics (we draw the frame ourselves) ───────────────────────────
    def showEvent(self, e):
        super().showEvent(e)
        if not IS_WIN:
            return
        # minimize buttons on the frameless window, so a click on the taskbar minimizes it
        hwnd = int(self.winId())
        GWL_STYLE = -16
        style = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_STYLE)
        ctypes.windll.user32.SetWindowLongW(hwnd, GWL_STYLE, style | 0x00020000)  # WS_MINIMIZEBOX
        # Windows 11 rounded corners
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

    # Linux/macOS: window edges are dragged through Qt (on Windows: WM_NCHITTEST below)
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
            elif msg.message == 0x00A3:  # WM_NCLBUTTONDBLCLK on the title bar
                self.toggle_maximize()
                return True, 0
            elif msg.message == 0x00A1 and msg.wParam == HTCAPTION and self._maxed:  # dragging a maximized window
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
        """Window shaped like the video: vertical video gets a tall narrow window, movies get no black bars."""
        if self._fs or self._maxed or self.isMinimized() or not self.store.get("fit_window"):
            return
        a = vw / vh
        scr = self.screen().availableGeometry()
        cw = self.width() - self.stack.width()     # title bar, panels and frame around the video
        ch = self.height() - self.stack.height()
        maxw = int(scr.width() * 0.92) - cw
        maxh = int(scr.height() * 0.92) - ch
        h = max(self.stack.height(), 360)          # keep the height the user chose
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

    # ── actions, menus, shortcuts ──────────────────────────────────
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
        self.a_open = A(tr("Open file"), "file", "Ctrl+O", self.open_file)
        self.a_multi = A(tr("Open several files"), "files", "Ctrl+Shift+O", lambda: self.open_file(True))
        self.a_dir = A(tr("Open folder"), "folder", "Ctrl+F", self.open_folder)
        self.a_disc = A(tr("Open disc"), "disc", "Ctrl+D", self.open_disc)
        self.a_net = A(tr("Open network stream"), "network", "Ctrl+N", self.open_stream)
        self.a_clip = A(tr("Open link from clipboard"), "link", "Ctrl+V", self.open_clipboard)
        self.a_save = A(tr("Save queue to a file"), "save", "Ctrl+Y", self.save_playlist)
        self.a_snap = A(tr("Snapshot"), "camera", "Shift+S", self.snapshot)
        self.a_sub = A(tr("Add subtitles"), "subtitles", "", self.add_subtitle)
        self.a_set = A(tr("Settings"), "settings", "Ctrl+P", self.open_settings)
        self.a_about = A(tr("About"), "info", "Ctrl+I", self.show_about)
        self.a_quit = A(tr("Quit"), "close", "Ctrl+Q", self.close)
        A(tr("Library"), "sidebar", "Ctrl+L", self.toggle_library)
        A(tr("Stop"), "close", "S", self.engine.stop)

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

    def show_about(self):
        AboutDialog(self).exec()

    def _menu(self):
        m = styled_menu(self)
        for a in (self.a_open, self.a_multi, self.a_dir, self.a_disc, self.a_net, self.a_clip):
            m.addAction(a)
        rec = m.addMenu(T.qicon("recent"), tr("Recent"))
        rec.setWindowFlags(rec.windowFlags() | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        rec.setAttribute(Qt.WA_TranslucentBackground)
        items = self.store.recent()[:12]
        for r in items:
            rec.addAction(r.get("title") or display_name(r["path"]), lambda p=r["path"]: self.play_files([p], 0))
        if not items:
            rec.addAction(tr("Empty")).setEnabled(False)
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
        m.addAction(T.qicon("pause" if e.is_playing() else "play"), tr("Pause") if e.is_playing() else tr("Play"), self.toggle_play)
        m.addAction(T.qicon("prev"), tr("Previous"), e.prev)
        m.addAction(T.qicon("next"), tr("Next"), e.next)
        m.addSeparator()
        m.addAction(T.qicon("fullscreen"), tr("Exit full screen") if self._fs else tr("Full screen"), self.toggle_fullscreen)
        m.addAction(self.a_snap)
        m.addAction(self.a_sub)
        m.addSeparator()
        m.addAction(self.a_open)
        m.addAction(self.a_set)
        m.exec(gpos)

    # ── opening ─────────────────────────────────────────────────────────
    def _media_filter(self):
        v = " ".join("*" + x for x in sorted(VIDEO_EXT))
        a = " ".join("*" + x for x in sorted(AUDIO_EXT))
        pl = " ".join("*" + x for x in sorted(PLAYLIST_EXT))
        return f"{tr('Media files')} ({v} {a} {pl});;{tr('Video')} ({v});;{tr('Audio')} ({a});;{tr('All files')} (*)"

    def open_file(self, multi=False):
        start = self.store.s.value("last_dir", os.path.expanduser("~"))
        if multi:
            files, _ = QFileDialog.getOpenFileNames(self, tr("Open files"), start, self._media_filter())
        else:
            f, _ = QFileDialog.getOpenFileName(self, tr("Open file"), start, self._media_filter())
            files = [f] if f else []
        if files:
            self.store.s.setValue("last_dir", str(Path(files[0]).parent))
            if multi:
                self.play_files(files, 0)
            else:
                self.play_with_siblings(files[0])

    def play_with_siblings(self, path):
        """Open a file and queue the others from the same folder, like episodes of a season."""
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
        d = QFileDialog.getExistingDirectory(self, tr("Open folder"), self.store.s.value("last_dir", ""))
        if d:
            self.store.s.setValue("last_dir", d)
            self.library._play_folder(d)

    def open_disc(self):
        d = QFileDialog.getExistingDirectory(self, tr("Choose a drive or a DVD/Blu-ray folder"), "")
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
        f, _ = QFileDialog.getOpenFileName(self, tr("Subtitle file"), start, f"{tr('Subtitles')} ({exts});;{tr('All files')} (*)")
        if f and self.engine.add_subtitle(f):
            self.engine.osd(tr("Subtitles added"))

    def save_playlist(self):
        if not self.engine.queue:
            self.toast(tr("The queue is empty"))
            return
        f, _ = QFileDialog.getSaveFileName(self, tr("Save queue"), "playlist.m3u8", tr("Playlist") + " (*.m3u8)")
        if f:
            Path(f).write_text("#EXTM3U\n" + "\n".join(self.engine.queue) + "\n", encoding="utf-8")

    def snapshot(self):
        if not self.engine.mp.has_vout():
            return
        out = self.engine.snapshot()
        if out:
            self.engine.osd(tr("Snapshot saved to Pictures"))

    def open_settings(self):
        SettingsDialog(self).exec()

    # ── playback control ──────────────────────────────────────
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
            self.engine.osd(tr("Volume {v}%", v=self.engine.volume), 900)

    def toggle_mute(self):
        self.engine.set_muted(not self.engine.muted)
        self.controls.vol.muted = self.engine.muted
        self.controls.vol.update()
        self.controls.mute.set_icon("mute" if self.engine.muted else "volume")
        self.engine.osd(tr("Sound off") if self.engine.muted else tr("Volume {v}%", v=self.engine.volume), 900)

    def set_rate(self, r):
        self.engine.set_rate(r)
        self.engine.osd(tr("Speed {v}×", v=f"{r:g}"), 900)
        self.play_pop.sync()

    def cycle_subs(self):
        tracks = self.engine.spu_tracks()
        if not tracks:
            return
        ids = [t for t, _ in tracks]
        cur = self.engine.mp.video_get_spu()
        nxt = ids[(ids.index(cur) + 1) % len(ids)] if cur in ids else ids[0]
        self.engine.mp.video_set_spu(nxt)
        name = dict(tracks).get(nxt, "")
        self.engine.osd(tr("Subtitles: off") if nxt == -1 else tr("Subtitles: {name}", name=name), 1200)

    def cycle_audio(self):
        tracks = self.engine.audio_tracks()
        ids = [t for t, _ in tracks if t != -1]
        if not ids:
            return
        cur = self.engine.mp.audio_get_track()
        nxt = ids[(ids.index(cur) + 1) % len(ids)] if cur in ids else ids[0]
        if self.engine.mix:
            self.engine.set_mix(False)   # the B key cycles through tracks one by one
        self.engine.set_active_audio([nxt])
        self.engine.osd(tr("Audio: {name}", name=dict(tracks).get(nxt, "")), 1200)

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
            self.engine.osd(tr("Queue shuffled"), 1000)

    def cycle_repeat(self):
        e = self.engine
        e.repeat = {0: 2, 2: 1, 1: 0}[e.repeat]     # off -> whole queue -> one file
        self.controls.sync_repeat()
        self.play_pop.sync()
        e.osd((tr("Repeat: off"), tr("Repeat: one file"), tr("Repeat: whole queue"))[e.repeat], 1000)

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
        self.titlebar.set_crumb(SECTION_ICON[key], tr(SECTION_TITLE[key]))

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

    # ── state ────────────────────────────────────────────────────────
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

    # ── drag and drop ────────────────────────────────────────────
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
            self.engine.osd(tr("Subtitles added"))
            return
        self.open_paths(paths)

    def open_paths(self, paths):
        """Files/folders from drag and drop or the command line ("Open with")."""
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
            mp.audio_set_mute(True)   # the process itself ends in main() right after the event loop
        self.floating.close()
        super().closeEvent(ev)

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(T.SURFACE))   # frame in the same color as the title bar and the bottom bar


class _FileOpenFilter(QObject):
    """macOS: "Open with" and drops on the Dock icon arrive as a FileOpen event."""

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
    """AppImage: an icon in the app menu and an "Open with" entry for video and music."""
    try:
        import install
        from engine import AUDIO_EXT, VIDEO_EXT  # noqa: F401
        home = Path.home()
        apps = home / ".local" / "share" / "applications"
        icons = home / ".local" / "share" / "icons" / "hicolor" / "256x256" / "apps"
        apps.mkdir(parents=True, exist_ok=True)
        icons.mkdir(parents=True, exist_ok=True)
        icon = icons / "vorobix.png"
        if not icon.exists():
            icon.write_bytes(install._png(256))
        mimes = ("video/mp4;video/x-matroska;video/webm;video/quicktime;video/x-msvideo;video/mpeg;video/x-flv;"
                 "video/x-ms-wmv;video/mp2t;video/3gpp;video/ogg;audio/mpeg;audio/flac;audio/x-wav;audio/ogg;"
                 "audio/mp4;audio/aac;audio/x-matroska;audio/opus;")
        text = "\n".join([
            "[Desktop Entry]", "Type=Application", "Name=Vorobix", "Comment=Modern media player",
            f"Exec=\"{os.environ['APPIMAGE']}\" %F", "Icon=vorobix", "Terminal=false",
            "Categories=AudioVideo;Player;Video;", f"MimeType={mimes}", ""])
        f = apps / "vorobix.desktop"
        for old in (apps / "vlc-modern.desktop", icons / "vlc-modern.png"):   # old name "VLC Modern"
            old.unlink(missing_ok=True)
        if not f.exists() or f.read_text(encoding="utf-8") != text:
            f.write_text(text, encoding="utf-8")
    except Exception:
        pass


def setup_command() -> int:
    """--register and --unregister, called by the installer and the uninstaller (packaging/windows/vorobix.iss)."""
    import install
    if "--unregister" in sys.argv:
        install.uninstall()
        return 0
    install.install()
    # Warm-up: the first engine start after install is slow (Windows scans the new files).
    # Let it happen now, under the installer's progress bar, not when the person opens a video.
    try:
        Engine(Store())
    except Exception:
        pass
    return 0


def main():
    if IS_WIN:
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Vorobix.Player")
        except Exception:
            pass
    elif not IS_MAC:
        # libVLC draws video only into X11 windows; in a Wayland session Qt goes through XWayland.
        os.environ.setdefault("QT_QPA_PLATFORM", "xcb")
    # The video lives in its own native window. Without this flag Qt makes the neighbor widgets native too,
    # and the title bar stops telling Windows that the window can be dragged by it.
    QApplication.setAttribute(Qt.AA_DontCreateNativeWidgetSiblings)
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    # The internal name is from the old name "VLC Modern": history and settings are stored under it.
    app.setApplicationName("VLCModern")
    app.setOrganizationName("VLCModern")
    app.setStyle("Fusion")
    i18n.set_language(Store().get("language"))
    pal = QPalette()
    for role, col in ((QPalette.Window, T.SURFACE), (QPalette.Base, T.ELEV), (QPalette.Text, T.TEXT),
                      (QPalette.WindowText, T.TEXT), (QPalette.Button, "#262626"), (QPalette.ButtonText, T.TEXT),
                      (QPalette.Highlight, T.ACCENT), (QPalette.HighlightedText, T.ON_ACCENT),
                      (QPalette.ToolTipBase, "#1f1f1f"), (QPalette.ToolTipText, T.TEXT)):
        pal.setColor(role, QColor(col))
    app.setPalette(pal)
    chevron = T.write_asset_icons(data_dir() / "assets")
    app.setStyleSheet(T.stylesheet(chevron))
    if IS_WIN and ("--register" in sys.argv or "--unregister" in sys.argv):
        os._exit(setup_command())
    if IS_WIN:   # the uninstaller looks for it to know that the player is open; Windows frees it when we exit
        ctypes.windll.kernel32.CreateMutexW(None, False, "Vorobix.Player.Running")
    if os.environ.get("APPIMAGE"):
        linux_integrate()
    files = [a for a in sys.argv[1:] if not a.startswith("-")]
    w = MainWindow(files)
    if IS_MAC:
        app.installEventFilter(_FileOpenFilter(app, w))
    w.show()
    code = app.exec()
    # libVLC sometimes hangs in garbage collection at exit, so we quit at once.
    # (The built version has no console and sys.stdout is None.)
    for stream in (sys.stdout, sys.stderr):
        if stream is not None:
            try:
                stream.flush()
            except Exception:
                pass
    if IS_WIN:
        # On Windows os._exit still unloads the DLLs (DLL_PROCESS_DETACH) while libVLC threads
        # are running, which crashed on close. TerminateProcess does not do that.
        k32 = ctypes.windll.kernel32
        k32.TerminateProcess(ctypes.c_void_p(k32.GetCurrentProcess()), code)
    os._exit(code)


if __name__ == "__main__":
    main()
