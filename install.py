"""Ярлыки, «Открыть с помощью» и запись в «Установленных приложениях» для Vorobix.

Из исходников:
    .venv\\Scripts\\python.exe install.py              — зарегистрировать (можно повторять после переноса папки)
    .venv\\Scripts\\python.exe install.py --uninstall  — убрать ярлыки и записи в реестре

В собранной версии то же самое делают «Vorobix.exe --register» и «Vorobix.exe --uninstall»
(их вызывают установщик и «Удалить» в Параметрах Windows).

Всё пишется только для текущего пользователя (HKCU), права администратора не нужны.
Привязки «по умолчанию» не меняются: плеер просто появляется в списке «Открыть с помощью».
"""
import ctypes
import math
import os
import struct
import subprocess
import sys

try:
    import winreg   # только Windows; иконку (make_icon) можно рисовать и на Linux/macOS
except ImportError:
    winreg = None
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)      # собранная версия (Vorobix.exe)
HERE = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parent
PYTHONW = HERE / ".venv" / "Scripts" / "pythonw.exe"
MAIN = HERE / "main.py"
EXE = HERE / "Vorobix.exe"
ICO = HERE / "assets" / "vorobix.ico"
APP_EXE = "Vorobix.Player"          # ключ в HKCU\Software\Classes\Applications
PROGID = "Vorobix.Media"
NAME = "Vorobix"
VERSION = "1.3.0"
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Vorobix"
# Раньше программа называлась «VLC Modern»: эти записи и ярлыки убираются при установке Vorobix.
LEGACY_NAME = "VLC Modern"
LEGACY_KEYS = (r"Software\Classes\VLCModern.Media", r"Software\Classes\Applications\VLCModern.Player",
               r"Software\Classes\Directory\shell\VLCModern.Play",
               r"Software\Microsoft\Windows\CurrentVersion\Uninstall\VLCModern")

if not FROZEN:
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


def start_menu_path() -> Path:
    return Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / f"{NAME}.lnk"


# Логотип-воробей (как в theme.ICONS["logo"]) в координатах 24x24: оранжевая птица,
# крыло — белый треугольник «играть».
_BODY = (11.2, 14.3, 7.0, 5.0, -20)          # эллипс: центр, полуоси, поворот в градусах
_HEAD = (16.3, 8.6, 4.0)                     # круг: центр, радиус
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
    """Цвет точки (u, v) в долях иконки [0..1]: RGBA."""
    if not _in_rrect(u, v, 0, 0, 1, 1, 0.22):
        return (0, 0, 0, 0)
    # логотип занимает 76% по центру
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
    """(программа, аргументы, иконка для реестра, файл иконки для ярлыка)."""
    if FROZEN:
        return EXE, "", f'"{EXE}",0', EXE
    return PYTHONW, f'"{MAIN}"', f'"{ICO}",0', ICO


def make_shortcut(lnk: Path):
    target, args, _, icon = _launch_target()
    lnk.parent.mkdir(parents=True, exist_ok=True)
    ps = (
        "$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:LNK);"
        "$s.TargetPath=$env:TGT;$s.Arguments=$env:ARG;"
        "$s.WorkingDirectory=$env:WD;$s.IconLocation=$env:ICO+',0';"
        "$s.Description=$env:DESC;$s.Save()"
    )
    env = dict(os.environ, LNK=str(lnk), TGT=str(target), ARG=args, WD=str(HERE), ICO=str(icon),
               DESC="Медиаплеер на движке VLC")
    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                   env=env, check=True, creationflags=0x08000000)


def folder_size_kb(folder: Path) -> int:
    return sum(f.stat().st_size for f in folder.rglob("*") if f.is_file()) // 1024


def remove_legacy():
    """Убирает ярлыки и записи в реестре, оставшиеся от «VLC Modern» (старое название)."""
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
            sys.exit("Не найден Vorobix.exe")
    else:
        if not PYTHONW.exists():
            sys.exit("Сначала запустите «Vorobix.bat» один раз — он установит зависимости.")
        make_icon()
    remove_legacy()
    target, args, icon, _ = _launch_target()
    cmd = " ".join(x for x in (f'"{target}"', args, '"%1"') if x)

    # ProgID: как открывать и какая иконка у файлов
    base = rf"{CLASSES}\{PROGID}"
    set_value(base, "", "Медиафайл (Vorobix)")
    set_value(base, "FriendlyTypeName", "Медиафайл (Vorobix)")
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

    # Папки: пункт «Воспроизвести в Vorobix» в контекстном меню
    d = rf"{CLASSES}\Directory\shell\Vorobix.Play"
    set_value(d, "", "Воспроизвести в Vorobix")
    set_value(d, "Icon", icon)
    set_value(d + r"\command", "", cmd)

    # Ярлыки: меню «Пуск» всегда, рабочий стол — по желанию
    make_shortcut(start_menu_path())
    if desktop_shortcut:
        make_shortcut(shortcut_path())
    elif shortcut_path().exists():
        shortcut_path().unlink()

    # «Установленные приложения» в Параметрах Windows — только у собранной версии
    if FROZEN:
        set_value(UNINSTALL_KEY, "DisplayName", NAME)
        set_value(UNINSTALL_KEY, "DisplayVersion", VERSION)
        set_value(UNINSTALL_KEY, "Publisher", NAME)
        set_value(UNINSTALL_KEY, "DisplayIcon", f"{EXE},0")
        set_value(UNINSTALL_KEY, "InstallLocation", str(HERE))
        set_value(UNINSTALL_KEY, "UninstallString", f'"{EXE}" --uninstall')
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY, 0, winreg.KEY_WRITE) as k:
            winreg.SetValueEx(k, "EstimatedSize", 0, winreg.REG_DWORD, folder_size_kb(HERE))
            winreg.SetValueEx(k, "NoModify", 0, winreg.REG_DWORD, 1)
            winreg.SetValueEx(k, "NoRepair", 0, winreg.REG_DWORD, 1)
    notify_shell()
    print(f"Готово: ярлыки и «Открыть с помощью» для {len(EXTS)} типов файлов.")


def uninstall():
    for lnk in (shortcut_path(), start_menu_path()):
        if lnk.exists():
            lnk.unlink()
    for ext in EXTS:
        delete_value(rf"{CLASSES}\{ext}\OpenWithProgids", PROGID)
    delete_tree(rf"{CLASSES}\{PROGID}")
    delete_tree(rf"{CLASSES}\Applications\{APP_EXE}")
    delete_tree(rf"{CLASSES}\Directory\shell\Vorobix.Play")
    delete_tree(UNINSTALL_KEY)
    notify_shell()
    print("Ярлыки и записи в реестре удалены.")


def remove_folder_after_exit():
    """Удаляет папку программы, когда этот процесс завершится (запущенный exe удалить нельзя)."""
    script = (
        f"$p=Get-Process -Id {os.getpid()} -ErrorAction SilentlyContinue; if($p){{$p.WaitForExit(20000)}};"
        "Get-Process | Where-Object { $_.Path -and $_.Path.StartsWith($env:TARGET_DIR) } | Stop-Process -Force;"
        "Start-Sleep -Milliseconds 700; Remove-Item -LiteralPath $env:TARGET_DIR -Recurse -Force"
    )
    subprocess.Popen(["powershell", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", script],
                     env=dict(os.environ, TARGET_DIR=str(HERE)), cwd=os.environ.get("TEMP", "C:\\"),
                     creationflags=0x08000000)  # CREATE_NO_WINDOW


if __name__ == "__main__":
    uninstall() if "--uninstall" in sys.argv else install()
