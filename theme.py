"""Colors, icons and the shared style sheet."""
import math
from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

# ── Palette ──────────────────────────────────────────────────────────────
BG = "#0e0e0e"          # video / home page background
SURFACE = "#151515"     # title bar, bottom bar
PANEL = "#1a1a1a"       # library, popovers
ELEV = "#222222"        # inputs, cards
BORDER = "#2a2a2a"
TEXT = "#e8e8e8"
TEXT2 = "#c4c4c4"
MUTED = "#8a8a8a"
ICON = "#a9a9a9"
ACCENT = "#ff8800"
ACCENT_HI = "#ffa133"
ACCENT_DIM = "#6a3a0c"
TRACK = "#241a12"
ON_ACCENT = "#151515"

FONT = '"Segoe UI Variable Text", "Segoe UI", sans-serif'


def _cog():
    pts = []
    for i in range(8):
        a = math.radians(i * 45)
        for da, r in ((-13, 9.6), (13, 9.6), (22.5 - 9, 7.2), (22.5 + 9, 7.2)):
            b = a + math.radians(da)
            pts.append((12 + r * math.cos(b), 12 + r * math.sin(b)))
    d = "M" + " L".join(f"{x:.2f} {y:.2f}" for x, y in pts) + " Z"
    return f'<path d="{d}"/><circle cx="12" cy="12" r="3"/>'


