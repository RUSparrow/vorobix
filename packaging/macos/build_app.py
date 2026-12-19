"""Builds "Vorobix.app" and Vorobix-macOS-<arch>.dmg (runs on macOS, see .github/workflows/build.yml).

Needs: brew install --cask vlc (the engine comes from it) and pip install -r requirements.txt pyinstaller pillow.

1. PyInstaller builds the app (Python + Qt).
2. libvlc, libvlccore and the plugins from VLC.app go into Contents/Resources/vlc, and the plugins.dat cache
   is built (VLC.app has none; without it every start goes through all plugins). Resources, not Frameworks,
   so that signing the app does not rewrite the plugins: that changes their dates and the cache stops matching.
3. File types are written into Info.plist, for "Open with".
4. Signing without a certificate (ad-hoc) and packing into a .dmg with a link to Applications.
"""
import os
import platform
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BUILD = ROOT / "build" / "macos"
VLC_APP = Path(os.environ.get("VLC_APP", "/Applications/VLC.app"))
NAME = "Vorobix"

VIDEO_UTI = ["public.movie", "public.mpeg-4", "public.avi", "com.apple.quicktime-movie", "public.mpeg",
             "org.matroska.mkv", "org.webmproject.webm"]
AUDIO_UTI = ["public.audio", "public.mp3", "public.mpeg-4-audio", "org.xiph.flac", "com.microsoft.waveform-audio"]


def run(*args, **kw):
    print(">", " ".join(str(a) for a in args), flush=True)
    subprocess.run([str(a) for a in args], check=True, **kw)


def main():
    shutil.rmtree(BUILD, ignore_errors=True)
    BUILD.mkdir(parents=True)
    sys.path.insert(0, str(ROOT))
    import install
    sys.path.insert(0, str(ROOT))
    from engine import AUDIO_EXT, VIDEO_EXT
    png = BUILD / "vorobix.png"
    png.write_bytes(install._png(256))
    version = install.VERSION

    print("1/4 App (PyInstaller)", flush=True)
    run(sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN",
        str(ROOT / "main.py"), "--name", NAME, "--windowed", "--onedir", "--icon", png,
        "--osx-bundle-identifier", "io.github.rusparrow.vlcmodern",
        "--distpath", BUILD / "dist", "--workpath", BUILD / "work", "--specpath", BUILD,
        "--exclude-module", "tkinter", "--exclude-module", "PySide6.QtQuick", "--exclude-module", "PySide6.QtQml",
        "--exclude-module", "PySide6.QtPdf", "--exclude-module", "PySide6.QtWebEngineCore", cwd=ROOT)
    app = BUILD / "dist" / f"{NAME}.app"

    print("2/4 VLC engine", flush=True)
    src = VLC_APP / "Contents" / "MacOS"
    dst = app / "Contents" / "Resources" / "vlc"
    (dst / "lib").mkdir(parents=True)
    for f in (src / "lib").iterdir():
        if f.name.startswith(("libvlc.", "libvlccore.")):
            shutil.copy2(f, dst / "lib" / f.name, follow_symlinks=False)
    shutil.copytree(src / "plugins", dst / "plugins", symlinks=True)   # copy2 keeps the dates
    if (src / "share").exists():
        shutil.copytree(src / "share", dst / "share", symlinks=True)
    run("otool", "-L", dst / "lib" / "libvlc.dylib")
    (dst / "plugins" / "plugins.dat").unlink(missing_ok=True)
    core = str(dst / "lib" / "libvlccore.dylib")
    code = "\n".join([
        "import ctypes",
        f"ctypes.CDLL({core!r}, mode=ctypes.RTLD_GLOBAL)",
        "import vlc",
        "i = vlc.Instance(['--reset-plugins-cache', '--quiet'])",
        "print('libVLC', vlc.libvlc_get_version().decode(), 'instance', bool(i))",
    ])
    env = {**os.environ, "PYTHON_VLC_LIB_PATH": str(dst / "lib" / "libvlc.dylib"),
           "PYTHON_VLC_MODULE_PATH": str(dst / "plugins"), "VLC_PLUGIN_PATH": str(dst / "plugins")}
    run(sys.executable, "-c", code, env=env)
    print("  plugins.dat:", (dst / "plugins" / "plugins.dat").exists(), flush=True)

    print("3/4 Info.plist", flush=True)
    plist_path = app / "Contents" / "Info.plist"
    pl = plistlib.loads(plist_path.read_bytes())
    pl.update({
        "CFBundleDisplayName": NAME, "CFBundleShortVersionString": version, "CFBundleVersion": version,
        "NSHighResolutionCapable": True, "LSMinimumSystemVersion": "11.0",
        "CFBundleDocumentTypes": [
            {"CFBundleTypeName": "Video", "CFBundleTypeRole": "Viewer", "LSHandlerRank": "Alternate",
             "LSItemContentTypes": VIDEO_UTI, "CFBundleTypeExtensions": sorted(e[1:] for e in VIDEO_EXT)},
            {"CFBundleTypeName": "Audio", "CFBundleTypeRole": "Viewer", "LSHandlerRank": "Alternate",
             "LSItemContentTypes": AUDIO_UTI, "CFBundleTypeExtensions": sorted(e[1:] for e in AUDIO_EXT)},
        ],
    })
    plist_path.write_bytes(plistlib.dumps(pl))

    print("4/4 Signing and .dmg", flush=True)
    run("codesign", "--force", "--deep", "--sign", "-", app)
    run("codesign", "--verify", "--deep", "--strict", "--verbose=2", app)
    arch = "arm64" if platform.machine() == "arm64" else "intel"
    stage = BUILD / "dmg"
    stage.mkdir()
    shutil.copytree(app, stage / app.name, symlinks=True)
    os.symlink("/Applications", stage / "Applications")
    out = ROOT / "dist" / f"Vorobix-macOS-{arch}.dmg"
    out.parent.mkdir(exist_ok=True)
    out.unlink(missing_ok=True)
    run("hdiutil", "create", "-volname", NAME, "-srcfolder", stage, "-ov", "-format", "UDZO", out)
    print(f"\nDone: {out}  ({out.stat().st_size / 1024 / 1024:.0f} MB)", flush=True)


if __name__ == "__main__":
    main()
