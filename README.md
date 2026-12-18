# Vorobix

A modern-looking media player powered by the VLC engine — for Windows, Linux, macOS and Android.

Современный медиаплеер на движке VLC — для Windows, Linux, macOS и Android.

Formerly called *VLC Modern*. Vorobix is an independent project, not affiliated with VideoLAN; VLC is a trademark of VideoLAN.

Раньше назывался *VLC Modern*. Vorobix — независимый проект, не связанный с VideoLAN; VLC — торговая марка VideoLAN.

## Download / Скачать

**[⬇ Download / Скачать](https://github.com/RUSparrow/vlc-modern/releases/latest)** — pick the file for your system / выберите файл для своей системы:

| System / Система | File / Файл | How to install / Как установить |
|---|---|---|
| Windows 10/11 | `Vorobix-Setup-….exe` | Run it and click **Install**. / Запустите и нажмите **«Установить»**. |
| Linux (x86_64) | `Vorobix-x86_64.AppImage` | Make it executable and run: right-click → Properties → "Allow executing", or `chmod +x`. / Разрешите запуск (ПКМ → Свойства → «Разрешить запуск» или `chmod +x`) и откройте. |
| macOS (Apple Silicon M1–M4) | `Vorobix-macOS-arm64.dmg` | Open, drag to Applications. First launch: right-click the app → **Open**. / Откройте, перетащите в «Программы». Первый запуск: ПКМ по приложению → **«Открыть»**. |
| macOS (Intel) | `Vorobix-macOS-intel.dmg` | Same as above. / Так же, как выше. |
| Android 8+ | `Vorobix-Android.apk` | Open the file on the phone and allow installing from this source. / Откройте файл на телефоне и разрешите установку из этого источника. |

Nothing else is needed — the VLC engine is inside. / Больше ничего не нужно — движок VLC уже внутри.

To uninstall on Windows: Settings → Apps → Installed apps → Vorobix → Uninstall.
Удалить в Windows: Параметры → Приложения → Установленные приложения → Vorobix → Удалить.

---

<details>
<summary>For developers / Для разработчиков</summary>

Run from source (needs Python 3.10+ and VLC 3.x 64-bit) / Запуск из исходников:

```powershell
.\Vorobix.bat
```

Build the Windows installer / Сборка установщика Windows:

```powershell
.\.venv\Scripts\python.exe -m pip install pyinstaller
.\.venv\Scripts\python.exe build.py
```

Linux AppImage and macOS .dmg are built by GitHub Actions (`.github/workflows/build.yml`), the Android app by
`.github/workflows/android.yml` (source in `android/`). / Linux и macOS собираются в GitHub Actions, Android — в `android/`.

</details>

## License / Лицензия

[GPL-3.0-or-later](LICENSE). Bundled components (VLC, Qt and others) and links to their source code are listed in [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).

Встроенные компоненты (VLC, Qt и др.) и ссылки на их исходники — в [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).