F = 'fill="currentColor" stroke="none"'
ICONS = {
    "play": f'<path d="M7 4.8v14.4c0 .8.9 1.3 1.6.9l11.3-7.2c.6-.4.6-1.3 0-1.7L8.6 3.9C7.9 3.5 7 4 7 4.8z" {F}/>',
    "pause": f'<rect x="6" y="4.5" width="4.2" height="15" rx="1.2" {F}/><rect x="13.8" y="4.5" width="4.2" height="15" rx="1.2" {F}/>',
    "prev": f'<path d="M18.5 5.6v12.8c0 .8-.9 1.2-1.5.8L8 13c-.6-.4-.6-1.3 0-1.7l9-6.4c.6-.5 1.5 0 1.5.7z" {F}/><rect x="5" y="5" width="2.6" height="14" rx="1.1" {F}/>',
    "next": f'<path d="M5.5 5.6v12.8c0 .8.9 1.2 1.5.8L16 13c.6-.4.6-1.3 0-1.7l-9-6.4c-.6-.5-1.5 0-1.5.7z" {F}/><rect x="16.4" y="5" width="2.6" height="14" rx="1.1" {F}/>',
    "volume": f'<path d="M3.5 9.6c0-.6.4-1 1-1h2.8L11.4 5c.6-.5 1.6-.1 1.6.7v12.6c0 .8-1 1.2-1.6.7l-4.1-3.6H4.5c-.6 0-1-.4-1-1z" {F}/><path d="M16 9a4.2 4.2 0 0 1 0 6"/><path d="M18.8 6.2a8.2 8.2 0 0 1 0 11.6"/>',
    "mute": f'<path d="M3.5 9.6c0-.6.4-1 1-1h2.8L11.4 5c.6-.5 1.6-.1 1.6.7v12.6c0 .8-1 1.2-1.6.7l-4.1-3.6H4.5c-.6 0-1-.4-1-1z" {F}/><path d="M16.5 9.5l5 5M21.5 9.5l-5 5"/>',
    "audio": '<path d="M4 10v4M8 7v10M12 4v16M16 8v8M20 10.5v3"/>',
    "subtitles": '<rect x="3" y="5" width="18" height="14" rx="2.5"/><path d="M7 15h4M13.5 15H17M7 11.5h2.5M12 11.5h5"/>',
    "settings": _cog(),
    "list": '<path d="M4 6h16M4 12h16M4 18h10"/>',
    "more": f'<circle cx="5.5" cy="12" r="1.7" {F}/><circle cx="12" cy="12" r="1.7" {F}/><circle cx="18.5" cy="12" r="1.7" {F}/>',
    "sidebar": '<rect x="3" y="4" width="18" height="16" rx="2.5"/><path d="M9 4v16"/>',
    "folder": '<path d="M3.5 7.5a2 2 0 0 1 2-2h4l2 2.5h7a2 2 0 0 1 2 2v7.5a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/>',
    "folder-open": '<path d="M3.5 7.5a2 2 0 0 1 2-2h4l2 2.5h6a2 2 0 0 1 2 2v1"/><path d="M3.5 7.5v10a2 2 0 0 0 2 2h12l3-8H7.2l-3.7 8"/>',
    "video": '<rect x="3.5" y="3.5" width="17" height="17" rx="3.5"/><path d="M10 8.6v6.8l5.4-3.4z"/>',
    "music": '<rect x="3.5" y="3.5" width="17" height="17" rx="3.5"/><circle cx="10" cy="15" r="2"/><path d="M12 15V8l3.5 1"/>',
    "network": f'<circle cx="12" cy="12" r="1.7" {F}/><path d="M8.3 8.3a5.3 5.3 0 0 0 0 7.4M15.7 8.3a5.3 5.3 0 0 1 0 7.4M5.4 5.4a9.4 9.4 0 0 0 0 13.2M18.6 5.4a9.4 9.4 0 0 1 0 13.2"/>',
    "playlist": f'<path d="M4 6h12M4 11h12M4 16h7"/><path d="M15 14v6l4.8-3z" {F}/>',
    "recent": '<path d="M3.8 12a8.2 8.2 0 1 0 2.4-5.8"/><path d="M3.8 4.6V8h3.4"/><path d="M12 8v4.4l3 1.8"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "back": '<path d="M19 12H5M11 6l-6 6 6 6"/>',
    "forward": '<path d="M5 12h14M13 6l6 6-6 6"/>',
    "check": '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    "chevron": '<path d="M9.5 6l6 6-6 6"/>',
    "chevron-down": '<path d="M6 9.5l6 6 6-6"/>',
    "close": '<path d="M6.5 6.5l11 11M17.5 6.5l-11 11"/>',
    "minimize": '<path d="M5.5 12h13"/>',
    "maximize": '<rect x="5.5" y="5.5" width="13" height="13" rx="1.8"/>',
    "restore": '<rect x="5" y="8.5" width="10.5" height="10.5" rx="1.6"/><path d="M8.5 8.5V6.8c0-.7.6-1.3 1.3-1.3h7.9c.7 0 1.3.6 1.3 1.3v7.9c0 .7-.6 1.3-1.3 1.3h-2.2"/>',
    "fullscreen": '<path d="M4 9V5.5C4 4.7 4.7 4 5.5 4H9M15 4h3.5c.8 0 1.5.7 1.5 1.5V9M20 15v3.5c0 .8-.7 1.5-1.5 1.5H15M9 20H5.5C4.7 20 4 19.3 4 18.5V15"/>',
    "exit-fullscreen": '<path d="M9 4v3.5C9 8.3 8.3 9 7.5 9H4M20 9h-3.5C15.7 9 15 8.3 15 7.5V4M15 20v-3.5c0-.8.7-1.5 1.5-1.5H20M4 15h3.5c.8 0 1.5.7 1.5 1.5V20"/>',
    "file": '<path d="M6 3.5h8l4.5 4.5v12.5h-12.5z"/><path d="M14 3.5V8h4.5"/>',
    "files": '<path d="M8.5 3.5h7l4 4v11h-11z"/><path d="M15.5 3.5v4h4"/><path d="M5.5 7v13.5h10"/>',
    "disc": '<circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="2.3"/>',
    "link": '<path d="M10 14a4 4 0 0 0 5.66 0l3-3a4 4 0 0 0-5.66-5.66l-1 1"/><path d="M14 10a4 4 0 0 0-5.66 0l-3 3a4 4 0 0 0 5.66 5.66l1-1"/>',
    "info": f'<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5"/><circle cx="12" cy="8" r="1.1" {F}/>',
    "camera": '<path d="M4 8.5c0-.8.7-1.5 1.5-1.5h2l1.5-2.2h6L16.5 7h2c.8 0 1.5.7 1.5 1.5v9c0 .8-.7 1.5-1.5 1.5h-13C4.7 19 4 18.3 4 17.5z"/><circle cx="12" cy="12.8" r="3.3"/>',
    "save": '<path d="M12 4v11M7.5 10.5L12 15l4.5-4.5"/><path d="M5 19.5h14"/>',
    "search": '<circle cx="11" cy="11" r="6.3"/><path d="M15.7 15.7L20 20"/>',
    "external": '<path d="M14 4h6v6M20 4l-8.5 8.5M18 14v4.5c0 .8-.7 1.5-1.5 1.5h-11c-.8 0-1.5-.7-1.5-1.5v-11C4 6.7 4.7 6 5.5 6H10"/>',
    "queue-add": '<path d="M4 6h12M4 11h12M4 16h7"/><path d="M17.5 13.5v6M14.5 16.5h6"/>',
    "trash": '<path d="M4.5 7h15M9.5 7V5h5v2M6.5 7l1 13h9l1-13"/>',
    "shuffle": '<path d="M4 7h3.5c4.5 0 4.5 10 9 10H20M17.5 14.5L20 17l-2.5 2.5"/><path d="M4 17h3.5c1.3 0 2.2-.8 2.9-2M13.6 9c.7-1.2 1.6-2 2.9-2H20M17.5 4.5L20 7l-2.5 2.5"/>',
    "repeat": '<path d="M17 3l3 3-3 3"/><path d="M4 11V9.5C4 7.6 5.6 6 7.5 6H20"/><path d="M7 21l-3-3 3-3"/><path d="M20 13v1.5c0 1.9-1.6 3.5-3.5 3.5H4"/>',
    "repeat-one": '<path d="M17 3l3 3-3 3"/><path d="M4 11V9.5C4 7.6 5.6 6 7.5 6H20"/><path d="M7 21l-3-3 3-3"/><path d="M20 13v1.5c0 1.9-1.6 3.5-3.5 3.5H4"/><path d="M11 10.5l1.3-.9v4.8" stroke-width="1.6"/>',
    # skip back 10 s and forward 30 s, like Windows Media Player
    "skip-back": f'<path d="M5.2 9.2A7.8 7.8 0 1 1 4.6 14"/><path d="M4.4 4.8v4.6H9"/>'
                 f'<text x="13" y="15.6" font-family="Segoe UI" font-size="8.4" font-weight="700" text-anchor="middle" {F}>10</text>',
    "skip-fwd": f'<path d="M18.8 9.2A7.8 7.8 0 1 0 19.4 14"/><path d="M19.6 4.8v4.6H15"/>'
                f'<text x="11" y="15.6" font-family="Segoe UI" font-size="8.4" font-weight="700" text-anchor="middle" {F}>30</text>',
    "home": '<path d="M4 10.5L12 4l8 6.5V19c0 .6-.4 1-1 1H5c-.6 0-1-.4-1-1z"/><path d="M10 20v-5.5h4V20"/>',
    "sliders": '<path d="M4 7h10M18 7h2M4 17h4M12 17h8"/><circle cx="16" cy="7" r="2"/><circle cx="10" cy="17" r="2"/>',
    "brush": '<path d="M14.5 4.5l5 5-7.5 7.5-5-5z"/><path d="M7 12c-2 0-3 1.5-3 3.5 0 1.5-.5 2.5-1 3 2.5.5 6 0 6.5-3.5"/>',
    "update": '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5v8.5M8.3 12.6L12 16.3l3.7-3.7"/>',
    # Sparrow: an orange bird whose wing is a white "play" triangle (same shape in install.py and Android).
    "logo": (
        '<path d="M17.78 11.91A7 5 -20 1 0 4.62 16.69A7 5 -20 1 0 17.78 11.91z'
        'M12.3 8.6a4 4 0 1 0 8 0a4 4 0 1 0 -8 0z'
        'M6.6 12.4L1.6 9 2.9 12.2 1.4 13.9 7 16.4z'
        'M19.6 7.3v3l3.3 -1.4z" fill="#ff8800" stroke="none"/>'
        '<path d="M9 11.1v6.2l5.3 -3.1z" fill="#ffffff" stroke="none"/>'
        '<circle cx="17.4" cy="7.9" r=".9" fill="#1a1a1a" stroke="none"/>'
    ),
}

