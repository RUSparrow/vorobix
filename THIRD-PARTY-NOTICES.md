# Сторонние компоненты

Код VLC Modern (файлы `*.py`, `VLC Modern.bat`) распространяется по лицензии
**GNU GPL версии 3 или (на ваш выбор) любой более поздней** — см. [LICENSE](LICENSE).

Установщик `VLC Modern Setup.exe` содержит перечисленные ниже сторонние компоненты
в **неизменённом** виде. Все они подключаются как отдельные DLL/модули, их можно заменить
своими сборками тех же версий.

| Компонент | Версия | Лицензия | Исходный код |
|---|---|---|---|
| VLC / libVLC (libvlc, libvlccore, плагины, lua-скрипты) | 3.0.24 | LGPL-2.1+ (libVLC), GPL-2.0+ и LGPL-2.1+ (плагины) | `vlc-3.0.24.tar.xz` в каждом выпуске на GitHub; также https://download.videolan.org/pub/videolan/vlc/3.0.24/ |
| Qt | 6.12.0 | LGPL-3.0 | https://download.qt.io/official_releases/qt/6.12/6.12.0/single/qt-everywhere-src-6.12.0.tar.xz |
| PySide6, Shiboken6 | 6.12.0 | LGPL-3.0 | https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.12.0-src/ |
| python-vlc | 3.0.21203 | LGPL-2.1+ | https://pypi.org/project/python-vlc/3.0.21203/ |
| Python | 3.12.10 | PSF License 2.0 | https://www.python.org/downloads/release/python-31210/ |
| PyInstaller (загрузчик) | 6.22.3 | GPL-2.0 с исключением для загрузчика | https://github.com/pyinstaller/pyinstaller/tree/v6.22.3/bootloader |
| Tcl/Tk (окно установщика) | 8.6 | Tcl/Tk License (BSD-подобная) | https://www.tcl-lang.org/software/tcltk/ |
| Mesa llvmpipe (`opengl32sw.dll`, из комплекта Qt) | — | MIT | https://www.mesa3d.org/ |
| Microsoft Visual C++ Runtime (`MSVCP140*.dll`, `VCRUNTIME140*.dll`) | 14.x | Microsoft Visual C++ Redistributable | — (распространяемые библиотеки Microsoft) |

## Про VLC

Библиотеки и плагины VLC взяты без изменений из официальной 64-битной сборки VLC 3.0.24 для Windows
(VideoLAN). Архив `vlc-3.0.24.tar.xz` — официальный архив исходников этой версии
(SHA-256 `e7cab503d1d7d5849b89d2cf0e1ee60d0ef6d012407791b644b9cfc0cc225fdf`, совпадает с
опубликованным на download.videolan.org). В нём же, в папке `contrib/src/`, перечислены точные
версии, адреса и контрольные суммы сторонних библиотек (FFmpeg и др.), из которых собраны плагины.

Тексты лицензий VLC: `vlc\COPYING.txt` в папке установленной программы и `COPYING`, `COPYING.LIB`
в архиве исходников.

## Linux, macOS, Android

| Сборка | Компонент | Лицензия | Исходный код |
|---|---|---|---|
| Linux AppImage | VLC / libVLC и плагины из пакетов Ubuntu 22.04 (vlc 3.0.16), а также библиотеки, от которых они зависят (FFmpeg, libass, x264 и др. — пакеты Ubuntu 22.04 без изменений) | LGPL-2.1+ / GPL-2.0+ и лицензии соответствующих пакетов | https://launchpad.net/ubuntu/jammy/+source/vlc и страницы исходных пакетов Ubuntu 22.04 (`apt-get source <пакет>`) |
| Linux AppImage | AppImage runtime (appimagetool) | MIT | https://github.com/AppImage/appimagetool |
| macOS .dmg | libVLC и плагины из официального VLC.app (VideoLAN) без изменений | LGPL-2.1+ / GPL-2.0+ | https://download.videolan.org/pub/videolan/vlc/ (версия указана в журнале сборки и в «О программе» VLC.app) |
| Android .apk | libVLC для Android (`org.videolan.android:libvlc-all` 3.6.2) | LGPL-2.1+ | https://code.videolan.org/videolan/vlc-android |
| Android .apk | Kotlin, Jetpack Compose, AndroidX | Apache-2.0 | https://github.com/JetBrains/kotlin, https://android.googlesource.com/platform/frameworks/support |

Qt, PySide6, python-vlc, Python и PyInstaller в сборках для Linux и macOS — те же версии и лицензии, что указаны выше.
