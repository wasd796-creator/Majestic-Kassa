"""Стартовая заставка Majestic Helper на время загрузки приложения."""
from __future__ import annotations

import sys
import time
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QColor, QGuiApplication, QLinearGradient, QPainter, QPainterPath, QPen,
    QPixmap, QRadialGradient,
)
from PySide6.QtWidgets import (
    QApplication, QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget,
)

ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))

_QSS = """
QLabel{color:#F4F4F5;background:transparent;}
QLabel#splashTitle{font-size:19px;font-weight:700;color:#FFFFFF;}
QLabel#splashSub{font-size:11px;color:#8F95A8;}
QLabel#splashStatus{font-size:11px;color:#B4B9C8;}
QLabel#splashPct{font-size:11px;font-weight:700;color:#FB7185;}
QLabel#splashVer{font-size:9px;font-weight:600;color:#5B6072;}
"""


def _logo_pixmap(size=56, radius=15):
    """Иконка приложения (icon.png/icon.ico), обрезанная по центру со скруглением."""
    src = QPixmap()
    for name in ("icon.png", "icon.ico"):
        path = ROOT / name
        if path.exists() and src.load(str(path)) and not src.isNull():
            break
    out = QPixmap(size, size)
    out.fill(Qt.GlobalColor.transparent)
    painter = QPainter(out)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    rect = QRectF(0, 0, size, size)
    clip = QPainterPath()
    clip.addRoundedRect(rect, radius, radius)
    if src.isNull():
        grad = QLinearGradient(0, 0, size, size)
        grad.setColorAt(0, QColor("#F43F5E"))
        grad.setColorAt(1, QColor("#BE123C"))
        painter.fillPath(clip, grad)
        painter.setPen(QColor("#FFFFFF"))
        font = painter.font()
        font.setPixelSize(int(size * 0.5))
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "M")
    else:
        scaled = src.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                            Qt.TransformationMode.SmoothTransformation)
        x = max(0, (scaled.width() - size) // 2)
        y = max(0, (scaled.height() - size) // 2)
        painter.setClipPath(clip)
        painter.drawPixmap(0, 0, scaled.copy(x, y, size, size))
        painter.setClipping(False)
        painter.setPen(QPen(QColor(255, 255, 255, 44), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), radius - 0.5,
                                radius - 0.5)
    painter.end()
    return out


class _Card(QFrame):
    """Фон заставки: тёмный градиент, мягкое свечение и тонкая рамка."""

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = self.width(), self.height()
        rect = QRectF(0.5, 0.5, w - 1, h - 1)
        path = QPainterPath()
        path.addRoundedRect(rect, 20, 20)
        bg = QLinearGradient(0, 0, w, h)
        bg.setColorAt(0.0, QColor("#181B26"))
        bg.setColorAt(1.0, QColor("#0A0B10"))
        p.fillPath(path, bg)

        p.save()
        p.setClipPath(path)
        glow = QRadialGradient(QPointF(w * 0.88, h * 0.02), w * 0.65)
        glow.setColorAt(0.0, QColor(225, 29, 72, 78))
        glow.setColorAt(1.0, QColor(225, 29, 72, 0))
        p.fillRect(self.rect(), glow)
        glow2 = QRadialGradient(QPointF(w * 0.05, h * 1.0), w * 0.55)
        glow2.setColorAt(0.0, QColor(244, 63, 94, 26))
        glow2.setColorAt(1.0, QColor(244, 63, 94, 0))
        p.fillRect(self.rect(), glow2)
        p.restore()

        p.setPen(QPen(QColor(255, 255, 255, 30), 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        p.end()


class _ProgressBar(QWidget):
    """Заполняющаяся полоса прогресса со скруглёнными краями и бликом на конце."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(6)
        self._value = 0.0

    def set_value(self, value):
        self._value = max(0.0, min(100.0, float(value)))
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = self.width(), self.height()
        r = h / 2.0
        track = QPainterPath()
        track.addRoundedRect(QRectF(0, 0, w, h), r, r)
        p.fillPath(track, QColor(255, 255, 255, 20))
        fill_w = w * self._value / 100.0
        if fill_w > 0.5:
            fill = QPainterPath()
            fill.addRoundedRect(QRectF(0, 0, max(fill_w, h), h), r, r)
            grad = QLinearGradient(0, 0, w, 0)
            grad.setColorAt(0.0, QColor("#E11D48"))
            grad.setColorAt(0.6, QColor("#F43F5E"))
            grad.setColorAt(1.0, QColor("#FDA4AF"))
            p.fillPath(fill, grad)
            tip_x = min(max(fill_w - r, r), w - r)
            tip = QRadialGradient(QPointF(tip_x, h / 2.0), r * 2.6)
            tip.setColorAt(0.0, QColor(255, 255, 255, 170))
            tip.setColorAt(1.0, QColor(255, 255, 255, 0))
            p.fillRect(QRectF(tip_x - r * 2.6, 0, r * 5.2, h), tip)
        p.end()


class SplashScreen(QWidget):
    def __init__(self):
        super().__init__(None)
        self.setWindowTitle("Majestic Helper")
        # Намеренно без WindowStaysOnTopHint: при переключении на другие окна
        # заставка уходит на задний план, а не висит поверх всего.
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(390, 228)
        self._started = 0.0
        self._value = 4.0
        self._from = 4.0
        self._to = 6.0
        self._anim_t0 = time.monotonic()
        self._anim_dur = 0.15

        card = _Card(self)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(card)

        box = QVBoxLayout(card)
        box.setContentsMargins(28, 22, 28, 16)
        box.setSpacing(0)

        logo = QLabel()
        logo.setFixedSize(56, 56)
        logo.setPixmap(_logo_pixmap(56, 15))
        box.addWidget(logo, 0, Qt.AlignmentFlag.AlignHCenter)
        box.addSpacing(11)
        self.setStyleSheet(_QSS)

        name = QLabel("Majestic Helper")
        name.setObjectName("splashTitle")
        name.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        box.addWidget(name)
        box.addSpacing(2)
        sub = QLabel("Majestic RP · личная бухгалтерия")
        sub.setObjectName("splashSub")
        sub.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        box.addWidget(sub)
        box.addSpacing(18)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.status = QLabel("Загрузка…")
        self.status.setObjectName("splashStatus")
        self.pct = QLabel("4%")
        self.pct.setObjectName("splashPct")
        row.addWidget(self.status, 1)
        row.addWidget(self.pct)
        box.addLayout(row)
        box.addSpacing(8)
        self._bar = _ProgressBar()
        self._bar.set_value(self._value)
        box.addWidget(self._bar)
        box.addStretch(1)
        ver = QLabel("Majestic Helper · v5.1.0")
        ver.setObjectName("splashVer")
        ver.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        box.addWidget(ver)

        self._anim = QTimer(self)
        self._anim.setInterval(16)
        self._anim.timeout.connect(self._render)

    def _now_value(self):
        t = (time.monotonic() - self._anim_t0) / self._anim_dur
        if t >= 1.0:
            return self._to
        if t <= 0.0:
            return self._from
        eased = 1.0 - (1.0 - t) ** 3
        return self._from + (self._to - self._from) * eased

    def _render(self):
        self._value = self._now_value()
        self._bar.set_value(self._value)
        self.pct.setText(f"{int(round(self._value))}%")

    def _retarget(self, percent):
        self._from = self._now_value()
        self._to = max(self._from, min(100.0, float(percent)))
        delta = self._to - self._from
        self._anim_t0 = time.monotonic()
        self._anim_dur = max(0.14, min(0.4, 0.12 + delta * 0.01))

    def pump(self, seconds):
        deadline = time.monotonic() + max(0.0, seconds)
        while time.monotonic() < deadline:
            QApplication.processEvents()
            time.sleep(0.008)

    def start(self):
        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            geo = screen.availableGeometry()
            self.move(geo.center().x() - self.width() // 2,
                      geo.center().y() - self.height() // 2)
        self._started = time.monotonic()
        self.show()
        self._anim.start()
        QApplication.processEvents()

    def step(self, text, percent=None):
        self.status.setText(text)
        if percent is not None:
            self._retarget(percent)
        self._render()
        QApplication.processEvents()

    def hold(self, min_seconds=0.8):
        """Не даём заставке мелькнуть одним кадром, если загрузка очень быстрая."""
        remaining = min_seconds - (time.monotonic() - self._started)
        self.pump(remaining)

    def finish(self):
        self.step("Готово", 100)
        self.pump(0.3)
        self._anim.stop()
        self._value = 100.0
        self._bar.set_value(100.0)
        self.pct.setText("100%")
        QApplication.processEvents()
        t0 = time.monotonic()
        while True:
            t = (time.monotonic() - t0) / 0.15
            if t >= 1.0:
                break
            self.setWindowOpacity(max(0.0, 1.0 - t))
            QApplication.processEvents()
            time.sleep(0.008)
        self.close()

    def hideEvent(self, event):
        self._anim.stop()
        super().hideEvent(event)
