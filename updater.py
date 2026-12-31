"""Quiet updates: a small badge in the title bar when a new version is out on GitHub.

Nothing is forced. The player checks GitHub Releases a few seconds after start and then every few hours.
If there is a newer version, a small orange "update" badge appears next to the window buttons.
A click opens a popover: "A new version is out" with "Update" and "Later".

"Update" downloads the new build and installs it:
    Windows  — the new installer with /VERYSILENT /RUN: it closes the player, installs, starts it again
    Linux    — the new AppImage replaces the running one ($APPIMAGE), then the player restarts
    macOS    — the .dmg is saved to Downloads and opened (drag the app to Applications)
    other    — (running from sources) the release page opens in the browser

VOROBIX_UPDATE_URL=<url of a JSON like GitHub's releases/latest> overrides the source (for testing).
"""
import hashlib
import os
import platform
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import QObject, QPoint, QTimer, QUrl, Qt, Signal
from PySide6.QtGui import QColor, QDesktopServices, QPainter
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout

import theme as T
from widgets import IconButton, Popover

from i18n import tr

REPO = "RUSparrow/vorobix"
API_URL = os.environ.get("VOROBIX_UPDATE_URL") or f"https://api.github.com/repos/{REPO}/releases/latest"
PAGE_URL = f"https://github.com/{REPO}/releases/latest"
FIRST_CHECK_MS = 8_000
RECHECK_MS = 6 * 3600 * 1000
IS_WIN = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"
FROZEN = getattr(sys, "frozen", False)


def current_version() -> str:
    try:
        from install import VERSION
        return VERSION
    except Exception:
        return "0"


def parse_version(text: str) -> tuple:
    """'v1.4.0' -> (1, 4, 0). Pre-release suffixes ('-beta') are ignored."""
    m = re.match(r"\s*v?(\d+(?:\.\d+)*)", text or "")
    if not m:
        return ()
    parts = [int(x) for x in m.group(1).split(".")]
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def is_newer(remote: str, local: str) -> bool:
    r, l = parse_version(remote), parse_version(local)
    return bool(r) and r > l


def pick_asset(assets, plat=sys.platform, machine=None):
    """The download that fits this computer, or None."""
    machine = (machine or platform.machine()).lower()
    names = [(a.get("name", ""), a) for a in assets or []]

    def first(pred):
        return next((a for n, a in names if pred(n.lower())), None)

    if plat == "win32":
        return first(lambda n: n.endswith(".exe") and "setup" in n)
    if plat == "darwin":
        arm = machine in ("arm64", "aarch64")
        return (first(lambda n: n.endswith(".dmg") and ("arm64" in n if arm else "intel" in n))
                or first(lambda n: n.endswith(".dmg")))
    return first(lambda n: n.endswith(".appimage") and ("x86_64" in n or "amd64" in n)) \
        or first(lambda n: n.endswith(".appimage"))


def _cyrillic(s):
    return bool(re.search("[а-яА-ЯёЁіїєґІЇЄҐ]", s))


def short_notes(body: str, limit=4, lang=None) -> str:
    """A few plain lines from the release notes (no markdown headers, links shortened).
    Release notes are in English and Russian: keep the lines in the user's script when both are there."""
    if lang is None:
        import i18n
        lang = i18n.current()
    want_cyr = lang.split("_")[0] in ("ru", "uk", "be", "bg", "sr", "kk", "mk")
    lines = [l for l in (body or "").splitlines() if l.strip()]
    if any(_cyrillic(l) for l in lines) and any(not _cyrillic(l) and re.search("[A-Za-z]", l) for l in lines):
        lines = [l for l in lines if _cyrillic(l) == want_cyr]
    body = "\n".join(lines)
    out = []
    for line in (body or "").splitlines():
        s = line.strip()
        if not s or s.startswith(("#", "---", "|", "```")):
            continue
        s = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", s)
        s = re.sub(r"[*_`]", "", s).lstrip("-• ").strip()
        if s:
            out.append("• " + s)
        if len(out) >= limit:
            break
    return "\n".join(out)


