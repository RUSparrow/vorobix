# Vorobix — notes for Claude

Vorobix (formerly "VLC Modern") is a modern-looking media player on the VLC engine (libVLC). The owner writes in Russian. Everything in the repo
(code, comments, README, release notes, commit and PR text) is in plain, simple English ("download the installer,
click Install"). The app itself is translated into 14 languages (see Languages below).

Repo: https://github.com/RUSparrow/vorobix (public). License GPL-3.0-or-later; bundled third-party
components are listed in THIRD-PARTY-NOTICES.md, and each release also attaches the VLC source tarball.

## Desktop (Windows, Linux, macOS) — Python 3.12 + PySide6 + python-vlc

| File | What |
|---|---|
| main.py | window, title bar, centered controls, "Subtitles and audio" popover, settings, selftest mode |
| engine.py | libVLC wrapper: queue, history/resume, several audio tracks at once (companion players), bundled-VLC lookup |
| videocheck.py | list of video modes (decoding + output); finds coloured stripes at the picture's edges |
| library.py | side library panel and home page |
| widgets.py, theme.py | drawn widgets, palette, SVG icons |
| i18n.py, translations/ | interface languages: tr("English text"), one file per language, system language by default |
| tools/android_strings.py | writes android res/values*/strings.xml and locales_config.xml from translations/ |
| install.py | "Open with" entries (HKCU), shortcuts when run from source; VERSION; also draws the icon |
| packaging/windows/vorobix.iss | Windows installer and uninstaller (Inno Setup 6.7): files, shortcuts, Installed apps entry |
| build.py | Windows build: PyInstaller + VLC from C:\Program Files\VideoLAN\VLC + Inno Setup -> dist\Vorobix-Setup-X.Y.Z.exe |
| packaging/linux/build_appimage.py | AppImage with libVLC + plugins + deps from Ubuntu 22.04 |
| packaging/macos/build_app.py | .app + .dmg with libVLC from VLC.app (brew cask) |
| updater.py | quiet updates: badge in the title bar, popover, download + install (Android: Updater.kt) |

Things that were hard to find:
- The rename from "VLC Modern" to Vorobix kept every internal id that user data or updates depend on: Android
  applicationId/package io.github.rusparrow.vlcmodern and key alias vlcmodern (a new id would be a different app),
  the macOS bundle id, Qt application/organization name "VLCModern" (settings and history live under it) and
  the VLCMODERN_SELFTEST variable. install.remove_legacy() and vorobix.iss clean up the old
  Windows shortcuts, registry keys and %LOCALAPPDATA%\Programs\VLC Modern. The logo (a sparrow whose wing is a
  play triangle) is defined three times: theme.ICONS["logo"], install.py (_BODY, _HEAD…) and android drawable
  ic_vorobix(_mono).xml. Keep them in step.
- VLC's plugins.dat checks each plugin's mtime. Unzipping changed mtimes, so VLC loaded all ~350 plugins on every
  start (first start 12.5 s). build.py sets every plugin's mtime to PLUGIN_MTIME and
  vorobix.iss keeps it (TimeStampsInUTC).
- QApplication.setAttribute(AA_DontCreateNativeWidgetSiblings) is required. Without it the title bar becomes a native
  window and Windows stops dragging the frameless window.
- A FRAME margin around the layout keeps the resize edges outside the libVLC video window.
- The Windows installer is kept small: build.py deletes Qt parts the player does not use (UNUSED_QT: QML/Quick,
  PDF, software OpenGL, Qt translations, Qt's OpenSSL; HTTPS for updates uses Windows' schannel), skips VLC
  streaming/recording plugins (SKIP_PLUGINS, SKIP_PLUGIN_FILES) and Inno Setup packs with LZMA2.
  If a Qt feature stops working after a PySide6 update, check UNUSED_QT first.
- Windows exit uses TerminateProcess. os._exit unloaded libVLC DLLs while its threads ran and crashed.
- libVLC plays one audio ES per player. "All tracks together" runs extra players with :no-video and
  :audio-track-id=N, synced by median drift > 400 ms. Used for NVIDIA recordings (System sounds + Microphone).
- Blue stripes at the edges on some laptops come from hardware decoding. Engine checks each file 2.5 s and 6 s after
  start (screen area + decoded frame) and, if both checks find stripes, recreates libVLC with the next mode from
  videocheck.modes(). So never keep a reference to engine.mp: it changes. The screen is not read on macOS (it would
  ask for the screen recording permission). Tests: tests/test_videocheck.py.
- Linux needs QT_QPA_PLATFORM=xcb (libVLC renders only into X11 windows). macOS opens files via QFileOpenEvent.
- VLCMODERN_SELFTEST=<path.json> plays the given file, writes a JSON report, a screenshot and a libVLC log, then exits.
  CI uses it.
- macOS: libVLC lives in Contents/Resources/vlc (not Frameworks) so codesign --deep does not rewrite plugins and
  break plugins.dat. GitHub's macOS runners have no accelerated OpenGL, so VLC cannot draw video there (CI checks
  playback and audio only). Video on a real Mac has not been confirmed yet.
- Companion audio players pick the track by index (:audio-track=N). ES ids differ between VLC builds.
- Some old NVIDIA recordings (2021) really have one audio track as VLC sees them. Use the "Desktop 2023…" files to
  test mixing.

