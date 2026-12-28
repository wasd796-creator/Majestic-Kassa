"""Страницы-заглушки для разделов, которые переедут на PySide6 на Этапе 2."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout, QWidget

from ..icons import icon


class PlaceholderPage(QWidget):
    def __init__(self, title, icon_name="overview", parent=None):
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        head = QLabel(title)
        head.setObjectName("pageTitle")
        root.addWidget(head)

        card = QFrame()
        card.setObjectName("card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(24, 28, 24, 28)
        lay.setSpacing(12)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)

        badge = QLabel("В процессе переноса (Этап 2)")
        badge.setObjectName("placeholderBadge")
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(badge, 0, Qt.AlignmentFlag.AlignHCenter)

        glyph = QLabel()
        glyph.setPixmap(icon(icon_name, 48, "#8B8F9C").pixmap(48, 48))
        glyph.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(glyph, 0, Qt.AlignmentFlag.AlignHCenter)

        hint = QLabel("Раздел появится в следующем этапе миграции. "
                      "Данные и бизнес-логика уже используют общую базу.")
        hint.setObjectName("muted")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hint.setWordWrap(True)
        lay.addWidget(hint)

        root.addWidget(card, 1)
