"""Страница «Мониторинг»: онлайн сегодня, календарь за год, день и сессии."""
from __future__ import annotations

import calendar
from datetime import date, datetime, time as dtime, timedelta

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QButtonGroup, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton,
    QScrollArea, QToolTip, QVBoxLayout, QWidget,
)

from ...core.theme import palette
from ..icons import icon

GREEN = "#10B981"
MONTHS = ["Янв", "Фев", "Мар", "Апр", "Май", "Июн",
          "Июл", "Авг", "Сен", "Окт", "Ноя", "Дек"]
WEEKDAYS = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]


def fmt_duration(seconds):
    minutes = int(round(max(0.0, float(seconds or 0)) / 60.0))
    if minutes <= 0:
        return "0 мин"
    hours, mins = divmod(minutes, 60)
    if hours:
        return f"{hours} ч {mins:02d} мин"
    return f"{mins} мин"


def fmt_badge(seconds):
    minutes = int(round(max(0.0, float(seconds or 0)) / 60.0))
    if minutes <= 0:
        return ""
    if minutes >= 60:
        return f"{minutes // 60}ч{minutes % 60:02d}"
    return f"{minutes}м"


class CalendarWidget(QWidget):
    dayClicked = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.year = date.today().year
        self.month = date.today().month
        self.totals = {}
        self.selected = date.today()
        self.today = date.today()
        self.pal = palette("majestic")
        self.setMinimumHeight(350)
        self.setSizePolicy(self.sizePolicy().horizontalPolicy(),
                           self.sizePolicy().verticalPolicy())
        self.setMouseTracking(True)
        self._cells = []

    def set_palette(self, pal):
        self.pal = pal
        self.update()

    def set_data(self, year, month, totals, selected, today):
        self.year, self.month = year, month
        self.totals = totals or {}
        self.selected = selected
        self.today = today
        self._cells = []
        self.update()

    def _layout_cells(self):
        rows = calendar.Calendar(firstweekday=0).monthdayscalendar(self.year, self.month)
        top = 28
        cell_w = max(1.0, self.width() / 7.0)
        cell_h = max(38.0, (self.height() - top) / max(1, len(rows)))
        cells = []
        for r, week in enumerate(rows):
            for c, daynum in enumerate(week):
                rect = QRectF(c * cell_w + 3, top + r * cell_h + 3,
                              cell_w - 6, cell_h - 6)
                cells.append((daynum, rect))
        return cells

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pal = self.pal
        cell_w = max(1.0, self.width() / 7.0)
        f = QFont(self.font())
        f.setPointSizeF(8.5)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QPen(QColor(pal["muted"])))
        for c, name in enumerate(WEEKDAYS):
            p.drawText(QRectF(c * cell_w, 2, cell_w, 24),
                       Qt.AlignmentFlag.AlignCenter, name)

        cells = self._layout_cells()
        self._cells = cells
        for daynum, rect in cells:
            if not daynum:
                continue
            day = date(self.year, self.month, daynum)
            secs = float(self.totals.get(day, 0.0) or 0.0)
            fill = QColor(pal["card2"])
            if secs > 0:
                fill = QColor(pal["green"])
                fill.setAlpha(34)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(fill)
            p.drawRoundedRect(rect, 9, 9)
            border = None
            if day == self.selected:
                border = QColor(pal["accent"])
            elif day == self.today:
                border = QColor(pal["green"])
            if border is not None:
                pen = QPen(border, 1.6)
                p.setPen(pen)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRoundedRect(rect.adjusted(0.8, 0.8, -0.8, -0.8), 9, 9)
            fnum = QFont(self.font())
            fnum.setPointSizeF(9.5)
            fnum.setBold(day == self.today or day == self.selected)
            p.setFont(fnum)
            p.setPen(QPen(QColor(pal["text"])))
            p.drawText(rect.adjusted(8, 4, -4, -4),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
                       str(daynum))
            badge = fmt_badge(secs)
            if badge:
                fb = QFont(self.font())
                fb.setPointSizeF(7.5)
                fb.setBold(True)
                p.setFont(fb)
                fm = p.fontMetrics()
                bw = fm.horizontalAdvance(badge) + 10
                bh = 17.0
                br = QRectF(rect.right() - bw - 4, rect.bottom() - bh - 4, bw, bh)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(pal["green"]))
                p.drawRoundedRect(br, 6, 6)
                p.setPen(QPen(QColor("#FFFFFF")))
                p.drawText(br, Qt.AlignmentFlag.AlignCenter, badge)
        p.end()

    def _day_at(self, pos):
        x, y = pos.x(), pos.y()
        for daynum, rect in self._cells:
            if daynum and rect.contains(QPointF(x, y)):
                return date(self.year, self.month, daynum)
        return None

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            day = self._day_at(event.position())
            if day is not None:
                self.selected = day
                self.update()
                self.dayClicked.emit(day)
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        day = self._day_at(event.position())
        if day is not None:
            secs = float(self.totals.get(day, 0.0) or 0.0)
            QToolTip.showText(event.globalPosition().toPoint(),
                              f"{day:%d.%m.%Y} · {fmt_duration(secs)}", self)
        else:
            QToolTip.hideText()
        super().mouseMoveEvent(event)


