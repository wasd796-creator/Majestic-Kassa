"""Страница «Оформление»: пресеты тем с живым предпросмотром, свои цвета, прозрачность и поверх окон."""
from __future__ import annotations

import json

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import (
    QCheckBox, QColorDialog, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel,
    QPushButton, QScrollArea, QSizePolicy, QSlider, QVBoxLayout, QWidget,
)

from ...core.theme import (
    CUSTOM_BASE, CUSTOM_EXTRA, PRESETS, THEME_LABELS, palette,
    parse_custom_colors, set_custom_colors,
)

ACCENT = "#E11D48"

THEME_DESCRIPTIONS = {key: info["hint"] for key, info in PRESETS.items()}


class ThemePreview(QWidget):
    """Мини-макет интерфейса, нарисованный цветами выбранной темы."""

    def __init__(self, theme_key, parent=None):
        super().__init__(parent)
        self.theme_key = theme_key
        self.setFixedHeight(118)

    def paintEvent(self, _event):
        pal = palette(self.theme_key, {})
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = self.width(), self.height()
        p.setPen(QPen(QColor(pal["line"]), 1))
        p.setBrush(QColor(pal["bg"]))
        p.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), 10, 10)

        # сайдбар
        side_w = w * 0.30
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(pal["card"]))
        p.drawRoundedRect(QRectF(6, 6, side_w - 6, h - 12), 8, 8)
        p.setBrush(QColor(pal["nav_active"]))
        p.drawRoundedRect(QRectF(11, 16, side_w - 16, 16), 7, 7)
        p.setBrush(QColor(pal["accent"]))
        p.drawEllipse(QRectF(14, 19, 5, 5))
        for i in range(3):
            p.setBrush(QColor(pal["line"]))
            p.drawRoundedRect(QRectF(16, 42 + i * 14, side_w - 26, 6), 3, 3)

        # карточки и кнопка
        left = side_w + 8
        card_w = w - left - 10
        p.setBrush(QColor(pal["card"]))
        p.drawRoundedRect(QRectF(left, 10, card_w, 34), 8, 8)
        p.setBrush(QColor(pal["card2"]))
        p.drawRoundedRect(QRectF(left + 8, 18, card_w * 0.45, 7), 3, 3)
        p.setBrush(QColor(pal["accent"]))
        p.drawRoundedRect(QRectF(left + 8, 29, card_w * 0.28, 8), 4, 4)

        p.setBrush(QColor(pal["card"]))
        p.drawRoundedRect(QRectF(left, 50, card_w, 56), 8, 8)
        for i in range(3):
            p.setBrush(QColor(pal["line"]))
            p.drawRoundedRect(QRectF(left + 8, 60 + i * 13, card_w - 16, 6), 3, 3)
        p.end()


class ThemeCard(QFrame):
    clicked = Signal(str)

    def __init__(self, theme_key, title, parent=None):
        super().__init__(parent)
        self.theme_key = theme_key
        self._active = False
        self.setObjectName("themeCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)
        lay.addWidget(ThemePreview(theme_key))
        self.title = QLabel(title)
        lay.addWidget(self.title)
        self.desc = QLabel(THEME_DESCRIPTIONS.get(theme_key, ""))
        self.desc.setWordWrap(True)
        lay.addWidget(self.desc)
        self.badge = QLabel("")
        self.badge.setObjectName("placeholderBadge")
        self.badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.badge)
        self._restyle()

    def set_active(self, active):
        self._active = bool(active)
        self._restyle()

    def _restyle(self):
        pal = palette(self.theme_key, {})
        border = pal["accent"] if self._active else pal["line"]
        width = 2 if self._active else 1
        is_light = self.theme_key == "light"
        title_color = "#111827" if is_light else pal["text"]
        desc_color = "#4B5563" if is_light else pal["muted"]
        self.setStyleSheet(
            f"#themeCard{{background:{pal['card']};border:{width}px solid {border};"
            f"border-radius:14px;}}"
            f"#themeCard QLabel{{background:transparent;border:none;}}")
        self.title.setStyleSheet(
            f"font-size:14px;font-weight:600;color:{title_color};"
            "background:transparent;border:none;")
        self.desc.setStyleSheet(
            f"font-size:11px;color:{desc_color};background:transparent;border:none;")
        if self._active:
            self.badge.setText("✓  Активна")
            self.badge.setStyleSheet(
                f"color:{pal['accent']};background:{pal['accent_soft']};"
                "font-size:11px;font-weight:600;padding:4px 10px;border:none;"
                "border-radius:10px;")
        else:
            self.badge.setText("Нажми, чтобы применить")
            self.badge.setStyleSheet(
                f"color:{pal['muted']};background:transparent;"
                "font-size:11px;font-weight:600;padding:4px 10px;border:none;")

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.theme_key)
        super().mousePressEvent(event)


