"""Side library panel and home page."""
import os
import subprocess
import sys
import threading
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, QStandardPaths, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (QAbstractButton, QButtonGroup, QFileDialog, QGridLayout, QHBoxLayout, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QMenu, QPushButton, QScrollArea,
                               QStackedWidget, QVBoxLayout, QWidget)

import theme as T
from i18n import tr
from engine import AUDIO_EXT, MEDIA_EXT, display_name, is_media, is_url, natural_key, thumb_path
from widgets import IconButton, fmt_time

PATH_ROLE = Qt.UserRole
KIND_ROLE = Qt.UserRole + 1

SECTIONS = [
    ("videos", "video", "Video"),
    ("music", "music", "Music"),
    ("network", "network", "Network"),
    ("queue", "playlist", "Queue"),
    ("recent", "recent", "Recent"),
]
SECTION_TITLE = {k: t for k, _, t in SECTIONS}   # English; shown through tr()
SECTION_ICON = {k: i for k, i, _ in SECTIONS}


def styled_menu(parent=None):
    m = QMenu(parent)
    m.setWindowFlags(m.windowFlags() | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
    m.setAttribute(Qt.WA_TranslucentBackground)
    return m


REVEAL_TEXT = {"win32": "Show in Explorer", "darwin": "Show in Finder"}.get(sys.platform, "Open containing folder")


def open_folder(path):
    if sys.platform == "win32":
        subprocess.Popen(["explorer", os.path.normpath(path)])
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


def reveal_in_explorer(path):
    if path and not is_url(path) and os.path.exists(path):
        if sys.platform == "win32":
            subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", path])
        else:
            open_folder(os.path.dirname(path))


_thumb_cache = {}


def item_icon(kind, path=None, progress=None, w=46, h=28):
    """16:9 thumbnail for a list row: a video frame or an icon on a dark background."""
    key = (kind, path, progress)
    if key in _thumb_cache:
        return _thumb_cache[key]
    dpr = 2.0
    pm = QPixmap(int(w * dpr), int(h * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    clip = QPainterPath()
    clip.addRoundedRect(QRectF(0, 0, w, h), 4, 4)
    p.setClipPath(clip)
    tp = thumb_path(path) if path and kind in ("file", "recent", "queue") else None
    if kind == "folder":
        p.drawPixmap(QPointF((w - 20) / 2, (h - 20) / 2), T.icon_pixmap("folder", T.MUTED, 20, dpr))
    elif tp is not None and tp.exists():
        img = QPixmap(str(tp))
        if not img.isNull():
            img = img.scaled(int(w * dpr), int(h * dpr), Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            img.setDevicePixelRatio(dpr)
            p.drawPixmap(QPointF((w - img.width() / dpr) / 2, (h - img.height() / dpr) / 2), img)
    else:
        p.fillRect(QRectF(0, 0, w, h), QColor("#232323"))
        ic = "music" if path and Path(path).suffix.lower() in AUDIO_EXT else ("network" if path and is_url(path) else "video")
        p.drawPixmap(QPointF((w - 16) / 2, (h - 16) / 2), T.icon_pixmap(ic, "#6e6e6e", 16, dpr))
    if progress:
        p.fillRect(QRectF(0, h - 3, w, 3), QColor(0, 0, 0, 160))
        p.fillRect(QRectF(0, h - 3, w * progress, 3), QColor(T.ACCENT))
    p.end()
    ic = QIcon(pm)
    _thumb_cache[key] = ic
    return ic


class Rail(QWidget):
    """Narrow column with section icons."""
    sectionClicked = Signal(str)

    def __init__(self):
        super().__init__()
        self.setFixedWidth(48)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)
        self.group = QButtonGroup(self)
        self.buttons = {}
        for key, icon, title in SECTIONS:
            b = IconButton(icon, tr(title), 32, 20)
            b.setCheckable(True)
            b.clicked.connect(lambda _=False, k=key: self.sectionClicked.emit(k))
            self.group.addButton(b)
            self.buttons[key] = b
            lay.addWidget(b)
        lay.addStretch(1)

    def set_current(self, key):
        b = self.buttons.get(key)
        if b:
            b.setChecked(True)

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(T.SURFACE))


class LibraryPanel(QWidget):
    playFiles = Signal(list, int)      # paths, start index
    enqueueFiles = Signal(list)
    playQueueIndex = Signal(int)
    openUrl = Signal(str)
    sectionChanged = Signal(str)

    def __init__(self, engine, store):
        super().__init__()
        self.engine = engine
        self.store = store
        self.setFixedWidth(330)
        self.section = "videos"
        self.cwd = {}
        self.hist = {}       # section -> (back, forward)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 10, 10)
        lay.setSpacing(6)

        head = QHBoxLayout()
        head.setSpacing(2)
        self.btn_back = IconButton("back", tr("Back"), 28, 17)
        self.btn_fwd = IconButton("forward", tr("Forward"), 28, 17)
        self.btn_back.clicked.connect(self.go_back)
        self.btn_fwd.clicked.connect(self.go_forward)
        head.addWidget(self.btn_back)
        head.addWidget(self.btn_fwd)
        self.crumbs = QHBoxLayout()
        self.crumbs.setSpacing(0)
        head.addSpacing(4)
        head.addLayout(self.crumbs)
        head.addStretch(1)
        self.btn_more = IconButton("more", tr("More"), 28, 17)
        self.btn_more.clicked.connect(self.more_menu)
        head.addWidget(self.btn_more)
        lay.addLayout(head)

        sub = QHBoxLayout()
        self.count = QLabel("")
        self.count.setObjectName("muted")
        sub.addWidget(self.count)
        sub.addStretch(1)
        self.btn_search = IconButton("search", tr("Search"), 28, 16)
        self.btn_search.setCheckable(True)
        self.btn_search.toggled.connect(self._toggle_search)
        sub.addWidget(self.btn_search)
        lay.addLayout(sub)

        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Filter by name…"))
        self.search.textChanged.connect(self._filter)
        self.search.hide()
        lay.addWidget(self.search)

        line = QWidget()
        line.setFixedHeight(1)
        line.setStyleSheet(f"background:{T.BORDER};")
        lay.addWidget(line)

        self.stack = QStackedWidget()
        lay.addWidget(self.stack, 1)

        self.list = QListWidget()
        self.list.setIconSize(QSize(46, 28))
        self.list.setUniformItemSizes(True)
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._context)
        self.list.itemActivated.connect(self._activate)
        self.list.itemClicked.connect(self._clicked)
        self.list.setTextElideMode(Qt.ElideMiddle)
        self.list.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.stack.addWidget(self.list)

        self.net = QWidget()
        nl = QVBoxLayout(self.net)
        nl.setContentsMargins(0, 10, 0, 0)
        nl.setSpacing(8)
        cap = QLabel(tr("Stream address"))
        cap.setObjectName("section")
        nl.addWidget(cap)
        self.url = QLineEdit()
        self.url.setPlaceholderText("https://…, rtsp://…, udp://@…")
        self.url.returnPressed.connect(self._open_url)
        nl.addWidget(self.url)
        go = QPushButton(tr("Open stream"))
        go.setObjectName("accent")
        go.setCursor(Qt.PointingHandCursor)
        go.clicked.connect(self._open_url)
        nl.addWidget(go)
        cap2 = QLabel(tr("Recent streams"))
        cap2.setObjectName("section")
        cap2.setContentsMargins(0, 10, 0, 0)
        nl.addWidget(cap2)
        self.streams = QListWidget()
        self.streams.itemActivated.connect(lambda it: self.openUrl.emit(it.text()))
        nl.addWidget(self.streams, 1)
        self.stack.addWidget(self.net)

        engine.queueChanged.connect(lambda: self.section == "queue" and self.refresh())
        engine.recentChanged.connect(lambda: self.section == "recent" and self.refresh())
        self.set_section("videos")

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(T.PANEL))

    # ── navigation ──────────────────────────────────────────────────────
    def _root(self, section):
        loc = QStandardPaths.MoviesLocation if section == "videos" else QStandardPaths.MusicLocation
        return self.store.folder(section, QStandardPaths.writableLocation(loc))

    def set_section(self, key):
        self.section = key
        if key in ("videos", "music") and key not in self.cwd:
            self.cwd[key] = self._root(key)
            self.hist[key] = ([], [])
        self.search.clear()
        self.refresh()
        self.sectionChanged.emit(key)

    def navigate(self, path, record=True):
        sec = self.section
        if record:
            back, fwd = self.hist[sec]
            back.append(self.cwd[sec])
            fwd.clear()
        self.cwd[sec] = path
        self.search.clear()
        self.refresh()

    def go_back(self):
        sec = self.section
        if sec not in self.hist:
            return
        back, fwd = self.hist[sec]
        if back:
            fwd.append(self.cwd[sec])
            self.cwd[sec] = back.pop()
            self.refresh()
        else:
            parent = str(Path(self.cwd[sec]).parent)
            if parent != self.cwd[sec]:
                self.navigate(parent, record=False)

    def go_forward(self):
        sec = self.section
        if sec not in self.hist:
            return
        back, fwd = self.hist[sec]
        if fwd:
            back.append(self.cwd[sec])
            self.cwd[sec] = fwd.pop()
            self.refresh()

    def _set_crumbs(self, parts):
        while self.crumbs.count():
            it = self.crumbs.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        if len(parts) > 3:
            parts = [("…", parts[-4][1])] + parts[-3:]
        for i, (label, target) in enumerate(parts):
            if i:
                sep = QLabel()
                sep.setPixmap(T.icon_pixmap("chevron", "#5a5a5a", 12, self.devicePixelRatioF()))
                self.crumbs.addWidget(sep)
            b = QPushButton(label if len(label) <= 18 else label[:16] + "…")
            b.setObjectName("crumbLast" if i == len(parts) - 1 else "crumb")
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip(target or label)
            if target and i < len(parts) - 1:
                b.clicked.connect(lambda _=False, t=target: self.navigate(t))
            self.crumbs.addWidget(b)

    # ── filling the list ─────────────────────────────────────────────────────
    def refresh(self):
        sec = self.section
        self.list.clear()
        nav = sec in ("videos", "music")
        self.btn_back.setVisible(nav)
        self.btn_fwd.setVisible(nav)
        self.btn_search.setVisible(sec != "network")
        if sec == "network":
            self.stack.setCurrentWidget(self.net)
            self._set_crumbs([(tr(SECTION_TITLE[sec]), None)])
            self.streams.clear()
            for u in self.store.recent_streams():
                it = QListWidgetItem(item_icon("file", u), u)
                self.streams.addItem(it)
            self.streams.setIconSize(QSize(46, 28))
            self.count.setText("")
            return
        self.stack.setCurrentWidget(self.list)
        if nav:
            self._fill_folder()
        elif sec == "queue":
            self._set_crumbs([(tr(SECTION_TITLE[sec]), None)])
            for i, p in enumerate(self.engine.queue):
                cur = i == self.engine.index
                it = QListWidgetItem(item_icon("queue", p), ("▶  " if cur else "") + display_name(p))
                it.setData(PATH_ROLE, p)
                it.setData(KIND_ROLE, "queue")
                it.setToolTip(p)
                if cur:
                    it.setForeground(QColor(T.ACCENT))
                self.list.addItem(it)
            self.count.setText(tr("In queue: {n}", n=len(self.engine.queue)))
            if 0 <= self.engine.index < self.list.count():
                self.list.scrollToItem(self.list.item(self.engine.index))
        elif sec == "recent":
            self._set_crumbs([(tr(SECTION_TITLE[sec]), None)])
            items = self.store.recent()
            for r in items:
                p = r.get("path")
                ln, t = r.get("length", 0), r.get("time", 0)
                prog = (t / ln) if ln and t else None
                it = QListWidgetItem(item_icon("recent", p, round(prog, 2) if prog else None),
                                     r.get("title") or display_name(p))
                it.setData(PATH_ROLE, p)
                it.setData(KIND_ROLE, "recent")
                tip = p
                if t:
                    tip += "\n" + tr("Stopped at {t} of {total}", t=fmt_time(t), total=fmt_time(ln))
                it.setToolTip(tip)
                self.list.addItem(it)
            self.count.setText(tr("In history: {n}", n=len(items)))
        self._filter(self.search.text())

    def _fill_folder(self):
        sec = self.section
        cwd = self.cwd[sec]
        root = self._root(sec)
        try:
            rel = Path(cwd).relative_to(Path(root))
            parts = [(tr(SECTION_TITLE[sec]), root)]
            acc = Path(root)
            for seg in rel.parts:
                acc = acc / seg
                parts.append((seg, str(acc)))
        except ValueError:
            parts = []
            acc = None
            for seg in Path(cwd).parts:
                acc = Path(seg) if acc is None else acc / seg
                parts.append((seg.rstrip("\\") or seg, str(acc)))
        self._set_crumbs(parts)
        dirs, files = [], []
        try:
            with os.scandir(cwd) as it:
                for e in it:
                    if e.name.startswith((".", "$")) or e.name in ("desktop.ini",):
                        continue
                    try:
                        if e.is_dir():
                            dirs.append(e)
                        elif is_media(e.name):
                            files.append(e)
                    except OSError:
                        pass
        except OSError:
            self.count.setText(tr("Folder not available"))
            return
        dirs.sort(key=lambda e: natural_key(e.name))
        files.sort(key=lambda e: natural_key(e.name))
        prog = {r.get("path"): r for r in self.store.recent()}
        for e in dirs:
            it = QListWidgetItem(item_icon("folder"), e.name)
            it.setData(PATH_ROLE, e.path)
            it.setData(KIND_ROLE, "folder")
            self.list.addItem(it)
        for e in files:
            r = prog.get(e.path)
            pr = None
            if r and r.get("length") and r.get("time"):
                pr = round(r["time"] / r["length"], 2)
            it = QListWidgetItem(item_icon("file", e.path, pr), e.name)
            it.setData(PATH_ROLE, e.path)
            it.setData(KIND_ROLE, "file")
            it.setToolTip(e.path)
            self.list.addItem(it)
        n = len(dirs) + len(files)
        self.count.setText(tr("Items: {n}", n=n))

    def _folder_files(self):
        return [self.list.item(i).data(PATH_ROLE) for i in range(self.list.count())
                if self.list.item(i).data(KIND_ROLE) == "file"]

    def _toggle_search(self, on):
        self.search.setVisible(on)
        if on:
            self.search.setFocus()
        else:
            self.search.clear()

    def _filter(self, text):
        t = text.lower().strip()
        for i in range(self.list.count()):
            it = self.list.item(i)
            it.setHidden(bool(t) and t not in it.text().lower())

    # ── actions ───────────────────────────────────────────────────────
    def _clicked(self, it):
        if it.data(KIND_ROLE) == "folder":
            self.navigate(it.data(PATH_ROLE))

    def _activate(self, it):
        kind, path = it.data(KIND_ROLE), it.data(PATH_ROLE)
        if kind == "folder":
            return
        if kind == "file":
            files = self._folder_files()
            self.playFiles.emit(files, files.index(path))
        elif kind == "queue":
            self.playQueueIndex.emit(self.list.row(it))
        elif kind == "recent":
            self.playFiles.emit([path], 0)

    def _context(self, pos):
        it = self.list.itemAt(pos)
        if it is None:
            return
        kind, path = it.data(KIND_ROLE), it.data(PATH_ROLE)
        m = styled_menu(self)
        if kind == "folder":
            m.addAction(T.qicon("folder-open"), tr("Open"), lambda: self.navigate(path))
            m.addAction(T.qicon("play"), tr("Play folder"), lambda: self._play_folder(path))
            m.addAction(T.qicon("queue-add"), tr("Add folder to queue"), lambda: self._play_folder(path, True))
        else:
            m.addAction(T.qicon("play"), tr("Play"), lambda: self._activate(it))
            if kind != "queue":
                m.addAction(T.qicon("queue-add"), tr("Add to queue"), lambda: self.enqueueFiles.emit([path]))
            if kind == "queue":
                m.addAction(T.qicon("trash"), tr("Remove from queue"), lambda: self.engine.remove(self.list.row(it)))
            if kind == "recent":
                m.addAction(T.qicon("trash"), tr("Remove from history"), lambda: self.engine.forget(path))
        if not is_url(path or ""):
            m.addSeparator()
            m.addAction(T.qicon("external"), tr(REVEAL_TEXT), lambda: reveal_in_explorer(path))
        m.exec(self.list.viewport().mapToGlobal(pos))

    def _play_folder(self, folder, enqueue=False):
        files = []
        for dp, dn, fn in os.walk(folder):
            dn.sort(key=natural_key)
            files += [os.path.join(dp, f) for f in sorted(fn, key=natural_key) if is_media(f)]
        if not files:
            return
        if enqueue:
            self.enqueueFiles.emit(files)
        else:
            self.playFiles.emit(files, 0)

    def _open_url(self):
        u = self.url.text().strip()
        if u:
            self.openUrl.emit(u)
            self.url.clear()

    def more_menu(self):
        m = styled_menu(self)
        sec = self.section
        if sec in ("videos", "music"):
            m.addAction(T.qicon("folder"), tr("Choose section folder…"), self._pick_root)
            m.addAction(T.qicon("play"), tr("Play everything here"), lambda: self._play_folder(self.cwd[sec]))
            m.addAction(T.qicon("external"), tr("Open in Explorer") if sys.platform == "win32" else tr("Open folder"),
                        lambda: open_folder(self.cwd[sec]))
        elif sec == "queue":
            m.addAction(T.qicon("shuffle"), tr("Shuffle"), self.engine.shuffle)
            m.addAction(T.qicon("trash"), tr("Clear queue"), self.engine.clear)
        elif sec == "recent":
            m.addAction(T.qicon("trash"), tr("Clear history"), self.engine.clear_history)
        else:
            return
        m.exec(self.btn_more.mapToGlobal(self.btn_more.rect().bottomLeft()))

    def _pick_root(self):
        d = QFileDialog.getExistingDirectory(self, tr("Section folder"), self.cwd.get(self.section, ""))
        if d:
            self.store.set_folder(self.section, d)
            self.cwd[self.section] = d
            self.hist[self.section] = ([], [])
            self.refresh()


