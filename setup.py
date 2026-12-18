"""Установщик Vorobix: одна кнопка — распаковать, зарегистрировать, запустить.

Собирается build.py в «Vorobix Setup.exe» вместе с архивом payload.zip
(готовый плеер + движок VLC). Python и VLC на компьютере не нужны.
Права администратора не нужны: ставится в %LOCALAPPDATA%\\Programs\\Vorobix.

    "Vorobix Setup.exe"            — окно установщика
    "Vorobix Setup.exe" /S         — тихая установка (с ярлыком на рабочем столе)
    "Vorobix Setup.exe" /S /NODESKTOP
"""
import os
import shutil
import stat
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path

NAME = "Vorobix"
TARGET = Path(os.environ["LOCALAPPDATA"]) / "Programs" / NAME
EXE = TARGET / f"{NAME}.exe"
# Папка прежней версии, когда программа называлась «VLC Modern». Удаляется при установке Vorobix;
# история и настройки хранятся отдельно и не теряются.
LEGACY_TARGET = Path(os.environ["LOCALAPPDATA"]) / "Programs" / "VLC Modern"
PLUGIN_MTIME = 1735689600   # та же константа в build.py (дата плагинов в кэше VLC)

BG, PANEL, TEXT, MUTED, ACCENT, ACCENT_HI, TRACK = (
    "#0e0e0e", "#1a1a1a", "#f2f2f2", "#9a9a9a", "#ff8800", "#ffa133", "#2a2a2a")


def resource(name: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent / "build"))
    return base / name


def clean_env():
    """Окружение для запуска плеера: без служебных переменных PyInstaller от самого установщика,
    иначе собранный плеер принимает их за свои и не показывает окно."""
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("_PYI", "_MEI", "TCL_", "TK_")) and k not in ("PYTHONPATH", "PYTHONHOME")}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def running_from_target(folder=TARGET):
    """Процессы, запущенные из папки установки (их нужно закрыть перед заменой файлов)."""
    ps = ("Get-Process | Where-Object { $_.Path -and $_.Path.StartsWith($env:T, 'OrdinalIgnoreCase') } "
          "| ForEach-Object { $_.Id }")
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True,
                       text=True, env=dict(os.environ, T=str(folder) + "\\"), creationflags=0x08000000)
    return [int(x) for x in r.stdout.split() if x.strip().isdigit()]


def stop_processes(pids):
    for pid in pids:
        subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True, creationflags=0x08000000)
    time.sleep(0.8)


def _force_remove(func, path, _exc):
    """Файлы «только для чтения» (например, из .git) — снять атрибут и удалить."""
    os.chmod(path, stat.S_IWRITE)
    func(path)


def clear_target(folder=TARGET):
    if not folder.exists():
        return
    for attempt in range(5):
        try:
            shutil.rmtree(folder, onexc=_force_remove)
            return
        except OSError:
            time.sleep(0.6)
    shutil.rmtree(folder, onexc=_force_remove)


def remove_legacy_install():
    """Удаляет программу со старым названием «VLC Modern» (её ярлыки и записи в реестре убирает --register)."""
    if not LEGACY_TARGET.exists():
        return
    try:
        stop_processes(running_from_target(LEGACY_TARGET))
        clear_target(LEGACY_TARGET)
    except OSError:
        pass   # не получилось — не мешаем установке, старая папка просто останется


def do_install(progress, desktop=True):
    """progress(доля 0..1, текст)."""
    progress(0.0, "Подготовка…")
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
                progress(0.92 * done / total, "Копирование файлов…")
    # Даты плагинов — как при сборке кэша plugins.dat, иначе VLC грузит их все при каждом запуске.
    plugins = TARGET / "vlc" / "plugins"
    for f in plugins.rglob("*"):
        if f.is_file() and f.name != "plugins.dat":
            os.utime(f, (PLUGIN_MTIME, PLUGIN_MTIME))
    progress(0.94, "Регистрация в Windows…")
    args = [str(EXE), "--register"] + ([] if desktop else ["--no-desktop"])
    r = subprocess.run(args, cwd=str(TARGET), env=clean_env(), timeout=120)
    if r.returncode != 0:
        raise RuntimeError(f"Регистрация завершилась с кодом {r.returncode}")
    remove_legacy_install()
    progress(1.0, "Готово")


# ── тихий режим ──────────────────────────────────────────────────────────────
def silent():
    stop_processes(running_from_target())
    do_install(lambda f, t: None, desktop="/NODESKTOP" not in [a.upper() for a in sys.argv])
    return 0


# ── окно ─────────────────────────────────────────────────────────────────────
def gui():
    import tkinter as tk
    from tkinter import messagebox

    root = tk.Tk()
    root.title(f"Установка {NAME}")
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
    try:  # тёмный заголовок окна (Windows 10 2004+ / 11)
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
    c.create_text(W // 2, 180, text="Современный медиаплеер на движке VLC", fill=MUTED, font=(font, 10))
    status = c.create_text(W // 2, 214, text=f"Будет установлен в  {TARGET}", fill=MUTED, font=(font, 9),
                           width=W - 60, justify="center")

    # прогресс-бар (появляется после нажатия «Установить»)
    PX0, PX1, PY = 70, W - 70, 252
    track = c.create_line(PX0, PY, PX1, PY, fill=TRACK, width=6, capstyle="round", state="hidden")
    bar = c.create_line(PX0, PY, PX0, PY, fill=ACCENT, width=6, capstyle="round", state="hidden")

    # чекбокс «ярлык на рабочем столе»
    desktop = tk.BooleanVar(value=True)
    chk = tk.Checkbutton(root, text="  Ярлык на рабочем столе", variable=desktop, bg=BG, fg=TEXT,
                         activebackground=BG, activeforeground=TEXT, selectcolor=PANEL, font=(font, 10),
                         bd=0, highlightthickness=0, cursor="hand2")
    chk_win = c.create_window(W // 2, 248, window=chk)

    # большая оранжевая кнопка
    def rounded(x0, y0, x1, y1, r, **kw):
        pts = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1, x1 - r, y1,
               x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]
        return c.create_polygon(pts, smooth=True, **kw)

    BX0, BY0, BX1, BY1 = W // 2 - 110, 290, W // 2 + 110, 338
    btn = rounded(BX0, BY0, BX1, BY1, 24, fill=ACCENT, outline="")
    btn_text = c.create_text(W // 2, (BY0 + BY1) // 2, text="Установить", fill="#111111",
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
            c.itemconfigure(status, text=f"Ошибка: {error}", fill="#ff5c5c")
            state["mode"] = "ready"
            set_button("Повторить")
            return
        c.itemconfigure(status, text="Vorobix установлен — ярлык в меню «Пуск»", fill=TEXT)
        state["mode"] = "done"
        set_button("Запустить")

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
            if not messagebox.askokcancel(f"Установка {NAME}",
                                          "Vorobix сейчас открыт. Закрыть его и продолжить установку?",
                                          parent=root):
                return
            stop_processes(pids)
        state["mode"] = "busy"
        set_button("Установка…", enabled=False)
        c.itemconfigure(chk_win, state="hidden")
        c.itemconfigure(track, state="normal")
        c.itemconfigure(bar, state="normal")
        threading.Thread(target=worker, args=(desktop.get(),), daemon=True).start()

    def on_close():
        if state["mode"] == "busy":
            return  # не прерываем распаковку на середине
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", on_close)
    root.bind("<Return>", lambda e: on_click())
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(silent() if "/S" in [a.upper() for a in sys.argv[1:]] else gui())