def _card(title, subtitle=""):
    card = QFrame()
    card.setObjectName("card")
    lay = QVBoxLayout(card)
    lay.setContentsMargins(18, 16, 18, 16)
    lay.setSpacing(10)
    cap = QLabel(title)
    cap.setObjectName("accentCap")
    lay.addWidget(cap)
    if subtitle:
        sub = QLabel(subtitle)
        sub.setObjectName("muted")
        sub.setWordWrap(True)
        lay.addWidget(sub)
    return card, lay


class ColorTile(QFrame):
    """Плашка настраиваемого цвета: образец, название и HEX; клик открывает выбор цвета."""

    clicked = Signal(str)

    def __init__(self, key, title, parent=None):
        super().__init__(parent)
        self.key = key
        self._title = title
        self._color = "#000000"
        self._pal = palette("majestic")
        self._modified = False
        self._hover = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(56)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setToolTip(f"{title}: нажми, чтобы выбрать цвет")

    def set_state(self, color, pal, modified=False):
        self._color = color
        self._pal = pal
        self._modified = bool(modified)
        self.update()

    def enterEvent(self, event):
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.key)
        super().mousePressEvent(event)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pal = self._pal
        w, h = self.width(), self.height()
        p.setPen(QPen(QColor(pal["accent"] if self._hover else pal["line"]), 1))
        p.setBrush(QColor(pal["card2"]))
        p.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), 10, 10)

        p.setPen(QPen(QColor(pal["line"]), 1))
        p.setBrush(QColor(self._color))
        p.drawRoundedRect(QRectF(11, (h - 30) / 2, 30, 30), 8, 8)

        font = QFont(self.font())
        font.setPixelSize(12)
        font.setWeight(QFont.Weight.DemiBold)
        p.setFont(font)
        p.setPen(QColor(pal["text"]))
        title_w = max(10, w - 64)
        title = QFontMetrics(font).elidedText(
            self._title, Qt.TextElideMode.ElideRight, title_w)
        p.drawText(QRectF(52, 8, title_w, 19),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, title)
        font.setPixelSize(10)
        font.setWeight(QFont.Weight.Normal)
        p.setFont(font)
        p.setPen(QColor(pal["muted"]))
        p.drawText(QRectF(52, 27, title_w, 17),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   self._color.upper())
        if self._modified:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(pal["accent"]))
            p.drawEllipse(QRectF(w - 16, 9, 7, 7))
        p.end()


