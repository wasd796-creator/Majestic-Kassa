"""Скругление углов всех таблиц: QSS border-radius не обрезает header/viewport."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QRectF
from PySide6.QtGui import QPainterPath, QRegion
from PySide6.QtWidgets import QApplication, QTableView


class RoundedTables(QObject):
    def __init__(self, radius: int = 12, parent=None):
        super().__init__(parent)
        self.radius = radius

    def eventFilter(self, obj, event):
        if isinstance(obj, QTableView) and event.type() in (
                QEvent.Type.Resize, QEvent.Type.Show, QEvent.Type.Polish):
            self._apply(obj)
        return False

    def _apply(self, table: QTableView):
        w, h = table.width(), table.height()
        if w <= 0 or h <= 0:
            return
        path = QPainterPath()
        path.addRoundedRect(QRectF(0, 0, w, h), self.radius, self.radius)
        table.setMask(QRegion(path.toFillPolygon().toPolygon()))


def install_rounded_tables(parent=None) -> RoundedTables | None:
    app = QApplication.instance()
    if app is None:
        return None
    flt = RoundedTables(12, parent)
    app.installEventFilter(flt)
    return flt
