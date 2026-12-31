""""Open with" entries (and, when run from source, shortcuts) for Vorobix.

From source:
    .venv\\Scripts\\python.exe install.py              - register (can be repeated after moving the folder)
    .venv\\Scripts\\python.exe install.py --uninstall  - remove shortcuts and registry entries

In the built version the installer (packaging/windows/vorobix.iss) makes the shortcuts, the "Installed apps" entry
and the uninstaller. It calls "Vorobix.exe --register" and "Vorobix.exe --unregister" for the rest.

Everything is written for the current user only (HKCU), no admin rights needed.
Default apps are not changed: the player just appears in the "Open with" list.
"""
import ctypes
import math
import os
import struct
import sys

try:
    import winreg   # Windows only; the icon (make_icon) can also be drawn on Linux/macOS
except ImportError:
    winreg = None
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)      # built version (Vorobix.exe)
HERE = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parent
PYTHONW = HERE / ".venv" / "Scripts" / "pythonw.exe"
MAIN = HERE / "main.py"
EXE = HERE / "Vorobix.exe"
ICO = HERE / "assets" / "vorobix.ico"
APP_EXE = "Vorobix.Player"          # key in HKCU\Software\Classes\Applications
PROGID = "Vorobix.Media"
NAME = "Vorobix"
VERSION = "1.5.2"
# "Installed apps" entry written by our own installer up to 1.4.3; Inno Setup has its own (Vorobix_is1)
OLD_UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Vorobix"
# The program used to be called "VLC Modern": these entries and shortcuts are removed when Vorobix is installed.
LEGACY_NAME = "VLC Modern"
LEGACY_KEYS = (r"Software\Classes\VLCModern.Media", r"Software\Classes\Applications\VLCModern.Player",
               r"Software\Classes\Directory\shell\VLCModern.Play",
               r"Software\Microsoft\Windows\CurrentVersion\Uninstall\VLCModern")

if not FROZEN:
    sys.path.insert(0, str(HERE))
from engine import VIDEO_EXT, AUDIO_EXT, PLAYLIST_EXT  # noqa: E402
from i18n import tr  # noqa: E402

EXTS = sorted(VIDEO_EXT | AUDIO_EXT | PLAYLIST_EXT)
CLASSES = r"Software\Classes"


def desktop() -> Path:
    buf = ctypes.create_unicode_buffer(260)
    ctypes.windll.shell32.SHGetFolderPathW(None, 0x10, None, 0, buf)  # CSIDL_DESKTOPDIRECTORY
    return Path(buf.value)


def shortcut_path() -> Path:
    return desktop() / f"{NAME}.lnk"


def start_menu_path() -> Path:
    return Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / f"{NAME}.lnk"


# Sparrow logo (as in theme.ICONS["logo"]) in 24x24 coordinates: an orange bird,
# its wing is a white "play" triangle.
_BODY = (11.2, 14.3, 7.0, 5.0, -20)          # ellipse: center, half-axes, rotation in degrees
_HEAD = (16.3, 8.6, 4.0)                     # circle: center, radius
_EYE = (17.4, 7.9, 0.9)
_TAIL = [(6.6, 12.4), (1.6, 9.0), (2.9, 12.2), (1.4, 13.9), (7.0, 16.4)]
_BEAK = [(19.6, 7.3), (22.9, 8.9), (19.6, 10.3)]
_WING = [(9.0, 11.1), (9.0, 17.3), (14.3, 14.2)]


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


def _in_circle(x, y, cx, cy, r):
    return (x - cx) ** 2 + (y - cy) ** 2 <= r * r


def _in_ellipse(x, y, cx, cy, rx, ry, deg):
    a = math.radians(deg)
    dx, dy = x - cx, y - cy
    u = dx * math.cos(a) + dy * math.sin(a)
    v = -dx * math.sin(a) + dy * math.cos(a)
    return (u / rx) ** 2 + (v / ry) ** 2 <= 1


def _sample(u, v):
    """Color of point (u, v) in icon fractions [0..1]: RGBA."""
    if not _in_rrect(u, v, 0, 0, 1, 1, 0.22):
        return (0, 0, 0, 0)
    # the logo takes 76% in the middle
    x = (u - 0.12) / 0.76 * 24
    y = (v - 0.12) / 0.76 * 24
    if _in_circle(x, y, *_EYE):
        return (26, 26, 26, 255)
    if _in_poly(x, y, _WING):
        return (255, 255, 255, 255)
    if (_in_ellipse(x, y, *_BODY) or _in_circle(x, y, *_HEAD)
            or _in_poly(x, y, _TAIL) or _in_poly(x, y, _BEAK)):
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


def make_icon(path: Path = ICO):
    entries = [(s, _png(s)) for s in (16, 24, 32, 48, 64, 128, 256)]
    path.parent.mkdir(parents=True, exist_ok=True)
    head = struct.pack("<HHH", 0, 1, len(entries))
    offset = 6 + 16 * len(entries)
    dirs, blobs = b"", b""
    for size, png in entries:
        s = 0 if size >= 256 else size
        dirs += struct.pack("<BBBBHHII", s, s, 0, 0, 1, 32, len(png), offset)
        offset += len(png)
        blobs += png
    path.write_bytes(head + dirs + blobs)
    path.with_name(path.stem + "-256.png").write_bytes(entries[-1][1])
    return path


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


