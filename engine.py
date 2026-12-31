"""libVLC wrapper: queue, history, resume where you left off."""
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
from PySide6.QtGui import QImage

from i18n import tr


def _use_bundled_vlc():
    """In the built version the VLC engine sits next to the program (the vlc folder).

    Windows: vlc/libvlc.dll next to the exe. Linux (AppImage): vlc/lib/libvlc.so.5, AppRun sets the
    paths to its dependencies. macOS: Vorobix.app/Contents/Resources/vlc/lib/libvlc.dylib.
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
            if (lib / core).exists():   # load the core first so libvlc finds it without system paths
                ctypes.CDLL(str(lib / core), mode=ctypes.RTLD_GLOBAL)
            os.environ["PYTHON_VLC_LIB_PATH"] = str(lib / name)
            os.environ["PYTHON_VLC_MODULE_PATH"] = str(root / "plugins")
            os.environ["VLC_PLUGIN_PATH"] = str(root / "plugins")
            return


_use_bundled_vlc()
import vlc  # noqa: E402

import videocheck  # noqa: E402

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
        "hide_library_on_play": True, "volume": 80, "muted": False, "language": "auto",
        "mix_audio": False,   # play all audio tracks of a file at once
        "fit_window": True,   # fit the window to the shape of the video
        "check_updates": True,   # quietly check GitHub for a new version (updater.py)
        "video_check": True,  # look at the edges of the picture and change the video mode if needed
        "video_mode": "",     # chosen mode from videocheck.modes(); "" is the best one
    }

    def __init__(self):
        self.s = QSettings()  # organization/name come from QApplication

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

    currentChanged = Signal()      # the file changed
    queueChanged = Signal()
    stopped = Signal()             # the queue ended
    recentChanged = Signal()
    error = Signal(str)
    osdRequested = Signal(str, int)
    playerRecreated = Signal()     # new MediaPlayer: the window must attach itself again
    videoModeChanged = Signal(str)

    def __init__(self, store: Store):
        super().__init__()
        self.store = store
        # Video mode (hardware/software decoding, Direct3D 11/9, OpenGL). Start with the saved one; if the
        # picture has coloured stripes at the edges, _check_edges moves to the next mode and saves it.
        self.grab_video = None     # main.py: () -> (QImage, QRect of the picture), the video area on the screen
        self._snaps = 0            # snapshots being taken: the player must not be recreated meanwhile
        self._snaps_lock = threading.Lock()
        self.last_edge_check = None
        self._quiet_resume = False
        self._edge_hits = 0
        self._edge_gave_up = False
        self._checked_path = None
        self.inst = self.mp = None
        self._make_player()
        self._ev_end.connect(self._on_end)
        self._ev_playing.connect(self._on_playing)
        self._ev_error.connect(self._on_error)

        self.queue: list[str] = []
        self.index = -1
        self.repeat = 0            # 0: off, 1: one file, 2: whole queue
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

        # Several audio tracks at once. libVLC 3 plays one track per player, so every extra
        # track is played by its own player of the same file without video, kept in sync with
        # the main one. The file itself is not changed.
        self.mix = store.get("mix_audio")
        self.audio_device = ""
        self._comps: list[dict] = []          # {"mp": MediaPlayer, "tid": track id}
        self._sync = QTimer(self, interval=250)
        self._sync.timeout.connect(self._sync_companions)

    # ── player and video mode ─────────────────────────────────────────
    def video_modes(self):
        return videocheck.modes(self.store.get("hw_decoding"))

    def video_mode(self):
        ms = self.video_modes()
        key = self.store.get("video_mode")
        return next((m for m in ms if m[0] == key), ms[0])

    def _make_player(self):
        store = self.store
        args = ["--no-video-title-show", "--quiet", "--no-snapshot-preview", "--no-osd",
                f"--sub-text-scale={store.get('sub_scale')}"] + self.video_mode()[3]
        if not store.get("sub_autodetect"):
            args.append("--no-sub-autodetect-file")
        if os.environ.get("VLCMODERN_SELFTEST"):   # libVLC log for checking builds
            args += ["--verbose=2", "--file-logging", f"--logfile={os.environ['VLCMODERN_SELFTEST']}.vlc.log"]
        if os.environ.get("VLCMODERN_VIDEO_ARGS"):  # for tests: extra libVLC arguments
            args += os.environ["VLCMODERN_VIDEO_ARGS"].split()
        self.inst = vlc.Instance(args) or vlc.Instance(["--quiet"])
        self.mp = self.inst.media_player_new()
        self.mp.video_set_mouse_input(False)
        self.mp.video_set_key_input(False)
        em = self.mp.event_manager()
        em.event_attach(vlc.EventType.MediaPlayerEndReached, lambda e: self._ev_end.emit())
        em.event_attach(vlc.EventType.MediaPlayerPlaying, lambda e: self._ev_playing.emit())
        em.event_attach(vlc.EventType.MediaPlayerEncounteredError, lambda e: self._ev_error.emit())

    def set_video_mode(self, key):
        """Switch the video mode now: recreate libVLC and go on from the same place."""
        self.store.set("video_mode", key)
        self.videoModeChanged.emit(videocheck.label(self.video_mode()))
        self._recreate()

    def reset_video_mode(self):
        """Pick the mode again from the best one (also after the decoding setting changes)."""
        self._checked_path = None
        self._edge_gave_up = False
        self.set_video_mode("")

    def _recreate(self):
        if self._snaps:   # a snapshot is still running in its thread, wait for it
            QTimer.singleShot(200, self._recreate)
            return
        path, idx = self.current(), self.index
        t = self.mp.get_time() if path else -1
        paused = self.mp.get_state() == vlc.State.Paused
        if path:
            self.save_progress()
        self._stop_companions()
        old_mp, old_inst = self.mp, self.inst
        old_mp.stop()
        old_mp.release()
        self._make_player()
        old_inst.release()
        self.playerRecreated.emit()
        if path:
            self.play_index(idx)
            self._resume_ms = max(0, t)
            self._quiet_resume = True
            if paused:
                QTimer.singleShot(800, lambda: self.mp.get_state() == vlc.State.Playing and self.mp.pause())

    def _schedule_edge_check(self):
        path = self.current()
        if not path or self._edge_gave_up or not self.store.get("video_check") or path == self._checked_path:
            return
        self._checked_path = path
        self._edge_hits = 0
        # Two checks at different moments: the stripe must be there both times, so that one blue
        # frame (sky, a game menu) does not change the mode.
        for ms in (2500, 6000):
            QTimer.singleShot(ms, lambda p=path: self._check_edges(p))

    def _check_edges(self, path):
        if path != self.current() or not self.is_playing() or not self.mp.has_vout():
            return
        sides = set()
        # 1) The video area on the screen: what the person sees, including faults of the video output.
        if self.grab_video:
            try:
                img, rect = self.grab_video()
                sides |= set(videocheck.edge_artifacts(img, rect))
            except Exception:
                pass
        # 2) The whole decoded frame: spare rows left by the hardware decoder.
        out = str(data_dir() / "edgecheck.png")
        try:
            os.remove(out)
        except OSError:
            pass
        self._snap_bg(out, 0)

        def after(tries=0):
            if not os.path.exists(out) and tries < 10:
                QTimer.singleShot(300, lambda: after(tries + 1))
                return
            found = sides | set(videocheck.edge_artifacts(QImage(out)) if os.path.exists(out) else [])
            self._edge_result(path, sorted(found))
        QTimer.singleShot(300, after)

    def _edge_result(self, path, sides):
        self.last_edge_check = {"path": path, "mode": self.video_mode()[0], "sides": sides}
        if not sides or path != self.current():
            return
        self._edge_hits += 1
        if self._edge_hits < 2:
            return
        ms = self.video_modes()
        i = ms.index(self.video_mode())
        if i + 1 < len(ms):
            nxt = ms[i + 1]
            self.osd(tr("Coloured stripes at the edges. Switching to: {m}", m=videocheck.label(nxt)), 3500)
            self._checked_path = None   # check the same file again in the new mode
            self.set_video_mode(nxt[0])
        else:
            # Stripes in every mode: they are part of the video itself. Go back to the best mode
            # and stop checking until the next start.
            self._edge_gave_up = True
            if self.video_mode() != ms[0]:
                self.set_video_mode("")

    # ── queue ─────────────────────────────────────────────────────────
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

    # ── control ─────────────────────────────────────────────────────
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

    # ── several audio tracks at once ─────────────────────────────
    def real_audio_ids(self):
        return [t for t, _ in self.audio_tracks() if t != -1]

    def can_mix(self):
        path = self.current()
        return bool(path) and not is_url(path) and len(self.real_audio_ids()) >= 2

    def active_audio(self):
        """Tracks that can be heard now."""
        main = self.mp.audio_get_track()
        ids = [main] if main != -1 else []
        return ids + [c["tid"] for c in self._comps]

    def set_mix(self, on):
        """The 'All tracks together' switch. Remembered for the next files."""
        self.mix = bool(on)
        self.store.set("mix_audio", self.mix)
        if self.mix and self.can_mix():
            self.set_active_audio(self.real_audio_ids())
        else:
            self._stop_companions()

    def toggle_audio(self, tid):
        """Click on a track: when mixing, turns it on/off; otherwise picks only it."""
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
        # Pick the track by its index (:audio-track), not by id: id numbering differs between VLC
        # builds (3.0.16 on Ubuntu, 3.0.21 on macOS) and the main player sees other ids.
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
        """Keeps the extra tracks in step with the main one: pause, seeking, speed, drift."""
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
                    mp.play()  # seeked back after the end: start again
                continue
            if st == vlc.State.Paused and cst == vlc.State.Playing:
                mp.set_pause(1)
            elif st == vlc.State.Playing and cst == vlc.State.Paused:
                mp.set_pause(0)
            if abs(mp.get_rate() - self.rate) > 0.01:
                mp.set_rate(self.rate)
            ct = mp.get_time()
            if not c.get("aligned") and cst == vlc.State.Playing and main_t >= 0:
                # the main video moved on while the track was opening: align once right away
                c["aligned"] = True
                mp.set_time(main_t)
                c["started"] = time.monotonic()
                continue
            if main_t < 0 or ct < 0 or time.monotonic() - c["started"] < 0.8:
                continue
            d = main_t - ct
            if abs(d) > 1500:
                # the main video was seeked: catch up right away
                mp.set_time(main_t)
                c["started"] = time.monotonic()
                c["drift"].clear()
                continue
            # get_time() in libVLC 3 updates in jumps (±300 ms noise), so we look at the median over
            # ~2 s (values step up to 250 ms) and adjust only on a steady drift over 0.4 s.
            # Otherwise extra seeks would make the sound click.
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
            self.osd(tr("All audio tracks together"), 1600)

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
        # The hint is drawn by a Qt window over the video: VLC's own marquee
        # freezes the picture when VLC is embedded.
        self.osdRequested.emit(text, ms)

    # ── history and resume ──────────────────────────────────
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
        # A snapshot waits for a frame to be drawn; on the main thread this can freeze the window.
        mp = self.mp
        with self._snaps_lock:
            self._snaps += 1

        def run():
            try:
                mp.video_take_snapshot(0, out, width, 0)
            except Exception:
                pass
            finally:
                with self._snaps_lock:
                    self._snaps -= 1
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

    # ── libVLC events (already on the main thread) ──────────────────────────────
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
                if not self._quiet_resume:
                    from widgets import fmt_time
                    self.osd(tr("Resumed from {t}", t=fmt_time(self._resume_ms)), 2500)
            self._quiet_resume = False
            if path and self.store.get("history"):
                self._touch_recent(path, self._resume_ms, max(0, self.mp.get_length()))
            self._schedule_edge_check()
            if self.mix:
                # The track list appears after the Playing event, and from a slow drive seconds later.
                # Try several times; _auto_mix does nothing if it already mixes.
                for ms in (500, 1500, 3000, 6000):
                    QTimer.singleShot(ms, self._auto_mix)
            self.currentChanged.emit()

    def _on_end(self):
        self._stop_companions()
        path = self.current()
        ln = self.mp.get_length()
        broken = bool(path) and 0 <= ln < 1500 and not is_url(path)
        if broken:
            # For example, a cut-off recording: the file exists but is shorter than 1.5 s. Say so instead of staying silent.
            msg = tr("The file is empty or damaged: {name}", name=display_name(path))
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
        self.error.emit(tr("Could not open: {name}", name=display_name(self.current() or "")))
