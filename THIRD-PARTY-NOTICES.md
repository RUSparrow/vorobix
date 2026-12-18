# Third-party components

The Vorobix code (`*.py` files, `Vorobix.bat`) is released under the
**GNU GPL version 3 or (at your choice) any later version**. See [LICENSE](LICENSE).

The `Vorobix Setup.exe` installer contains the third-party components listed below,
**unchanged**. Each of them is a separate DLL/module and can be replaced with
your own build of the same version.

| Component | Version | License | Source code |
|---|---|---|---|
| VLC / libVLC (libvlc, libvlccore, plugins, lua scripts) | 3.0.24 | LGPL-2.1+ (libVLC), GPL-2.0+ and LGPL-2.1+ (plugins) | `vlc-3.0.24.tar.xz` in every GitHub release; also https://download.videolan.org/pub/videolan/vlc/3.0.24/ |
| Qt | 6.12.0 | LGPL-3.0 | https://download.qt.io/official_releases/qt/6.12/6.12.0/single/qt-everywhere-src-6.12.0.tar.xz |
| PySide6, Shiboken6 | 6.12.0 | LGPL-3.0 | https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.12.0-src/ |
| python-vlc | 3.0.21203 | LGPL-2.1+ | https://pypi.org/project/python-vlc/3.0.21203/ |
| Python | 3.12.10 | PSF License 2.0 | https://www.python.org/downloads/release/python-31210/ |
| PyInstaller (bootloader) | 6.22.3 | GPL-2.0 with the bootloader exception | https://github.com/pyinstaller/pyinstaller/tree/v6.22.3/bootloader |
| Tcl/Tk (installer window) | 8.6 | Tcl/Tk License (BSD-style) | https://www.tcl-lang.org/software/tcltk/ |
| Mesa llvmpipe (`opengl32sw.dll`, comes with Qt) | — | MIT | https://www.mesa3d.org/ |
| Microsoft Visual C++ Runtime (`MSVCP140*.dll`, `VCRUNTIME140*.dll`) | 14.x | Microsoft Visual C++ Redistributable | — (Microsoft redistributable libraries) |

## About VLC

The VLC libraries and plugins are taken unchanged from the official 64-bit VLC 3.0.24 build for Windows
(VideoLAN). `vlc-3.0.24.tar.xz` is the official source archive of that version
(SHA-256 `e7cab503d1d7d5849b89d2cf0e1ee60d0ef6d012407791b644b9cfc0cc225fdf`, the same as the one
published on download.videolan.org). Its `contrib/src/` folder lists the exact versions, addresses and
checksums of the third-party libraries (FFmpeg and others) the plugins are built from.

VLC license texts: `vlc\COPYING.txt` in the installed program's folder, and `COPYING`, `COPYING.LIB`
in the source archive.

## Linux, macOS, Android

| Build | Component | License | Source code |
|---|---|---|---|
| Linux AppImage | VLC / libVLC and plugins from Ubuntu 22.04 packages (vlc 3.0.16), plus the libraries they depend on (FFmpeg, libass, x264 and others, unchanged Ubuntu 22.04 packages) | LGPL-2.1+ / GPL-2.0+ and the licenses of those packages | https://launchpad.net/ubuntu/jammy/+source/vlc and the Ubuntu 22.04 source package pages (`apt-get source <package>`) |
| Linux AppImage | AppImage runtime (appimagetool) | MIT | https://github.com/AppImage/appimagetool |
| macOS .dmg | libVLC and plugins from the official VLC.app (VideoLAN), unchanged | LGPL-2.1+ / GPL-2.0+ | https://download.videolan.org/pub/videolan/vlc/ (the version is in the build log and in VLC.app's About window) |
| Android .apk | libVLC for Android (`org.videolan.android:libvlc-all` 3.6.2) | LGPL-2.1+ | https://code.videolan.org/videolan/vlc-android |
| Android .apk | Kotlin, Jetpack Compose, AndroidX | Apache-2.0 | https://github.com/JetBrains/kotlin, https://android.googlesource.com/platform/frameworks/support |

Qt, PySide6, python-vlc, Python and PyInstaller in the Linux and macOS builds: same versions and licenses as above.
