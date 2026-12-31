# Vorobix

A simple, modern media player for Windows, Linux, macOS and Android. It plays almost any video or music file,
because inside it uses the VLC engine.

Vorobix used to be called *VLC Modern*. It is an independent project and is not made by VideoLAN.
VLC is a trademark of VideoLAN.

## Download

**[⬇ Download the latest version](https://github.com/RUSparrow/vorobix/releases/latest)** and pick the file for your system:

| System | File | How to install |
|---|---|---|
| Windows 10/11 | `Vorobix-Setup-….exe` | Open it, click **Next**, then **Finish**. |
| Linux (x86_64) | `Vorobix-x86_64.AppImage` | Right-click → Properties → allow running it as a program (or `chmod +x`), then open it. |
| macOS (Apple M1–M4) | `Vorobix-macOS-arm64.dmg` | Open it and drag Vorobix to Applications. The first time, right-click the app and choose **Open**. |
| macOS (Intel) | `Vorobix-macOS-intel.dmg` | Same as above. |
| Android 8+ | `Vorobix-Android.apk` | Open the file on your phone and allow installing from this source. |

You don't need anything else: the VLC engine is already inside.

To remove it on Windows: Settings → Apps → Installed apps → Vorobix → Uninstall.

## Code signing policy

The Windows files are not signed yet, so Windows may show "Windows protected your PC". Click **More info**, then
**Run anyway**. We are applying for free code signing for open source projects:

Free code signing provided by [SignPath.io](https://about.signpath.io), certificate by
[SignPath Foundation](https://signpath.org).

- Committers and reviewers: [RUSparrow](https://github.com/RUSparrow)
- Approvers: [RUSparrow](https://github.com/RUSparrow)

The Windows installer is built from this repository by GitHub Actions
([`windows.yml`](.github/workflows/windows.yml)). Every signature is approved by hand. Only Vorobix's own files
(`Vorobix.exe` and the installer) will be signed; libraries from other projects are included unchanged.

You can check that the installer (1.5.0 or newer) was really built here and that nobody changed it. With the
[GitHub command line tool](https://cli.github.com): `gh attestation verify Vorobix-Setup-….exe -R RUSparrow/vorobix`

## Privacy

Vorobix has no accounts, ads or statistics. Your history and settings stay on your device.

It goes online only for these things:

- **Update check.** The app asks GitHub (`api.github.com`) for the number of the latest version. GitHub sees your IP
  address, as with any web page ([GitHub's privacy statement](https://docs.github.com/site-policy/privacy-policies/github-general-privacy-statement)).
  On a computer you can turn this off in Settings → General → Check for updates; then the app asks only when you
  click **Check now** in the About window. A new version is downloaded only when you click **Update**.
- **Links and streams you open yourself.** The player connects to the address you give it.

## Languages

Vorobix speaks English, Русский, Українська, Español, Português, Français, Deutsch, Italiano, Polski, Türkçe,
Bahasa Indonesia, 中文 (简体), 日本語 and 한국어. It picks your system language by itself.
On a computer you can change it in Settings → Interface → Language. On Android it follows the phone's language
(Android 13+ also lets you pick it in the system settings, under App languages).

Want to add or fix a language? Edit or add a file in [`translations/`](translations/): each line is
`"English text": "your translation"`.

---

<details>
<summary>For developers</summary>

Run from source on Windows (needs Python 3.10+ and 64-bit VLC 3.x):

```powershell
.\Vorobix.bat
```

Build the Windows installer:

```powershell
.\.venv\Scripts\python.exe -m pip install pyinstaller   # also install Inno Setup 6.7 from jrsoftware.org
.\.venv\Scripts\python.exe build.py
```

GitHub Actions builds the Windows installer (`.github/workflows/windows.yml`), the Linux AppImage and macOS .dmg
(`.github/workflows/build.yml`) and the Android app (`.github/workflows/android.yml`, source in `android/`).

All text in the code is English, wrapped in `tr("...")` (see `i18n.py`). After changing `translations/`, run
`python tools/android_strings.py` to update the Android app as well.

</details>

## License

[GPL-3.0-or-later](LICENSE). The parts of other projects that come with Vorobix (VLC, Qt and others) and links
to their source code are listed in [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).