def _launch_target():
    """(program, arguments, icon for the registry, icon file for the shortcut)."""
    if FROZEN:
        return EXE, "", f'"{EXE}",0', EXE
    return PYTHONW, f'"{MAIN}"', f'"{ICO}",0', ICO


def make_shortcut(lnk: Path):
    """Writes a .lnk file through the Windows shell (IShellLinkW, IPersistFile)."""
    from ctypes import wintypes
    target, args, _, icon = _launch_target()
    lnk.parent.mkdir(parents=True, exist_ok=True)
    ole32 = ctypes.OleDLL("ole32")

    def guid(text):
        g = (ctypes.c_byte * 16)()
        ole32.CLSIDFromString(ctypes.c_wchar_p(text), g)
        return g

    def call(obj, index, types, *values):
        table = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        return ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, *types)(table[index])(obj, *values)

    text = (wintypes.LPCWSTR,)
    ole32.CoInitialize(None)
    link, file = ctypes.c_void_p(), ctypes.c_void_p()
    ole32.CoCreateInstance(guid("{00021401-0000-0000-C000-000000000046}"), None, 1,
                           guid("{000214F9-0000-0000-C000-000000000046}"), ctypes.byref(link))
    call(link, 20, text, str(target))                          # SetPath
    call(link, 11, text, args)                                 # SetArguments
    call(link, 9, text, str(HERE))                             # SetWorkingDirectory
    call(link, 17, (wintypes.LPCWSTR, ctypes.c_int), str(icon), 0)   # SetIconLocation
    call(link, 7, text, tr("A modern media player on the VLC engine"))   # SetDescription
    persist_file = guid("{0000010B-0000-0000-C000-000000000046}")
    call(link, 0, (ctypes.c_void_p, ctypes.c_void_p), ctypes.addressof(persist_file), ctypes.addressof(file))   # QueryInterface
    call(file, 6, (wintypes.LPCWSTR, wintypes.BOOL), str(lnk), True)   # Save


def remove_legacy():
    """Removes shortcuts and registry entries left from "VLC Modern" (the old name)."""
    for lnk in (desktop() / f"{LEGACY_NAME}.lnk", start_menu_path().with_name(f"{LEGACY_NAME}.lnk")):
        if lnk.exists():
            lnk.unlink()
    for ext in EXTS:
        delete_value(rf"{CLASSES}\{ext}\OpenWithProgids", "VLCModern.Media")
    for key in LEGACY_KEYS:
        delete_tree(key)


def install(desktop_shortcut=True):
    if FROZEN:
        if not EXE.exists():
            sys.exit("Vorobix.exe not found")
    else:
        if not PYTHONW.exists():
            sys.exit("Run Vorobix.bat once first: it installs the dependencies.")
        make_icon()
    remove_legacy()
    target, args, icon, _ = _launch_target()
    cmd = " ".join(x for x in (f'"{target}"', args, '"%1"') if x)

    # ProgID: how to open the files and which icon they have
    base = rf"{CLASSES}\{PROGID}"
    set_value(base, "", tr("Media file") + " (Vorobix)")
    set_value(base, "FriendlyTypeName", tr("Media file") + " (Vorobix)")
    set_value(base + r"\DefaultIcon", "", icon)
    set_value(base + r"\shell\open", "FriendlyAppName", NAME)
    set_value(base + r"\shell\open", "Icon", icon)
    set_value(base + r"\shell\open\command", "", cmd)

    # Applications: name and icon in the "Open with" list
    app = rf"{CLASSES}\Applications\{APP_EXE}"
    set_value(app, "FriendlyAppName", NAME)
    set_value(app + r"\DefaultIcon", "", icon)
    set_value(app + r"\shell\open", "FriendlyAppName", NAME)
    set_value(app + r"\shell\open\command", "", cmd)
    for ext in EXTS:
        set_value(app + r"\SupportedTypes", ext, "")
        set_value(rf"{CLASSES}\{ext}\OpenWithProgids", PROGID, "")

    # Folders: a "Play in Vorobix" item in the context menu
    d = rf"{CLASSES}\Directory\shell\Vorobix.Play"
    set_value(d, "", tr("Play in Vorobix"))
    set_value(d, "Icon", icon)
    set_value(d + r"\command", "", cmd)

    if FROZEN:
        delete_tree(OLD_UNINSTALL_KEY)
    else:   # shortcuts: Start menu always, desktop if wanted
        make_shortcut(start_menu_path())
        if desktop_shortcut:
            make_shortcut(shortcut_path())
        elif shortcut_path().exists():
            shortcut_path().unlink()
    notify_shell()
    print(f"Done: \"Open with\" for {len(EXTS)} file types.")


def uninstall():
    if not FROZEN:   # in the built version the uninstaller removes its own shortcuts
        for lnk in (shortcut_path(), start_menu_path()):
            if lnk.exists():
                lnk.unlink()
    for ext in EXTS:
        delete_value(rf"{CLASSES}\{ext}\OpenWithProgids", PROGID)
    delete_tree(rf"{CLASSES}\{PROGID}")
    delete_tree(rf"{CLASSES}\Applications\{APP_EXE}")
    delete_tree(rf"{CLASSES}\Directory\shell\Vorobix.Play")
    delete_tree(OLD_UNINSTALL_KEY)
    notify_shell()
    print("Registry entries removed.")


if __name__ == "__main__":
    import i18n
    i18n.set_language()
    uninstall() if "--uninstall" in sys.argv else install()
