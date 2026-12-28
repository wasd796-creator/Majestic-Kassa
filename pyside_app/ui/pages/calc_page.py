"""Страница «Калькулятор»: флип, себестоимость крафта, окупаемость бизнеса."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QPushButton, QScrollArea,
    QVBoxLayout, QWidget,
)

import helper_tools as ht

from ...core.theme import palette
from ..frameless import FramelessDialog, FramelessMessageBox as QMessageBox


def fmt(n):
    return f"{int(round(n)):,}".replace(",", " ")


def num(text, default=0.0):
    return ht._num(text, default)


class MarketPickerDialog(FramelessDialog):
    def __init__(self, storage, initial="", parent=None):
        super().__init__(parent)
        self.storage = storage
        self.setWindowTitle("Цены рынка сервера")
        self.setMinimumSize(560, 460)
        lay = QVBoxLayout(self)
        server = str(storage.config_get("default_server_id", "RU1") or "RU1")
        city = dict(storage.servers()).get(server, server)
        title = QLabel(f"ЦЕНЫ НА СЕРВЕРЕ {city.upper()}")
        title.setObjectName("accentCap")
        lay.addWidget(title)
        hint = QLabel("Закупка подставится по минимальной цене, продажа — по средней. "
                      "Цены берутся из кэша вкладки «Маркетплейс».")
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        self.search = QLineEdit(initial)
        self.search.setPlaceholderText("Поиск предмета…")
        self.search.setClearButtonEnabled(True)
        lay.addWidget(self.search)
        self.list = QListWidget()
        lay.addWidget(self.list, 1)
        self.items = []
        self.shown = []
        try:
            rows = storage.kassa.db.execute(
                "SELECT item_name, MAX(avg_price) avg_price, MAX(min_price) min_price, "
                "MAX(max_price) max_price, MAX(listings_count) listings_count "
                "FROM market_prices WHERE server_id=? GROUP BY item_name ORDER BY item_name",
                (server,)).fetchall()
        except Exception:
            rows = []
        self.items = [{
            "name": r["item_name"], "avg": int(r["avg_price"] or 0),
            "min": int(r["min_price"] or 0), "max": int(r["max_price"] or 0),
            "count": int(r["listings_count"] or 0),
        } for r in rows if r["item_name"]]
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        ok = QPushButton("Подставить")
        ok.setObjectName("primary")
        ok.clicked.connect(self._pick)
        cancel = QPushButton("Отмена")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(ok)
        buttons.addWidget(cancel)
        lay.addLayout(buttons)
        self.search.textChanged.connect(self._refill)
        self.list.itemDoubleClicked.connect(lambda _i: self._pick())
        self._refill()

    def _refill(self, *_):
        self.list.clear()
        self.shown = []
        q = self.search.text().strip().lower()
        for item in self.items:
            if q and q not in item["name"].lower():
                continue
            self.shown.append(item)
            self.list.addItem(QListWidgetItem(
                f"{item['name']}  ·  мин {fmt(item['min'] or item['avg'])} $"
                f"  ·  средняя {fmt(item['avg'])} $"))
            if len(self.shown) >= 200:
                break
        if not self.shown:
            text = ("Ничего не найдено — обнови цены на вкладке «Маркетплейс»"
                    if self.items else
                    "Цены ещё не загружены — открой «Маркетплейс» и нажми «Обновить сервер»")
            self.list.addItem(QListWidgetItem(text))

    def _pick(self):
        row = self.list.currentRow()
        if row < 0 or row >= len(self.shown):
            return
        self.picked = self.shown[row]
        self.accept()


class CalcPage(QWidget):
    def __init__(self, storage, parent=None):
        super().__init__(parent)
        self.storage = storage
        self.on_data_changed = None
        self.craft_rows = []
        self._build()

    def _build(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 20, 24, 20)
        outer.setSpacing(10)
        head = QVBoxLayout()
        head.setSpacing(2)
        title = QLabel("Калькулятор")
        title.setObjectName("pageTitle")
        subtitle = QLabel("Перекуп, себестоимость крафта и окупаемость бизнеса")
        subtitle.setObjectName("pageSubtitle")
        head.addWidget(title)
        head.addWidget(subtitle)
        outer.addLayout(head)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        grid = QGridLayout(content)
        grid.setContentsMargins(0, 0, 8, 0)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(14)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)

        grid.addWidget(self._build_flip_card(), 0, 0)
        grid.addWidget(self._build_craft_card(), 0, 1)
        grid.addWidget(self._build_payback_card(), 1, 0, 1, 2)
        grid.setRowStretch(2, 1)

    def _card(self, title, subtitle):
        card = QFrame()
        card.setObjectName("card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(6)
        cap = QLabel(title)
        cap.setObjectName("accentCap")
        lay.addWidget(cap)
        sub = QLabel(subtitle)
        sub.setObjectName("muted")
        sub.setWordWrap(True)
        lay.addWidget(sub)
        return card, lay

    def _field(self, layout, caption, value=""):
        line = QHBoxLayout()
        line.setSpacing(8)
        lbl = QLabel(caption)
        lbl.setObjectName("muted")
        lbl.setFixedWidth(160)
        line.addWidget(lbl)
        edit = QLineEdit(str(value))
        line.addWidget(edit, 1)
        layout.addLayout(line)
        return edit

    def _build_flip_card(self):
        card, lay = self._card(
            "КАЛЬКУЛЯТОР ФЛИПА",
            "Прибыль с перепродажи: комиссия вычитается из цены продажи.")
        self.flip_name = self._field(lay, "Название")
        self.flip_buy = self._field(lay, "Цена закупки ($)", "0")
        self.flip_sell = self._field(lay, "Цена продажи ($)", "0")
        self.flip_comm = self._field(lay, "Комиссия (%)", "0")
        self.flip_qty = self._field(lay, "Кол-во", "1")
        for edit in (self.flip_buy, self.flip_sell, self.flip_comm, self.flip_qty):
            edit.textChanged.connect(self._update_flip)

        lookup_row = QHBoxLayout()
        pick_btn = QPushButton("Цены с рынка сервера")
        pick_btn.clicked.connect(self._open_market_picker)
        lookup_row.addWidget(pick_btn)
        self.flip_hint = QLabel("")
        self.flip_hint.setObjectName("muted")
        self.flip_hint.setWordWrap(True)
        lookup_row.addWidget(self.flip_hint, 1)
        lay.addLayout(lookup_row)

        self.flip_profit = QLabel("0 $")
        self.flip_profit.setStyleSheet("font-size:22px;font-weight:600;")
        self.flip_margin = QLabel("Маржа: 0.0%")
        self.flip_margin.setObjectName("muted")
        lay.addSpacing(8)
        lay.addWidget(self.flip_profit)
        lay.addWidget(self.flip_margin)
        save_btn = QPushButton("Записать профит в кассу")
        save_btn.setObjectName("primary")
        save_btn.clicked.connect(self._save_profit)
        lay.addSpacing(6)
        lay.addWidget(save_btn, 0, Qt.AlignmentFlag.AlignLeft)
        self._update_flip()
        return card

    def _build_craft_card(self):
        card, lay = self._card(
            "СЕБЕСТОИМОСТЬ КРАФТА",
            "Добавь ресурсы партии — итог и цена одной штуки посчитаются сами.")
        head = QHBoxLayout()
        for text, width in (("Ресурс", 180), ("Цена 1 шт.", 90), ("Кол-во", 70)):
            lbl = QLabel(text)
            lbl.setObjectName("kpiLabel")
            lbl.setFixedWidth(width)
            head.addWidget(lbl)
        head.addStretch(1)
        lay.addLayout(head)
        self.craft_box = QVBoxLayout()
        self.craft_box.setSpacing(4)
        lay.addLayout(self.craft_box)
        self._add_craft_row()

        out_row = QHBoxLayout()
        lbl = QLabel("Выход готовых, шт.")
        lbl.setObjectName("muted")
        lbl.setFixedWidth(160)
        out_row.addWidget(lbl)
        self.craft_output = QLineEdit("1")
        self.craft_output.setFixedWidth(90)
        self.craft_output.textChanged.connect(self._recalc_craft)
        out_row.addWidget(self.craft_output)
        out_row.addStretch(1)
        lay.addLayout(out_row)

        self.craft_total = QLabel("Себестоимость партии: 0 $")
        self.craft_total.setStyleSheet("font-weight:600;font-size:15px;")
        self.craft_unit = QLabel("Себестоимость 1 шт.: 0 $")
        self.craft_unit.setObjectName("muted")
        lay.addWidget(self.craft_total)
        lay.addWidget(self.craft_unit)
        add_btn = QPushButton("+ Добавить ресурс")
        add_btn.clicked.connect(lambda: self._add_craft_row("", "0", "1"))
        lay.addSpacing(6)
        lay.addWidget(add_btn, 0, Qt.AlignmentFlag.AlignLeft)
        self._recalc_craft()
        return card

    def _build_payback_card(self):
        card, lay = self._card(
            "ОКУПАЕМОСТЬ БИЗНЕСА",
            "Впиши цену покупки и сколько бизнес приносит и тратит в день — "
            "посчитаем срок окупаемости и прибыль за 30 дней.")
        row = QHBoxLayout()
        row.setSpacing(12)
        self.pay_price = self._pay_field(row, "Цена покупки ($)", "0")
        self.pay_income = self._pay_field(row, "Доход в день ($)", "0")
        self.pay_expense = self._pay_field(row, "Расходы в день ($)", "0")
        lay.addLayout(row)
        self.pay_main = QLabel("Окупаемость: —")
        self.pay_main.setStyleSheet("font-weight:600;font-size:16px;")
        self.pay_sub = QLabel("")
        self.pay_sub.setObjectName("muted")
        lay.addSpacing(8)
        lay.addWidget(self.pay_main)
        lay.addWidget(self.pay_sub)
        for edit in (self.pay_price, self.pay_income, self.pay_expense):
            edit.textChanged.connect(self._update_pay)
        self._update_pay()
        return card

    def _pay_field(self, row, caption, value):
        cell = QVBoxLayout()
        cell.setSpacing(4)
        lbl = QLabel(caption)
        lbl.setObjectName("muted")
        edit = QLineEdit(value)
        cell.addWidget(lbl)
        cell.addWidget(edit)
        row.addLayout(cell, 1)
        return edit

    def _pal(self):
        try:
            key = str(self.storage.get_setting("ui_theme", "majestic") or "majestic")
        except Exception:
            key = "majestic"
        return palette(key)

    # --- флип ---
    def _flip_values(self):
        buy = max(0.0, num(self.flip_buy.text()))
        sell = max(0.0, num(self.flip_sell.text()))
        comm = num(self.flip_comm.text())
        qty = max(1, int(num(self.flip_qty.text(), 1)))
        return ht.flip_result(buy, sell, comm, qty)

    def _update_flip(self, *_):
        profit, margin = self._flip_values()
        rounded = int(round(profit))
        pal = self._pal()
        color = pal["green"] if rounded > 0 else pal["red"] if rounded < 0 else pal["text"]
        self.flip_profit.setText(f"{fmt(rounded)} $")
        self.flip_profit.setStyleSheet(f"font-size:22px;font-weight:600;color:{color};")
        self.flip_margin.setText(f"Маржа: {margin:.1f}%")

    def _open_market_picker(self):
        dlg = MarketPickerDialog(self.storage, self.flip_name.text().strip(), self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        item = getattr(dlg, "picked", None)
        if not item:
            return
        server = str(self.storage.config_get("default_server_id", "RU1") or "RU1")
        city = dict(self.storage.servers()).get(server, server)
        self.flip_name.setText(item["name"])
        self.flip_buy.setText(str(item["min"] or item["avg"]))
        self.flip_sell.setText(str(item["avg"]))
        self.flip_hint.setText(
            f"{city}: мин {fmt(item['min'])} $ · средняя {fmt(item['avg'])} $ · "
            f"объявлений {item['count']}")

    def _save_profit(self):
        profit, _margin = self._flip_values()
        amount = int(round(profit))
        if amount <= 0:
            QMessageBox.information(self, "Калькулятор",
                                    "Нужна положительная чистая прибыль для записи.")
            return
        if self.storage.kassa is None:
            return
        item = self.flip_name.text().strip() or "Перекуп"
        self.storage.add("in", amount, "cash", "Перекуп", item)
        if callable(self.on_data_changed):
            self.on_data_changed()
        QMessageBox.information(self, "Калькулятор",
                                f"Профит {fmt(amount)} $ записан в кассу.")

    # --- крафт ---
    def _add_craft_row(self, name="", price="0", qty="1"):
        line = QWidget()
        lay = QHBoxLayout(line)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        name_edit = QLineEdit(str(name))
        name_edit.setPlaceholderText("Ресурс")
        name_edit.setFixedWidth(180)
        price_edit = QLineEdit(str(price))
        price_edit.setFixedWidth(90)
        qty_edit = QLineEdit(str(qty))
        qty_edit.setFixedWidth(70)
        remove_btn = QPushButton("×")
        remove_btn.setObjectName("iconButton")
        remove_btn.setFixedWidth(36)
        lay.addWidget(name_edit)
        lay.addWidget(price_edit)
        lay.addWidget(qty_edit)
        lay.addWidget(remove_btn)
        lay.addStretch(1)
        self.craft_box.addWidget(line)
        row = {"widget": line, "name": name_edit, "price": price_edit, "qty": qty_edit}
        price_edit.textChanged.connect(self._recalc_craft)
        qty_edit.textChanged.connect(self._recalc_craft)
        remove_btn.clicked.connect(lambda: self._remove_craft_row(row))
        self.craft_rows.append(row)
        if hasattr(self, "craft_output"):
            self._recalc_craft()
        return line

    def _remove_craft_row(self, row):
        if row in self.craft_rows:
            self.craft_rows.remove(row)
        row["widget"].hide()
        row["widget"].deleteLater()
        self._recalc_craft()

    def _recalc_craft(self, *_):
        rows = [("", max(0.0, num(r["price"].text())),
                 max(0.0, num(r["qty"].text()))) for r in self.craft_rows]
        output = max(1, int(num(self.craft_output.text(), 1)))
        total, unit = ht.craft_cost(rows, output)
        self.craft_total.setText(f"Себестоимость партии: {fmt(round(total))} $")
        self.craft_unit.setText(f"Себестоимость 1 шт.: {fmt(round(unit))} $")

    def load_craft(self, rows_in, output=1):
        for row in list(self.craft_rows):
            row["widget"].hide()
            row["widget"].deleteLater()
        self.craft_rows.clear()
        for name, price, qty in rows_in:
            self._add_craft_row(name, price, qty)
        self.craft_output.setText(str(max(1, int(output or 1))))
        self._recalc_craft()

    # --- окупаемость ---
    def _update_pay(self, *_):
        price = max(0.0, num(self.pay_price.text()))
        income = max(0.0, num(self.pay_income.text()))
        expense = max(0.0, num(self.pay_expense.text()))
        net, days, month = ht.payback(price, income, expense)
        pal = self._pal()
        if days is None:
            self.pay_main.setText("Не окупается: расходы съедают весь доход")
            self.pay_main.setStyleSheet(f"font-weight:600;font-size:16px;color:{pal['red']};")
        elif days == 0:
            self.pay_main.setText("Укажи цену покупки")
            self.pay_main.setStyleSheet(f"font-weight:600;font-size:16px;color:{pal['dim']};")
        else:
            self.pay_main.setText(
                f"Окупится за {int(round(days))} дн. (~{days / 30.0:.1f} мес.)")
            color = pal["green"] if net > 0 else pal["text"]
            self.pay_main.setStyleSheet(f"font-weight:600;font-size:16px;color:{color};")
        self.pay_sub.setText(
            f"Чистыми в день: {fmt(round(net))} $ · за 30 дней: {fmt(round(month))} $")

    def refresh(self):
        self._update_flip()
        self._update_pay()
