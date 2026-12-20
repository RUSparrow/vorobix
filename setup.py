"""Vorobix installer: one button to unpack, register and start.

build.py builds it into "Vorobix Setup.exe" together with payload.zip
(the ready player + the VLC engine). Python and VLC are not needed on the computer.
No admin rights needed: it installs into %LOCALAPPDATA%\\Programs\\Vorobix.

    "Vorobix Setup.exe"            - installer window
    "Vorobix Setup.exe" /S         - silent install (with a desktop shortcut)
    "Vorobix Setup.exe" /S /NODESKTOP
    "Vorobix Setup.exe" /S /RUN    - update from the player: wait for it to close, install, start it again
"""
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from pathlib import Path

from i18n import set_language, tr

NAME = "Vorobix"
TARGET = Path(os.environ["LOCALAPPDATA"]) / "Programs" / NAME
EXE = TARGET / f"{NAME}.exe"
# Folder of the old version, when the program was called "VLC Modern". Removed when Vorobix is installed;
# history and settings are stored elsewhere and are kept.
LEGACY_TARGET = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "VLC Modern"
PLUGIN_MTIME = 1735689600   # same constant in build.py (plugin date in the VLC cache)

BG, PANEL, TEXT, MUTED, ACCENT, ACCENT_HI, TRACK = (
    "#0e0e0e", "#1a1a1a", "#f2f2f2", "#9a9a9a", "#ff8800", "#ffa133", "#2a2a2a")


def resource(name: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent / "build"))
    return base / name


def clean_env():
    """Environment for starting the player: without the installer's own PyInstaller variables,
    otherwise the built player takes them as its own and shows no window."""
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("_PYI", "_MEI", "TCL_", "TK_")) and k not in ("PYTHONPATH", "PYTHONHOME")}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def running_from_target(folder=TARGET):
    """Processes started from the install folder (they must be closed before files are replaced)."""
    ps = ("Get-Process | Where-Object { $_.Path -and $_.Path.StartsWith($env:T, 'OrdinalIgnoreCase') } "
          "| ForEach-Object { $_.Id }")
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True,
                       text=True, env=dict(os.environ, T=str(folder) + "\\"), creationflags=0x08000000)
    return [int(x) for x in r.stdout.split() if x.strip().isdigit()]


def desktop_dir() -> Path:
    import ctypes
    buf = ctypes.create_unicode_buffer(260)
    ctypes.windll.shell32.SHGetFolderPathW(None, 0x10, None, 0, buf)  # CSIDL_DESKTOPDIRECTORY, as in install.py
    return Path(buf.value)


def stop_processes(pids):
    for pid in pids:
        subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True, creationflags=0x08000000)
    time.sleep(0.8)


def _force_remove(func, path, _exc):
    """Read-only files (for example from .git): clear the flag and delete."""
    os.chmod(path, stat.S_IWRITE)
    func(path)


def _remove_contents(folder):
    for p in folder.iterdir():
        if p.is_dir() and not p.is_symlink():
            shutil.rmtree(p, onexc=_force_remove)
        else:
            _force_remove(os.unlink, p, None)


def clear_target(folder=TARGET, remove_folder=False):
    """Deletes everything inside the folder. The folder itself stays: when the player starts the update,
    the installer (and its PyInstaller parent process) inherits the player's working folder, which is
    this folder, and Windows does not let anyone delete a folder that is a process's working folder."""
    if not folder.exists():
        return
    for attempt in range(6):
        try:
            _remove_contents(folder)
            break
        except OSError:
            if attempt == 5:
                raise
            time.sleep(0.6)
    if remove_folder:
        try:
            folder.rmdir()
        except OSError:
            pass


def remove_legacy_install():
    """Removes the program with the old name "VLC Modern" (--register removes its shortcuts and registry entries)."""
    if not LEGACY_TARGET.exists():
        return
    try:
        stop_processes(running_from_target(LEGACY_TARGET))
        clear_target(LEGACY_TARGET, remove_folder=True)
    except OSError:
        pass   # if it fails, do not block the install; the old folder just stays


