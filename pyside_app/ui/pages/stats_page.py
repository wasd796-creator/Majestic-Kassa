"""Страница «Статистика»: KPI за период и разбивка по категориям."""
from __future__ import annotations

import math
from collections import defaultdict
from datetime import date, datetime, timedelta

from PySide6.QtCore import QDate, QPoint, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import (
    QButtonGroup, QCalendarWidget, QComboBox, QFrame, QHBoxLayout, QLabel,
    QProgressBar, QPushButton, QScrollArea, QSizePolicy, QToolTip, QVBoxLayout,
    QWidget,
)

from ...core.theme import palette
from ..icons import icon

MONTHS_SHORT = ("Янв", "Фев", "Мар", "Апр", "Май", "Июн",
                "Июл", "Авг", "Сен", "Окт", "Ноя", "Дек")


def fmt_short(n):
    n = float(n or 0)
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f} млн".replace(".0", "")
    if n >= 1_000:
        return f"{n / 1_000:.1f} тыс".replace(".0", "")
    return f"{int(round(n))}"


class DateField(QWidget):
    """Аккуратный выбор даты: [−] [ 28.12.2026 ] [+], клик по дате открывает календарь."""

    dateChanged = Signal()

    def __init__(self, value: date, parent=None):
        super().__init__(parent)
        self._date = value
        self._popup = None
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)

        self.prev_btn = QPushButton()
        self.prev_btn.setObjectName("iconButton")
        self.prev_btn.setIcon(icon("minus", 12, "#A1A5B4"))
        self.prev_btn.setFixedSize(28, 28)
        self.prev_btn.setToolTip("−1 день")
        self.prev_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.prev_btn.clicked.connect(lambda: self._shift(-1))
        lay.addWidget(self.prev_btn)

        self.btn = QPushButton()
        self.btn.setObjectName("dateField")
        self.btn.setFixedHeight(28)
        self.btn.setMinimumWidth(100)
        self.btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn.setToolTip("Нажмите, чтобы выбрать дату в календаре")
        self.btn.clicked.connect(self._open_calendar)
        lay.addWidget(self.btn)

        self.next_btn = QPushButton()
        self.next_btn.setObjectName("iconButton")
        self.next_btn.setIcon(icon("plus", 12, "#A1A5B4"))
        self.next_btn.setFixedSize(28, 28)
        self.next_btn.setToolTip("+1 день")
        self.next_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.next_btn.clicked.connect(lambda: self._shift(1))
        lay.addWidget(self.next_btn)
        self._update_text()

    def date(self) -> date:
        return self._date

    def setDate(self, value: date):
        value = date(value.year, value.month, value.day)
        if value == self._date:
            return
        self._date = value
        self._update_text()
        self.dateChanged.emit()

    def _shift(self, delta):
        self.setDate(self._date + timedelta(days=delta))

    def _update_text(self):
        self.btn.setText(self._date.strftime("%d.%m.%Y"))

    def _open_calendar(self):
        if not self.isEnabled():
            return
        if self._popup is not None:
            try:
                self._popup.close()
            except RuntimeError:
                pass
            self._popup = None
        popup = QFrame(self, Qt.WindowType.Popup)
        popup.setObjectName("calendarPopup")
        lay = QVBoxLayout(popup)
        lay.setContentsMargins(8, 8, 8, 8)
        cal = QCalendarWidget()
        cal.setGridVisible(False)
        cal.setVerticalHeaderFormat(QCalendarWidget.VerticalHeaderFormat.NoVerticalHeader)
        cal.setSelectedDate(
            QDate(self._date.year, self._date.month, self._date.day))
        cal.setFixedSize(300, 240)

        def pick(qdate):
            self.setDate(qdate.toPython())
            popup.close()

        cal.clicked.connect(pick)
        cal.activated.connect(pick)
        lay.addWidget(cal)
        popup.move(self.btn.mapToGlobal(QPoint(0, self.btn.height() + 4)))
        popup.show()
        self._popup = popup