class Card(QAbstractButton):
    def __init__(self, rec, parent=None):
        super().__init__(parent)
        self.rec = rec
        self.setFixedSize(236, 186)
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover)
        path = rec.get("path", "")
        tp = thumb_path(path)
        self.thumb = QPixmap(str(tp)) if tp.exists() else QPixmap()
        self.setToolTip(path)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        w = self.width()
        thumb_r = QRectF(0, 0, w, w * 9 / 16)
        clip = QPainterPath()
        clip.addRoundedRect(thumb_r, 10, 10)
        p.save()
        p.setClipPath(clip)
        p.fillRect(thumb_r, QColor("#222222" if not self.underMouse() else "#282828"))
        if not self.thumb.isNull():
            dpr = self.devicePixelRatioF()
            img = self.thumb.scaled(int(thumb_r.width() * dpr), int(thumb_r.height() * dpr),
                                    Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            img.setDevicePixelRatio(dpr)
            p.drawPixmap(QPointF((thumb_r.width() - img.width() / dpr) / 2, (thumb_r.height() - img.height() / dpr) / 2), img)
            if self.underMouse():
                p.fillRect(thumb_r, QColor(0, 0, 0, 70))
        else:
            ic = "music" if Path(self.rec.get("path", "")).suffix.lower() in AUDIO_EXT else "video"
            p.drawPixmap(QPointF((w - 34) / 2, (thumb_r.height() - 34) / 2),
                         T.icon_pixmap(ic, "#5a5a5a", 34, self.devicePixelRatioF(), 1.4))
        ln, t = self.rec.get("length", 0), self.rec.get("time", 0)
        if ln and t:
            p.fillRect(QRectF(0, thumb_r.bottom() - 4, w, 4), QColor(0, 0, 0, 150))
            p.fillRect(QRectF(0, thumb_r.bottom() - 4, w * t / ln, 4), QColor(T.ACCENT))
        if self.underMouse():
            r = QRectF(w / 2 - 22, thumb_r.height() / 2 - 15, 44, 30)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(T.ACCENT))
            p.drawRoundedRect(r, 7, 7)
            p.drawPixmap(QPointF(r.center().x() - 8, r.center().y() - 8),
                         T.icon_pixmap("play", T.ON_ACCENT, 16, self.devicePixelRatioF()))
        p.restore()
        p.setPen(QColor(T.TEXT))
        title = self.rec.get("title") or display_name(self.rec.get("path", ""))
        fm = self.fontMetrics()
        p.drawText(QRectF(2, thumb_r.bottom() + 8, w - 4, 20), Qt.AlignLeft | Qt.AlignVCenter,
                   fm.elidedText(title, Qt.ElideRight, w - 4))
        p.setPen(QColor(T.MUTED))
        sub = f"{fmt_time(t)} / {fmt_time(ln)}" if t and ln else (fmt_time(ln) if ln else "")
        p.drawText(QRectF(2, thumb_r.bottom() + 28, w - 4, 18), Qt.AlignLeft | Qt.AlignVCenter, sub)


