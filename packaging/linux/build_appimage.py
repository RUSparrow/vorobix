"""Сборка VLC-Modern-x86_64.AppImage (запускается на Ubuntu 22.04, см. .github/workflows/build.yml).

Нужны: apt install vlc libvlc-dev libxcb-cursor0 (+ всё, что ставит workflow) и pip install -r requirements.txt pyinstaller.

1. PyInstaller собирает плеер (Python + Qt).
2. Рядом кладётся движок VLC из пакетов Ubuntu: libvlc, плагины и все их библиотеки,
   кроме тех, что есть в любой системе (список исключений проекта AppImage).
3. appimagetool упаковывает всё в один файл. Запуск — двойным щелчком, установка не нужна.
"""
import os
import shutil
import stat
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BUILD = ROOT / "build" / "linux"
APPDIR = BUILD / "AppDir"
APP = APPDIR / "opt" / "vlc-modern"
LIBDIR = Path("/usr/lib/x86_64-linux-gnu")
VLC_PRIV = LIBDIR / "vlc"
SKIP_PLUGINS = {"gui", "control", "visualization"}
EXCLUDELIST_URL = "https://raw.githubusercontent.com/AppImageCommunity/pkg2appimage/master/excludelist"
APPIMAGETOOL_URL = "https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage"


def run(*args, **kw):
    print(">", " ".join(str(a) for a in args), flush=True)
    subprocess.run([str(a) for a in args], check=True, **kw)


def excludelist():
    names = set()
    text = urllib.request.urlopen(EXCLUDELIST_URL, timeout=60).read().decode()
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            names.add(line)
    return names


def is_elf(p: Path):
    try:
        with open(p, "rb") as f:
            return f.read(4) == b"\x7fELF"
    except OSError:
        return False


def ldd(p: Path):
    r = subprocess.run(["ldd", str(p)], capture_output=True, text=True,
                       env={**os.environ, "LD_LIBRARY_PATH": str(APP / "vlc" / "lib")})
    for line in r.stdout.splitlines():
        if "=>" in line:
            name, rest = line.strip().split("=>", 1)
            path = rest.strip().split(" (")[0].strip()
            if path and path != "not" and os.path.isabs(path):
                yield name.strip(), Path(path)
        elif "not found" in line:
            print("  ! не найдено:", line.strip(), "для", p, flush=True)


