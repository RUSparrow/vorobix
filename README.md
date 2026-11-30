# VLC Modern

A modern-looking media player for Windows, powered by the VLC engine.

Современный медиаплеер для Windows на движке VLC.

## Download / Скачать

**[⬇ Download the installer / Скачать установщик](https://github.com/RUSparrow/vlc-modern/releases/latest)**

Run it and click **Install**. That's it — nothing else is needed.

Запустите и нажмите **«Установить»**. Больше ничего не нужно.

To uninstall: Settings → Apps → Installed apps → VLC Modern → Uninstall.

Удалить: Параметры → Приложения → Установленные приложения → VLC Modern → Удалить.

---

<details>
<summary>For developers / Для разработчиков</summary>

Run from source (needs Python 3.10+ and VLC 3.x 64-bit) / Запуск из исходников:

```powershell
.\VLC Modern.bat
```

Build the installer / Сборка установщика:

```powershell
.\.venv\Scripts\python.exe -m pip install pyinstaller
.\.venv\Scripts\python.exe build.py
```

The result is `dist\VLC Modern Setup.exe`. / Результат — `dist\VLC Modern Setup.exe`.

</details>

## License / Лицензия

[GPL-3.0-or-later](LICENSE). Bundled components (VLC, Qt and others) and links to their source code are listed in [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).

Встроенные компоненты (VLC, Qt и др.) и ссылки на их исходники — в [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).