def do_install(progress, desktop=True):
    """progress(fraction 0..1, text)."""
    progress(0.0, tr("Preparing…"))
    clear_target()
    TARGET.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(resource("payload.zip")) as z:
        items = z.infolist()
        total = sum(i.file_size for i in items) or 1
        done = 0
        for i, info in enumerate(items):
            z.extract(info, TARGET)
            done += info.file_size
            if i % 25 == 0:
                progress(0.92 * done / total, tr("Copying files…"))
    # Plugin dates must match the plugins.dat cache, otherwise VLC loads all of them on every start.
    plugins = TARGET / "vlc" / "plugins"
    for f in plugins.rglob("*"):
        if f.is_file() and f.name != "plugins.dat":
            os.utime(f, (PLUGIN_MTIME, PLUGIN_MTIME))
    progress(0.94, tr("Registering with Windows…"))
    args = [str(EXE), "--register"] + ([] if desktop else ["--no-desktop"])
    r = subprocess.run(args, cwd=str(TARGET), env=clean_env(), timeout=120)
    if r.returncode != 0:
        raise RuntimeError(f"Registration failed with code {r.returncode}")
    remove_legacy_install()
    progress(1.0, tr("Done"))


# ── silent mode ──────────────────────────────────────────────────────────────
def silent():
    args = [a.upper() for a in sys.argv[1:]]
    if "/RUN" in args:
        # Started by the player's "Update" button: give it time to close on its own (it saves the history).
        for _ in range(30):
            if not running_from_target():
                break
            time.sleep(0.5)
    stop_processes(running_from_target())
    # An update keeps the user's choice about the desktop shortcut: only add it if it was there.
    desktop = "/NODESKTOP" not in args
    if "/RUN" in args:
        desktop = (desktop_dir() / f"{NAME}.lnk").exists()
    do_install(lambda f, t: None, desktop=desktop)
    if "/RUN" in args:
        subprocess.Popen([str(EXE)], cwd=str(TARGET), env=clean_env(), creationflags=0x00000008)
    return 0


