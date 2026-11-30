"""Обёртка над libVLC: очередь, история, продолжение с места остановки."""
import hashlib
import json
import os
import random
import re
import sys
import threading
import time
from pathlib import Path

from PySide6.QtCore import QObject, QSettings, QStandardPaths, QTimer, Signal


def _use_bundled_vlc():
    """В собранной версии движок VLC лежит рядом с программой (папка vlc\\)."""
    if not getattr(sys, "frozen", False):
        return
    root = Path(sys.executable).resolve().parent / "vlc"
    if (root / "libvlc.dll").exists():
        os.add_dll_directory(str(root))
        os.environ["PATH"] = str(root) + os.pathsep + os.environ.get("PATH", "")
        os.environ["PYTHON_VLC_LIB_PATH"] = str(root / "libvlc.dll")
        os.environ["PYTHON_VLC_MODULE_PATH"] = str(root / "plugins")


_use_bundled_vlc()
import vlc  # noqa: E402

VIDEO_EXT = {".mp4", ".mkv", ".avi", ".mov", ".wmv", ".flv", ".webm", ".m4v", ".mpg", ".mpeg", ".ts",
             ".m2ts", ".mts", ".3gp", ".ogv", ".vob", ".divx", ".rm", ".rmvb", ".asf", ".f4v"}
AUDIO_EXT = {".mp3", ".flac", ".wav", ".aac", ".m4a", ".ogg", ".opus", ".wma", ".ape", ".alac",
             ".aiff", ".mka", ".ac3", ".dts"}
SUB_EXT = {".srt", ".ass", ".ssa", ".sub", ".vtt", ".idx", ".smi", ".txt"}
PLAYLIST_EXT = {".m3u", ".m3u8", ".pls", ".xspf"}
MEDIA_EXT = VIDEO_EXT | AUDIO_EXT | PLAYLIST_EXT


def is_url(s: str) -> bool:
    return bool(re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]{1,}://", s or ""))


def is_media(path: str) -> bool:
    return Path(path).suffix.lower() in MEDIA_EXT


def natural_key(s):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s)]


def display_name(path: str) -> str:
    if is_url(path):
        return path
    return Path(path).name


def data_dir() -> Path:
    d = Path(QStandardPaths.writableLocation(QStandardPaths.AppDataLocation))
    d.mkdir(parents=True, exist_ok=True)
    return d


def thumb_path(path: str) -> Path:
    h = hashlib.sha1(path.encode("utf-8", "ignore")).hexdigest()[:20]
    d = data_dir() / "thumbs"
    d.mkdir(exist_ok=True)
    return d / f"{h}.png"


def _dec(v):
    if isinstance(v, bytes):
        return v.decode("utf-8", "replace")
    return v or ""


class Store:
    DEFAULTS = {
        "resume": True, "history": True, "hw_decoding": True, "autoplay_next": True,
        "sub_scale": 100, "sub_autodetect": True, "seek_step": 10, "show_library": True,
        "hide_library_on_play": True, "volume": 80, "muted": False,
    }

    def __init__(self):
        self.s = QSettings()  # организация/имя берутся из QApplication

    def get(self, key):
        d = self.DEFAULTS.get(key)
        v = self.s.value(key, d)
        if isinstance(d, bool):
            return v in (True, "true", "1", 1)
        if isinstance(d, int):
            try:
                return int(v)
            except (TypeError, ValueError):
                return d
        return v

    def set(self, key, value):
        self.s.setValue(key, value)

    def _json(self, key, default):
        try:
            return json.loads(self.s.value(key, json.dumps(default)))
        except Exception:
            return default

    def recent(self):
        return self._json("recent", [])

    def save_recent(self, items):
        self.s.setValue("recent", json.dumps(items[:40], ensure_ascii=False))

    def recent_streams(self):
        return self._json("streams", [])

    def add_stream(self, url):
        lst = [u for u in self.recent_streams() if u != url]
        lst.insert(0, url)
        self.s.setValue("streams", json.dumps(lst[:15]))

    def folder(self, section, default):
        return self.s.value(f"folder/{section}", default)

    def set_folder(self, section, path):
        self.s.setValue(f"folder/{section}", path)