def main():
    shutil.rmtree(BUILD, ignore_errors=True)
    BUILD.mkdir(parents=True)
    sys.path.insert(0, str(ROOT))
    import install
    icon = BUILD / "vlc-modern.png"
    icon.write_bytes(install._png(256))

    print("1/4 Плеер (PyInstaller)", flush=True)
    run(sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN",
        str(ROOT / "main.py"), "--name", "vlc-modern", "--windowed", "--onedir",
        "--distpath", BUILD / "dist", "--workpath", BUILD / "work", "--specpath", BUILD,
        "--exclude-module", "tkinter", "--exclude-module", "PySide6.QtQuick", "--exclude-module", "PySide6.QtQml",
        "--exclude-module", "PySide6.QtPdf", "--exclude-module", "PySide6.QtWebEngineCore", cwd=ROOT)
    APP.parent.mkdir(parents=True)
    shutil.copytree(BUILD / "dist" / "vlc-modern", APP, symlinks=True)

    print("2/4 Движок VLC", flush=True)
    vlib = APP / "vlc" / "lib"
    vlib.mkdir(parents=True)
    for pat in ("libvlc.so.5*", "libvlccore.so.9*"):
        for f in LIBDIR.glob(pat):
            if not f.is_symlink():
                soname = "libvlc.so.5" if f.name.startswith("libvlc.so") else "libvlccore.so.9"
                shutil.copy2(f, vlib / soname)
    for f in VLC_PRIV.glob("libvlc_*.so*"):        # libvlc_pulse, libvlc_xcb_events, libvlc_vdpau …
        shutil.copy2(f.resolve(), vlib / f.name)
    shutil.copytree(VLC_PRIV / "plugins", APP / "vlc" / "plugins",
                    ignore=lambda d, names: [n for n in names if Path(d) == VLC_PRIV / "plugins" and n in SKIP_PLUGINS])
    (APP / "vlc" / "plugins" / "plugins.dat").unlink(missing_ok=True)
    lua = VLC_PRIV / "lua"
    if lua.exists():
        shutil.copytree(lua, APP / "vlc" / "lua")

    print("3/4 Зависимости", flush=True)
    excl = excludelist()
    have = {p.name for p in APP.rglob("*") if p.is_file()}
    elves = [p for p in (APP / "vlc").rglob("*") if p.is_file() and is_elf(p)]
    qt_plugins = APP / "_internal" / "PySide6" / "Qt" / "plugins"
    elves += [p for p in qt_plugins.rglob("*.so")] if qt_plugins.exists() else []
    copied = 0
    seen = set()
    while elves:
        e = elves.pop()
        for name, path in ldd(e):
            if name in excl or name in have or name in seen:
                continue
            seen.add(name)
            if str(path).startswith(str(APP)):
                continue
            shutil.copy2(path.resolve(), vlib / name)
            have.add(name)
            elves.append(vlib / name)
            copied += 1
    print(f"  скопировано библиотек: {copied}", flush=True)
    for p in vlib.iterdir():
        p.chmod(p.stat().st_mode | stat.S_IWUSR)
        subprocess.run(["strip", "--strip-unneeded", str(p)], capture_output=True)
    # кэш плагинов: без него VLC при каждом запуске перебирает все ~400 плагинов
    gen = VLC_PRIV / "vlc-cache-gen"
    run(gen, APP / "vlc" / "plugins", env={**os.environ, "LD_LIBRARY_PATH": str(vlib)})

    print("4/4 AppImage", flush=True)
    (APPDIR / "AppRun").write_text(
        "#!/bin/sh\n"
        'HERE="$(dirname "$(readlink -f "$0")")"\n'
        'export LD_LIBRARY_PATH="$HERE/opt/vlc-modern/vlc/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"\n'
        'export VLC_PLUGIN_PATH="$HERE/opt/vlc-modern/vlc/plugins"\n'
        'export VLC_DATA_PATH="$HERE/opt/vlc-modern/vlc"\n'
        '# видео libVLC рисует только в окно X11 (в Wayland — через XWayland)\n'
        'export QT_QPA_PLATFORM="${QT_QPA_PLATFORM:-xcb}"\n'
        'exec "$HERE/opt/vlc-modern/vlc-modern" "$@"\n', encoding="utf-8")
    (APPDIR / "AppRun").chmod(0o755)
    shutil.copy2(icon, APPDIR / "vlc-modern.png")
    (APPDIR / "vlc-modern.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=VLC Modern\nComment=Modern media player\n"
        "Exec=vlc-modern %F\nIcon=vlc-modern\nTerminal=false\nCategories=AudioVideo;Player;Video;\n"
        "MimeType=video/mp4;video/x-matroska;video/webm;video/quicktime;video/x-msvideo;audio/mpeg;audio/flac;\n",
        encoding="utf-8")
    tool = BUILD / "appimagetool"
    urllib.request.urlretrieve(APPIMAGETOOL_URL, tool)
    tool.chmod(0o755)
    out = ROOT / "dist" / "VLC-Modern-x86_64.AppImage"
    out.parent.mkdir(exist_ok=True)
    run(tool, "--appimage-extract-and-run", "--no-appstream", APPDIR, out, env={**os.environ, "ARCH": "x86_64"})
    print(f"\nГотово: {out}  ({out.stat().st_size / 1024 / 1024:.0f} МБ)", flush=True)


if __name__ == "__main__":
    main()