# ── window ─────────────────────────────────────────────────────────────────────
def gui():
    import tkinter as tk
    from tkinter import messagebox

    root = tk.Tk()
    root.title(tr("Install {name}", name=NAME))
    root.configure(bg=BG)
    root.resizable(False, False)
    try:
        root.iconbitmap(default=str(resource("vorobix.ico")))
    except tk.TclError:
        pass
    W, H = 560, 380
    root.update_idletasks()
    x = (root.winfo_screenwidth() - W) // 2
    y = (root.winfo_screenheight() - H) // 3
    root.geometry(f"{W}x{H}+{x}+{y}")
    try:  # dark window title bar (Windows 10 2004+ / 11)
        import ctypes
        hwnd = ctypes.windll.user32.GetParent(root.winfo_id())
        val = ctypes.c_int(1)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(val), 4)
    except Exception:
        pass

    font = "Segoe UI"
    c = tk.Canvas(root, width=W, height=H, bg=BG, highlightthickness=0)
    c.pack(fill="both", expand=True)

    logo = tk.PhotoImage(file=str(resource("vorobix-256.png"))).subsample(3)  # ~85px
    c.create_image(W // 2, 78, image=logo)
    c.create_text(W // 2, 150, text=NAME, fill=TEXT, font=(font, 20, "bold"))
    c.create_text(W // 2, 180, text=tr("A modern media player on the VLC engine"), fill=MUTED, font=(font, 10))
    status = c.create_text(W // 2, 214, text=tr("Will be installed to:") + f"  {TARGET}", fill=MUTED, font=(font, 9),
                           width=W - 60, justify="center")

    # progress bar (appears after "Install" is clicked)
    PX0, PX1, PY = 70, W - 70, 252
    track = c.create_line(PX0, PY, PX1, PY, fill=TRACK, width=6, capstyle="round", state="hidden")
    bar = c.create_line(PX0, PY, PX0, PY, fill=ACCENT, width=6, capstyle="round", state="hidden")

    # "desktop shortcut" check box
    desktop = tk.BooleanVar(value=True)
    chk = tk.Checkbutton(root, text="  " + tr("Desktop shortcut"), variable=desktop, bg=BG, fg=TEXT,
                         activebackground=BG, activeforeground=TEXT, selectcolor=PANEL, font=(font, 10),
                         bd=0, highlightthickness=0, cursor="hand2")
    chk_win = c.create_window(W // 2, 248, window=chk)

    # big orange button
    def rounded(x0, y0, x1, y1, r, **kw):
        pts = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1, x1 - r, y1,
               x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]
        return c.create_polygon(pts, smooth=True, **kw)

    BX0, BY0, BX1, BY1 = W // 2 - 110, 290, W // 2 + 110, 338
    btn = rounded(BX0, BY0, BX1, BY1, 24, fill=ACCENT, outline="")
    btn_text = c.create_text(W // 2, (BY0 + BY1) // 2, text=tr("Install"), fill="#111111",
                             font=(font, 12, "bold"))
    state = {"mode": "ready", "enabled": True}

    def set_button(text, enabled=True):
        state["enabled"] = enabled
        c.itemconfigure(btn_text, text=text, fill="#111111" if enabled else "#555555")
        c.itemconfigure(btn, fill=ACCENT if enabled else TRACK)

    def hover(on):
        if state["enabled"]:
            c.itemconfigure(btn, fill=ACCENT_HI if on else ACCENT)
            c.configure(cursor="hand2" if on else "")

    for item in (btn, btn_text):
        c.tag_bind(item, "<Enter>", lambda e: hover(True))
        c.tag_bind(item, "<Leave>", lambda e: hover(False))
        c.tag_bind(item, "<Button-1>", lambda e: on_click())

    def progress(frac, text):
        def apply():
            c.coords(bar, PX0, PY, PX0 + max(1, (PX1 - PX0) * frac), PY)
            c.itemconfigure(status, text=text, fill=MUTED)
        root.after(0, apply)

    def finished(error=None):
        if error:
            c.itemconfigure(status, text=tr("Error: {error}", error=error), fill="#ff5c5c")
            state["mode"] = "ready"
            set_button(tr("Try again"))
            return
        c.itemconfigure(status, text=tr("Vorobix is installed. You can find it in the Start menu."), fill=TEXT)
        state["mode"] = "done"
        set_button(tr("Start"))

    def worker(want_desktop):
        try:
            do_install(progress, want_desktop)
            root.after(0, finished)
        except Exception as e:  # noqa: BLE001
            root.after(0, lambda: finished(str(e)))

    def on_click():
        if not state["enabled"]:
            return
        if state["mode"] == "done":
            subprocess.Popen([str(EXE)], cwd=str(TARGET), env=clean_env(), creationflags=0x00000008)
            root.destroy()
            return
        pids = running_from_target()
        if pids:
            if not messagebox.askokcancel(tr("Install {name}", name=NAME),
                                          tr("Vorobix is open now. Close it and continue?"),
                                          parent=root):
                return
            stop_processes(pids)
        state["mode"] = "busy"
        set_button(tr("Installing…"), enabled=False)
        c.itemconfigure(chk_win, state="hidden")
        c.itemconfigure(track, state="normal")
        c.itemconfigure(bar, state="normal")
        threading.Thread(target=worker, args=(desktop.get(),), daemon=True).start()

    def on_close():
        if state["mode"] == "busy":
            return  # do not stop in the middle of unpacking
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", on_close)
    root.bind("<Return>", lambda e: on_click())
    root.mainloop()
    return 0


if __name__ == "__main__":
    os.chdir(tempfile.gettempdir())   # do not keep the install folder busy (see clear_target)
    set_language("auto")
    sys.exit(silent() if "/S" in [a.upper() for a in sys.argv[1:]] else gui())
