"""Builds "Vorobix Setup.exe".

    .venv\\Scripts\\python.exe build.py               - everything
    .venv\\Scripts\\python.exe build.py --setup-only  - only the installer (after changes to setup.py)

1. Draws the icon.
2. PyInstaller builds the player into a folder (Vorobix.exe + Python/Qt libraries).
3. The VLC engine (libvlc + plugins) from the installed VLC is put next to it.
4. Everything is packed into payload.zip, and that goes inside the installer (setup.py).

Needs: installed VLC 3.x (64-bit) and pip install pyinstaller in .venv.
Result: dist\\Vorobix Setup.exe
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
APP = BUILD / "app" / "Vorobix"
VLC_DIR = Path(os.environ.get("VLC_DIR", r"C:\Program Files\VideoLAN\VLC"))

# VLC plugins the embedded player does not need: VLC's own interface (Qt5, skins) and so on.
SKIP_PLUGINS = {"gui", "control", "visualization"}
PLUGIN_MTIME = 1735689600   # 2025-01-01, same constant in setup.py


def run(*args):
    print(">", " ".join(str(a) for a in args), flush=True)
    subprocess.run([str(a) for a in args], check=True, cwd=ROOT)


def pyinstaller(*args):
    run(sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN", *args)


def main():
    if not (VLC_DIR / "libvlc.dll").exists():
        sys.exit(f"VLC not found in {VLC_DIR} (set the path in the VLC_DIR variable)")
    setup_only = "--setup-only" in sys.argv and (BUILD / "payload.zip").exists()
    if setup_only:  # the player did not change: rebuild only the installer
        ico = BUILD / "vorobix.ico"
        return make_setup(ico)
    shutil.rmtree(BUILD, ignore_errors=True)
    BUILD.mkdir()

    print("1/4 Icon", flush=True)
    sys.path.insert(0, str(ROOT))
    import install
    ico = install.make_icon(BUILD / "vorobix.ico")

    print("2/4 Player", flush=True)
    pyinstaller("main.py", "--name", "Vorobix", "--windowed", "--onedir", "--icon", ico,
                "--distpath", BUILD / "app", "--workpath", BUILD / "work", "--specpath", BUILD,
                "--exclude-module", "tkinter",
                "--exclude-module", "PySide6.QtWebEngineCore", "--exclude-module", "PySide6.QtQuick",
                "--exclude-module", "PySide6.QtQml", "--exclude-module", "PySide6.QtPdf")

    print("3/4 VLC engine", flush=True)
    dst = APP / "vlc"
    dst.mkdir()
    for f in ("libvlc.dll", "libvlccore.dll", "COPYING.txt"):
        shutil.copy2(VLC_DIR / f, dst / f)
    shutil.copytree(VLC_DIR / "lua", dst / "lua")  # YouTube and other link parsing for "Network stream"
    shutil.copytree(VLC_DIR / "plugins", dst / "plugins",
                    ignore=lambda d, names: [n for n in names if Path(d) == VLC_DIR / "plugins" and n in SKIP_PLUGINS])
    # The plugin cache of the installed VLC also lists the folders we dropped, so rebuild it.
    # VLC checks each plugin's date against the cache. Unpacking changes dates, so here and in the
    # installer every plugin gets the same date. Otherwise the cache does not match and VLC loads
    # all ~350 plugins on every start: the first start after install took over 10 seconds.
    (dst / "plugins" / "plugins.dat").unlink(missing_ok=True)
    for p in (dst / "plugins").rglob("*"):
        if p.is_file():
            os.utime(p, (PLUGIN_MTIME, PLUGIN_MTIME))
    if (VLC_DIR / "vlc-cache-gen.exe").exists():
        run(VLC_DIR / "vlc-cache-gen.exe", dst / "plugins")

    # Licenses go next to the program
    for f in ("LICENSE", "THIRD-PARTY-NOTICES.md"):
        shutil.copy2(ROOT / f, APP / f)

    print("4/4 Installer", flush=True)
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
    pyinstaller("setup.py", "--name", "Vorobix Setup", "--onefile", "--windowed", "--icon", ico,
                "--distpath", DIST, "--workpath", BUILD / "work-setup", "--specpath", BUILD,
                "--add-data", f"{payload}{sep}.", "--add-data", f"{ico}{sep}.",
                "--add-data", f"{BUILD / 'vorobix-256.png'}{sep}.",
                "--exclude-module", "PySide6", "--exclude-module", "vlc")

    out = DIST / "Vorobix Setup.exe"
    print(f"\nDone: {out}  ({out.stat().st_size / 1024 / 1024:.0f} MB)")


if __name__ == "__main__":
    main()
