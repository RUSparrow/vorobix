"""Ярлык на рабочем столе и пункт «Открыть с помощью» для VLC Modern.

    .venv\\Scripts\\python.exe install.py              — установить (можно повторять после переноса папки)
    .venv\\Scripts\\python.exe install.py --uninstall  — убрать ярлык и записи в реестре

Всё пишется только для текущего пользователя (HKCU), права администратора не нужны.
Привязки «по умолчанию» не меняются: плеер просто появляется в списке «Открыть с помощью».
"""
import ctypes
import os
import struct
import subprocess
import sys
import winreg
from pathlib import Path

HERE = Path(__file__).resolve().parent
PYTHONW = HERE / ".venv" / "Scripts" / "pythonw.exe"
MAIN = HERE / "main.py"
ICO = HERE / "assets" / "vlc-modern.ico"
APP_EXE = "VLCModern.Player"          # ключ в HKCU\Software\Classes\Applications
PROGID = "VLCModern.Media"
NAME = "VLC Modern"

sys.path.insert(0, str(HERE))
from engine import VIDEO_EXT, AUDIO_EXT, PLAYLIST_EXT  # noqa: E402

EXTS = sorted(VIDEO_EXT | AUDIO_EXT | PLAYLIST_EXT)
CLASSES = r"Software\Classes"


def desktop() -> Path:
    buf = ctypes.create_unicode_buffer(260)
    ctypes.windll.shell32.SHGetFolderPathW(None, 0x10, None, 0, buf)  # CSIDL_DESKTOPDIRECTORY
    return Path(buf.value)


def shortcut_path() -> Path:
    return desktop() / f"{NAME}.lnk"


# Логотип-конус (как в theme.ICONS["logo"]) в координатах 24x24.
_CONE = [(9.3, 2.8), (14.7, 2.8), (19.9, 17.2), (4.1, 17.2)]
_STRIPES = [[(8.9, 7.6), (15.1, 7.6), (16.15, 10.7), (7.85, 10.7)],
            [(7.1, 13.0), (16.9, 13.0), (17.85, 15.9), (6.15, 15.9)]]
_BASE = (2.5, 17.2, 21.5, 20.8, 1.2)


def _in_poly(x, y, poly):
    inside = False
    j = len(poly) - 1
    for i in range(len(poly)):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def _in_rrect(x, y, x0, y0, x1, y1, r):
    if not (x0 <= x <= x1 and y0 <= y <= y1):
        return False
    cx = min(max(x, x0 + r), x1 - r)
    cy = min(max(y, y0 + r), y1 - r)
    return (x - cx) ** 2 + (y - cy) ** 2 <= r * r


def _sample(u, v):
    """Цвет точки (u, v) в долях иконки [0..1]: RGBA."""
    if not _in_rrect(u, v, 0, 0, 1, 1, 0.22):
        return (0, 0, 0, 0)
    # логотип занимает 76% по центру
    x = (u - 0.12) / 0.76 * 24
    y = (v - 0.12) / 0.76 * 24
    if any(_in_poly(x, y, s) for s in _STRIPES):
        return (255, 255, 255, 255)
    if _in_poly(x, y, _CONE) or _in_rrect(x, y, *_BASE):
        return (255, 136, 0, 255)
    return (26, 26, 26, 255)


def _png(size):
    import zlib
    ss = 4 if size <= 64 else 3
    rows = bytearray()
    for py in range(size):
        rows.append(0)
        for px in range(size):
            acc = [0, 0, 0, 0]
            for sy in range(ss):
                for sx in range(ss):
                    c = _sample((px + (sx + .5) / ss) / size, (py + (sy + .5) / ss) / size)
                    a = c[3]
                    acc[0] += c[0] * a; acc[1] += c[1] * a; acc[2] += c[2] * a; acc[3] += a
            n = ss * ss
            a = acc[3]
            rows += bytes((acc[0] // a, acc[1] // a, acc[2] // a, a // n) if a else (0, 0, 0, 0))

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))
    return (bytes.fromhex("89504e470d0a1a0a") + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(rows), 9)) + chunk(b"IEND", b""))