Build Windows: GitHub Actions `windows` workflow (artifact `windows`: installer + self-test). Use this one for
releases. Locally: `.venv\Scripts\python.exe build.py` (set PYTHONIOENCODING=utf-8 when output is piped).
Linux/macOS: GitHub Actions `build` workflow (artifacts: AppImage, dmg, self-test JSON + screenshots).

## Antivirus false alarms

Unsigned programs are judged by how they look, so do not bring back what looks like malware: a self-extracting Python
installer (used up to 1.4.3), the ready-made PyInstaller bootloader (CI compiles it from source), hidden PowerShell or
taskkill calls, VLC parts the player does not use. Fix the cause, never hide a feature from a scanner. The `windows`
workflow installs 1.4.3, updates it, scans the result with Microsoft Defender and uninstalls it. The owner's own scan
site (FileCheck, in the HomeLab repository) is a good second check. Only a signature removes the SmartScreen warning.

## Windows signing (SignPath Foundation)

Status: prepared, not active. The owner has to apply at https://signpath.org/apply and be accepted; until then
releases are unsigned. SignPath signs only files built by GitHub Actions on GitHub's machines.
- After acceptance, in SignPath: project slug `vorobix`, signing policy slug `release-signing`, artifact configuration
  from packaging/windows/signpath-artifact-configuration.xml, GitHub.com trusted build system linked to the project.
- In GitHub: repository variable SIGNPATH_ORGANIZATION_ID and secret SIGNPATH_API_TOKEN.
- For a release: run the `windows` workflow on main with "sign" on. It makes two signing requests, Vorobix.exe first
  and then the installer around it, and waits up to 2 hours for the owner to approve each one in SignPath.
- SignPath checks ProductName and ProductVersion. build.py version_file() writes them from install.VERSION.
- SignPath needs the "Code signing policy" and "Privacy" sections in README.md. Keep them true: if the app starts
  sending anything new over the network, update "Privacy".
- packaging/windows/requirements.txt pins the versions named in THIRD-PARTY-NOTICES.md. Change both together.

## Languages

All UI text in Python is English inside tr("...") from i18n.py; named placeholders: tr("Volume {v}%", v=80).
translations/<code>.py holds T = {"English": "translation"}; a missing key falls back to English. Languages: en ru uk
es pt fr de it pl tr id zh ja ko (list in i18n.LANGUAGES). The setting "language" ("auto" = system) is read in main()
before any window is built, so never call tr() at import time (module constants stay English and are passed through
tr() where they are shown). The Windows
installer uses Inno Setup's own translations (Indonesian and Chinese are kept in packaging/windows/).
Android: Kotlin uses getString(R.string.id); ids and their English text are in tools/android_strings.py, and the
res/values-*/strings.xml files are generated by it. After adding a string anywhere, add it to every translations file
and rerun the script.

## Android — android/ (Kotlin, Jetpack Compose, org.videolan.android:libvlc-all)

MainActivity (library from MediaStore, "Continue watching"), PlayerActivity (controls, tracks sheet, auto-rotate to
the video's shape), PlayerEngine (libVLC + audio mixing), MediaRepo (MediaStore, history).
CI: `android` workflow builds a debug APK and runs android/ci-selftest.sh in an emulator.
The same workflow builds the signed release APK (artifact `android-release-apk`, file Vorobix-Android.apk) with the
key from GitHub secrets ANDROID_KEYSTORE_B64 and ANDROID_KEYSTORE_PASSWORD (alias vlcmodern). The original key is
kept in C:\Users\Sparrow\.android-build-tools\vlc-modern-signing. To build locally, copy its keystore.properties
to android/ and run `gradlew.bat assembleRelease` with JAVA_HOME = the JDK 21 in C:\Users\Sparrow\.android-build-tools.

## Updates

The apps read https://api.github.com/repos/RUSparrow/vorobix/releases/latest (desktop: 8 s after start and every
6 h; Android: on the home screen, cached 6 h). If tag_name is newer than install.VERSION / versionName, an orange
badge appears (desktop: next to the window buttons; Android: top right of the home screen). Nothing pops up by
itself. "Update" picks the asset by name: Windows `*Setup*.exe` run as `/VERYSILENT /RUN` (Inno Setup closes
the player, installs, starts it again; versions up to 1.4.3 send `/S /RUN`, so vorobix.iss must keep accepting it), Linux `*.AppImage` replaces $APPIMAGE and restarts, macOS `*arm64*.dmg` /
`*intel*.dmg` is saved to Downloads and opened, Android `*.apk` via DownloadManager + system installer (needs the
same signing key). Drafts and pre-releases are ignored. Settings → General → "Check for updates" turns it off.
Test with VOROBIX_UPDATE_URL=file:///path/release.json (same shape as GitHub's answer).

## Releases

Push the new version to main, wait until `windows`, `build` and `android` are green, write the notes to
release-notes.md, then run the `release` workflow (release.yml) with the three run ids. It collects the installer,
AppImage, dmgs and APK from those runs (build files are kept 1 day: release the same day, or run the builds again), copies vlc-3.0.24.tar.xz from the latest release and publishes vX.Y.Z.
Bump install.VERSION and android versionCode/versionName: the tag must match
them, or the apps keep offering the update. Keep the asset names above (Setup .exe, AppImage, arm64/intel dmg, apk).