class AppearancePage(QWidget):
    def __init__(self, storage, parent=None):
        super().__init__(parent)
        self.storage = storage
        self.on_theme_changed = None
        self.on_overlay_changed = None
        self._loading = False
        self._applying_theme = False
        self._active_theme = "majestic"
        self._overrides = {}
        self.theme_cards = {}
        self.color_tiles = {}
        self._adv_dialog = None
        self._adv_tiles = {}
        self._theme_unlock_timer = QTimer(self)
        self._theme_unlock_timer.setSingleShot(True)
        self._theme_unlock_timer.setInterval(700)
        self._theme_unlock_timer.timeout.connect(self._theme_apply_done)
        self._build()
        self.refresh()

    def _build(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 20, 24, 20)
        outer.setSpacing(10)
        titles = QVBoxLayout()
        titles.setSpacing(2)
        title = QLabel("Оформление")
        title.setObjectName("pageTitle")
        subtitle = QLabel("Тема интерфейса, прозрачность и режим поверх окон")
        subtitle.setObjectName("pageSubtitle")
        titles.addWidget(title)
        titles.addWidget(subtitle)
        outer.addLayout(titles)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        box = QVBoxLayout(content)
        box.setContentsMargins(0, 0, 8, 0)
        box.setSpacing(14)
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)

        theme_card, theme_lay = _card(
            "ТЕМА ОФОРМЛЕНИЯ",
            "Нажми на карточку — тема применится сразу ко всему приложению и запомнится.")
        self.theme_status = QLabel("")
        self.theme_status.setObjectName("accentCap")
        self.theme_status.hide()
        theme_lay.addWidget(self.theme_status)
        row = QHBoxLayout()
        row.setSpacing(12)
        for key, label in THEME_LABELS:
            card = ThemeCard(key, label)
            card.clicked.connect(self._select_theme)
            self.theme_cards[key] = card
            row.addWidget(card, 1)
        theme_lay.addLayout(row)
        box.addWidget(theme_card)

        colors_card, colors_lay = _card(
            "ЦВЕТА ИНТЕРФЕЙСА",
            "Нажми на плашку, чтобы поменять базовые цвета. Изменения применяются сразу "
            "и запоминаются для профиля; точка на плашке — цвет отличается от темы.")
        top = QHBoxLayout()
        top.addStretch(1)
        self.reset_colors_btn = QPushButton("Сбросить цвета")
        self.reset_colors_btn.clicked.connect(self._reset_colors)
        top.addWidget(self.reset_colors_btn)
        colors_lay.addLayout(top)
        grid = QGridLayout()
        grid.setSpacing(10)
        for i, (key, label) in enumerate(CUSTOM_BASE):
            tile = ColorTile(key, label)
            tile.clicked.connect(self._pick_color)
            self.color_tiles[key] = tile
            grid.addWidget(tile, i // 4, i % 4)
        for col in range(4):
            grid.setColumnStretch(col, 1)
        colors_lay.addLayout(grid)
        adv_row = QHBoxLayout()
        self.advanced_btn = QPushButton("Расширенная настройка цвета  →")
        self.advanced_btn.setObjectName("advancedColorsBtn")
        self.advanced_btn.clicked.connect(self._open_advanced)
        adv_row.addWidget(self.advanced_btn)
        adv_row.addStretch(1)
        colors_lay.addLayout(adv_row)
        box.addWidget(colors_card)

        overlay_card, overlay_lay = _card(
            "ПРОЗРАЧНОСТЬ И ПОВЕРХ ОКОН",
            "Настройки окна оверлея. Включение и позиция — в разделе «Настройки».")
        row1 = QHBoxLayout()
        lbl = QLabel("Прозрачность оверлея")
        lbl.setObjectName("muted")
        self.opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.opacity_slider.setRange(30, 100)
        self.opacity_slider.setFixedWidth(240)
        self.opacity_slider.valueChanged.connect(self._overlay_changed)
        self.opacity_label = QLabel("85%")
        self.opacity_label.setObjectName("muted")
        row1.addWidget(lbl)
        row1.addWidget(self.opacity_slider)
        row1.addWidget(self.opacity_label)
        row1.addStretch(1)
        overlay_lay.addLayout(row1)

        self.topmost_box = QCheckBox("Показывать оверлей поверх всех окон (режим поверх окон)")
        self.topmost_box.toggled.connect(self._overlay_changed)
        overlay_lay.addWidget(self.topmost_box)
        box.addWidget(overlay_card)
        box.addStretch(1)

    def refresh(self):
        if self.storage.kassa is None:
            return
        self._loading = True
        key = str(self.storage.get_setting("ui_theme", "majestic") or "majestic")
        if key not in PRESETS:
            key = "majestic"
        self._active_theme = key
        self._overrides = parse_custom_colors(
            self.storage.get_setting("ui_custom_colors", ""))
        for card_key, card in self.theme_cards.items():
            card.set_active(card_key == key)
        self._sync_color_tiles()
        try:
            opacity = int(self.storage.get_setting("overlay_opacity", "85"))
        except (ValueError, TypeError):
            opacity = 85
        self.opacity_slider.setValue(max(30, min(100, opacity)))
        self.opacity_label.setText(f"{self.opacity_slider.value()}%")
        self.topmost_box.setChecked(
            str(self.storage.get_setting("overlay_topmost", "1")) == "1")
        self._loading = False

    def _select_theme(self, key):
        if (self._loading or self._applying_theme
                or self.storage.kassa is None or key not in PRESETS):
            return
        if key == self._active_theme:
            bar = getattr(self, "theme_status", None)
            if bar is not None:
                label = dict(THEME_LABELS).get(key, key)
                bar.setText(f"✓ Тема «{label}» уже активна")
                bar.show()
            return
        self._applying_theme = True
        self._active_theme = key
        self.theme_status.setText("Применяем тему, подождите…")
        self.theme_status.show()
        for card_key, card in self.theme_cards.items():
            card.set_active(card_key == key)
            card.setEnabled(False)
        # даём интерфейсу перерисовать индикатор до тяжёлого применения QSS
        QTimer.singleShot(30, lambda k=key: self._apply_theme_now(k))

    def _apply_theme_now(self, key):
        try:
            if self.storage.kassa is not None:
                self.storage.set_setting("ui_theme", key)
                # пресет задаёт полную палитру — свои цвета сбрасываем
                self._overrides = {}
                set_custom_colors({})
                self.storage.set_setting("ui_custom_colors", "{}")
            for card_key, card in self.theme_cards.items():
                card.set_active(card_key == key)
            if callable(self.on_theme_changed):
                self.on_theme_changed(key)
        finally:
            self._theme_unlock_timer.start()

    def _theme_apply_done(self):
        self._applying_theme = False
        for card in self.theme_cards.values():
            card.setEnabled(True)
        self.theme_status.setText("✓ Тема применена")

    # --- свои цвета ---
    def _sync_color_tiles(self):
        pal = palette(self._active_theme)
        pure = palette(self._active_theme, {})
        tiles = list(self.color_tiles.items()) + list(self._adv_tiles.items())
        for key, tile in tiles:
            tile.set_state(
                self._overrides.get(key, pure.get(key, "#000000")),
                pal, key in self._overrides)

    def _pick_color(self, key):
        if (self._loading or self._applying_theme or self.storage.kassa is None
                or key not in dict(CUSTOM_BASE + CUSTOM_EXTRA)):
            return
        pure = palette(self._active_theme, {})
        current = self._overrides.get(key, pure.get(key, "#000000"))
        color = QColorDialog.getColor(QColor(current), self, "Выберите цвет")
        if not color.isValid():
            return
        chosen = color.name().upper()
        if chosen == str(pure.get(key, "")).upper():
            self._overrides.pop(key, None)
        else:
            self._overrides[key] = chosen
        self._apply_colors()

    def _apply_colors(self):
        if self.storage.kassa is None:
            return
        set_custom_colors(self._overrides)
        self.storage.set_setting(
            "ui_custom_colors",
            json.dumps(self._overrides, ensure_ascii=False, sort_keys=True))
        self._sync_color_tiles()
        if callable(self.on_theme_changed):
            self.on_theme_changed(self._active_theme)

    def _reset_colors(self, *_):
        if (self._loading or self._applying_theme or self.storage.kassa is None
                or not self._overrides):
            return
        self._overrides = {}
        self._apply_colors()

    def _open_advanced(self, *_):
        if self._adv_dialog is not None and self._adv_dialog.isVisible():
            self._adv_dialog.raise_()
            self._adv_dialog.activateWindow()
            return
        dlg = QDialog(self)
        dlg.setWindowTitle("Расширенная настройка цвета")
        dlg.setModal(True)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(22, 18, 22, 18)
        lay.setSpacing(12)
        title = QLabel("Расширенная настройка цвета")
        title.setObjectName("pageTitle")
        sub = QLabel(
            "Тонкие цвета: наведение, выделение, таблицы, статусы и прокрутка. "
            "Нажми на плашку — цвет применится сразу ко всему приложению.")
        sub.setObjectName("muted")
        sub.setWordWrap(True)
        lay.addWidget(title)
        lay.addWidget(sub)

        scroll = QScrollArea(dlg)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        grid = QGridLayout(content)
        grid.setContentsMargins(0, 0, 8, 0)
        grid.setSpacing(10)
        self._adv_tiles = {}
        for i, (key, label) in enumerate(CUSTOM_EXTRA):
            tile = ColorTile(key, label)
            tile.clicked.connect(self._pick_color)
            self._adv_tiles[key] = tile
            grid.addWidget(tile, i // 3, i % 3)
        for col in range(3):
            grid.setColumnStretch(col, 1)
        grid.setRowStretch(grid.rowCount(), 1)
        scroll.setWidget(content)
        lay.addWidget(scroll, 1)

        bottom = QHBoxLayout()
        reset = QPushButton("Сбросить все цвета")
        reset.clicked.connect(self._reset_colors)
        done = QPushButton("Готово")
        done.setObjectName("primary")
        done.clicked.connect(lambda: dlg.accept())
        bottom.addWidget(reset)
        bottom.addStretch(1)
        bottom.addWidget(done)
        lay.addLayout(bottom)

        self._adv_dialog = dlg
        dlg.finished.connect(self._advanced_closed)
        self._sync_color_tiles()
        dlg.resize(760, 600)
        dlg.show()

    def _advanced_closed(self, *_):
        self._adv_dialog = None
        self._adv_tiles = {}

    def _overlay_changed(self, *_):
        if self._loading or self.storage.kassa is None:
            return
        self.storage.set_setting("overlay_opacity", str(self.opacity_slider.value()))
        self.storage.set_setting(
            "overlay_topmost", "1" if self.topmost_box.isChecked() else "0")
        self.opacity_label.setText(f"{self.opacity_slider.value()}%")
        if callable(self.on_overlay_changed):
            self.on_overlay_changed()
