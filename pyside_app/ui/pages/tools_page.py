"""Страница «Таймеры и задачи»: чек-лист дня, кулдауны и регулярные платежи."""
from __future__ import annotations

import json
import time
from datetime import date, datetime

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFrame, QHBoxLayout, QLabel,
    QLineEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

import helper_tools as ht

from ...core.theme import palette
from ..frameless import FramelessMessageBox as QMessageBox


def fmt(n):
    return f"{int(round(n)):,}".replace(",", " ")


def _card(title, subtitle=""):
    card = QFrame()
    card.setObjectName("card")
    lay = QVBoxLayout(card)
    lay.setContentsMargins(18, 16, 18, 16)
    lay.setSpacing(8)
    cap = QLabel(title)
    cap.setObjectName("accentCap")
    lay.addWidget(cap)
    if subtitle:
        sub = QLabel(subtitle)
        sub.setObjectName("muted")
        sub.setWordWrap(True)
        lay.addWidget(sub)
    return card, lay


class ToolsPage(QWidget):
    def __init__(self, storage, parent=None):
        super().__init__(parent)
        self.storage = storage
        self.done = set()
        self.custom_tasks = []
        self.timers = []
        self.recurring = []
        self._day_check = 0.0
        self._build()
        self._load_tasks()
        self._load_recurring()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(500)

    def _pal(self):
        try:
            key = str(self.storage.get_setting("ui_theme", "majestic") or "majestic")
        except Exception:
            key = "majestic"
        return palette(key)

    # --- построение ---
    def _build(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 20, 24, 20)
        outer.setSpacing(10)
        titles = QVBoxLayout()
        titles.setSpacing(2)
        title = QLabel("Таймеры и задачи")
        title.setObjectName("pageTitle")
        subtitle = QLabel("Ежедневный чек-лист, кулдауны и регулярные платежи")
        subtitle.setObjectName("pageSubtitle")
        titles.addWidget(title)
        titles.addWidget(subtitle)
        outer.addLayout(titles)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        grid = QVBoxLayout(content)
        grid.setContentsMargins(0, 0, 8, 0)
        grid.setSpacing(14)
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)

        row = QHBoxLayout()
        row.setSpacing(14)
        row.addWidget(self._build_daily(), 1)
        row.addWidget(self._build_timers(), 1)
        grid.addLayout(row)
        grid.addWidget(self._build_recurring())
        grid.addStretch(1)

    def _build_daily(self):
        card, lay = _card(
            "ЕЖЕДНЕВНЫЙ ЧЕК-ЛИСТ",
            "Чек-лист сам сбрасывается в полночь. Отмечай, что уже сделано за день.")
        self.tasks_box = QVBoxLayout()
        self.tasks_box.setSpacing(4)
        lay.addLayout(self.tasks_box)

        add_row = QHBoxLayout()
        self.task_edit = QLineEdit()
        self.task_edit.setPlaceholderText("Своя задача на сегодня…")
        self.task_edit.returnPressed.connect(self._add_task)
        add_row.addWidget(self.task_edit, 1)
        add_btn = QPushButton("+ Добавить")
        add_btn.clicked.connect(self._add_task)
        add_row.addWidget(add_btn)
        lay.addLayout(add_row)
        return card

    def _build_timers(self):
        card, lay = _card(
            "ТАЙМЕРЫ ОТКАТА",
            "Выбери пресет или задай своё время — таймер напомнит звуком.")
        self.timers_box = QVBoxLayout()
        self.timers_box.setSpacing(6)
        lay.addLayout(self.timers_box)

        presets = QHBoxLayout()
        presets.setSpacing(6)
        for name, minutes in ht.PRESET_TIMERS:
            btn = QPushButton(f"{name}\n{minutes} мин")
            btn.setToolTip(f"Запустить таймер «{name}» на {minutes} мин")
            btn.clicked.connect(lambda _=False, n=name, m=minutes: self._start_timer(n, m))
            presets.addWidget(btn, 1)
        lay.addLayout(presets)

        custom = QHBoxLayout()
        self.timer_name = QLineEdit()
        self.timer_name.setPlaceholderText("Название")
        self.timer_minutes = QLineEdit()
        self.timer_minutes.setPlaceholderText("Мин.")
        self.timer_minutes.setFixedWidth(70)
        custom_btn = QPushButton("Запустить")
        custom_btn.setObjectName("primary")
        custom.addWidget(self.timer_name, 1)
        custom.addWidget(self.timer_minutes)
        custom.addWidget(custom_btn)
        lay.addLayout(custom)

        def add_custom():
            name = self.timer_name.text().strip() or "Кулдаун"
            raw_minutes = int(ht._num(self.timer_minutes.text(), 0))
            if raw_minutes <= 0:
                QMessageBox.information(self, "Таймеры", "Укажи время в минутах.")
                return
            minutes = raw_minutes
            self._start_timer(name, minutes)
            self.timer_name.clear()
            self.timer_minutes.clear()

        custom_btn.clicked.connect(add_custom)
        self.timer_minutes.returnPressed.connect(add_custom)
        return card

    def _build_recurring(self):
        card, lay = _card(
            "РЕГУЛЯРНЫЕ ПЛАТЕЖИ",
            "Подписки, аренда, налоги и зарплата: запись в кассу в один клик, "
            "а когда подходит срок — программа напомнит.")
        self.rec_box = QVBoxLayout()
        self.rec_box.setSpacing(4)
        lay.addLayout(self.rec_box)

        line1 = QHBoxLayout()
        self.r_name = QLineEdit()
        self.r_name.setPlaceholderText("Название (напр. Премиум)…")
        self.r_amount = QLineEdit()
        self.r_amount.setPlaceholderText("Сумма")
        self.r_amount.setFixedWidth(110)
        self.r_period = QComboBox()
        for days, label in ht.RECURRING_PERIODS:
            self.r_period.addItem(label, days)
        self.r_period.setCurrentIndex(2)
        line1.addWidget(self.r_name, 1)
        line1.addWidget(self.r_amount)
        line1.addWidget(self.r_period)
        lay.addLayout(line1)

        line2 = QHBoxLayout()
        self.r_kind = QComboBox()
        for key, label in ht.RECURRING_KINDS:
            self.r_kind.addItem(label, key)
        self.r_account = QComboBox()
        for key, label in ht.RECURRING_ACCOUNTS:
            self.r_account.addItem(label, key)
        self.r_category = QLineEdit()
        self.r_category.setPlaceholderText("Категория")
        self.r_first = QLineEdit()
        self.r_first.setPlaceholderText("Первый срок: дд.мм.гггг")
        add_btn = QPushButton("+ Добавить")
        add_btn.setObjectName("primary")
        add_btn.clicked.connect(self._add_recurring)
        line2.addWidget(self.r_kind)
        line2.addWidget(self.r_account)
        line2.addWidget(self.r_category, 1)
        line2.addWidget(self.r_first, 1)
        line2.addWidget(add_btn)
        lay.addLayout(line2)
        return card

    # --- чек-лист ---
    def _load_tasks(self):
        if self.storage.kassa is None:
            return
        today = date.today().isoformat()
        if (self.storage.get_setting("helper_daily_date", "") or "") != today:
            self.storage.set_setting("helper_daily_date", today)
            self.storage.set_setting("helper_daily_done", "[]")
        try:
            self.done = set(json.loads(
                self.storage.get_setting("helper_daily_done", "[]") or "[]"))
            self.custom_tasks = list(json.loads(
                self.storage.get_setting("helper_daily_custom", "[]") or "[]"))
        except (ValueError, TypeError):
            self.done, self.custom_tasks = set(), []
        self._render_tasks()

    def _render_tasks(self):
        while self.tasks_box.count():
            item = self.tasks_box.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().deleteLater()
        tasks = list(ht.PRESET_TASKS) + [t for t in self.custom_tasks if t not in ht.PRESET_TASKS]
        if not tasks:
            empty = QLabel("Пока нет задач на день.")
            empty.setObjectName("muted")
            self.tasks_box.addWidget(empty)
            return
        for name in tasks:
            row = QWidget()
            lay = QHBoxLayout(row)
            lay.setContentsMargins(0, 0, 0, 0)
            box = QCheckBox(name)
            box.setChecked(name in self.done)
            box.toggled.connect(lambda checked, n=name: self._toggle_task(n, checked))
            lay.addWidget(box, 1)
            if name in self.custom_tasks:
                remove = QPushButton("×")
                remove.setObjectName("iconButton")
                remove.setFixedWidth(34)
                remove.setToolTip("Удалить задачу")
                remove.clicked.connect(lambda _=False, n=name: self._remove_task(n))
                lay.addWidget(remove)
            self.tasks_box.addWidget(row)

    def _save_done(self):
        self.storage.set_setting("helper_daily_done",
                                 json.dumps(sorted(self.done), ensure_ascii=False))

    def _toggle_task(self, name, checked):
        if checked:
            self.done.add(name)
        else:
            self.done.discard(name)
        self._save_done()

    def _add_task(self):
        name = self.task_edit.text().strip()
        if not name:
            return
        if name not in self.custom_tasks and name not in ht.PRESET_TASKS:
            self.custom_tasks.append(name)
            self.storage.set_setting("helper_daily_custom",
                                     json.dumps(self.custom_tasks, ensure_ascii=False))
        self.task_edit.clear()
        self._render_tasks()

    def _remove_task(self, name):
        if name in self.custom_tasks:
            self.custom_tasks.remove(name)
            self.done.discard(name)
            self.storage.set_setting("helper_daily_custom",
                                     json.dumps(self.custom_tasks, ensure_ascii=False))
            self._save_done()
            self._render_tasks()

    # --- таймеры ---
    def _start_timer(self, name, minutes):
        self.timers.append({
            "name": name, "minutes": minutes,
            "end": time.time() + max(1, int(minutes)) * 60,
            "notified": False, "widgets": None,
        })
        self._render_timers()

    def _render_timers(self):
        while self.timers_box.count():
            item = self.timers_box.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().deleteLater()
        if not self.timers:
            empty = QLabel("Активных таймеров нет.")
            empty.setObjectName("muted")
            self.timers_box.addWidget(empty)
            return
        for timer in self.timers:
            row = QWidget()
            lay = QHBoxLayout(row)
            lay.setContentsMargins(0, 0, 0, 0)
            name = QLabel(timer["name"])
            name.setStyleSheet("font-weight:600;")
            left = QLabel(self._fmt_left(timer["end"] - time.time()))
            left.setStyleSheet(f"color:{self._pal()['amber']};font-weight:600;")
            remove = QPushButton("×")
            remove.setObjectName("iconButton")
            remove.setFixedWidth(34)
            remove.clicked.connect(lambda _=False, t=timer: self._remove_timer(t))
            lay.addWidget(name)
            lay.addStretch(1)
            lay.addWidget(left)
            lay.addWidget(remove)
            timer["widgets"] = (row, left)
            self.timers_box.addWidget(row)

    @staticmethod
    def _fmt_left(seconds):
        seconds = max(0, int(seconds))
        h, rem = divmod(seconds, 3600)
        m, s = divmod(rem, 60)
        if h:
            return f"{h}:{m:02d}:{s:02d}"
        return f"{m:02d}:{s:02d}"

    def _remove_timer(self, timer):
        if timer in self.timers:
            self.timers.remove(timer)
        self._render_timers()

    def _tick(self):
        now = time.time()
        expired = []
        for timer in list(self.timers):
            if timer["end"] <= now:
                if not timer["notified"]:
                    timer["notified"] = True
                    expired.append(timer)
                continue
            widgets = timer.get("widgets")
            if widgets:
                try:
                    widgets[1].setText(self._fmt_left(timer["end"] - now))
                except RuntimeError:
                    timer["widgets"] = None
        for timer in expired:
            self._remove_timer(timer)
            self._notify(timer["name"])
        if self.storage.kassa is not None and now - self._day_check >= 30.0:
            self._day_check = now
            today = date.today().isoformat()
            if (self.storage.get_setting("helper_daily_date", "") or "") != today:
                self.storage.set_setting("helper_daily_date", today)
                self.storage.set_setting("helper_daily_done", "[]")
                self.done.clear()
                self._render_tasks()

    def _notify(self, name):
        try:
            from PySide6.QtWidgets import QApplication
            QApplication.beep()
        except Exception:
            pass
        try:
            import winsound
            winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
        except Exception:
            pass
        QMessageBox.information(self, "Таймер", f"Время вышло: «{name}»")

    # --- регулярные платежи ---
    def _load_recurring(self):
        if self.storage.kassa is None:
            return
        try:
            self.recurring = [it for it in json.loads(
                self.storage.get_setting("helper_recurring", "[]") or "[]")
                if isinstance(it, dict) and it.get("name")]
        except (ValueError, TypeError):
            self.recurring = []
        self._render_recurring()

    def _save_recurring(self):
        self.storage.set_setting("helper_recurring",
                                 json.dumps(self.recurring, ensure_ascii=False))

    def _render_recurring(self):
        while self.rec_box.count():
            item = self.rec_box.takeAt(0)
            if item.widget():
                item.widget().hide()
                item.widget().deleteLater()
        if not self.recurring:
            empty = QLabel("Пока нет регулярных платежей. Добавь первый — "
                           "например, подписку Majestic Премиум раз в месяц.")
            empty.setObjectName("muted")
            empty.setWordWrap(True)
            self.rec_box.addWidget(empty)
            return
        period_label = dict(ht.RECURRING_PERIODS)
        account_label = dict(ht.RECURRING_ACCOUNTS)
        pal = self._pal()
        today = date.today()
        for item in sorted(self.recurring, key=lambda it: it.get("next_date") or ""):
            next_date = item.get("next_date") or today.isoformat()
            try:
                due, delta = ht.recurring_status(next_date, today)
                when_short = date.fromisoformat(next_date).strftime("%d.%m.%Y")
            except ValueError:
                due, delta, when_short = False, 0, "—"
            if delta < 0:
                when, color = f"просрочено на {-delta} дн. ({when_short})", pal["red"]
            elif delta == 0:
                when, color = "сегодня", pal["amber"]
            else:
                when, color = f"через {delta} дн. ({when_short})", pal["dim"]
            row = QFrame()
            row.setObjectName("toolRow")
            lay = QHBoxLayout(row)
            lay.setContentsMargins(12, 8, 12, 8)
            info = QVBoxLayout()
            info.setSpacing(2)
            sign = "+" if item.get("kind") == "in" else "−"
            head = QLabel(
                f"<b>{item.get('name')}</b>  "
                f"<span style='color:{pal['green'] if item.get('kind') == 'in' else pal['red']};'>"
                f"{sign}{fmt(int(item.get('amount') or 0))} $</span>")
            head.setTextFormat(Qt.TextFormat.RichText)
            details = " · ".join((
                account_label.get(item.get("account"), "Наличные"),
                period_label.get(int(item.get("period_days") or 30),
                                 f"раз в {item.get('period_days')} дн."),
                when))
            sub = QLabel(details)
            sub.setStyleSheet(f"color:{color};")
            info.addWidget(head)
            info.addWidget(sub)
            lay.addLayout(info, 1)
            rec_btn = QPushButton("Записать")
            rec_btn.setObjectName("primary" if due else "")
            rec_btn.clicked.connect(lambda _=False, it=item: self._record_recurring(it))
            rem_btn = QPushButton("×")
            rem_btn.setObjectName("iconButton")
            rem_btn.setFixedWidth(34)
            rem_btn.clicked.connect(lambda _=False, it=item: self._remove_recurring(it))
            lay.addWidget(rec_btn)
            lay.addWidget(rem_btn)
            self.rec_box.addWidget(row)

    def _record_recurring(self, item):
        amount = int(item.get("amount") or 0)
        if amount <= 0 or self.storage.kassa is None:
            return
        self.storage.add(item.get("kind") or "out", amount,
                         item.get("account") or "cash",
                         item.get("category") or "Регулярные",
                         item.get("name") or "Регулярный платёж")
        item["next_date"] = ht.advance_recurring(
            item.get("next_date") or date.today().isoformat(),
            item.get("period_days") or 30)
        self._save_recurring()
        self._render_recurring()

    def _remove_recurring(self, item):
        if item in self.recurring:
            self.recurring.remove(item)
        self._save_recurring()
        self._render_recurring()

    def _add_recurring(self):
        name = self.r_name.text().strip()
        amount = int(round(ht._num(self.r_amount.text())))
        if not name or amount <= 0:
            QMessageBox.information(
                self, "Регулярные платежи", "Укажи название и сумму больше нуля.")
            return
        next_date = date.today()
        first_raw = self.r_first.text().strip()
        if first_raw:
            try:
                next_date = datetime.strptime(first_raw, "%d.%m.%Y").date()
            except ValueError:
                QMessageBox.information(
                    self, "Регулярные платежи",
                    "Дата в формате дд.мм.гггг — или оставь поле пустым.")
                return
        self.recurring.append({
            "id": str(int(time.time() * 1000)),
            "name": name, "kind": self.r_kind.currentData() or "out",
            "amount": amount, "account": self.r_account.currentData() or "cash",
            "category": self.r_category.text().strip() or "Регулярные",
            "period_days": int(self.r_period.currentData() or 30),
            "next_date": next_date.isoformat(),
        })
        self._save_recurring()
        self.r_name.clear()
        self.r_amount.clear()
        self.r_category.clear()
        self.r_first.clear()
        self._render_recurring()

    def refresh(self):
        if self.storage.kassa is None:
            return
        self._load_tasks()
        self._render_timers()
        self._load_recurring()
