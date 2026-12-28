"""Плавающий оверлей с балансом (аналог tk-оверлея старой версии)."""
from __future__ import annotations

import ctypes

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout, QWidget

GREEN = "#22C55E"
RED = "#F43F5E"

POSITIONS = {
    "Верхний правый": (2, 2), "Верхний слева": (0, 2),
    "Нижний правый": (2, 0), "Нижний слева": (0, 0),
}
OVERLAY_DEFAULT_POS = "Верхний слева"
_OLD_POSITIONS = {
    "Верхний светлый": "Верхний слева", "Правый светлый": "Верхний правый",
    "Верхний синий": "Верхний слева", "Правый синий": "Верхний правый",
    "Верхний тёмный": "Верхний слева",
    "Нижний тёмный": "Нижний слева", "Тёмный": "Нижний слева",
    "Правый тёмный": "Нижний правый", "Нижний левый": "Нижний слева",
    "Свой угол": "Нижний слева",
}


def normalize_position(name):
    if name in POSITIONS:
        return name
    return _OLD_POSITIONS.get(name, OVERLAY_DEFAULT_POS)


def fmt(n):
    return f"{int(n):,}".replace(",", " ")


class OverlayWindow(QWidget):
    def __init__(self, storage, parent=None):
        super().__init__(parent)
        self.storage = storage
        self.enabled = False
        self.only_game = True
        self.drag_enabled = False
        self._drag_offset = None
        self.setWindowTitle("Majestic Helper — оверлей")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.WindowStaysOnTopHint |
            Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setFixedWidth(230)

        card = QFrame(self)
        card.setObjectName("overlayCard")
        card.setStyleSheet(
            "QFrame#overlayCard{background:rgba(17,19,25,230);"
            "border:1px solid #262934;border-radius:10px;}"
            "QLabel{color:#F4F4F5;} QLabel#ovMuted{color:#A1A5B4;font-size:11px;}")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(card)
        box = QVBoxLayout(card)
        box.setContentsMargins(12, 10, 12, 10)
        box.setSpacing(2)
        self.title = QLabel("Majestic Helper")
        self.title.setStyleSheet("font-weight:600;")
        box.addWidget(self.title)
        self.cash_lbl = QLabel("Наличные: 0 $")
        self.bank_lbl = QLabel("Банк: 0 $")
        self.total_lbl = QLabel("Капитал: 0 $")
        self.today_lbl = QLabel("За день: 0 $")
        for lbl in (self.cash_lbl, self.bank_lbl, self.total_lbl, self.today_lbl):
            box.addWidget(lbl)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(2000)

    def apply_settings(self):
        k = self.storage
        self.enabled = str(k.get_setting("overlay_on", "0")) == "1"
        self.only_game = str(k.get_setting("overlay_only_game", "1")) == "1"
        self.drag_enabled = str(k.get_setting("overlay_drag_enabled", "0")) == "1"
        try:
            opacity = max(20, min(100, int(k.get_setting("overlay_opacity", "85"))))
        except (ValueError, TypeError):
            opacity = 85
        self.setWindowOpacity(opacity / 100.0)
        topmost = str(k.get_setting("overlay_topmost", "1")) == "1"
        flags = self.windowFlags()
        has_top = bool(flags & Qt.WindowType.WindowStaysOnTopHint)
        if has_top != topmost:
            self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, topmost)
            if self.isVisible():
                self.show()
        self._place(normalize_position(k.get_setting("overlay_pos", OVERLAY_DEFAULT_POS)))
        self._apply_click_through()
        self.refresh()

    def _place(self, position):
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        geo = screen.availableGeometry()
        hints = self.sizeHint()
        w, h = max(230, hints.width()), max(90, hints.height())
        self.resize(w, h)
        col, row = POSITIONS.get(position, (0, 2))
        if col == 2:
            x = geo.right() - w - 12
        else:
            x = geo.left() + 12
        if row == 2:
            y = geo.top() + 12
        else:
            y = geo.bottom() - h - 12
        custom_x = self.storage.get_setting("overlay_x", "")
        custom_y = self.storage.get_setting("overlay_y", "")
        if position == "Свой угол" and custom_x and custom_y:
            try:
                x, y = int(custom_x), int(custom_y)
            except ValueError:
                pass
        self.move(x, y)

    def _apply_click_through(self):
        """Прозрачность для кликов, когда перетаскивание выключено."""
        if not self.enabled:
            return
        try:
            hwnd = int(self.winId())
            user32 = ctypes.windll.user32
            get_long = getattr(user32, "GetWindowLongPtrW", user32.GetWindowLongW)
            set_long = getattr(user32, "SetWindowLongPtrW", user32.SetWindowLongW)
            ex = get_long(hwnd, -20)
            if self.drag_enabled:
                ex &= ~0x20
                ex &= ~0x80000
            else:
                ex = (ex | 0x20) & ~0x80000
            set_long(hwnd, -20, ex)
        except Exception:
            pass

    def refresh(self):
        if not self.enabled:
            if self.isVisible():
                self.hide()
            return
        if self.only_game and not self.storage.bk.game_running():
            if self.isVisible():
                self.hide()
            return
        if not self.isVisible():
            self.show()
        if self.storage.kassa is None:
            return
        s = self.storage
        cash = s.balance("cash")
        bank = s.balance("bank")
        assets = s.assets_total()
        inc, exp, _ = s.today_stats()
        net = inc - exp
        self.cash_lbl.setText(f"Наличные: {fmt(cash)} $")
        self.bank_lbl.setText(f"Банк: {fmt(bank)} $")
        self.total_lbl.setText(f"Капитал: {fmt(cash + bank + assets)} $")
        self.today_lbl.setText(
            f"<span style='color:{GREEN if net >= 0 else RED};'>За день: "
            f"{'+' if net >= 0 else '−'}{fmt(abs(net))} $</span>")

    def set_enabled(self, on):
        self.enabled = bool(on)
        self.storage.set_setting("overlay_on", "1" if on else "0")
        if self.enabled:
            self.apply_settings()
        else:
            self.hide()

    # --- перетаскивание (только если включено в настройках) ---
    def mousePressEvent(self, event):
        if self.drag_enabled and event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.drag_enabled and self._drag_offset is not None:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self.drag_enabled and self._drag_offset is not None:
            self._drag_offset = None
            pos = self.pos()
            self.storage.set_setting("overlay_x", str(pos.x()))
            self.storage.set_setting("overlay_y", str(pos.y()))
            event.accept()
            return
        super().mouseReleaseEvent(event)