def digest_ok(path, digest) -> bool:
    """Is the file the same as the one published on GitHub? No digest in the answer: nothing to compare."""
    if not digest:
        return True
    kind, _, want = digest.partition(":")
    if kind != "sha256":
        return True
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest() == want.lower()


def install_mode() -> str:
    """How this copy can update itself: 'setup', 'appimage', 'dmg' or 'page'."""
    if IS_WIN and FROZEN:
        return "setup"
    if os.environ.get("APPIMAGE") and os.access(os.environ["APPIMAGE"], os.W_OK):
        return "appimage"
    if IS_MAC and FROZEN:
        return "dmg"
    return "page"


class Updater(QObject):
    found = Signal(dict)              # {"version", "notes", "url", "page", "asset_name", "size"}
    progress = Signal(int, int)       # bytes done, total
    checked = Signal(str)             # "newer", "latest" or "failed" (offline, GitHub did not answer)
    failed = Signal(str)
    finished = Signal(str)            # what happened, for the popover text

    def __init__(self, store, parent=None):
        super().__init__(parent)
        self.store = store
        self.local = current_version()
        self.info = None
        self.net = QNetworkAccessManager(self)
        self.net.setRedirectPolicy(QNetworkRequest.NoLessSafeRedirectPolicy)
        self._check_reply = None
        self._dl = None
        self._file = None
        self.timer = QTimer(self, interval=RECHECK_MS)
        self.timer.timeout.connect(self.check)

    def start(self):
        if self.store.get("check_updates") and not os.environ.get("VLCMODERN_SELFTEST"):
            QTimer.singleShot(FIRST_CHECK_MS, self.check)
            self.timer.start()

    def set_enabled(self, on):
        self.store.set("check_updates", on)
        if on:
            self.timer.start()
            self.check()
        else:
            self.timer.stop()

    def _request(self, url):
        req = QNetworkRequest(QUrl(url))
        req.setRawHeader(b"User-Agent", f"Vorobix/{self.local}".encode())
        req.setRawHeader(b"Accept", b"application/vnd.github+json")
        return req

    # ── check ─────────────────────────────────────────────────────────
    def check(self, asked=False):
        """asked: the person asked for it, so it runs even when the automatic check is off."""
        if self._check_reply is not None or not (asked or self.store.get("check_updates")):
            return
        self._check_reply = self.net.get(self._request(API_URL))
        self._check_reply.finished.connect(self._on_checked)

    def _on_checked(self):
        r, self._check_reply = self._check_reply, None
        r.deleteLater()
        if r.error() != QNetworkReply.NoError:
            self.checked.emit("failed")      # offline or rate-limited: just try again later, quietly
            return
        import json
        try:
            data = json.loads(bytes(r.readAll()).decode("utf-8"))
            tag = data["tag_name"]
        except Exception:
            self.checked.emit("failed")
            return
        if data.get("draft") or data.get("prerelease") or not is_newer(tag, self.local):
            self.checked.emit("latest")
            return
        asset = pick_asset(data.get("assets"))
        self.info = {
            "version": tag.lstrip("vV"),
            "notes": short_notes(data.get("body", "")),
            "page": data.get("html_url") or PAGE_URL,
            "url": asset.get("browser_download_url") if asset else None,
            "asset_name": asset.get("name") if asset else None,
            "size": asset.get("size", 0) if asset else 0,
            "digest": (asset.get("digest") or "") if asset else "",      # "sha256:…", counted by GitHub
        }
        self.found.emit(self.info)
        self.checked.emit("newer")

    # ── download and install ──────────────────────────────────────────
    def busy(self):
        return self._dl is not None

    def update_now(self):
        info = self.info
        mode = install_mode()
        if not info or mode == "page" or not info.get("url"):
            self.open_page()
            self.finished.emit("page")
            return
        if self._dl is not None:
            return
        folder = Path(tempfile.gettempdir()) / "vorobix-update"
        if mode == "appimage":
            folder = Path(os.environ["APPIMAGE"]).parent          # same disk, so the swap is atomic
        elif mode == "dmg":
            folder = Path.home() / "Downloads"
        folder.mkdir(parents=True, exist_ok=True)
        name = info["asset_name"] if mode != "appimage" else f".{info['asset_name']}.part"
        self._target = folder / name
        try:
            self._file = open(self._target, "wb")
        except OSError as ex:
            self.failed.emit(str(ex))
            return
        self._dl = self.net.get(self._request(info["url"]))
        self._dl.readyRead.connect(lambda: self._file.write(bytes(self._dl.readAll())))
        self._dl.downloadProgress.connect(lambda done, total: self.progress.emit(int(done), int(total)))
        self._dl.finished.connect(lambda: self._on_downloaded(mode))

    def cancel(self):
        if self._dl is not None:
            self._dl.abort()

    def _on_downloaded(self, mode):
        r, self._dl = self._dl, None
        self._file.write(bytes(r.readAll()))
        self._file.close()
        err, why = r.error(), r.errorString()
        r.deleteLater()
        if err != QNetworkReply.NoError:
            self._target.unlink(missing_ok=True)
            if err != QNetworkReply.OperationCanceledError:
                self.failed.emit(why)
            return
        size = self.info.get("size") or 0
        if size and self._target.stat().st_size != size:
            self._target.unlink(missing_ok=True)
            self.failed.emit(tr("The download was incomplete."))
            return
        if not digest_ok(self._target, self.info.get("digest")):
            self._target.unlink(missing_ok=True)
            self.failed.emit(tr("The downloaded file is damaged."))
            return
        try:
            getattr(self, f"_install_{mode}")(self._target)
        except Exception as ex:
            self.failed.emit(str(ex))

    def _install_setup(self, path):
        # The installer waits for this window to close, replaces the files and starts the player again.
        # cwd: not the install folder, or the installer could not replace it (a working folder is locked).
        subprocess.Popen([str(path), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/RUN"], cwd=str(Path(path).parent),
                         creationflags=0x00000008 | 0x00000200)  # DETACHED | NEW_GROUP
        self.finished.emit("restart")

    def _install_appimage(self, path):
        target = Path(os.environ["APPIMAGE"])
        os.chmod(path, 0o755)
        os.replace(path, target)          # the running copy keeps its open file; the new one is used next start
        subprocess.Popen([str(target)], start_new_session=True,
                         env={k: v for k, v in os.environ.items() if not k.startswith(("APPIMAGE", "APPDIR", "ARGV0", "OWD"))})
        self.finished.emit("restart")

    def _install_dmg(self, path):
        subprocess.Popen(["open", str(path)])
        self.finished.emit("dmg")

    def open_page(self):
        QDesktopServices.openUrl(QUrl((self.info or {}).get("page") or PAGE_URL))


# ── UI ───────────────────────────────────────────────────────────────────
class UpdateBadge(IconButton):
    """The badge next to the window buttons. Hidden until there is an update."""

    def __init__(self):
        super().__init__("update", "", 34, 18, color=T.ACCENT)
        self.hover_color = T.ACCENT_HI
        self.hide()

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.ACCENT_HI))
        p.drawEllipse(self.width() - 11, 6, 6, 6)