class ExpenseChartWidget(QWidget):
    """Интерактивный график доходов и расходов по времени (QPainter)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        # [(full_label, short_label, income, expense, inc_count, exp_count)]
        self.points = []
        self.pal = palette("majestic")
        self._hover = -1
        self._geom = None
        self.setMinimumHeight(280)
        self.setMouseTracking(True)

    def set_data(self, points):
        self.points = list(points or [])
        self._hover = -1
        self._geom = None
        self.update()

    def set_palette(self, pal):
        self.pal = pal
        self.update()

    def _nice_max(self):
        top = max((max(p[2], p[3]) for p in self.points), default=0)
        if top <= 0:
            return 100.0
        exp = 10 ** math.floor(math.log10(top))
        for mult in (1, 2, 2.5, 5, 10):
            if top <= mult * exp:
                return mult * exp
        return top

    @staticmethod
    def _draw_bar(p, x, base_y, plot_h, bar_w, value, top_val, color_top, color_bot, hover,
                  pal_text="#FFFFFF"):
        if value <= 0:
            return
        bh = max(3.0, plot_h * min(1.0, value / top_val))
        rect = QRectF(x, base_y - bh, bar_w, bh)
        grad = QLinearGradient(0, base_y - bh, 0, base_y)
        grad.setColorAt(0.0, QColor(color_top))
        grad.setColorAt(1.0, QColor(color_bot))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(grad)
        radius = min(4.0, bar_w / 2.0)
        p.drawRoundedRect(rect, radius, radius)
        if hover:
            p.setPen(QPen(QColor(pal_text), 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(rect, radius, radius)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pal = self.pal
        w, h = self.width(), self.height()
        pad_l, pad_r, pad_t, pad_b = 66.0, 12.0, 14.0, 36.0
        plot_w = max(1.0, w - pad_l - pad_r)
        plot_h = max(1.0, h - pad_t - pad_b)
        base_y = pad_t + plot_h

        # сетка и подписи Y
        top_val = self._nice_max()
        f = QFont(self.font())
        f.setPointSizeF(7.5)
        p.setFont(f)
        for i in range(4, -1, -1):
            frac = i / 4.0
            y = base_y - plot_h * frac
            p.setPen(QPen(QColor(pal["line"]), 1, Qt.PenStyle.SolidLine))
            p.drawLine(QPointF(pad_l, y), QPointF(w - pad_r, y))
            p.setPen(QPen(QColor(pal["dim"])))
            label = fmt_short(top_val * frac) + (" $" if i == 4 else "")
            p.drawText(QRectF(0, y - 9, pad_l - 10, 18),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, label)

        if not self.points:
            p.setPen(QPen(QColor(pal["dim"])))
            f2 = QFont(self.font())
            f2.setPointSizeF(10)
            p.setFont(f2)
            p.drawText(QRectF(pad_l, pad_t, plot_w, plot_h),
                       Qt.AlignmentFlag.AlignCenter,
                       "Нет данных за выбранный период и фильтр")
            p.end()
            return

        n = len(self.points)
        slot = plot_w / n
        group_w = max(4.0, min(48.0, slot * 0.74))
        gap = 2.0 if group_w >= 12 else 1.0
        bar_w = max(2.0, (group_w - gap) / 2.0)
        self._geom = (pad_l, slot)
        label_step = max(1, int(math.ceil(n / max(1, int(plot_w // 62)))))
        green = QColor(pal["green"])
        red = QColor(pal["red"])
        green_dark = green.darker(170).name()
        red_dark = red.darker(170).name()

        for i, (_full, short, inc, exp, _ic, _ec) in enumerate(self.points):
            cx = pad_l + slot * (i + 0.5)
            hover = i == self._hover
            if hover:
                p.setPen(Qt.PenStyle.NoPen)
                hover_bg = QColor(pal["hover"])
                hover_bg.setAlpha(90)
                p.setBrush(hover_bg)
                p.drawRoundedRect(
                    QRectF(pad_l + slot * i + 1, pad_t, max(2.0, slot - 2), plot_h + 22), 8, 8)
            if inc <= 0 and exp <= 0:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(pal["line"]))
                p.drawEllipse(QPointF(cx, base_y - 1.5), 1.8, 1.8)
            else:
                x0 = cx - group_w / 2.0
                self._draw_bar(
                    p, x0, base_y, plot_h, bar_w, inc, top_val,
                    green.lighter(120).name() if hover else pal["green"], green_dark, hover,
                    pal["text"])
                self._draw_bar(
                    p, x0 + bar_w + gap, base_y, plot_h, bar_w, exp, top_val,
                    red.lighter(120).name() if hover else pal["red"], red_dark, hover,
                    pal["text"])

            # подписи X
            if i % label_step == 0 or i == n - 1:
                fx = QFont(self.font())
                fx.setPointSizeF(7.5)
                fx.setBold(hover)
                p.setFont(fx)
                p.setPen(QPen(QColor(pal["text"] if hover else pal["dim"])))
                p.drawText(QRectF(pad_l + slot * i, base_y + 8, slot, 20),
                           Qt.AlignmentFlag.AlignCenter, short)
        p.end()

    def _index_at(self, x):
        if not self._geom:
            return -1
        pad_l, slot = self._geom
        if x < pad_l:
            return -1
        idx = int((x - pad_l) // slot)
        return idx if 0 <= idx < len(self.points) else -1

    def mouseMoveEvent(self, event):
        idx = self._index_at(event.position().x())
        if idx != self._hover:
            self._hover = idx
            self.update()
        if idx >= 0:
            full, _short, inc, exp, ic, ec = self.points[idx]
            lines = [full, f"Доходы: {fmt(inc)} $ ({ic})",
                     f"Расходы: {fmt(exp)} $ ({ec})",
                     f"Итог: {fmt(inc - exp)} $"]
            QToolTip.showText(event.globalPosition().toPoint(),
                              "\n".join(lines), self)
        else:
            QToolTip.hideText()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        self._hover = -1
        QToolTip.hideText()
        self.update()
        super().leaveEvent(event)


def fmt(n):
    return f"{int(round(n)):,}".replace(",", " ")


def parse_ts(value):
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        for pattern in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
            try:
                return datetime.strptime(text[:19], pattern)
            except ValueError:
                continue
    return None


class StatsPage(QWidget):
    def __init__(self, storage, parent=None):
        super().__init__(parent)
        self.storage = storage
        self._period = "month"
        self._build()
        self.refresh()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        head = QHBoxLayout()
        titles = QVBoxLayout()
        titles.setSpacing(2)
        title = QLabel("Статистика")
        title.setObjectName("pageTitle")
        subtitle = QLabel("Доходы, расходы и структура по категориям")
        subtitle.setObjectName("pageSubtitle")
        titles.addWidget(title)
        titles.addWidget(subtitle)
        head.addLayout(titles)
        head.addStretch(1)
        self.period_combo = QComboBox()
        self.period_combo.addItem("Сегодня", "today")
        self.period_combo.addItem("Неделя", "week")
        self.period_combo.addItem("Месяц", "month")
        self.period_combo.addItem("Всё время", "all")
        self.period_combo.setCurrentIndex(2)
        self.period_combo.setFixedWidth(150)
        self.period_combo.currentIndexChanged.connect(self._on_period)
        head.addWidget(self.period_combo)
        refresh_btn = QPushButton("Обновить")
        refresh_btn.setIcon(icon("refresh", 16, "#A1A5B4"))
        refresh_btn.clicked.connect(self.refresh)
        head.addWidget(refresh_btn)
        root.addLayout(head)

        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(12)
        self.kpi_income, self.kpi_income_sub = self._kpi_card(kpi_row, "ОБЩИЙ ДОХОД")
        self.kpi_expense, self.kpi_expense_sub = self._kpi_card(kpi_row, "РАСХОД")
        self.kpi_net, self.kpi_net_sub = self._kpi_card(kpi_row, "ЧИСТАЯ ПРИБЫЛЬ", accent=True)
        self.kpi_day, self.kpi_day_sub = self._kpi_card(kpi_row, "В СРЕДНЕМ В ДЕНЬ")
        self.kpi_hour, self.kpi_hour_sub = self._kpi_card(kpi_row, "В СРЕДНЕМ В ЧАС")
        root.addLayout(kpi_row)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        content_lay = QVBoxLayout(content)
        content_lay.setContentsMargins(0, 0, 8, 0)
        content_lay.setSpacing(12)
        self.breakdown_host = QWidget()
        self.breakdown_layout = QVBoxLayout(self.breakdown_host)
        self.breakdown_layout.setContentsMargins(0, 0, 0, 0)
        self.breakdown_layout.setSpacing(12)
        self._chart_ops = []
        self._chart_now = datetime.now()
        self._chart_preset = "30"
        content_lay.addWidget(self.breakdown_host)
        content_lay.addWidget(self._build_chart_card())
        content_lay.addStretch(1)
        scroll.setWidget(content)
        root.addWidget(scroll, 1)
        self._sync_chart_dates()

    def _build_chart_card(self):
        card = QFrame()
        card.setObjectName("card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(8)

        head = QHBoxLayout()
        head.setSpacing(8)
        caption = QLabel("ГРАФИК ДОХОДОВ И РАСХОДОВ")
        caption.setObjectName("kpiLabel")
        head.addWidget(caption)
        self.chart_summary = QLabel("")
        self.chart_summary.setObjectName("muted")
        head.addWidget(self.chart_summary)
        head.addStretch(1)
        self.legend_inc = QLabel("● Доходы")
        self.legend_exp = QLabel("● Расходы")
        head.addWidget(self.legend_inc)
        head.addWidget(self.legend_exp)
        lay.addLayout(head)

        controls = QHBoxLayout()
        controls.setSpacing(6)
        self.chart_preset_group = QButtonGroup(self)
        self.chart_preset_group.setExclusive(True)
        self.chart_preset_buttons = {}
        for key, title in (("1", "1 день"), ("7", "7 дней"),
                           ("30", "30 дней"), ("custom", "Свой период")):
            btn = QPushButton(title)
            btn.setObjectName("segButton")
            btn.setCheckable(True)
            btn.setChecked(key == self._chart_preset)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            btn.clicked.connect(lambda _=False, k=key: self._on_chart_preset(k))
            self.chart_preset_group.addButton(btn)
            self.chart_preset_buttons[key] = btn
            controls.addWidget(btn)

        today = datetime.now().date()
        controls.addSpacing(8)
        controls.addWidget(QLabel("с"))
        self.chart_from = DateField(today - timedelta(days=29))
        self.chart_from.dateChanged.connect(self._on_chart_dates_changed)
        controls.addWidget(self.chart_from)
        controls.addWidget(QLabel("по"))
        self.chart_to = DateField(today)
        self.chart_to.dateChanged.connect(self._on_chart_dates_changed)
        controls.addWidget(self.chart_to)
        controls.addStretch(1)
        lay.addLayout(controls)

        filters = QHBoxLayout()
        filters.setSpacing(6)
        cat_lbl = QLabel("Категория")
        cat_lbl.setObjectName("muted")
        filters.addWidget(cat_lbl)
        self.chart_category = QComboBox()
        self.chart_category.setMinimumWidth(170)
        self.chart_category.addItem("Все категории", None)
        self.chart_category.currentIndexChanged.connect(self._on_chart_filter)
        filters.addWidget(self.chart_category)
        acc_lbl = QLabel("Счёт")
        acc_lbl.setObjectName("muted")
        filters.addWidget(acc_lbl)
        self.chart_account = QComboBox()
        self.chart_account.addItem("Все счета", None)
        self.chart_account.addItem("Наличные", "cash")
        self.chart_account.addItem("Банк", "bank")
        self.chart_account.currentIndexChanged.connect(self._on_chart_filter)
        filters.addWidget(self.chart_account)
        filters.addStretch(1)
        lay.addLayout(filters)

        self.expense_chart = ExpenseChartWidget()
        lay.addWidget(self.expense_chart)
        return card

    def _on_chart_filter(self, *_):
        self._render_expense_chart()

    def _on_chart_preset(self, key):
        self._chart_preset = key
        self.chart_from.setEnabled(key == "custom")
        self.chart_to.setEnabled(key == "custom")
        self._sync_chart_dates()
        self._render_expense_chart()

    def _on_chart_dates_changed(self, *_):
        if self._chart_preset == "custom":
            self._render_expense_chart()

    def _chart_start_end(self, now):
        today = now.date()
        if self._chart_preset == "custom":
            frm = self.chart_from.date()
            to = self.chart_to.date()
            if frm > to:
                frm, to = to, frm
            return frm, to
        try:
            n_days = max(1, int(self._chart_preset))
        except (TypeError, ValueError):
            n_days = 30
        return today - timedelta(days=n_days - 1), today

    def _sync_chart_dates(self):
        if not hasattr(self, "chart_from"):
            return
        custom = self._chart_preset == "custom"
        self.chart_from.setEnabled(custom)
        self.chart_to.setEnabled(custom)
        for key, btn in self.chart_preset_buttons.items():
            btn.setChecked(key == self._chart_preset)
        if custom:
            return
        frm, to = self._chart_start_end(self._chart_now)
        self.chart_from.blockSignals(True)
        self.chart_to.blockSignals(True)
        self.chart_from.setDate(frm)
        self.chart_to.setDate(to)
        self.chart_from.blockSignals(False)
        self.chart_to.blockSignals(False)

    def _update_chart_categories(self, ops):
        current = self.chart_category.currentData()
        cats = sorted({str(r.get("category") or "Без категории") for r in ops})
        self.chart_category.blockSignals(True)
        self.chart_category.clear()
        self.chart_category.addItem("Все категории", None)
        for name in cats:
            self.chart_category.addItem(name, name)
        idx = self.chart_category.findData(current) if current is not None else 0
        self.chart_category.setCurrentIndex(max(0, idx))
        self.chart_category.blockSignals(False)

    def _chart_buckets(self, now):
        """Возвращает (начало, конец, ключи, full, short, mode)."""
        frm, to = self._chart_start_end(now)
        if frm == to:
            keys = list(range(24))
            full = {h: f"{frm:%d.%m.%Y} {h:02d}:00–{(h + 1) % 24:02d}:00" for h in keys}
            short = {h: f"{h:02d}" for h in keys}
            return frm, to, keys, full, short, "hour"
        span = (to - frm).days
        if span > 120:
            keys = []
            y, m = frm.year, frm.month
            while (y, m) <= (to.year, to.month):
                keys.append((y, m))
                m += 1
                if m > 12:
                    y, m = y + 1, 1
            full = {k: f"{MONTHS_SHORT[k[1] - 1]} {k[0]}" for k in keys}
            short = {k: f"{MONTHS_SHORT[k[1] - 1]} {k[0] % 100:02d}" for k in keys}
            return frm, to, keys, full, short, "month"
        days = [frm + timedelta(days=i) for i in range(span + 1)]
        full = {d: d.strftime("%d.%m.%Y") for d in days}
        short = {d: d.strftime("%d.%m") for d in days}
        return frm, to, days, full, short, "day"

    def _render_expense_chart(self):
        if self.storage.kassa is None or not hasattr(self, "expense_chart"):
            return
        now = self._chart_now
        cat = self.chart_category.currentData()
        acc = self.chart_account.currentData()
        frm, to, keys, full, short, mode = self._chart_buckets(now)
        inc_totals = defaultdict(int)
        exp_totals = defaultdict(int)
        inc_counts = defaultdict(int)
        exp_counts = defaultdict(int)
        for row in self._chart_ops:
            row_cat = str(row.get("category") or "Без категории")
            if cat is not None and row_cat != cat:
                continue
            if acc is not None and str(row.get("account") or "") != acc:
                continue
            ts = parse_ts(row.get("ts"))
            if ts is None or not (frm <= ts.date() <= to):
                continue
            if mode == "hour":
                if ts.date() != frm:
                    continue
                key = ts.hour
            elif mode == "month":
                key = (ts.year, ts.month)
            else:
                key = ts.date()
            if key not in full:
                continue
            amount = int(row.get("amount") or 0)
            if row.get("kind") == "in":
                inc_totals[key] += amount
                inc_counts[key] += 1
            else:
                exp_totals[key] += amount
                exp_counts[key] += 1
        points = [(full[k], short[k], inc_totals.get(k, 0), exp_totals.get(k, 0),
                   inc_counts.get(k, 0), exp_counts.get(k, 0)) for k in keys]
        self.expense_chart.set_data(points)
        total_inc = sum(p[2] for p in points)
        total_exp = sum(p[3] for p in points)
        net = total_inc - total_exp
        self.chart_summary.setText(
            f"Доходы: {fmt(total_inc)} $  ·  Расходы: {fmt(total_exp)} $  ·  "
            f"Итог: {fmt(net)} $")

    def _kpi_card(self, row_layout, title, accent=False):
        card = QFrame()
        card.setObjectName("card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(4)
        cap = QLabel(title)
        cap.setObjectName("kpiLabel")
        value = QLabel("0 $")
        value.setObjectName("kpiValueAccent" if accent else "kpiValue")
        sub = QLabel("")
        sub.setObjectName("kpiSub")
        lay.addWidget(cap)
        lay.addWidget(value)
        lay.addWidget(sub)
        card.setMinimumHeight(102)
        row_layout.addWidget(card, 1)
        return value, sub

    def _on_period(self, *_):
        self._period = self.period_combo.currentData() or "month"
        self.refresh()

    def _filter_ops(self, ops, now):
        if self._period == "all":
            return ops
        if self._period == "today":
            start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        elif self._period == "week":
            start = now - timedelta(days=7)
        else:
            start = now - timedelta(days=30)
        out = []
        for row in ops:
            ts = parse_ts(row.get("ts"))
            if ts is not None and ts >= start:
                out.append(row)
        return out

    def _clear_breakdown(self):
        while self.breakdown_layout.count():
            item = self.breakdown_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()

    def _add_breakdown(self, title, totals, color):
        card = QFrame()
        card.setObjectName("card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(8)
        caption = QLabel(title)
        caption.setObjectName("kpiLabel")
        lay.addWidget(caption)
        if not totals:
            empty = QLabel("Нет данных за выбранный период")
            empty.setObjectName("muted")
            lay.addWidget(empty)
            self.breakdown_layout.addWidget(card)
            return
        pal = self._pal()
        maximum = max(totals.values()) or 1
        for name, value in sorted(totals.items(), key=lambda kv: kv[1], reverse=True):
            line = QHBoxLayout()
            line.setSpacing(10)
            lbl = QLabel(str(name))
            lbl.setMinimumWidth(180)
            line.addWidget(lbl)
            bar = QProgressBar()
            bar.setRange(0, 1000)
            bar.setValue(int(value / maximum * 1000))
            bar.setTextVisible(False)
            bar.setFixedHeight(10)
            bar.setStyleSheet(
                f"QProgressBar{{background:{pal['card2']};border:none;border-radius:5px;}}"
                f"QProgressBar::chunk{{background:{color};border-radius:5px;}}")
            line.addWidget(bar, 1)
            amount = QLabel(f"{fmt(value)} $")
            amount.setMinimumWidth(110)
            amount.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            amount.setStyleSheet(f"color:{color};font-weight:600;")
            line.addWidget(amount)
            lay.addLayout(line)
        self.breakdown_layout.addWidget(card)

    def _pal(self):
        try:
            key = str(self.storage.get_setting("ui_theme", "majestic") or "majestic")
        except Exception:
            key = "majestic"
        return palette(key)

    def refresh(self):
        if self.storage.kassa is None:
            return
        pal = self._pal()
        self.legend_inc.setStyleSheet(f"color:{pal['green']};font-weight:600;")
        self.legend_exp.setStyleSheet(f"color:{pal['red']};font-weight:600;")
        self.expense_chart.set_palette(pal)
        now = datetime.now()
        all_ops = self.storage.ops()
        ops = self._filter_ops(all_ops, now)
        income = sum(int(r.get("amount") or 0) for r in ops if r.get("kind") == "in")
        expense = sum(int(r.get("amount") or 0) for r in ops if r.get("kind") != "in")
        net = income - expense

        if self._period == "today":
            days = 1
            hours = max(1.0, now.hour + now.minute / 60.0)
        elif self._period == "week":
            days, hours = 7, 7 * 24.0
        elif self._period == "month":
            days, hours = 30, 30 * 24.0
        else:
            stamps = [parse_ts(r.get("ts")) for r in all_ops]
            stamps = [s for s in stamps if s is not None]
            if stamps:
                first = min(stamps)
                span = max(now - first, timedelta(hours=1))
                days = max(1, span.days + (1 if span.seconds else 0))
                hours = max(1.0, span.total_seconds() / 3600.0)
            else:
                days, hours = 1, 1.0

        self.kpi_income.setText(f"{fmt(income)} $")
        self.kpi_income_sub.setText(f"Операций: {len(ops)}")
        self.kpi_expense.setText(f"{fmt(expense)} $")
        self.kpi_expense_sub.setText("За выбранный период")
        self.kpi_net.setText(f"{fmt(net)} $")
        self.kpi_net.setStyleSheet(
            f"color: {pal['green'] if net >= 0 else pal['red']};")
        self.kpi_net_sub.setText("Доходы минус расходы")
        self.kpi_day.setText(f"{fmt(income / days)} $")
        self.kpi_day_sub.setText(f"Дней: {days}")
        self.kpi_hour.setText(f"{fmt(income / hours)} $")
        self.kpi_hour_sub.setText(f"Часов: {hours:.1f}")

        inc_cats = defaultdict(int)
        exp_cats = defaultdict(int)
        for row in ops:
            category = str(row.get("category") or "Без категории")
            amount = int(row.get("amount") or 0)
            if row.get("kind") == "in":
                inc_cats[category] += amount
            else:
                exp_cats[category] += amount
        self._clear_breakdown()
        self._add_breakdown("ДОХОДЫ ПО КАТЕГОРИЯМ", dict(inc_cats), pal["green"])
        self._add_breakdown("РАСХОДЫ ПО КАТЕГОРИЯМ", dict(exp_cats), pal["red"])

        self._chart_ops = all_ops
        self._chart_now = now
        self._update_chart_categories(all_ops)
        self._sync_chart_dates()
        self._render_expense_chart()
