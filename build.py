"""Builds "Vorobix Setup.exe".

    .venv\\Scripts\\python.exe build.py               - everything
    .venv\\Scripts\\python.exe build.py --setup-only  - only the installer (after changes to setup.py)
    build.py --app-only   - steps 1-3: only the player folder (build\\app\\Vorobix)
    build.py --pack-only  - step 4: the installer from that folder. CI signs Vorobix.exe between the two.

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
# Also streaming and recording (access_output, stream_out, mux): the player only plays.
SKIP_PLUGINS = {"gui", "control", "visualization", "access_output", "stream_out", "mux"}
# Single plugins the player does not need: SRT/RIST/VNC streams, webcams and TV tuners, screen capture,
# Blu-ray Java menus (need Java anyway).
SKIP_PLUGIN_FILES = {"libaccess_srt_plugin.dll", "librist_plugin.dll", "libvnc_plugin.dll", "libdshow_plugin.dll",
                     "libdtv_plugin.dll", "libscreen_plugin.dll", "libbluray-j2se-1.4.1.jar",
                     "libbluray-awt-j2se-1.4.1.jar"}
# Parts of Qt that PyInstaller copies but the player does not use (about 40 MB unpacked):
# QML/Quick (pulled in by the virtual keyboard plugin), PDF (image plugin), software OpenGL, Qt's own
# translations (the player has its own), OpenSSL for Qt (Qt uses Windows' own TLS, "schannel").
# Paths are relative to the player folder; * matches any characters.
UNUSED_QT = ["_internal/PySide6/Qt6Quick*", "_internal/PySide6/Qt6Qml*", "_internal/PySide6/Qt6Pdf*",
             "_internal/PySide6/Qt6VirtualKeyboard*", "_internal/PySide6/Qt6OpenGL*",
             "_internal/PySide6/opengl32sw.dll", "_internal/PySide6/translations",
             "_internal/PySide6/plugins/platforminputcontexts", "_internal/PySide6/plugins/imageformats/qpdf.dll",
             "_internal/PySide6/plugins/tls/qopensslbackend.dll", "_internal/PySide6/plugins/tls/qcertonlybackend.dll",
             "_internal/libcrypto-3-x64.dll", "_internal/libssl-3-x64.dll"]
PLUGIN_MTIME = 1735689600   # 2025-01-01, same constant in setup.py


def run(*args):
    print(">", " ".join(str(a) for a in args), flush=True)
    subprocess.run([str(a) for a in args], check=True, cwd=ROOT)


def pyinstaller(*args):
    run(sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN", *args)


def version_file(name, description):
    """Name and version shown in the file's Properties. SignPath signs only files that have them."""
    from install import NAME, VERSION
    nums = tuple(([int(x) for x in VERSION.split(".")] + [0, 0, 0, 0])[:4])
    strings = {"CompanyName": NAME, "ProductName": NAME, "ProductVersion": VERSION, "FileVersion": VERSION,
               "FileDescription": description, "OriginalFilename": f"{name}.exe", "InternalName": name,
               "LegalCopyright": "GPL-3.0-or-later"}
    table = ", ".join(f"StringStruct({k!r}, {v!r})" for k, v in strings.items())
    path = BUILD / f"{name}.version.txt"
    path.write_text(f"VSVersionInfo(ffi=FixedFileInfo(filevers={nums}, prodvers={nums}), "
                    f"kids=[StringFileInfo([StringTable('040904B0', [{table}])]), "
                    f"VarFileInfo([VarStruct('Translation', [1033, 1200])])])\n", encoding="utf-8")
    return path


def main():
    sys.path.insert(0, str(ROOT))
    # install.py imports python-vlc, which must find libVLC even if VLC is only unpacked, not installed.
    os.environ.setdefault("PYTHON_VLC_LIB_PATH", str(VLC_DIR / "libvlc.dll"))
    if "--pack-only" in sys.argv:
        if not (APP / "Vorobix.exe").exists():
            sys.exit("Run build.py --app-only first")
        return pack(BUILD / "vorobix.ico")
    if not (VLC_DIR / "libvlc.dll").exists():
        sys.exit(f"VLC not found in {VLC_DIR} (set the path in the VLC_DIR variable)")
    setup_only = "--setup-only" in sys.argv and (BUILD / "payload.zip").exists()
    if setup_only:  # the player did not change: rebuild only the installer
        ico = BUILD / "vorobix.ico"
        return make_setup(ico)
    shutil.rmtree(BUILD, ignore_errors=True)
    BUILD.mkdir()

    print("1/4 Icon", flush=True)
    import install
    ico = install.make_icon(BUILD / "vorobix.ico")

    print("2/4 Player", flush=True)
    pyinstaller("main.py", "--name", "Vorobix", "--windowed", "--onedir", "--icon", ico,
                "--version-file", version_file("Vorobix", "Vorobix media player"),
                "--distpath", BUILD / "app", "--workpath", BUILD / "work", "--specpath", BUILD,
                "--exclude-module", "tkinter",
                "--exclude-module", "PySide6.QtWebEngineCore", "--exclude-module", "PySide6.QtQuick",
                "--exclude-module", "PySide6.QtQml", "--exclude-module", "PySide6.QtPdf")
    for pattern in UNUSED_QT:
        for p in APP.glob(pattern):
            shutil.rmtree(p) if p.is_dir() else p.unlink()

    print("3/4 VLC engine", flush=True)
    dst = APP / "vlc"
    dst.mkdir()
    for f in ("libvlc.dll", "libvlccore.dll", "COPYING.txt"):
        shutil.copy2(VLC_DIR / f, dst / f)
    shutil.copytree(VLC_DIR / "lua", dst / "lua")  # YouTube and other link parsing for "Network stream"
    shutil.copytree(VLC_DIR / "plugins", dst / "plugins",
                    ignore=lambda d, names: [n for n in names if n in SKIP_PLUGIN_FILES
                                             or (Path(d) == VLC_DIR / "plugins" and n in SKIP_PLUGINS)])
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

    if "--app-only" not in sys.argv:
        pack(ico)


def pack(ico):
    print("4/4 Installer", flush=True)
    payload = BUILD / "payload.zip"
    # LZMA: about 20% smaller than ZIP_DEFLATED; unpacking takes 2-3 s.
    with zipfile.ZipFile(payload, "w", zipfile.ZIP_LZMA) as z:
        for p in sorted(APP.rglob("*")):
            if p.is_file():
                z.write(p, p.relative_to(APP))
    make_setup(ico)


def make_setup(ico):
    payload = BUILD / "payload.zip"
    DIST.mkdir(exist_ok=True)
    sep = os.pathsep
    pyinstaller("setup.py", "--name", "Vorobix Setup", "--onefile", "--windowed", "--icon", ico,
                "--version-file", version_file("Vorobix Setup", "Vorobix installer"),
                "--distpath", DIST, "--workpath", BUILD / "work-setup", "--specpath", BUILD,
                "--add-data", f"{payload}{sep}.", "--add-data", f"{ico}{sep}.",
                "--add-data", f"{BUILD / 'vorobix-256.png'}{sep}.",
                "--hidden-import", "lzma", "--exclude-module", "PySide6", "--exclude-module", "vlc")

    out = DIST / "Vorobix Setup.exe"
    print(f"\nDone: {out}  ({out.stat().st_size / 1024 / 1024:.0f} MB)")


if __name__ == "__main__":
    main()
