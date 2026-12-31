**Download the file for your system below and install it.** If you have an older Vorobix or VLC Modern, this replaces it and keeps your history and settings.

| System | File |
|---|---|
| Windows 10/11 | `Vorobix-Setup-1.5.2.exe`: open it, click **Next**, then **Finish** |
| Linux (x86_64) | `Vorobix-x86_64.AppImage`: allow running it as a program, then open it |
| macOS Apple Silicon (M1–M4) | `Vorobix-macOS-arm64.dmg`: drag it to Applications; the first time, right-click → **Open** |
| macOS Intel | `Vorobix-macOS-intel.dmg` |
| Android 8+ | `Vorobix-Android.apk`: open it on the phone and allow installing |

**What's new**
- On a computer, a new round **i** button at the top left shows the version and says if it is the latest one. The keyboard shortcut is now Ctrl+I: on some laptops F1 puts the computer to sleep.

**New since 1.4.3**
- Android shows its version on the home screen.
- Windows: a new installer, made with the well-known Inno Setup. The old one was home-made, and antivirus programs often distrust such installers.
- Windows: the program no longer uses hidden system commands to make shortcuts, update or uninstall itself.
- Windows: parts of VLC and Qt that the player never used are gone.
- Windows, Linux, macOS: before installing an update, the player checks that the downloaded file is exactly the one published on GitHub.

The player itself works as before. Your history and settings stay.

**Windows says "Windows protected your PC"?** The installer is not signed yet, so SmartScreen does not know it. Click **More info**, then **Run anyway**.

---

<sub>`vlc-3.0.24.tar.xz` is the source code of the VLC engine inside the player (GPL). You don't need it to install. Vorobix is an independent project and is not made by VideoLAN.</sub>
