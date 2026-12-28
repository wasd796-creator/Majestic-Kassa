"""Векторные контурные иконки 16x16 / 18x18 на QPainter (без эмодзи и шрифтов)."""
from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

VIEW = 24.0


def _line(p, x1, y1, x2, y2):
    p.drawLine(QPointF(x1, y1), QPointF(x2, y2))


def _poly(p, pts, close=False):
    path = QPainterPath()
    path.moveTo(*pts[0])
    for pt in pts[1:]:
        path.lineTo(*pt)
    if close:
        path.closeSubpath()
    p.drawPath(path)


def _paint(name, p):
    if name == "overview":  # домик
        _poly(p, [(3, 11), (12, 3.5), (21, 11)])
        _poly(p, [(5.5, 9.5), (5.5, 20), (18.5, 20), (18.5, 9.5)])
        _poly(p, [(10, 20), (10, 14), (14, 14), (14, 20)])
    elif name == "history":  # часы со стрелкой
        path = QPainterPath()
        path.arcMoveTo(QRectF(4, 5, 16, 16), 120)
        path.arcTo(QRectF(4, 5, 16, 16), 120, 250)
        p.drawPath(path)
        _poly(p, [(3.5, 4.5), (4, 9.5), (8.5, 8)])
        _poly(p, [(12, 9), (12, 13), (15, 14.8)])
    elif name == "chart":  # 3 столбца
        p.drawRoundedRect(QRectF(4, 12, 4, 8), 1, 1)
        p.drawRoundedRect(QRectF(10, 7, 4, 13), 1, 1)
        p.drawRoundedRect(QRectF(16, 4, 4, 16), 1, 1)
    elif name == "pulse":  # линия пульса
        _poly(p, [(2.5, 12.5), (7, 12.5), (9.5, 6.5), (13, 18), (15.5, 12.5), (21.5, 12.5)])
    elif name == "briefcase":  # чемоданчик
        p.drawRoundedRect(QRectF(3, 7.5, 18, 12), 2.4, 2.4)
        _poly(p, [(8.5, 7.5), (8.5, 4.5), (15.5, 4.5), (15.5, 7.5)])
        _line(p, 3, 13.5, 21, 13.5)
    elif name == "car":  # автомобиль
        _poly(p, [(3.5, 13), (5.5, 8), (8, 6.5), (16, 6.5), (18.5, 8), (20.5, 13)])
        p.drawRoundedRect(QRectF(3, 12.5, 18, 5.5), 2, 2)
        p.drawEllipse(QPointF(7.5, 18.5), 2.2, 2.2)
        p.drawEllipse(QPointF(16.5, 18.5), 2.2, 2.2)
        _line(p, 6, 10.5, 18, 10.5)
    elif name == "shirt":  # одежда
        _poly(p, [(8, 4), (4, 7), (6, 11), (8, 10), (8, 20), (16, 20),
                  (16, 10), (18, 11), (20, 7), (16, 4), (12, 6.5)], True)
    elif name == "wallet":
        p.drawRoundedRect(QRectF(3, 6, 18, 13), 2.5, 2.5)
        _line(p, 3, 10, 21, 10)
        p.drawEllipse(QPointF(16.5, 14.5), 1.1, 1.1)
    elif name == "calc":
        p.drawRoundedRect(QRectF(5, 3, 14, 18), 2.2, 2.2)
        _line(p, 8, 7.5, 16, 7.5)
        for x in (8.8, 12, 15.2):
            for y in (12, 16):
                p.drawEllipse(QPointF(x, y), 0.9, 0.9)
    elif name in ("timer", "stopwatch"):  # секундомер
        p.drawEllipse(QRectF(4, 5, 16, 16))
        _line(p, 9.5, 2.5, 14.5, 2.5)
        _line(p, 12, 2.5, 12, 5)
        _line(p, 19, 7.5, 20.5, 6)
        _poly(p, [(12, 9.5), (12, 13), (15, 14.6)])
    elif name == "profile":  # человек
        p.drawEllipse(QRectF(8, 4, 8, 8))
        path = QPainterPath()
        path.moveTo(4, 20)
        path.cubicTo(4, 15.2, 7.6, 13.5, 12, 13.5)
        path.cubicTo(16.4, 13.5, 20, 15.2, 20, 20)
        p.drawPath(path)
    elif name == "cooking":  # вилка и нож
        _line(p, 7, 3.5, 7, 20.5)
        _line(p, 4.5, 3.5, 4.5, 8)
        _line(p, 9.5, 3.5, 9.5, 8)
        _poly(p, [(4.5, 8), (9.5, 8)])
        _poly(p, [(16.5, 3.5), (14, 9), (14, 12), (17, 12), (17, 20.5)])
        _poly(p, [(16.5, 3.5), (19, 9), (19, 12), (17, 12)])
    elif name == "wrench":  # гаечный ключ
        p.drawEllipse(QRectF(14.5, 3, 6.5, 6.5))
        _line(p, 15.5, 8.5, 5, 19.5)
        _line(p, 4, 20, 7, 17)
        _poly(p, [(17, 4.5), (19, 6.5)])
    elif name == "scales":  # весы правосудия
        _line(p, 12, 4, 12, 20)
        _line(p, 6, 20, 18, 20)
        _line(p, 4, 7, 20, 7)
        _poly(p, [(4, 7), (2, 12), (6, 12)], True)
        _poly(p, [(20, 7), (18, 12), (22, 12)], True)
        _line(p, 12, 4, 12, 7)
    elif name == "minmax":  # стрелки вверх-вниз
        _line(p, 8, 19, 8, 5)
        _poly(p, [(4.5, 8.5), (8, 5), (11.5, 8.5)])
        _line(p, 16, 5, 16, 19)
        _poly(p, [(12.5, 15.5), (16, 19), (19.5, 15.5)])
    elif name == "mask":  # маска / смайл
        p.drawRoundedRect(QRectF(3.5, 5, 17, 14), 7, 7)
        p.drawEllipse(QPointF(8.5, 10.5), 1.2, 1.2)
        p.drawEllipse(QPointF(15.5, 10.5), 1.2, 1.2)
        path = QPainterPath()
        path.moveTo(8, 14.5)
        path.cubicTo(10, 16.6, 14, 16.6, 16, 14.5)
        p.drawPath(path)
    elif name == "crosshair":  # прицел
        p.drawEllipse(QRectF(4, 4, 16, 16))
        p.drawEllipse(QPointF(12, 12), 2.2, 2.2)
        _line(p, 12, 1.5, 12, 6)
        _line(p, 12, 18, 12, 22.5)
        _line(p, 1.5, 12, 6, 12)
        _line(p, 18, 12, 22.5, 12)
    elif name == "lightning":  # молния
        _poly(p, [(13.5, 2.5), (5.5, 13), (11.5, 13), (10.5, 21.5), (18.5, 10.5), (12.5, 10.5)], True)
    elif name in ("market", "bag"):  # сумка покупок
        _poly(p, [(5, 8), (19, 8), (20, 20.5), (4, 20.5)], True)
        _poly(p, [(8.5, 8), (8.5, 6), (12, 3.5), (15.5, 6), (15.5, 8)])
    elif name == "palette":  # палитра
        path = QPainterPath()
        path.moveTo(12, 3.5)
        path.cubicTo(6, 3.5, 3, 8, 3, 12.5)
        path.cubicTo(3, 17.5, 7, 20.5, 11.5, 20.5)
        path.cubicTo(14, 20.5, 14.5, 18, 13.5, 16.5)
        path.cubicTo(12.8, 15.3, 14, 14, 15.5, 14)
        path.lineTo(18, 14)
        path.cubicTo(20, 14, 21, 12, 21, 10)
        path.cubicTo(21, 6.2, 17, 3.5, 12, 3.5)
        p.drawPath(path)
        for x, y in ((7.5, 10), (10.5, 7), (14.5, 7), (17, 10)):
            p.drawEllipse(QPointF(x, y), 1.1, 1.1)
    elif name in ("settings", "gear"):  # шестерёнка
        p.drawEllipse(QRectF(8, 8, 8, 8))
        for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0),
                       (0.7, -0.7), (-0.7, -0.7), (0.7, 0.7), (-0.7, 0.7)):
            _line(p, 12 + dx * 5.2, 12 + dy * 5.2, 12 + dx * 7.4, 12 + dy * 7.4)
    elif name == "help":  # ? в круге
        p.drawEllipse(QRectF(3.5, 3.5, 17, 17))
        path = QPainterPath()
        path.moveTo(9.2, 9.2)
        path.cubicTo(9.2, 6.8, 14.8, 6.8, 14.8, 9.8)
        path.cubicTo(14.8, 11.6, 12, 11.8, 12, 14)
        p.drawPath(path)
        p.drawEllipse(QPointF(12, 17), 0.9, 0.9)
    elif name == "book":
        p.drawRoundedRect(QRectF(4, 4, 16, 16), 2, 2)
        _line(p, 8, 4, 8, 20)
        _line(p, 11, 9, 17, 9)
        _line(p, 11, 13, 17, 13)
    elif name == "bp":
        path = QPainterPath()
        path.moveTo(12, 3)
        path.lineTo(20, 6)
        path.lineTo(20, 12)
        path.cubicTo(20, 16.5, 16.5, 19.5, 12, 21)
        path.cubicTo(7.5, 19.5, 4, 16.5, 4, 12)
        path.lineTo(4, 6)
        path.closeSubpath()
        p.drawPath(path)
        _poly(p, [(8.5, 12), (11, 14.5), (15.5, 9.5)])
    elif name == "fletcher":
        p.drawEllipse(QRectF(3, 3, 9, 9))
        _line(p, 10.5, 10.5, 20, 20)
        _poly(p, [(15.5, 15.5), (15.5, 20), (20, 20)])
    elif name == "server":
        p.drawEllipse(QRectF(3.5, 3.5, 17, 17))
        p.drawEllipse(QRectF(8, 3.5, 8, 17))
        _line(p, 3.5, 12, 20.5, 12)
    elif name == "chevron":
        _poly(p, [(6, 9), (12, 15), (18, 9)])
    elif name == "chevron-left":
        _poly(p, [(15, 6), (9, 12), (15, 18)])
    elif name == "chevron-right":
        _poly(p, [(9, 6), (15, 12), (9, 18)])
    elif name == "snowflake":
        for dx, dy in ((0, 1), (0.87, 0.5), (0.87, -0.5)):
            _line(p, 12 - dx * 8, 12 - dy * 8, 12 + dx * 8, 12 + dy * 8)
        for a in ((12, 5), (12, 19)):
            _line(p, a[0] - 2.5, a[1], a[0] + 2.5, a[1])
    elif name == "plus":
        _line(p, 12, 5, 12, 19)
        _line(p, 5, 12, 19, 12)
    elif name == "minus":
        _line(p, 5, 12, 19, 12)
    elif name == "transfer":
        _poly(p, [(4, 9), (20, 9)])
        _poly(p, [(16, 5), (20, 9), (16, 13)])
        _poly(p, [(20, 15), (4, 15)])
        _poly(p, [(8, 11), (4, 15), (8, 19)])
    elif name == "search":
        p.drawEllipse(QRectF(4, 4, 12, 12))
        _line(p, 14.5, 14.5, 20, 20)
    elif name == "refresh":
        path = QPainterPath()
        path.arcMoveTo(QRectF(4, 4, 16, 16), 40)
        path.arcTo(QRectF(4, 4, 16, 16), 40, 280)
        p.drawPath(path)
        _poly(p, [(19.5, 4.5), (20, 9.5), (15, 8.5)])
    elif name == "trash":
        _line(p, 4, 7, 20, 7)
        _line(p, 9, 4, 15, 4)
        _poly(p, [(6, 7), (7, 20), (17, 20), (18, 7)])
        _line(p, 10, 10.5, 10, 16.5)
        _line(p, 14, 10.5, 14, 16.5)
    elif name == "menu":
        for y in (6, 12, 18):
            _line(p, 4, y, 20, y)
    else:
        p.drawEllipse(QRectF(4, 4, 16, 16))
        _line(p, 12, 8, 12, 16)


@lru_cache(maxsize=256)
def icon(name, size=18, color="#A1A1AA"):
    """QIcon с контурной отрисовкой в 2x для чёткости на HiDPI."""
    scale = 2
    pix = QPixmap(size * scale, size * scale)
    pix.setDevicePixelRatio(scale)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    pen = QPen(QColor(color), 1.7)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    # QPixmap с devicePixelRatio рисуется в логических координатах size×size
    p.scale(size / VIEW, size / VIEW)
    _paint(name, p)
    p.end()
    return QIcon(pix)