def make_icon():
    entries = [(s, _png(s)) for s in (16, 24, 32, 48, 64, 128, 256)]
    ICO.parent.mkdir(parents=True, exist_ok=True)
    head = struct.pack("<HHH", 0, 1, len(entries))
    offset = 6 + 16 * len(entries)
    dirs, blobs = b"", b""
    for size, png in entries:
        s = 0 if size >= 256 else size
        dirs += struct.pack("<BBBBHHII", s, s, 0, 0, 1, 32, len(png), offset)
        offset += len(png)
        blobs += png
    ICO.write_bytes(head + dirs + blobs)
    (ICO.parent / "vlc-modern-256.png").write_bytes(entries[-1][1])


def set_value(root_path, name, value):
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, root_path, 0, winreg.KEY_WRITE) as k:
        winreg.SetValueEx(k, name, 0, winreg.REG_SZ, value)


def delete_tree(path):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_ALL_ACCESS) as k:
            while True:
                try:
                    sub = winreg.EnumKey(k, 0)
                except OSError:
                    break
                delete_tree(path + "\\" + sub)
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, path)
    except FileNotFoundError:
        pass


def delete_value(path, name):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_WRITE) as k:
            winreg.DeleteValue(k, name)
    except FileNotFoundError:
        pass


def notify_shell():
    ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)  # SHCNE_ASSOCCHANGED


def install():
    if not PYTHONW.exists():
        sys.exit("Сначала запустите «VLC Modern.bat» один раз — он установит зависимости.")
    make_icon()
    cmd = f'"{PYTHONW}" "{MAIN}" "%1"'
    icon = f'"{ICO}",0'

    # ProgID: как открывать и какая иконка у файлов
    base = rf"{CLASSES}\{PROGID}"
    set_value(base, "", "Медиафайл (VLC Modern)")
    set_value(base, "FriendlyTypeName", "Медиафайл (VLC Modern)")
    set_value(base + r"\DefaultIcon", "", icon)
    set_value(base + r"\shell\open", "FriendlyAppName", NAME)
    set_value(base + r"\shell\open", "Icon", icon)
    set_value(base + r"\shell\open\command", "", cmd)

    # Applications: имя и иконка в списке «Открыть с помощью»
    app = rf"{CLASSES}\Applications\{APP_EXE}"
    set_value(app, "FriendlyAppName", NAME)
    set_value(app + r"\DefaultIcon", "", icon)
    set_value(app + r"\shell\open", "FriendlyAppName", NAME)
    set_value(app + r"\shell\open\command", "", cmd)
    for ext in EXTS:
        set_value(app + r"\SupportedTypes", ext, "")
        set_value(rf"{CLASSES}\{ext}\OpenWithProgids", PROGID, "")

    # Папки: пункт «Воспроизвести в VLC Modern» в контекстном меню
    d = rf"{CLASSES}\Directory\shell\VLCModern.Play"
    set_value(d, "", "Воспроизвести в VLC Modern")
    set_value(d, "Icon", icon)
    set_value(d + r"\command", "", cmd)

    # Ярлык на рабочем столе
    lnk = shortcut_path()
    ps = (
        "$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:LNK);"
        "$s.TargetPath=$env:TGT;$s.Arguments='\"'+$env:ARG+'\"';"
        "$s.WorkingDirectory=$env:WD;$s.IconLocation=$env:ICO+',0';"
        "$s.Description='Медиаплеер на движке VLC';$s.Save()"
    )
    env = dict(os.environ, LNK=str(lnk), TGT=str(PYTHONW), ARG=str(MAIN), WD=str(HERE), ICO=str(ICO))
    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                   env=env, check=True, creationflags=0x08000000)
    notify_shell()
    print(f"Готово: ярлык {lnk}, «Открыть с помощью» для {len(EXTS)} типов файлов.")


def uninstall():
    lnk = shortcut_path()
    if lnk.exists():
        lnk.unlink()
    for ext in EXTS:
        delete_value(rf"{CLASSES}\{ext}\OpenWithProgids", PROGID)
    delete_tree(rf"{CLASSES}\{PROGID}")
    delete_tree(rf"{CLASSES}\Applications\{APP_EXE}")
    delete_tree(rf"{CLASSES}\Directory\shell\VLCModern.Play")
    notify_shell()
    print("Ярлык и записи «Открыть с помощью» удалены.")


if __name__ == "__main__":
    uninstall() if "--uninstall" in sys.argv else install()