_SVG = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
        'stroke="{c}" stroke-width="{w}" stroke-linecap="round" stroke-linejoin="round">{b}</svg>')
_cache = {}


def icon_pixmap(name, color=ICON, size=18, dpr=1.0, stroke=1.8):
    key = (name, color, size, round(dpr, 2), stroke)
    pm = _cache.get(key)
    if pm is not None:
        return pm
    body = ICONS[name].replace("currentColor", color)
    svg = _SVG.format(c=color, w=stroke, b=body)
    r = QSvgRenderer(QByteArray(svg.encode()))
    px = max(1, int(round(size * dpr)))
    pm = QPixmap(px, px)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    r.render(p, QRectF(0, 0, px, px))
    p.end()
    pm.setDevicePixelRatio(dpr)
    _cache[key] = pm
    return pm


def qicon(name, color=ACCENT, size=18):
    return QIcon(icon_pixmap(name, color, size, 2.0))


def write_asset_icons(folder: Path):
    """Icons that the QSS refers to (the arrow of drop-down lists)."""
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / "chevron-down.svg"
    out.write_text(_SVG.format(c=MUTED, w=2, b=ICONS["chevron-down"]), encoding="utf-8")
    return out.as_posix()


def stylesheet(chevron_path: str) -> str:
    return f"""
QWidget {{ color: {TEXT}; font-family: {FONT}; font-size: 9.5pt; }}
QToolTip {{ background: #1f1f1f; color: {TEXT}; border: 1px solid #333; border-radius: 6px; padding: 4px 8px; }}

QMenu {{ background: #1c1c1c; border: 1px solid #2e2e2e; border-radius: 10px; padding: 6px; }}
QMenu::item {{ padding: 7px 26px 7px 10px; border-radius: 6px; color: {TEXT2}; }}
QMenu::item:selected {{ background: #2a2a2a; color: {TEXT}; }}
QMenu::item:disabled {{ color: #5c5c5c; }}
QMenu::separator {{ height: 1px; background: #2a2a2a; margin: 5px 8px; }}
QMenu::icon {{ padding-left: 10px; }}
QMenu::right-arrow {{ width: 10px; height: 10px; }}

QListWidget {{ background: transparent; border: none; outline: 0; }}
QListWidget::item {{ padding: 5px 6px; border-radius: 6px; color: {TEXT2}; }}
QListWidget::item:hover {{ background: rgba(255,255,255,0.05); }}
QListWidget::item:selected {{ background: rgba(255,255,255,0.09); color: #fff; }}

QScrollArea {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #383838; border-radius: 3px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: #4a4a4a; }}
QScrollBar:horizontal {{ height: 0; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}

QLineEdit {{ background: {ELEV}; border: 1px solid #2f2f2f; border-radius: 7px; padding: 6px 10px;
            selection-background-color: {ACCENT}; selection-color: {ON_ACCENT}; }}
QLineEdit:focus {{ border-color: {ACCENT}; }}

QPushButton {{ background: #262626; border: 1px solid #303030; border-radius: 7px; padding: 7px 14px; color: {TEXT}; }}
QPushButton:hover {{ background: #2f2f2f; }}
QPushButton:pressed {{ background: #252525; }}
QPushButton#accent {{ background: {ACCENT}; border: none; color: {ON_ACCENT}; font-weight: 600; }}
QPushButton#accent:hover {{ background: {ACCENT_HI}; }}
QPushButton#ghost {{ background: transparent; border: none; color: {TEXT2}; text-align: left; padding: 6px 8px; }}
QPushButton#ghost:hover {{ background: rgba(255,255,255,0.06); color: {TEXT}; }}
QPushButton#crumb {{ background: transparent; border: none; padding: 3px 4px; color: {MUTED}; font-size: 10.5pt; }}
QPushButton#crumb:hover {{ color: {TEXT}; }}
QPushButton#crumbLast {{ background: transparent; border: none; padding: 3px 4px; color: {TEXT}; font-size: 10.5pt; }}
QFrame#segwrap {{ background: #1f1f1f; border: 1px solid #2c2c2c; border-radius: 8px; }}
QPushButton#seg {{ background: transparent; border: none; border-radius: 6px; padding: 4px 10px; color: #bdbdbd; }}
QPushButton#seg:hover {{ background: #2a2a2a; }}
QPushButton#seg:checked {{ background: {ACCENT}; color: {ON_ACCENT}; font-weight: 600; }}
QPushButton#tab {{ background: transparent; border: none; border-bottom: 2px solid transparent; border-radius: 0;
                   padding: 6px 4px; color: {MUTED}; }}
QPushButton#tab:hover {{ color: {TEXT}; }}
QPushButton#tab:checked {{ color: {ACCENT}; border-bottom-color: {ACCENT}; }}
QPushButton#cat {{ background: transparent; border: none; border-radius: 7px; padding: 7px 10px; color: {TEXT2}; text-align: left; }}
QPushButton#cat:hover {{ background: rgba(255,255,255,0.05); }}
QPushButton#cat:checked {{ background: rgba(255,255,255,0.08); color: #fff; }}

QComboBox {{ background: {ELEV}; border: 1px solid #2f2f2f; border-radius: 7px; padding: 5px 10px; min-width: 120px; }}
QComboBox:hover {{ border-color: #3a3a3a; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox::down-arrow {{ image: url("{chevron_path}"); width: 12px; height: 12px; }}
QComboBox QAbstractItemView {{ background: #1d1d1d; border: 1px solid #2f2f2f; outline: 0; padding: 4px;
                               selection-background-color: #2c2c2c; selection-color: #fff; }}

QLabel#muted {{ color: {MUTED}; }}
QLabel#section {{ color: {MUTED}; font-size: 8.5pt; }}
QLabel#h1 {{ font-size: 19pt; font-weight: 600; color: #f2f2f2; }}
QLabel#h2 {{ font-size: 12pt; font-weight: 600; color: #f0f0f0; }}
QLabel#time {{ color: #bdbdbd; font-size: 9pt; }}
QLabel#title {{ color: #bdbdbd; }}
"""
