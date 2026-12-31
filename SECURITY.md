# Security policy

## Supported versions

Only the [latest version](https://github.com/RUSparrow/vorobix/releases/latest) gets security fixes. Please update
first and check if the problem is still there.

## Report a security problem

Please do not open a public issue. Use the [private report form](https://github.com/RUSparrow/vorobix/security/advisories/new)
(the **Security** tab → **Report a vulnerability**). Only the maintainer sees it. You need a GitHub account.

Please write:

- the version of Vorobix (it is in the About window) and your system
- what happens and why it is dangerous
- how to repeat it; attach a sample file if a file causes it

Vorobix is maintained by one person, so an answer can take some time. When the problem is fixed, a new version comes
out and the report can be published, with your name if you want.

## Problems in VLC or other libraries

Vorobix plays files with the VLC engine (libVLC) and uses Qt and other libraries
([full list](THIRD-PARTY-NOTICES.md)). If the same file also causes the problem in VLC itself, please report it to
[VideoLAN](https://www.videolan.org/security/). Tell us too, so that we can ship the fixed version.

## An antivirus warns about Vorobix

Download Vorobix only from [Releases](https://github.com/RUSparrow/vorobix/releases). If your antivirus still warns
you, open a [bug report](https://github.com/RUSparrow/vorobix/issues/new/choose) with the name of the antivirus, the
name of the threat and the version of Vorobix. The README explains
[how to check that the installer was built here](README.md#code-signing-policy).