class Engine(QObject):
    _ev_end = Signal()
    _ev_playing = Signal()
    _ev_error = Signal()

    currentChanged = Signal()      # сменился файл
    queueChanged = Signal()
    stopped = Signal()             # очередь закончилась
    recentChanged = Signal()
    error = Signal(str)
    osdRequested = Signal(str, int)

    def __init__(self, store: Store):
        super().__init__()
        self.store = store
        args = ["--no-video-title-show", "--quiet", "--no-snapshot-preview", "--no-osd",
                f"--avcodec-hw={'any' if store.get('hw_decoding') else 'none'}",
                f"--sub-text-scale={store.get('sub_scale')}"]
        if not store.get("sub_autodetect"):
            args.append("--no-sub-autodetect-file")
        self.inst = vlc.Instance(args) or vlc.Instance(["--quiet"])
        self.mp = self.inst.media_player_new()
        self.mp.video_set_mouse_input(False)
        self.mp.video_set_key_input(False)
        em = self.mp.event_manager()
        em.event_attach(vlc.EventType.MediaPlayerEndReached, lambda e: self._ev_end.emit())
        em.event_attach(vlc.EventType.MediaPlayerPlaying, lambda e: self._ev_playing.emit())
        em.event_attach(vlc.EventType.MediaPlayerEncounteredError, lambda e: self._ev_error.emit())
        self._ev_end.connect(self._on_end)
        self._ev_playing.connect(self._on_playing)
        self._ev_error.connect(self._on_error)

        self.queue: list[str] = []
        self.index = -1
        self.repeat = 0            # 0 — нет, 1 — один файл, 2 — вся очередь
        self.rate = 1.0
        self.eq_preset = -1
        self._eq = None
        self.volume = store.get("volume")
        self.muted = store.get("muted")
        self._resume_ms = 0
        self._resumed = False
        self.title = ""
        self._thumbs = QTimer(self, interval=12000)
        self._thumbs.timeout.connect(self._thumb_tick)
        self._thumbs.start()

    # ── очередь ─────────────────────────────────────────────────────────
    def current(self):
        return self.queue[self.index] if 0 <= self.index < len(self.queue) else None

    def set_queue(self, paths, start=0):
        paths = [p for p in paths if p]
        if not paths:
            return
        self.save_progress()
        self.queue = list(paths)
        self.index = -1
        self.queueChanged.emit()
        self.play_index(start)

    def enqueue(self, paths):
        was_empty = self.current() is None
        self.queue.extend(p for p in paths if p)
        self.queueChanged.emit()
        if was_empty and self.queue:
            self.play_index(len(self.queue) - len(paths))

    def remove(self, i):
        if not (0 <= i < len(self.queue)):
            return
        if i == self.index:
            self.save_progress()
            self.mp.stop()
            del self.queue[i]
            if self.queue:
                self.play_index(min(i, len(self.queue) - 1))
            else:
                self.index = -1
                self.stopped.emit()
        else:
            del self.queue[i]
            if i < self.index:
                self.index -= 1
        self.queueChanged.emit()

    def clear(self):
        self.stop()
        self.queue = []
        self.index = -1
        self.queueChanged.emit()

    def shuffle(self):
        cur = self.current()
        rest = [p for i, p in enumerate(self.queue) if i != self.index]
        random.shuffle(rest)
        self.queue = ([cur] if cur else []) + rest
        self.index = 0 if cur else -1
        self.queueChanged.emit()

    def play_index(self, i):
        if not (0 <= i < len(self.queue)):
            return
        if self.current() is not None:
            self.save_progress()
        self.index = i
        path = self.queue[i]
        media = self.inst.media_new(path) if is_url(path) else self.inst.media_new_path(path)
        self.mp.set_media(media)
        self._media = media
        self._resume_ms = self.progress_for(path) if self.store.get("resume") else 0
        self._resumed = False
        self.title = display_name(path)
        self.mp.play()
        self.currentChanged.emit()
        self.queueChanged.emit()

    def next(self):
        if self.index + 1 < len(self.queue):
            self.play_index(self.index + 1)
        elif self.repeat == 2 and self.queue:
            self.play_index(0)

    def prev(self):
        if self.mp.get_time() > 4000:
            self.mp.set_time(0)
        elif self.index > 0:
            self.play_index(self.index - 1)
        elif self.repeat == 2 and self.queue:
            self.play_index(len(self.queue) - 1)

    def stop(self):
        self.save_progress()
        self.mp.stop()
        self.stopped.emit()

    # ── управление ─────────────────────────────────────────────────────
    def toggle(self):
        st = self.mp.get_state()
        if st in (vlc.State.Ended, vlc.State.Stopped, vlc.State.NothingSpecial, vlc.State.Error):
            if self.current() is not None:
                self.play_index(self.index)
        else:
            self.mp.pause()

    def is_playing(self):
        return self.mp.get_state() == vlc.State.Playing

    def is_active(self):
        return self.current() is not None and self.mp.get_state() in (
            vlc.State.Playing, vlc.State.Paused, vlc.State.Opening, vlc.State.Buffering)

    def seek_rel(self, ms):
        t = self.mp.get_time()
        if t >= 0:
            ln = self.mp.get_length()
            self.mp.set_time(int(max(0, min(t + ms, ln - 500 if ln > 0 else t + ms))))

    def set_volume(self, v):
        self.volume = int(max(0, min(100, v)))
        self.mp.audio_set_volume(self.volume)
        self.store.set("volume", self.volume)

    def set_muted(self, m):
        self.muted = bool(m)
        self.mp.audio_set_mute(self.muted)
        self.store.set("muted", self.muted)

    def set_rate(self, r):
        self.rate = r
        self.mp.set_rate(r)

    def eq_presets(self):
        n = vlc.libvlc_audio_equalizer_get_preset_count()
        return [_dec(vlc.libvlc_audio_equalizer_get_preset_name(i)) for i in range(n)]

    def set_eq(self, idx):
        self.eq_preset = idx
        if idx < 0:
            self._eq = None
            self.mp.set_equalizer(None)
        else:
            self._eq = vlc.libvlc_audio_equalizer_new_from_preset(idx)
            self.mp.set_equalizer(self._eq)

    def audio_tracks(self):
        return [(i, _dec(n)) for i, n in (self.mp.audio_get_track_description() or [])]

    def spu_tracks(self):
        return [(i, _dec(n)) for i, n in (self.mp.video_get_spu_description() or [])]

    def audio_devices(self):
        out = []
        head = self.mp.audio_output_device_enum()
        node = head
        while node:
            d = node.contents
            out.append((_dec(d.device), _dec(d.description)))
            node = d.next
        if head:
            vlc.libvlc_audio_output_device_list_release(head)
        return out

    def current_audio_device(self):
        try:
            return _dec(self.mp.audio_output_device_get())
        except Exception:
            return ""

    def add_subtitle(self, path):
        uri = Path(path).as_uri()
        return self.mp.add_slave(vlc.MediaSlaveType.subtitle, uri, True) == 0

    def snapshot(self):
        pics = Path(QStandardPaths.writableLocation(QStandardPaths.PicturesLocation))
        pics.mkdir(parents=True, exist_ok=True)
        out = pics / f"vlc-snapshot-{time.strftime('%Y%m%d-%H%M%S')}.png"
        self._snap_bg(str(out), 0)
        return str(out)

    def osd(self, text, ms=1400):
        # Подсказку рисует окно Qt поверх видео: встроенный marquee VLC
        # в режиме встраивания подвешивает вывод картинки.
        self.osdRequested.emit(text, ms)

    # ── история и продолжение просмотра ──────────────────────────────────
    def progress_for(self, path):
        for r in self.store.recent():
            if r.get("path") == path:
                return int(r.get("time", 0))
        return 0

    def save_progress(self):
        path = self.current()
        if not path or not self.store.get("history"):
            return
        ln, t = self.mp.get_length(), self.mp.get_time()
        if ln <= 0 or t < 0:
            return
        keep = 5000 < t < ln - 15000
        self._touch_recent(path, t if keep else 0, ln)

    def _snap_bg(self, out, width):
        # Снимок ждёт отрисовки кадра — в главном потоке это может заблокировать окно.
        def run():
            try:
                self.mp.video_take_snapshot(0, out, width, 0)
            except Exception:
                pass
        threading.Thread(target=run, daemon=True).start()

    def _thumb_tick(self):
        path = self.current()
        if path and self.is_playing() and self.mp.has_vout() and self.mp.get_time() > 5000:
            self._snap_bg(str(thumb_path(path)), 320)

    def _touch_recent(self, path, t, ln):
        items = [r for r in self.store.recent() if r.get("path") != path]
        items.insert(0, {"path": path, "title": self.title or display_name(path),
                         "time": int(t), "length": int(ln), "ts": int(time.time())})
        self.store.save_recent(items)
        self.recentChanged.emit()

    def forget(self, path):
        self.store.save_recent([r for r in self.store.recent() if r.get("path") != path])
        self.recentChanged.emit()

    def clear_history(self):
        self.store.save_recent([])
        self.recentChanged.emit()

    # ── события libVLC (уже в главном потоке) ──────────────────────────────
    def _on_playing(self):
        self.mp.audio_set_volume(self.volume)
        self.mp.audio_set_mute(self.muted)
        if self.rate != 1.0:
            self.mp.set_rate(self.rate)
        if self._eq is not None:
            self.mp.set_equalizer(self._eq)
        m = self.mp.get_media()
        if m is not None:
            t = _dec(m.get_meta(vlc.Meta.Title))
            path = self.current() or ""
            if t and t not in (path, display_name(path)) and not t.startswith(("file:", "fd://")):
                self.title = t
        if not self._resumed:
            self._resumed = True
            path = self.current()
            if self._resume_ms > 0:
                self.mp.set_time(self._resume_ms)
                from widgets import fmt_time
                self.osd(f"Продолжено с {fmt_time(self._resume_ms)}", 2500)
            if path and self.store.get("history"):
                self._touch_recent(path, self._resume_ms, max(0, self.mp.get_length()))
            self.currentChanged.emit()

    def _on_end(self):
        path = self.current()
        if path and self.store.get("history"):
            ln = self.mp.get_length()
            self._touch_recent(path, 0, ln)
        if self.repeat == 1 and path:
            self.play_index(self.index)
        elif self.store.get("autoplay_next") and self.index + 1 < len(self.queue):
            self.play_index(self.index + 1)
        elif self.repeat == 2 and self.queue:
            self.play_index(0)
        else:
            self.mp.stop()
            self.stopped.emit()

    def _on_error(self):
        self.error.emit(f"Не удалось открыть: {display_name(self.current() or '')}")
