"""Проверка картинки на цветные полосы по краям и выбор режима вывода видео.

На некоторых ноутбуках с Windows аппаратное декодирование (D3D11VA/DXVA2) отдаёт кадр вместе
с «запасом» строк и столбцов, которые видеокарта добавляет для выравнивания. Если драйвер или
вывод видео не обрезает этот запас, по краю картинки видны голубые (иногда зелёные) полосы.

Здесь две вещи:
- edge_artifacts() ищет такие полосы на снимке кадра или на снимке экрана;
- modes() — список режимов от лучшего (меньше нагрузка на процессор) к самому надёжному.
  Engine начинает с первого и при найденных полосах переходит к следующему.
"""
import sys

from PySide6.QtCore import QRect
from PySide6.QtGui import QImage

# (ключ, название для человека, аргументы libVLC)
_MODES_WIN = [
    ("hw-d3d11", "Аппаратное декодирование, Direct3D 11", ["--avcodec-hw=any"]),
    ("hw-d3d9", "Аппаратное декодирование, Direct3D 9", ["--avcodec-hw=dxva2", "--vout=direct3d9"]),
    ("sw-d3d11", "Программное декодирование, Direct3D 11", ["--avcodec-hw=none"]),
    ("sw-gl", "Программное декодирование, OpenGL", ["--avcodec-hw=none", "--vout=gl"]),
]
_MODES_OTHER = [
    ("hw", "Аппаратное декодирование", ["--avcodec-hw=any"]),
    ("sw", "Программное декодирование", ["--avcodec-hw=none"]),
]


def modes(hw_allowed=True, platform=None):
    """Режимы по порядку предпочтения. Без аппаратного декодирования остаются только программные."""
    lst = _MODES_WIN if (platform or sys.platform) == "win32" else _MODES_OTHER
    return [m for m in lst if hw_allowed or not m[0].startswith("hw")]


def _is_artifact(r, g, b):
    # Голубой/синий: синего заметно больше красного и не меньше зелёного (голубой = синий + зелёный).
    if b >= 90 and b - r >= 50 and b >= g - 20:
        return True
    # Зелёный мусор — тот же самый сбой, когда запас кадра заполнен нулями YUV.
    return g >= 90 and g - r >= 60 and g - b >= 60


def _line(px, bpl, x0, y0, dx, dy, n):
    """Какие точки отрезка (n точек, шаг 2 пикселя) похожи на цветной мусор."""
    out = []
    for i in range(0, n, 2):
        o = (y0 + dy * i) * bpl + (x0 + dx * i) * 3
        out.append(_is_artifact(px[o], px[o + 1], px[o + 2]))
    return out


# Насколько глубоко от края искать полосу и где брать «обычную» часть кадра для сравнения.
OUTER = range(-2, 6)        # с запасом в 2 пикселя наружу: рамка картинки на экране считается неточно
INNER = range(24, 30)       # запас кадра бывает до 16 строк, поэтому сравниваем глубже
HIT = 0.6                   # полоса: в тех местах, где кадр внутри обычный, край цветной хотя бы на 60 %
MIN_PLAIN = 0.3             # и таких мест на линии не меньше трети (иначе по кадру не понять)


def edge_artifacts(img: QImage, rect: QRect | None = None) -> list[str]:
    """Стороны картинки ("top", "bottom", "left", "right"), вдоль которых идёт цветная полоса.

    rect — где картинка лежит внутри img (на снимке экрана вокруг неё чёрные поля);
    по умолчанию весь img.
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
    # Углы пропускаем (по 5 % с каждой стороны): там бывает скругление окна и подсказки.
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
        # «Обычные» места: там, где на глубине INNER кадр не цветной ни на одной линии.
        # Так голубое небо или синяя стена у края, которые продолжаются внутрь, не считаются полосой.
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
    """Где libVLC рисует картинку внутри области area (вписывает с сохранением пропорций)."""
    if not (area_w > 0 and area_h > 0 and video_w > 0 and video_h > 0):
        return QRect(0, 0, max(area_w, 0), max(area_h, 0))
    k = min(area_w / video_w, area_h / video_h)
    w, h = round(video_w * k), round(video_h * k)
    return QRect((area_w - w) // 2, (area_h - h) // 2, w, h)
