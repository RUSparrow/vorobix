# Accessibility

We want everyone to be able to use Vorobix. It is not fully accessible yet. This page says honestly what works and what
does not. It comes from reading the code; Vorobix has not been tested with screen readers or checked against WCAG.

## What helps today

- **Keyboard (Windows, Linux, macOS).** Playback works without a mouse:

  | Keys | Action |
  |---|---|
  | Space or K | Play / pause |
  | ← → or J L | Back / forward (5, 10 or 30 seconds, set in Settings → Playback) |
  | Shift + ← → | Bigger step back / forward |
  | ↑ ↓, M | Volume, mute |
  | N, P | Next, previous file |
  | [ ] = | Slower, faster, normal speed |
  | V, B | Next subtitles, next audio track |
  | F or F11, Esc | Full screen, leave full screen |
  | Ctrl+O, Ctrl+P, Ctrl+L | Open file, settings, library |

- **Subtitles.** Four sizes on a computer (Settings → Subtitles), your own subtitle files, and a delay setting.
- **Sound.** You can choose another audio track, such as audio description, if the file has one.
- **Speed.** From 0.25× to 4× on a computer.
- **Android.** The icon buttons in the player have names that a screen reader such as TalkBack can read.

## Known problems

- On a computer, many buttons are drawn by the app. They have no names for screen readers, and the Tab key does not
  reach them.
- There is only a dark theme, and no high contrast mode.
- The size of the text in the app can't be changed in its settings.

## Report a barrier

[Open an issue](https://github.com/RUSparrow/vorobix/issues/new/choose) and choose **Accessibility problem**. Help with
the problems above is welcome: see [CONTRIBUTING.md](CONTRIBUTING.md).
