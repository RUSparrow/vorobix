"""Обёртка над libVLC: очередь, история, продолжение с места остановки."""
import collections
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
    """В собранной версии движок VLC лежит рядом с программой (папка vlc).

    Windows: vlc/libvlc.dll рядом с exe. Linux (AppImage): vlc/lib/libvlc.so.5, пути к
    зависимостям выставляет AppRun. macOS: VLC Modern.app/Contents/Frameworks/vlc/lib/libvlc.dylib.
    """
    if not getattr(sys, "frozen", False):
        return
    exe_dir = Path(sys.executable).resolve().parent
    for root in (exe_dir / "vlc", exe_dir.parent / "Frameworks" / "vlc", exe_dir.parent / "Resources" / "vlc"):
        if sys.platform == "win32" and (root / "libvlc.dll").exists():
            os.add_dll_directory(str(root))
            os.environ["PATH"] = str(root) + os.pathsep + os.environ.get("PATH", "")
            os.environ["PYTHON_VLC_LIB_PATH"] = str(root / "libvlc.dll")
            os.environ["PYTHON_VLC_MODULE_PATH"] = str(root / "plugins")
            return
        lib = root / "lib"
        name = "libvlc.dylib" if sys.platform == "darwin" else "libvlc.so.5"
        if (lib / name).exists():
            import ctypes
            core = "libvlccore.dylib" if sys.platform == "darwin" else "libvlccore.so.9"
            if (lib / core).exists():   # ядро грузим заранее, чтобы libvlc нашла его без системных путей
                ctypes.CDLL(str(lib / core), mode=ctypes.RTLD_GLOBAL)
            os.environ["PYTHON_VLC_LIB_PATH"] = str(lib / name)
            os.environ["PYTHON_VLC_MODULE_PATH"] = str(root / "plugins")
            os.environ["VLC_PLUGIN_PATH"] = str(root / "plugins")
            return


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
        "mix_audio": False,   # играть все аудиодорожки файла одновременно
        "fit_window": True,   # подгонять окно под форму видео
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
        if os.environ.get("VLCMODERN_SELFTEST"):   # журнал libVLC для проверки сборок
            args += ["--verbose=2", "--file-logging", f"--logfile={os.environ['VLCMODERN_SELFTEST']}.vlc.log"]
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

        # Несколько аудиодорожек сразу. libVLC 3 играет одну дорожку на проигрыватель,
        # поэтому каждую дополнительную играет свой проигрыватель того же файла без видео,
        # синхронизированный с основным. Сам файл не меняется.
        self.mix = store.get("mix_audio")
        self.audio_device = ""
        self._comps: list[dict] = []          # {"mp": MediaPlayer, "tid": id дорожки}
        self._sync = QTimer(self, interval=250)
        self._sync.timeout.connect(self._sync_companions)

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
        self._stop_companions()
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
        self._stop_companions()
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

    def _players(self):
        return [self.mp] + [c["mp"] for c in self._comps]

    def set_volume(self, v):
        self.volume = int(max(0, min(100, v)))
        for mp in self._players():
            mp.audio_set_volume(self.volume)
        self.store.set("volume", self.volume)

    def set_muted(self, m):
        self.muted = bool(m)
        for mp in self._players():
            mp.audio_set_mute(self.muted)
        self.store.set("muted", self.muted)

    def set_rate(self, r):
        self.rate = r
        for mp in self._players():
            mp.set_rate(r)

    def eq_presets(self):
        n = vlc.libvlc_audio_equalizer_get_preset_count()
        return [_dec(vlc.libvlc_audio_equalizer_get_preset_name(i)) for i in range(n)]

    def set_eq(self, idx):
        self.eq_preset = idx
        if idx < 0:
            self._eq = None
        else:
            self._eq = vlc.libvlc_audio_equalizer_new_from_preset(idx)
        for mp in self._players():
            mp.set_equalizer(self._eq)

    def audio_tracks(self):
        return [(i, _dec(n)) for i, n in (self.mp.audio_get_track_description() or [])]

    def set_audio_device(self, dev):
        self.audio_device = dev or ""
        for mp in self._players():
            mp.audio_output_device_set(None, dev)

    # ── несколько аудиодорожек одновременно ─────────────────────────────
    def real_audio_ids(self):
        return [t for t, _ in self.audio_tracks() if t != -1]

    def can_mix(self):
        path = self.current()
        return bool(path) and not is_url(path) and len(self.real_audio_ids()) >= 2

    def active_audio(self):
        """Дорожки, которые слышны сейчас."""
        main = self.mp.audio_get_track()
        ids = [main] if main != -1 else []
        return ids + [c["tid"] for c in self._comps]

    def set_mix(self, on):
        """Переключатель «Все дорожки вместе». Запоминается для следующих файлов."""
        self.mix = bool(on)
        self.store.set("mix_audio", self.mix)
        if self.mix and self.can_mix():
            self.set_active_audio(self.real_audio_ids())
        else:
            self._stop_companions()

    def toggle_audio(self, tid):
        """Клик по дорожке: в режиме смешивания включает/выключает её, иначе — выбирает одну."""
        if not self.mix or not self.can_mix():
            self._stop_companions()
            self.mp.audio_set_track(tid)
            return
        ids = self.active_audio()
        ids = [t for t in ids if t != tid] if tid in ids else ids + [tid]
        order = self.real_audio_ids()
        self.set_active_audio(sorted(ids, key=lambda t: order.index(t) if t in order else 99))

    def set_active_audio(self, ids):
        ids = [t for t in ids if t != -1]
        if not ids:
            self._stop_companions()
            self.mp.audio_set_track(-1)
            return
        if self.mp.audio_get_track() != ids[0]:
            self.mp.audio_set_track(ids[0])
        want = ids[1:]
        for c in [c for c in self._comps if c["tid"] not in want]:
            self._release_companion(c)
        have = {c["tid"] for c in self._comps}
        for tid in want:
            if tid not in have:
                self._start_companion(tid)
        if self._comps:
            self._sync.start()

    def _start_companion(self, tid):
        path = self.current()
        if not path:
            return
        mp = self.inst.media_player_new()
        media = self.inst.media_new_path(path)
        t = max(0, self.mp.get_time())
        # Дорожку выбираем по порядковому номеру (:audio-track), а не по id: нумерация id в разных
        # сборках VLC (3.0.16 в Ubuntu, 3.0.21 на macOS) не совпадает с той, что видит основной плеер.
        ids = self.real_audio_ids()
        sel = f":audio-track={ids.index(tid)}" if tid in ids else f":audio-track-id={tid}"
        for opt in (":no-video", ":no-spu", ":no-sub-autodetect-file", sel,
                    f":start-time={t / 1000:.3f}"):
            media.add_option(opt)
        mp.set_media(media)
        mp.audio_set_volume(self.volume)
        mp.audio_set_mute(self.muted)
        if self.audio_device:
            mp.audio_output_device_set(None, self.audio_device)
        if self._eq is not None:
            mp.set_equalizer(self._eq)
        mp.play()
        if self.rate != 1.0:
            mp.set_rate(self.rate)
        self._comps.append({"mp": mp, "tid": tid, "media": media, "started": time.monotonic(),
                            "drift": collections.deque(maxlen=9)})

    def _release_companion(self, c):
        self._comps.remove(c)
        try:
            c["mp"].stop()
            c["mp"].release()
        except Exception:
            pass

    def _stop_companions(self):
        self._sync.stop()
        for c in list(self._comps):
            self._release_companion(c)

    def _sync_companions(self):
        """Держит дополнительные дорожки в такт с основной: пауза, перемотка, скорость, расхождение."""
        if not self._comps:
            self._sync.stop()
            return
        st = self.mp.get_state()
        if st in (vlc.State.Ended, vlc.State.Stopped, vlc.State.Error, vlc.State.NothingSpecial):
            self._stop_companions()
            return
        main_t = self.mp.get_time()
        for c in self._comps:
            mp = c["mp"]
            cst = mp.get_state()
            if cst in (vlc.State.Opening, vlc.State.Buffering, vlc.State.NothingSpecial):
                continue
            if cst in (vlc.State.Ended, vlc.State.Stopped, vlc.State.Error):
                if st == vlc.State.Playing and main_t < self.mp.get_length() - 1000:
                    mp.play()  # перемотали назад после конца — запускаем снова
                continue
            if st == vlc.State.Paused and cst == vlc.State.Playing:
                mp.set_pause(1)
            elif st == vlc.State.Playing and cst == vlc.State.Paused:
                mp.set_pause(0)
            if abs(mp.get_rate() - self.rate) > 0.01:
                mp.set_rate(self.rate)
            ct = mp.get_time()
            if not c.get("aligned") and cst == vlc.State.Playing and main_t >= 0:
                # пока дорожка открывалась, основное видео ушло вперёд — выравниваем один раз сразу
                c["aligned"] = True
                mp.set_time(main_t)
                c["started"] = time.monotonic()
                continue
            if main_t < 0 or ct < 0 or time.monotonic() - c["started"] < 0.8:
                continue
            d = main_t - ct
            if abs(d) > 1500:
                # явная перемотка основного видео — догоняем сразу
                mp.set_time(main_t)
                c["started"] = time.monotonic()
                c["drift"].clear()
                continue
            # get_time() в libVLC 3 обновляется рывками (шум ±300 мс), поэтому смотрим на медиану
            # за ~2 с (шаг значений до 250 мс) и подстраиваем только при устойчивом расхождении
            # больше 0.4 с — иначе звук щёлкал бы от лишних перемоток.
            c["drift"].append(d)
            if len(c["drift"]) == c["drift"].maxlen:
                med = sorted(c["drift"])[len(c["drift"]) // 2]
                if abs(med) > 400:
                    mp.set_time(main_t)
                    c["started"] = time.monotonic()
                    c["drift"].clear()

    def _auto_mix(self):
        if self.mix and self.can_mix() and not self._comps:
            self.set_active_audio(self.real_audio_ids())
            self.osd("Все аудиодорожки вместе", 1600)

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
            if self.mix:
                # Список дорожек появляется позже события Playing, а с медленного диска — через
                # секунды. Пробуем несколько раз; _auto_mix ничего не делает, если уже смешивает.
                for ms in (500, 1500, 3000, 6000):
                    QTimer.singleShot(ms, self._auto_mix)
            self.currentChanged.emit()

    def _on_end(self):
        self._stop_companions()
        path = self.current()
        ln = self.mp.get_length()
        broken = bool(path) and 0 <= ln < 1500 and not is_url(path)
        if broken:
            # Например, оборванная запись: файл есть, но в нём меньше 1.5 с — сообщаем, а не молчим.
            msg = f"Файл пустой или повреждён: {display_name(path)}"
            QTimer.singleShot(0, lambda: self.error.emit(msg))
        elif path and self.store.get("history"):
            self._touch_recent(path, 0, ln)
        if self.repeat == 1 and path and not broken:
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
