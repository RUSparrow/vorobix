"""Сборка «VLC Modern Setup.exe».

    .venv\\Scripts\\python.exe build.py               — всё целиком
    .venv\\Scripts\\python.exe build.py --setup-only  — только установщик (после правок setup.py)

1. Рисует иконку.
2. PyInstaller собирает плеер в папку (VLC Modern.exe + библиотеки Python/Qt).
3. Рядом кладётся движок VLC (libvlc + плагины) из установленного VLC.
4. Всё упаковывается в payload.zip, а он — внутрь установщика (setup.py).

Нужны: установленный VLC 3.x (64-бит) и pip install pyinstaller в .venv.
Результат: dist\\VLC Modern Setup.exe
"""
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BUILD = ROOT / "build"
DIST = ROOT / "dist"
APP = BUILD / "app" / "VLC Modern"
VLC_DIR = Path(os.environ.get("VLC_DIR", r"C:\Program Files\VideoLAN\VLC"))

# Плагины VLC, которые встроенному плееру не нужны: собственный интерфейс VLC (Qt5, скины) и т. п.
SKIP_PLUGINS = {"gui", "control", "visualization"}
PLUGIN_MTIME = 1735689600   # 2025-01-01 — та же константа в setup.py


def run(*args):
    print(">", " ".join(str(a) for a in args), flush=True)
    subprocess.run([str(a) for a in args], check=True, cwd=ROOT)


def pyinstaller(*args):
    run(sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN", *args)


def main():
    if not (VLC_DIR / "libvlc.dll").exists():
        sys.exit(f"Не найден VLC в {VLC_DIR} (задайте путь переменной VLC_DIR)")
    setup_only = "--setup-only" in sys.argv and (BUILD / "payload.zip").exists()
    if setup_only:  # плеер не менялся — пересобрать только установщик
        ico = BUILD / "vlc-modern.ico"
        return make_setup(ico)
    shutil.rmtree(BUILD, ignore_errors=True)
    BUILD.mkdir()

    print("1/4 Иконка", flush=True)
    sys.path.insert(0, str(ROOT))
    import install
    ico = install.make_icon(BUILD / "vlc-modern.ico")

    print("2/4 Плеер", flush=True)
    pyinstaller("main.py", "--name", "VLC Modern", "--windowed", "--onedir", "--icon", ico,
                "--distpath", BUILD / "app", "--workpath", BUILD / "work", "--specpath", BUILD,
                "--exclude-module", "tkinter",
                "--exclude-module", "PySide6.QtWebEngineCore", "--exclude-module", "PySide6.QtQuick",
                "--exclude-module", "PySide6.QtQml", "--exclude-module", "PySide6.QtPdf")

    print("3/4 Движок VLC", flush=True)
    dst = APP / "vlc"
    dst.mkdir()
    for f in ("libvlc.dll", "libvlccore.dll", "COPYING.txt"):
        shutil.copy2(VLC_DIR / f, dst / f)
    shutil.copytree(VLC_DIR / "lua", dst / "lua")  # разбор ссылок YouTube и т. п. для «Сетевого потока»
    shutil.copytree(VLC_DIR / "plugins", dst / "plugins",
                    ignore=lambda d, names: [n for n in names if Path(d) == VLC_DIR / "plugins" and n in SKIP_PLUGINS])
    # Кэш плагинов из установленного VLC перечисляет и выкинутые папки — пересобираем его.
    # VLC сверяет в кэше дату каждого плагина. Распаковка меняет даты, поэтому и здесь, и в
    # установщике ставим всем плагинам одну и ту же. Иначе кэш не подходит, и VLC при
    # каждом запуске грузит все ~350 плагинов: первый старт после установки шёл больше 10 секунд.
    (dst / "plugins" / "plugins.dat").unlink(missing_ok=True)
    for p in (dst / "plugins").rglob("*"):
        if p.is_file():
            os.utime(p, (PLUGIN_MTIME, PLUGIN_MTIME))
    if (VLC_DIR / "vlc-cache-gen.exe").exists():
        run(VLC_DIR / "vlc-cache-gen.exe", dst / "plugins")

    # Лицензии — рядом с программой
    for f in ("LICENSE", "THIRD-PARTY-NOTICES.md"):
        shutil.copy2(ROOT / f, APP / f)

    print("4/4 Установщик", flush=True)
    payload = BUILD / "payload.zip"
    with zipfile.ZipFile(payload, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for p in sorted(APP.rglob("*")):
            if p.is_file():
                z.write(p, p.relative_to(APP))
    make_setup(ico)


def make_setup(ico):
    payload = BUILD / "payload.zip"
    DIST.mkdir(exist_ok=True)
    sep = os.pathsep
    pyinstaller("setup.py", "--name", "VLC Modern Setup", "--onefile", "--windowed", "--icon", ico,
                "--distpath", DIST, "--workpath", BUILD / "work-setup", "--specpath", BUILD,
                "--add-data", f"{payload}{sep}.", "--add-data", f"{ico}{sep}.",
                "--add-data", f"{BUILD / 'vlc-modern-256.png'}{sep}.",
                "--exclude-module", "PySide6", "--exclude-module", "vlc")

    out = DIST / "VLC Modern Setup.exe"
    print(f"\nГотово: {out}  ({out.stat().st_size / 1024 / 1024:.0f} МБ)")


if __name__ == "__main__":
    main()
