# Contributing to Vorobix

Thank you for helping! Please follow the [code of conduct](CODE_OF_CONDUCT.md).

## Report a bug or suggest an idea

[Open an issue](https://github.com/RUSparrow/vorobix/issues/new/choose) and pick a form. Look through the open issues
first: maybe it is already there. Security problems go to the [private form](SECURITY.md), not to public issues.

## Fix or add a translation

Edit the file of your language in [`translations/`](translations/). Each line is `"English text": "your translation"`.
Keep the parts in curly brackets, such as `{v}`, as they are. A missing line is shown in English.

For a new language, add a new file there and add the language to the list in `i18n.py`.

After changing translations, run `python tools/android_strings.py`. It updates the Android app. If you can't run it,
say so in the pull request.

## Change the code

For a big change, open an issue first, so that we can agree on it before you spend your time.

1. Fork the repository and make a branch from `main`.
2. Make your change. "For developers" in the [README](README.md) explains how to run and build the app.
3. Try it: open the player and play a video.
4. Open a pull request and say what changed and on which systems you tried it.

What is where:

| Part | Files |
|---|---|
| Window, controls, settings | `main.py`, `widgets.py`, `theme.py`, `library.py` |
| Playback (libVLC) | `engine.py` |
| Updates | `updater.py` |
| Languages | `i18n.py`, `translations/` |
| Installers | `build.py`, `packaging/` |
| Android app | `android/` |

Please keep to these rules:

- Code, comments and documents are in simple English.
- Text that people see in the desktop app goes through `tr("...")`. Android text comes from `tools/android_strings.py`.
  Add new text to every file in `translations/`.
- No ads, accounts or statistics. If the app starts using the network for something new, describe it under "Privacy"
  in the README.
- If you add or update a library, update [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md) too.

## License

Vorobix is under [GPL-3.0-or-later](LICENSE). By sending a change, you agree that it is published under the same license.
