"""Checks the search for coloured stripes at the edges: python tests/test_videocheck.py (or pytest)."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from PySide6.QtCore import QRect  # noqa: E402
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter  # noqa: E402

import videocheck as vc  # noqa: E402

W, H = 1280, 720


def frame(top="#d08030", bottom="#304020"):
    img = QImage(W, H, QImage.Format.Format_RGB888)
    p = QPainter(img)
    g = QLinearGradient(0, 0, W, H)
    g.setColorAt(0, QColor(top))
    g.setColorAt(1, QColor(bottom))
    p.fillRect(img.rect(), g)
    p.end()
    return img


def paint(img, rect, color):
    p = QPainter(img)
    p.fillRect(rect, QColor(color))
    p.end()
    return img


def test_clean():
    assert vc.edge_artifacts(frame()) == []


def test_blue_sky_is_not_a_stripe():
    # Blue sky goes deep into the frame: it is the picture, not a stripe.
    assert vc.edge_artifacts(paint(frame(), QRect(0, 0, W, 200), "#4aa0ff")) == []


def test_blue_padding_rows():
    assert vc.edge_artifacts(paint(frame(), QRect(0, H - 8, W, 8), "#2a7fff")) == ["bottom"]


def test_cyan_column():
    assert vc.edge_artifacts(paint(frame(), QRect(W - 2, 0, 2, H), "#40e0ff")) == ["right"]


def test_green_padding():
    assert vc.edge_artifacts(paint(frame(), QRect(0, H - 16, W, 16), "#00a000")) == ["bottom"]


def test_letterboxed_screen_grab():
    area = QImage(1400, 900, QImage.Format.Format_RGB888)
    area.fill(QColor("black"))
    r = vc.picture_rect(1400, 900, W, H)
    p = QPainter(area)
    p.drawImage(r, paint(frame(), QRect(0, H - 6, W, 6), "#3399ff"))
    p.end()
    assert vc.edge_artifacts(area, r) == ["bottom"]
    area.fill(QColor("black"))
    p = QPainter(area)
    p.drawImage(r, frame())
    p.end()
    assert vc.edge_artifacts(area, r) == []


def test_modes_order():
    assert [m[0] for m in vc.modes(True, "win32")] == ["hw-d3d11", "hw-d3d9", "sw-d3d11", "sw-gl"]
    assert [m[0] for m in vc.modes(False, "win32")] == ["sw-d3d11", "sw-gl"]
    assert [m[0] for m in vc.modes(True, "linux")] == ["hw", "sw"]


if __name__ == "__main__":
    from PySide6.QtGui import QGuiApplication
    app = QGuiApplication(sys.argv)
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
