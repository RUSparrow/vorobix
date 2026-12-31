"""Looks for coloured stripes at the edges of the picture and lists the video modes.

On some Windows laptops hardware decoding (D3D11VA/DXVA2) returns the frame together with the spare rows and
columns that the graphics card adds for alignment. If the driver or the video output does not cut them off,
blue (sometimes green) stripes show at the edge of the picture.

- edge_artifacts() finds such stripes in a snapshot of the frame or of the screen;
- modes() lists the modes from the best one (least load on the processor) to the most reliable one.
  Engine starts with the first and moves on when it finds stripes.
"""
import sys

from PySide6.QtCore import QRect
from PySide6.QtGui import QImage

from i18n import tr

# (key, kind of decoding, video output, libVLC arguments)
_MODES_WIN = [
    ("hw-d3d11", "Hardware decoding", "Direct3D 11", ["--avcodec-hw=any"]),
    ("hw-d3d9", "Hardware decoding", "Direct3D 9", ["--avcodec-hw=dxva2", "--vout=direct3d9"]),
    ("sw-d3d11", "Software decoding", "Direct3D 11", ["--avcodec-hw=none"]),
    ("sw-gl", "Software decoding", "OpenGL", ["--avcodec-hw=none", "--vout=gl"]),
]
_MODES_OTHER = [
    ("hw", "Hardware decoding", "", ["--avcodec-hw=any"]),
    ("sw", "Software decoding", "", ["--avcodec-hw=none"]),
]


def modes(hw_allowed=True, platform=None):
    """Modes in order of preference. Without hardware decoding only the software ones are left."""
    lst = _MODES_WIN if (platform or sys.platform) == "win32" else _MODES_OTHER
    return [m for m in lst if hw_allowed or not m[0].startswith("hw")]


def label(mode):
    """The name of a mode for people."""
    return ", ".join(x for x in (tr(mode[1]), mode[2]) if x)


def _is_artifact(r, g, b):
    # Blue or cyan: clearly more blue than red and not less than green.
    if b >= 90 and b - r >= 50 and b >= g - 20:
        return True
    # Green is the same fault, when the spare rows are filled with YUV zeros.
    return g >= 90 and g - r >= 60 and g - b >= 60


def _line(px, bpl, x0, y0, dx, dy, n):
    """Which points of a line (n points, every second pixel) look like a stripe."""
    out = []
    for i in range(0, n, 2):
        o = (y0 + dy * i) * bpl + (x0 + dx * i) * 3
        out.append(_is_artifact(px[o], px[o + 1], px[o + 2]))
    return out


# How deep from the edge to look for a stripe, and where to take the normal picture to compare with.
OUTER = range(-2, 6)        # 2 pixels outside too: the place of the picture on the screen is not exact
INNER = range(24, 30)       # the spare part can be 16 rows, so compare deeper
HIT = 0.6                   # a stripe: where the picture inside is normal, at least 60% of the edge is coloured
MIN_PLAIN = 0.3             # at least this part of the line must be normal inside (or the frame says nothing)


def edge_artifacts(img: QImage, rect: QRect | None = None) -> list[str]:
    """Sides of the picture ("top", "bottom", "left", "right") that have a coloured stripe.

    rect: where the picture is inside img (a screen grab has black bars around it); the whole img by default.
    """
    if img is None or img.isNull():
        return []
    img = img.convertToFormat(QImage.Format.Format_RGB888)
    W, H = img.width(), img.height()
    r = (rect or QRect(0, 0, W, H)).intersected(QRect(0, 0, W, H))
    if r.width() < 64 or r.height() < 64:
        return []
    px = bytes(img.constBits())
    bpl = img.bytesPerLine()
    # Skip the corners (5% on each side): the window can be rounded there or show hints.
    mx, my = r.width() // 20, r.height() // 20
    hx0, hn = r.left() + mx, r.width() - 2 * mx
    vy0, vn = r.top() + my, r.height() - 2 * my

    def row(d, from_bottom):
        y = r.bottom() - d if from_bottom else r.top() + d
        return _line(px, bpl, hx0, y, 1, 0, hn) if 0 <= y < H else None

    def col(d, from_right):
        x = r.right() - d if from_right else r.left() + d
        return _line(px, bpl, x, vy0, 0, 1, vn) if 0 <= x < W else None

    sides = []
    for name, line in (("top", lambda d: row(d, False)), ("bottom", lambda d: row(d, True)),
                       ("left", lambda d: col(d, False)), ("right", lambda d: col(d, True))):
        # Normal places: not coloured on any line at the INNER depth. So blue sky or a blue wall
        # that goes on into the picture is not a stripe.
        inner = [ln for ln in (line(d) for d in INNER) if ln is not None]
        if not inner:
            continue
        plain = [i for i in range(len(inner[0])) if not any(ln[i] for ln in inner)]
        if len(plain) < MIN_PLAIN * len(inner[0]):
            continue
        best = 0.0
        for d in OUTER:
            ln = line(d)
            if ln is not None:
                best = max(best, sum(ln[i] for i in plain) / len(plain))
        if best >= HIT:
            sides.append(name)
    return sides


def picture_rect(area_w, area_h, video_w, video_h) -> QRect:
    """Where libVLC draws the picture inside the area (it fits it and keeps the shape)."""
    if not (area_w > 0 and area_h > 0 and video_w > 0 and video_h > 0):
        return QRect(0, 0, max(area_w, 0), max(area_h, 0))
    k = min(area_w / video_w, area_h / video_h)
    w, h = round(video_w * k), round(video_h * k)
    return QRect((area_w - w) // 2, (area_h - h) // 2, w, h)