class HomePage(QWidget):
    openFile = Signal()
    openFolder = Signal()
    openStream = Signal()
    playPath = Signal(str)
    _checked = Signal()

    def __init__(self, store):
        super().__init__()
        self.store = store
        # Check in the background whether the file exists: a sleeping external drive can take seconds to wake up.
        self._exists = {}
        self._checking = False
        self._checked.connect(self.refresh)
        self.setAcceptDrops(False)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.viewport().setAutoFillBackground(False)
        outer.addWidget(scroll)
        inner = QWidget()
        inner.setAutoFillBackground(False)
        scroll.setWidget(inner)
        self.lay = QVBoxLayout(inner)
        self.lay.setContentsMargins(48, 40, 48, 40)
        self.lay.setSpacing(0)

        hero = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(T.icon_pixmap("logo", T.ACCENT, 64, 2.0))
        logo.setFixedSize(72, 72)
        hero.addWidget(logo, 0, Qt.AlignTop)
        hero.addSpacing(16)
        txt = QVBoxLayout()
        txt.setSpacing(4)
        h = QLabel(tr("What shall we watch?"))
        h.setObjectName("h1")
        txt.addWidget(h)
        s = QLabel(tr("Drop files or a folder into the window, or open them with the buttons below."))
        s.setObjectName("muted")
        txt.addWidget(s)
        btns = QHBoxLayout()
        btns.setSpacing(8)
        for text, sig, accent, icon in ((tr("Open file"), self.openFile, True, "file"),
                                         (tr("Open folder"), self.openFolder, False, "folder"),
                                         (tr("Network stream"), self.openStream, False, "network")):
            b = QPushButton("  " + text)
            b.setIcon(T.qicon(icon, T.ON_ACCENT if accent else T.TEXT2, 16))
            b.setIconSize(QSize(16, 16))
            if accent:
                b.setObjectName("accent")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(sig.emit)
            btns.addWidget(b)
        btns.addStretch(1)
        txt.addSpacing(12)
        txt.addLayout(btns)
        hero.addLayout(txt, 1)
        self.lay.addLayout(hero)
        self.lay.addSpacing(40)

        self.cont_head = QLabel(tr("Continue watching"))
        self.cont_head.setObjectName("h2")
        self.lay.addWidget(self.cont_head)
        self.lay.addSpacing(14)
        self.grid_host = QWidget()
        self.grid = QGridLayout(self.grid_host)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(18)
        self.grid.setVerticalSpacing(18)
        self.lay.addWidget(self.grid_host, 0, Qt.AlignLeft)
        self.lay.addStretch(1)
        self._cols = 0

    def paintEvent(self, _):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(T.BG))

    def refresh(self):
        while self.grid.count():
            w = self.grid.takeAt(0).widget()
            if w:
                w.deleteLater()
        recs = [r for r in self.store.recent() if not is_url(r.get("path", ""))]
        unknown = [r["path"] for r in recs if r["path"] not in self._exists]
        if unknown and not self._checking:
            self._checking = True

            def check(paths=unknown):
                for pth in paths:
                    self._exists[pth] = os.path.exists(pth)
                self._checking = False
                self._checked.emit()
            threading.Thread(target=check, daemon=True).start()
        recs = [r for r in recs if self._exists.get(r["path"])][:8]
        self.cont_head.setVisible(bool(recs))
        cols = max(1, (self.width() - 96 + 18) // (236 + 18))
        self._cols = cols
        for i, r in enumerate(recs):
            c = Card(r)
            c.clicked.connect(lambda _=False, pth=r["path"]: self.playPath.emit(pth))
            self.grid.addWidget(c, i // cols, i % cols)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        cols = max(1, (self.width() - 96 + 18) // (236 + 18))
        if cols != self._cols:
            self.refresh()