class UpdatePopover(Popover):
    def __init__(self, win, updater: Updater):
        super().__init__(win, 340)
        self.win = win
        self.up = updater
        self.body.setContentsMargins(18, 16, 18, 16)
        self.body.setSpacing(8)
        head = QHBoxLayout()
        icon = QLabel()
        icon.setPixmap(T.icon_pixmap("update", T.ACCENT, 22, 2.0))
        head.addWidget(icon)
        head.addSpacing(6)
        self.title = QLabel()
        self.title.setObjectName("h2")
        head.addWidget(self.title, 1)
        self.body.addLayout(head)
        self.text = QLabel()
        self.text.setWordWrap(True)
        self.body.addWidget(self.text)
        self.notes = QLabel()
        self.notes.setWordWrap(True)
        self.notes.setObjectName("muted")
        self.body.addWidget(self.notes)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(6)
        self.bar.setStyleSheet(f"QProgressBar{{background:{T.ELEV};border:none;border-radius:3px}}"
                               f"QProgressBar::chunk{{background:{T.ACCENT};border-radius:3px}}")
        self.bar.hide()
        self.body.addWidget(self.bar)
        self.body.addSpacing(4)
        row = QHBoxLayout()
        self.link = QPushButton(tr("What's new"))
        self.link.setFlat(True)
        self.link.setCursor(Qt.PointingHandCursor)
        self.link.setStyleSheet(f"color:{T.MUTED};border:none;background:transparent;padding:0;")
        self.link.clicked.connect(updater.open_page)
        row.addWidget(self.link)
        row.addStretch(1)
        self.later = QPushButton(tr("Later"))
        self.later.clicked.connect(self._later)
        self.go = QPushButton(tr("Update"))
        self.go.setObjectName("accent")
        self.go.clicked.connect(self._update)
        row.addWidget(self.later)
        row.addWidget(self.go)
        self.body.addLayout(row)
        updater.progress.connect(self._progress)
        updater.failed.connect(self._failed)
        updater.finished.connect(self._finished)

    def show_info(self, anchor):
        info = self.up.info or {}
        self.title.setText(tr("Vorobix {v} is out", v=info.get("version", "")))
        if not self.up.busy():
            self.text.setText(tr("You have {v}. Please update me, it takes about a minute. "
                                 "Your history and settings stay.", v=self.up.local))
            self.bar.hide()
            self.go.setEnabled(True)
            self.go.setText(tr("Update"))
            self.later.setText(tr("Later"))
        self.notes.setText(info.get("notes", ""))
        self.notes.setVisible(bool(info.get("notes")))
        self.popup_below(anchor)

    def popup_below(self, anchor):
        self.adjustSize()
        g = anchor.mapToGlobal(QPoint(anchor.width(), anchor.height()))
        scr = anchor.screen().availableGeometry()
        x = min(max(scr.left() + 6, g.x() - self.width()), scr.right() - self.width() - 6)
        self.move(x, g.y() + 6)
        self.show()
        self.raise_()

    def _later(self):
        if self.up.busy():
            self.up.cancel()
        self.hide()

    def _update(self):
        self.go.setEnabled(False)
        self.go.setText(tr("Downloading…"))
        self.later.setText(tr("Cancel"))
        self.text.setText(tr("Downloading the new version. You can keep watching."))
        self.bar.setRange(0, 0)
        self.bar.show()
        self.adjustSize()
        self.up.update_now()

    def _progress(self, done, total):
        if total > 0:
            self.bar.setRange(0, 1000)
            self.bar.setValue(int(done * 1000 / total))
            self.go.setText(f"{done * 100 // total}%")

    def _failed(self, why):
        self.bar.hide()
        self.go.setEnabled(True)
        self.go.setText(tr("Try again"))
        self.later.setText(tr("Later"))
        self.text.setText(tr("Could not download the update: {why}", why=why))
        self.adjustSize()

    def _finished(self, what):
        self.bar.hide()
        if what == "restart":
            self.text.setText(tr("Installing. The player will open again in a few seconds."))
            self.adjustSize()
            QTimer.singleShot(600, self.win.close)
        elif what == "dmg":
            self.text.setText(tr("Drag Vorobix to Applications in the window that opened, then restart the player."))
            self.go.setText(tr("Done"))
            self.later.setText(tr("Close"))
            self.adjustSize()
        else:
            self.hide()


def attach(win, anchor_row_layout, index):
    """Adds the badge to the title bar and starts checking. Returns the Updater."""
    up = Updater(win.store, win)
    badge = UpdateBadge()
    pop = UpdatePopover(win, up)

    def on_found(info):
        badge.setToolTip(tr("Vorobix {v} is out. Click to update", v=info["version"]))
        badge.show()

    def on_click():
        if pop.isVisible() or pop.just_closed():
            pop.hide()
            return
        pop.show_info(badge)

    up.found.connect(on_found)
    badge.clicked.connect(on_click)
    anchor_row_layout.insertWidget(index, badge)
    win.updater, win.update_badge, win.update_pop = up, badge, pop
    up.start()
    return up