class HourlyChart(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.day = date.today()
        self.spans = []
        self.pal = palette("majestic")
        self._hover = None
        self._geom = None
        self.setMinimumHeight(210)
        self.setMouseTracking(True)

    def set_data(self, day, spans, pal):
        self.day = day
        self.spans = list(spans or [])
        self.pal = pal
        self._hover = None
        self.update()

    def _hour_seconds(self, hour):
        base = datetime.combine(self.day, dtime(hour=hour))
        total = 0.0
        for a, b in self.spans:
            lo = max(a, base)
            hi = min(b, base + timedelta(hours=1))
            if hi > lo:
                total += (hi - lo).total_seconds()
        return total

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pal = self.pal
        w, h = self.width(), self.height()
        pad_l, pad_r, top, bottom = 34.0, 10.0, 12.0, 26.0
        base = h - bottom
        bar_h = max(40.0, base - top)
        cw = max(1.0, (w - pad_l - pad_r) / 24.0)
        gap = max(2.0, min(5.0, cw * 0.24))
        self._geom = (pad_l, cw, top, base, bar_h)
        f = QFont(self.font())
        f.setPointSizeF(7.5)
        p.setFont(f)
        for frac, label in ((1.0, "60"), (0.5, "30"), (0.0, "0")):
            y = base - bar_h * frac
            pen = QPen(QColor(pal["line"]), 1, Qt.PenStyle.DashLine)
            p.setPen(pen)
            p.drawLine(QPointF(pad_l, y), QPointF(w - pad_r, y))
            p.setPen(QPen(QColor(pal["dim"])))
            p.drawText(QRectF(0, y - 9, pad_l - 6, 18),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, label)
        for hour in range(24):
            x0 = pad_l + hour * cw + gap / 2
            x1 = pad_l + (hour + 1) * cw - gap / 2
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(pal["card2"]))
            p.drawRoundedRect(QRectF(x0, base - bar_h, max(1.0, x1 - x0), bar_h), 3, 3)
            secs = self._hour_seconds(hour)
            frac = min(1.0, secs / 3600.0)
            if frac > 0:
                bh = max(4.0, bar_h * frac)
                color = QColor(pal["green"])
                if self._hover == hour:
                    color = color.lighter(120)
                p.setBrush(color)
                p.drawRoundedRect(QRectF(x0, base - bh, max(1.0, x1 - x0), bh), 3, 3)
            p.setPen(QPen(QColor(pal["dim"])))
            p.drawText(QRectF(pad_l + hour * cw, base + 4, cw, 18),
                       Qt.AlignmentFlag.AlignCenter, f"{hour:02d}")
        p.end()

    def mouseMoveEvent(self, event):
        if not self._geom:
            return
        pad_l, cw, _top, _base, _bar_h = self._geom
        x = event.position().x()
        hour = int((x - pad_l) // cw) if x >= pad_l else -1
        if not 0 <= hour < 24:
            QToolTip.hideText()
            if self._hover is not None:
                self._hover = None
                self.update()
            return
        if hour != self._hover:
            self._hover = hour
            self.update()
        secs = self._hour_seconds(hour)
        QToolTip.showText(
            event.globalPosition().toPoint(),
            f"{hour:02d}:00–{hour + 1:02d}:00 · {fmt_duration(secs)}", self)
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        self._hover = None
        QToolTip.hideText()
        self.update()
        super().leaveEvent(event)


class OnlinePage(QWidget):
    def __init__(self, storage, parent=None):
        super().__init__(parent)
        self.storage = storage
        today = date.today()
        self.selected_day = today
        self.year = today.year
        self.month = today.month
        self._month_totals = {}
        self._build()
        self.timer = QTimer(self)
        self.timer.timeout.connect(lambda: self.refresh(from_timer=True))
        self.timer.start(3000)
        self.refresh()

    def _pal(self):
        try:
            key = str(self.storage.get_setting("ui_theme", "majestic") or "majestic")
        except Exception:
            key = "majestic"
        return palette(key)

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(12)
        titles = QVBoxLayout()
        titles.setSpacing(2)
        title = QLabel("Мониторинг")
        title.setObjectName("pageTitle")
        subtitle = QLabel("Время в игре считается по запущенному GTA5.exe (без чтения памяти)")
        subtitle.setObjectName("pageSubtitle")
        titles.addWidget(title)
        titles.addWidget(subtitle)
        root.addLayout(titles)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        box = QVBoxLayout(content)
        box.setContentsMargins(0, 0, 8, 0)
        box.setSpacing(14)
        scroll.setWidget(content)
        root.addWidget(scroll, 1)

        # --- верхняя карточка: онлайн сегодня ---
        top = QFrame()
        top.setObjectName("card")
        tl = QVBoxLayout(top)
        tl.setContentsMargins(20, 16, 20, 16)
        tl.setSpacing(8)
        r1 = QHBoxLayout()
        left = QVBoxLayout()
        left.setSpacing(2)
        cap = QLabel("ОНЛАЙН СЕГОДНЯ")
        cap.setObjectName("kpiLabel")
        self.today_value = QLabel("0 мин")
        self.today_value.setStyleSheet("font-size:38px;font-weight:700;")
        left.addWidget(cap)
        left.addWidget(self.today_value)
        r1.addLayout(left)
        r1.addStretch(1)
        self.live_label = QLabel("○ не в игре")
        self.live_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
        self.live_label.setStyleSheet("font-size:13px;font-weight:600;")
        r1.addWidget(self.live_label)
        tl.addLayout(r1)
        r2 = QHBoxLayout()
        self.today_line = QLabel("Онлайн за сегодня: 0 мин")
        self.today_line.setObjectName("muted")
        self.hour_line = QLabel("Онлайн за час: 0 / 60 мин")
        self.hour_line.setObjectName("muted")
        r2.addWidget(self.today_line)
        r2.addStretch(1)
        r2.addWidget(self.hour_line)
        tl.addLayout(r2)
        box.addWidget(top)

        # --- средняя карточка: календарь за год ---
        mid = QFrame()
        mid.setObjectName("card")
        ml = QVBoxLayout(mid)
        ml.setContentsMargins(20, 16, 20, 16)
        ml.setSpacing(10)
        mh = QHBoxLayout()
        mcap = QLabel("ОНЛАЙН ЗА ГОД")
        mcap.setObjectName("kpiLabel")
        mh.addWidget(mcap)
        mh.addStretch(1)
        self.month_total = QLabel("")
        self.month_total.setObjectName("muted")
        mh.addWidget(self.month_total)
        mh.addSpacing(12)
        self.prev_year_btn = QPushButton()
        self.prev_year_btn.setObjectName("iconButton")
        self.prev_year_btn.setIconSize(QSize(14, 14))
        self.prev_year_btn.setFixedSize(28, 28)
        self.prev_year_btn.setToolTip("Предыдущий год")
        self.prev_year_btn.clicked.connect(lambda: self._shift_year(-1))
        self.year_label = QLabel(str(self.year))
        self.year_label.setStyleSheet("font-size:15px;font-weight:600;")
        self.year_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.year_label.setFixedWidth(52)
        self.next_year_btn = QPushButton()
        self.next_year_btn.setObjectName("iconButton")
        self.next_year_btn.setIconSize(QSize(14, 14))
        self.next_year_btn.setFixedSize(28, 28)
        self.next_year_btn.setToolTip("Следующий год")
        self.next_year_btn.clicked.connect(lambda: self._shift_year(1))
        mh.addWidget(self.prev_year_btn)
        mh.addWidget(self.year_label)
        mh.addWidget(self.next_year_btn)
        ml.addLayout(mh)

        months_row = QHBoxLayout()
        months_row.setSpacing(4)
        self.month_group = QButtonGroup(self)
        self.month_group.setExclusive(True)
        self.month_buttons = []
        for i, name in enumerate(MONTHS):
            btn = QPushButton(name)
            btn.setObjectName("segButton")
            btn.setCheckable(True)
            btn.setFixedHeight(28)
            btn.setSizePolicy(btn.sizePolicy().horizontalPolicy(), btn.sizePolicy().verticalPolicy())
            btn.clicked.connect(lambda _=False, m=i + 1: self._set_month(m))
            self.month_group.addButton(btn, i)
            self.month_buttons.append(btn)
            months_row.addWidget(btn)
        ml.addLayout(months_row)

        self.calendar = CalendarWidget()
        self.calendar.dayClicked.connect(self._on_day_clicked)
        ml.addWidget(self.calendar)
        box.addWidget(mid)

        # --- нижняя карточка: выбранный день ---
        bottom = QFrame()
        bottom.setObjectName("card")
        bl = QVBoxLayout(bottom)
        bl.setContentsMargins(20, 16, 20, 16)
        bl.setSpacing(10)
        dh = QHBoxLayout()
        self.day_title = QLabel("")
        self.day_title.setStyleSheet("font-size:15px;font-weight:600;")
        self.day_total = QLabel("")
        self.day_total.setStyleSheet(f"font-size:13px;font-weight:600;color:{GREEN};")
        dh.addWidget(self.day_title)
        dh.addStretch(1)
        dh.addWidget(self.day_total)
        bl.addLayout(dh)
        self.chart = HourlyChart()
        bl.addWidget(self.chart)
        self.sessions_cap = QLabel("СЕССИИ · 0")
        self.sessions_cap.setObjectName("kpiLabel")
        bl.addWidget(self.sessions_cap)
        self.sessions_host = QWidget()
        self.sessions_grid = QGridLayout(self.sessions_host)
        self.sessions_grid.setContentsMargins(0, 0, 0, 0)
        self.sessions_grid.setHorizontalSpacing(8)
        self.sessions_grid.setVerticalSpacing(6)
        for c in range(6):
            self.sessions_grid.setColumnStretch(c, 1)
        bl.addWidget(self.sessions_host)
        box.addWidget(bottom)
        box.addStretch(1)

    # --- данные ---
    def _compute_month(self):
        totals = {}
        last = calendar.monthrange(self.year, self.month)[1]
        start = date(self.year, self.month, 1)
        end = start + timedelta(days=last)
        rows = None
        try:
            rows = self.storage.kassa.online_rows(start, end)
        except Exception:
            rows = None
        for dnum in range(1, last + 1):
            day = date(self.year, self.month, dnum)
            try:
                if rows is not None:
                    bk = self.storage.bk
                    spans = bk.online_day_slices(rows, day)
                    totals[day] = float(bk.online_seconds(spans) or 0.0)
                else:
                    _sp, sec = self.storage.online_day(day)
                    totals[day] = float(sec or 0.0)
            except Exception:
                totals[day] = 0.0
        self._month_totals = totals
        return totals

    def refresh(self, from_timer=False):
        if self.storage.kassa is None:
            return
        if from_timer and not self.isVisible():
            return
        pal = self._pal()
        today = date.today()
        try:
            _spans, today_sec = self.storage.online_day(today)
            today_sec = float(today_sec or 0.0)
        except Exception:
            today_sec = 0.0
        try:
            hour_sec = float(self.storage.online_hour_seconds() or 0.0)
        except Exception:
            hour_sec = 0.0
        running = self.storage.game_running()
        self.today_value.setText(fmt_duration(today_sec))
        self.today_value.setStyleSheet(
            f"font-size:38px;font-weight:700;color:{pal['green']};")
        self.live_label.setText("● сейчас в игре" if running else "○ не в игре")
        self.live_label.setStyleSheet(
            f"font-size:13px;font-weight:600;"
            f"color:{pal['green'] if running else pal['dim']};")
        self.today_line.setText(f"Онлайн за сегодня: {fmt_duration(today_sec)}")
        hour_min = min(60, int(round(hour_sec / 60.0)))
        self.hour_line.setText(f"Онлайн за час: {hour_min} / 60 мин")

        totals = self._compute_month()
        self.prev_year_btn.setIcon(icon("chevron-left", 14, pal["muted"]))
        self.next_year_btn.setIcon(icon("chevron-right", 14, pal["muted"]))
        self.year_label.setText(str(self.year))
        for i, btn in enumerate(self.month_buttons):
            btn.setChecked(i + 1 == self.month)
        self.month_total.setText(f"За месяц: {fmt_duration(sum(totals.values()))}")
        self.calendar.set_palette(pal)
        self.calendar.set_data(self.year, self.month, totals, self.selected_day, today)
        self._refresh_day(pal, today)

    def _refresh_day(self, pal=None, today=None):
        pal = pal or self._pal()
        today = today or date.today()
        day = self.selected_day
        try:
            spans, secs = self.storage.online_day(day)
            spans = list(spans or [])
            secs = float(secs or 0.0)
        except Exception:
            spans, secs = [], 0.0
        title = f"{day:%d.%m.%Y} · {WEEKDAYS[day.weekday()]}"
        if day == today:
            title += " · сегодня"
        self.day_title.setText(title)
        self.day_total.setText(f"Онлайн: {fmt_duration(secs)}" if secs > 0 else "Онлайна нет")
        self.day_total.setStyleSheet(
            f"font-size:13px;font-weight:600;color:{pal['green'] if secs > 0 else pal['dim']};")
        self.chart.set_data(day, spans, pal)
        self._rebuild_sessions(spans, pal)

    def _rebuild_sessions(self, spans, pal=None):
        pal = pal or self._pal()
        while self.sessions_grid.count():
            item = self.sessions_grid.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.deleteLater()
        self.sessions_cap.setText(f"СЕССИИ · {len(spans)}")
        if not spans:
            lbl = QLabel("Сессий в этот день нет")
            lbl.setObjectName("muted")
            self.sessions_grid.addWidget(lbl, 0, 0, 1, 6)
            return
        for i, (a, b) in enumerate(spans):
            dur = (b - a).total_seconds()
            chip = QLabel(f"{a:%H:%M}–{b:%H:%M} · {fmt_duration(dur)}")
            chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
            chip.setStyleSheet(
                f"background:{pal['card2']};border:1px solid {pal['line']};"
                f"color:{pal['text']};"
                "border-radius:8px;padding:5px 8px;font-size:11px;font-weight:600;")
            self.sessions_grid.addWidget(chip, i // 6, i % 6)

    # --- переключение дат ---
    def _on_day_clicked(self, day):
        self.selected_day = day
        self._refresh_day()

    def _set_month(self, month):
        self.month = max(1, min(12, int(month)))
        self._clamp_selected()
        self.refresh()

    def _shift_year(self, delta):
        year = max(2000, min(2100, self.year + int(delta)))
        if year == self.year:
            return
        self.year = year
        self._clamp_selected()
        self.refresh()

    def _clamp_selected(self):
        last = calendar.monthrange(self.year, self.month)[1]
        self.selected_day = date(
            self.year, self.month, min(self.selected_day.day, last))
