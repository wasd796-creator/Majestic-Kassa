"""Вкладка «Крафты»: карточки крафтов мастерской и построек с шансами и фото рынка."""
from __future__ import annotations

import queue
import threading

from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QComboBox, QFrame, QGridLayout, QHBoxLayout,
    QLabel, QLineEdit, QProgressBar, QPushButton, QScrollArea, QSizePolicy,
    QSpinBox, QVBoxLayout, QWidget,
)

import wiki_helper as wh

from ..frameless import FramelessDialog
from .cooking_tab import (
    ElidedLabel, _placeholder, fmt_int, fmt_money, load_price_data,
)
from .market_page import pil_to_pixmap

CRAFT_CARD_HEIGHT = 206
BUILD_CARD_HEIGHT = 158
CHUNK = 2


class CraftGrid(QWidget):
    """2 колонки на широком окне, 1 — на узком; высоты карточек фиксированные."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(12)
        self.grid.setVerticalSpacing(12)
        self.cards = []
        self._cols = 0
        self._stretch_rows = 0

    @staticmethod
    def _columns(width):
        return 2 if max(1, width) >= 880 else 1

    def clear(self):
        while self.grid.count():
            self.grid.takeAt(0)
        for card in self.cards:
            card.hide()
            card.deleteLater()
        self.cards = []
        self._stretch_rows = 0

    def add_cards(self, cards):
        new_cards = list(cards)
        if not new_cards:
            return
        start = len(self.cards)
        for card in new_cards:
            card.setSizePolicy(QSizePolicy.Policy.Expanding,
                               QSizePolicy.Policy.Fixed)
            self.cards.append(card)
        cols = self._columns(self.width())
        if cols != self._cols:
            self._relayout(cols)
            return
        for i, card in enumerate(new_cards, start=start):
            self.grid.addWidget(card, i // cols, i % cols)
        self._update_stretch(cols)

    def _update_stretch(self, cols):
        for c in range(2):
            self.grid.setColumnStretch(c, 1 if c < cols else 0)
        row_count = (len(self.cards) + cols - 1) // cols
        last = max(self._stretch_rows, row_count)
        for r in range(last + 1):
            self.grid.setRowStretch(r, 1 if r == row_count else 0)
        self._stretch_rows = row_count

    def _relayout(self, cols):
        while self.grid.count():
            self.grid.takeAt(0)
        for i, card in enumerate(self.cards):
            self.grid.addWidget(card, i // cols, i % cols)
        self._cols = cols
        self._update_stretch(cols)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        cols = self._columns(self.width())
        if cols != self._cols:
            self._relayout(cols)


class CraftChancePanel(QFrame):
    """Шансы Стандарт/Premium по уровням: 1м/2м/3м с полосками прогресса."""

    def __init__(self, std_map, prem_map, parent=None):
        super().__init__(parent)
        self.setObjectName("craftChance")
        grid = QGridLayout(self)
        grid.setContentsMargins(8, 6, 8, 6)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(4)
        levels = sorted(set(std_map or {}) | set(prem_map or {}))[:3]
        rows = (("Стандарт", std_map or {}, "craftChanceStd"),
                ("Premium", prem_map or {}, "craftChancePrem"))
        for r, (title, cmap, obj) in enumerate(rows):
            label = QLabel(title)
            label.setObjectName(obj)
            grid.addWidget(label, r, 0, Qt.AlignmentFlag.AlignVCenter)
            for c, lvl in enumerate(levels, start=1):
                value = cmap.get(lvl)
                cell = QVBoxLayout()
                cell.setContentsMargins(0, 0, 0, 0)
                cell.setSpacing(2)
                top = QHBoxLayout()
                top.setContentsMargins(0, 0, 0, 0)
                top.setSpacing(4)
                lvl_lbl = QLabel(f"{lvl}м")
                lvl_lbl.setObjectName("craftLvl")
                top.addWidget(lvl_lbl)
                top.addStretch(1)
                pct = QLabel(f"{value:g}%" if value is not None else "—")
                pct.setObjectName("craftPct")
                top.addWidget(pct)
                cell.addLayout(top)
                bar = QProgressBar()
                bar.setObjectName("craftBar")
                bar.setRange(0, 100)
                bar.setValue(int(round(value or 0)))
                bar.setTextVisible(False)
                bar.setFixedHeight(6)
                cell.addWidget(bar)
                grid.addLayout(cell, r, c)
        for c in range(1, len(levels) + 1):
            grid.setColumnStretch(c, 1)


def _ingredient_rows(row):
    rows = row.get("ingredient_rows")
    if rows:
        return rows
    return [{"name": n, "qty": q, "id": None}
            for n, q in row.get("ingredients") or []]


class CraftCard(QFrame):
    def __init__(self, tab, row):
        super().__init__()
        self.tab = tab
        self.row = row
        kind = row.get("kind")
        self.setObjectName("card")
        self.setFixedHeight(
            CRAFT_CARD_HEIGHT if kind == "craft" else BUILD_CARD_HEIGHT)

        name = str(row.get("name") or "Крафт")
        note = str(row.get("note") or "").strip()
        ing_rows = _ingredient_rows(row)
        ing_text = ", ".join(
            f"{i.get('name') or ''} ×{int(i.get('qty') or 0)}" for i in ing_rows)
        tooltip = "\n".join(
            part for part in (name, note,
                              ("Состав: " + ing_text) if ing_text else "") if part)
        self.setToolTip(tooltip)

        root = QHBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(14)

        size = 96
        photo = QLabel()
        photo.setFixedSize(size, size)
        photo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        photo.setPixmap(_placeholder(size, "items"))
        photo.setToolTip(tooltip)
        root.addWidget(photo, 0, Qt.AlignmentFlag.AlignTop)
        tab.request_image(name, photo, size, item_id=tab.item_id(name))

        right = QVBoxLayout()
        right.setSpacing(5)

        title_row = QHBoxLayout()
        title_row.setSpacing(6)
        output = int(row.get("output") or 1)
        title_text = f"{name} ×{output}" if kind == "craft" and output > 1 else name
        title = ElidedLabel(title_text)
        title.setObjectName("craftTitle")
        title.setToolTip(tooltip)
        title_row.addWidget(title, 1)
        more_btn = QPushButton("Подробнее")
        more_btn.setObjectName("craftMoreBtn")
        more_btn.setToolTip("Ресурсы, стоимость и расчёт количества крафтов")
        more_btn.clicked.connect(
            lambda _=False, r=row: tab.open_details(r))
        title_row.addWidget(more_btn)
        copy_btn = QPushButton("⧉")
        copy_btn.setObjectName("craftIconBtn")
        copy_btn.setFixedSize(24, 24)
        copy_btn.setToolTip("Копировать состав крафта")
        copy_btn.clicked.connect(lambda _=False, r=row: tab.copy_recipe(r))
        title_row.addWidget(copy_btn)
        right.addLayout(title_row)

        if note:
            desc = QLabel(note)
            desc.setObjectName("muted")
            desc.setWordWrap(True)
            desc.setMaximumHeight(34)
            desc.setSizePolicy(QSizePolicy.Policy.Ignored,
                               QSizePolicy.Policy.Preferred)
            desc.setToolTip(tooltip)
            right.addWidget(desc)

        chips = QHBoxLayout()
        chips.setSpacing(6)
        station = str(row.get("station") or "").strip()
        if station:
            chips.addWidget(self._chip(station, "craftChip"))
        time_text = str(row.get("time") or "").strip()
        if time_text and time_text != "—":
            chips.addWidget(self._chip(f"⏱ {time_text}", "craftChip"))
        price = int(row.get("price") or 0)
        if price > 0:
            chips.addWidget(self._chip(
                fmt_int(price) + " $", "craftChipPrice"))
        chips.addStretch(1)
        right.addLayout(chips)

        std_map = row.get("chance_standard") or {}
        prem_map = row.get("chance_premium") or {}
        if std_map or prem_map:
            right.addWidget(CraftChancePanel(std_map, prem_map))
        if ing_text:
            ing = ElidedLabel("Состав: " + ing_text)
            ing.setObjectName("muted")
            ing.setStyleSheet("font-size:11px;")
            ing.setToolTip(tooltip)
            right.addWidget(ing)
        right.addStretch(1)
        root.addLayout(right, 1)

    @staticmethod
    def _chip(text, obj_name):
        label = QLabel(text)
        label.setObjectName(obj_name)
        return label


class CraftDetailDialog(FramelessDialog):
    """Окно крафта: ресурсы, цены, стоимость крафта и попытки «в ноль»."""

    def __init__(self, tab, row, parent=None):
        super().__init__(parent)
        self.tab = tab
        self.row = row
        name = str(row.get("name") or "Крафт")
        self.name = name
        self.prices = tab.price_map()
        self.setWindowTitle(name)
        self.setModal(True)
        self.resize(680, 640)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(10)

        top = QHBoxLayout()
        top.setSpacing(12)
        photo = QLabel()
        photo.setFixedSize(72, 72)
        photo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        photo.setPixmap(_placeholder(72, "items"))
        top.addWidget(photo, 0, Qt.AlignmentFlag.AlignTop)
        tab.request_image(name, photo, 72, item_id=tab.item_id(name))
        head = QVBoxLayout()
        head.setSpacing(4)
        title = QLabel(name)
        title.setObjectName("pageTitle")
        title.setWordWrap(True)
        head.addWidget(title)
        note = str(row.get("note") or "").strip()
        if note:
            desc = QLabel(note)
            desc.setObjectName("muted")
            desc.setWordWrap(True)
            head.addWidget(desc)
        chips = QHBoxLayout()
        chips.setSpacing(6)
        station = str(row.get("station") or "").strip()
        if station:
            chips.addWidget(self._chip(station, "craftChip"))
        time_text = str(row.get("time") or "").strip()
        if time_text and time_text != "—":
            chips.addWidget(self._chip(f"⏱ {time_text}", "craftChip"))
        fee = int(row.get("price") or 0)
        if fee > 0:
            chips.addWidget(self._chip(fmt_money(fee), "craftChipPrice"))
        chips.addStretch(1)
        head.addLayout(chips)
        top.addLayout(head, 1)
        lay.addLayout(top)

        controls = QHBoxLayout()
        controls.setSpacing(8)
        need_cap = QLabel("Крафтов (попыток):")
        need_cap.setObjectName("muted")
        controls.addWidget(need_cap)
        self.need_spin = QSpinBox()
        self.need_spin.setRange(1, 99999)
        self.need_spin.setValue(10 if row.get("kind") == "craft" else 1)
        self.need_spin.valueChanged.connect(self._recalc)
        controls.addWidget(self.need_spin)
        controls.addSpacing(10)
        chance_cap = QLabel("Шанс:")
        chance_cap.setObjectName("muted")
        controls.addWidget(chance_cap)
        self.chance_combo = QComboBox()
        for label, pct in self._chance_options(row):
            self.chance_combo.addItem(label, pct)
        self.chance_combo.currentIndexChanged.connect(self._recalc)
        controls.addWidget(self.chance_combo, 1)
        lay.addLayout(controls)

        cap = QLabel("РЕСУРСЫ НА 1 КРАФТ")
        cap.setObjectName("kpiLabel")
        lay.addWidget(cap)
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(4)
        grid.setColumnStretch(0, 1)
        for col, text in enumerate(("Ресурс", "Кол-во", "Цена/шт", "Сумма")):
            hdr = QLabel(text)
            hdr.setObjectName("muted")
            if col:
                hdr.setAlignment(Qt.AlignmentFlag.AlignRight
                                 | Qt.AlignmentFlag.AlignVCenter)
            grid.addWidget(hdr, 0, col)
        for i, ing in enumerate(_ingredient_rows(row), start=1):
            ing_name = str(ing.get("name") or "")
            qty = int(ing.get("qty") or 0)
            unit = float(self.prices.get(ing_name) or 0.0)
            left = QLabel(ing_name)
            grid.addWidget(left, i, 0)
            qty_lbl = QLabel(f"×{qty}")
            qty_lbl.setAlignment(Qt.AlignmentFlag.AlignRight
                                 | Qt.AlignmentFlag.AlignVCenter)
            grid.addWidget(qty_lbl, i, 1)
            unit_lbl = QLabel(fmt_money(unit) if unit > 0 else "—")
            unit_lbl.setAlignment(Qt.AlignmentFlag.AlignRight
                                  | Qt.AlignmentFlag.AlignVCenter)
            grid.addWidget(unit_lbl, i, 2)
            sum_lbl = QLabel(fmt_money(unit * qty) if unit > 0 else "—")
            sum_lbl.setAlignment(Qt.AlignmentFlag.AlignRight
                                 | Qt.AlignmentFlag.AlignVCenter)
            grid.addWidget(sum_lbl, i, 3)
        lay.addLayout(grid)

        summary = QGridLayout()
        summary.setHorizontalSpacing(12)
        summary.setVerticalSpacing(4)
        summary.setColumnStretch(1, 1)
        self.total_lbl = self._summary_row(summary, 0, "Итого за 1 крафт")
        self.zero_lbl = self._summary_row(
            summary, 1, "Нужно для выхода в 0")
        self.plus_lbl = self._summary_row(
            summary, 2, "Нужно для выхода в +")
        self.expected_lbl = self._summary_row(
            summary, 3, "Ожидается за N попыток")
        lay.addLayout(summary)

        self.note_lbl = QLabel(
            "Выход в 0 — прибыль ≥ 0, выход в + — прибыль > 0. Удачные "
            "попытки считаются от затрат на N попыток и средней цены продажи "
            "предмета; в скобках — сколько всего попыток нужно при выбранном "
            "шансе. Цены — по рынку текущего сервера.")
        self.note_lbl.setObjectName("muted")
        self.note_lbl.setWordWrap(True)
        lay.addWidget(self.note_lbl)
        lay.addStretch(1)

        buttons = QHBoxLayout()
        copy_btn = QPushButton("Копировать состав")
        copy_btn.setObjectName("segButton")
        copy_btn.clicked.connect(lambda _=False: tab.copy_recipe(row))
        buttons.addWidget(copy_btn)
        buttons.addStretch(1)
        close_btn = QPushButton("Закрыть")
        close_btn.setObjectName("segButton")
        close_btn.clicked.connect(self.accept)
        buttons.addWidget(close_btn)
        lay.addLayout(buttons)

        self._recalc()

    @staticmethod
    def _chance_options(row):
        opts = []
        for tag, key in (("Стандарт", "chance_standard"),
                         ("Premium", "chance_premium")):
            cmap = row.get(key) or {}
            for lvl in sorted(cmap):
                opts.append((f"{tag} · {lvl} ур. — {float(cmap[lvl]):g}%",
                             float(cmap[lvl])))
        if not opts:
            pct = max(1.0, min(100.0, float(row.get("chance") or 100.0)))
            opts.append((f"Базовый шанс — {pct:g}%", pct))
        return opts

    @staticmethod
    def _chip(text, obj_name):
        label = QLabel(text)
        label.setObjectName(obj_name)
        return label

    @staticmethod
    def _summary_row(grid, row, caption):
        cap = QLabel(caption)
        cap.setObjectName("muted")
        grid.addWidget(cap, row, 0)
        val = QLabel("—")
        val.setAlignment(Qt.AlignmentFlag.AlignRight
                         | Qt.AlignmentFlag.AlignVCenter)
        val.setWordWrap(True)
        val.setSizePolicy(QSizePolicy.Policy.Ignored,
                          QSizePolicy.Policy.Preferred)
        val.setStyleSheet("font-weight:700;font-size:13px;")
        grid.addWidget(val, row, 1)
        val._caption = cap
        return val

    def _recalc(self):
        chance = self.chance_combo.currentData()
        planned = int(self.need_spin.value())
        self.expected_lbl._caption.setText(f"Ожидается за {planned} попыток")
        bd = wh.craft_breakdown(self.row, self.prices, planned, chance)
        total_text = fmt_money(bd["total_cost"])
        if bd["missing"]:
            total_text += f" (без {bd['missing']} поз.)"
        fee = bd["fee"]
        self.total_lbl.setText(
            f"{total_text} · ресурсы {fmt_money(bd['resources_cost'])}"
            + (f" + работа {fmt_money(fee)}" if fee > 0 else ""))
        if bd["need_zero"] is None:
            self.zero_lbl.setText("нет цены продажи предмета")
            self.plus_lbl.setText("нет цены продажи предмета")
        else:
            self.zero_lbl.setText(
                f"{bd['need_zero']} удачных крафтов "
                f"(≈{bd['attempts_zero']} попыток всего с учётом провалов "
                f"при шансе {bd['chance']:g}%)")
            self.plus_lbl.setText(
                f"{bd['need_plus']} удачных крафтов "
                f"(≈{bd['attempts_plus']} попыток всего с учётом провалов "
                f"при шансе {bd['chance']:g}%)")
        expected = (f"{bd['expected_successes']:.1f} удачных → "
                    f"{bd['expected_items']:.1f} шт.")
        if bd["sell_price"] > 0:
            profit = bd["expected_profit"]
            sign = "+" if profit >= 0 else "−"
            expected += f", прибыль {sign}{fmt_money(abs(profit))}"
        else:
            expected += ", цена продажи не найдена"
        self.expected_lbl.setText(expected)


class CraftTab(QWidget):
    def __init__(self, storage, seed, parent=None):
        super().__init__(parent)
        self.storage = storage
        self._item_images = wh.seed_item_images(seed)
        rows = wh.seed_crafts(seed)
        self.groups = {
            "craft": [r for r in rows if r.get("kind") == "craft"],
            "build": [r for r in rows if r.get("kind") == "build"],
        }
        self.kind = "craft"
        self._activated = False
        self._price_cache = {}
        self._market_images = {}
        self._market_ids = {}
        self._market_keys = []
        self._url_cache = {}
        self._img_cache = None
        self._img_lock = threading.Lock()
        self._img_q = queue.Queue()
        self._img_targets = {}
        self._pending_rows = []
        self._pending_idx = 0
        self._filter_key = None
        self._build_timer = QTimer(self)
        self._build_timer.setSingleShot(True)
        self._build_timer.setInterval(0)
        self._build_timer.timeout.connect(self._build_chunk)
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(180)
        self._search_timer.timeout.connect(self._apply_filters)
        self._img_timer = QTimer(self)
        self._img_timer.setInterval(120)
        self._img_timer.timeout.connect(self._poll_images)
        self._img_timer.start()
        _placeholder(96, "items")
        _placeholder(72, "items")
        # прогрев импорта PIL/кеша в фоне, чтобы первое открытие не подвисало
        threading.Thread(target=self._get_image_cache, daemon=True).start()
        self._build()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 10, 0, 0)
        root.setSpacing(8)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.search = QLineEdit()
        self.search.setPlaceholderText(
            "Поиск по крафтам, станциям и ингредиентам…")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(
            lambda _t: self._search_timer.start() if self._activated else None)
        bar.addWidget(self.search, 1)
        self.kind_group = QButtonGroup(self)
        self.kind_group.setExclusive(True)
        self.kind_buttons = {}
        for key, title in (("craft", "Крафт мастерской"),
                           ("build", "Крафт помещения своб. назначения")):
            btn = QPushButton(title)
            btn.setObjectName("segButton")
            btn.setCheckable(True)
            btn.setChecked(key == self.kind)
            btn.clicked.connect(lambda _=False, k=key: self._set_kind(k))
            self.kind_group.addButton(btn)
            self.kind_buttons[key] = btn
            bar.addWidget(btn)
        root.addLayout(bar)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.grid = CraftGrid()
        self.scroll.setWidget(self.grid)
        root.addWidget(self.scroll, 1)

        self.empty = QLabel("Ничего не найдено. Измените запрос или раздел.")
        self.empty.setObjectName("muted")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setMinimumHeight(90)
        self.empty.hide()
        root.addWidget(self.empty, 1)

    def activate(self):
        if self._activated:
            return
        self._activated = True
        self._reload_data()
        self._apply_filters()

    def refresh(self):
        if not self._activated or self._pending_idx < len(self._pending_rows):
            return
        old = (self._price_cache, self._market_images, self._market_ids)
        self._reload_data()
        if old != (self._price_cache, self._market_images, self._market_ids):
            self._apply_filters()

    def _set_kind(self, key):
        if key == self.kind:
            return
        self.kind = key
        if self._activated:
            self._apply_filters()

    def copy_recipe(self, row):
        lines = [str(row.get("name") or "")]
        for ing in _ingredient_rows(row):
            lines.append(
                f"{ing.get('name') or ''} — {int(ing.get('qty') or 0)} шт.")
        QApplication.clipboard().setText("\n".join(lines))

    def open_details(self, row):
        dlg = CraftDetailDialog(self, row, self)
        dlg.exec()

    # --- данные и карточки ---
    def _reload_data(self):
        names = set()
        for rows in self.groups.values():
            for row in rows:
                names.add(str(row.get("name") or ""))
                for ing in _ingredient_rows(row):
                    names.add(str(ing.get("name") or ""))
        names.discard("")
        self._price_cache, self._market_images, self._market_ids = (
            load_price_data(self.storage, names))
        self._market_keys = sorted(self._market_ids, key=len)
        self._url_cache = {}

    def price_map(self):
        return {name: float(val[2] or 0.0)
                for name, val in self._price_cache.items()
                if val and val[2] > 0}

    def price_of(self, name):
        val = self._price_cache.get(str(name or ""))
        return float(val[2] or 0.0) if val else 0.0

    def item_id(self, name):
        key = self._market_key(name)
        if not key:
            return ""
        ident = self._market_ids.get(key)
        if ident:
            return str(ident)
        for candidate in self._market_keys:
            if key in candidate:
                return str(self._market_ids.get(candidate) or "")
        return ""

    def _market_key(self, name):
        try:
            return self.storage.bk.market_item_key(name)
        except Exception:
            return ""

    def _apply_filters(self, force=False):
        if not self._activated:
            return
        query = self.search.text().strip().casefold().replace("ё", "е")
        key = (self.kind, query)
        if (not force and key == self._filter_key
                and (self.grid.cards or self._pending_rows)):
            return
        self._filter_key = key
        rows = []
        for row in self.groups.get(self.kind) or []:
            if query:
                hay = " ".join([
                    str(row.get("name") or ""), str(row.get("station") or ""),
                    str(row.get("note") or ""),
                    " ".join(f"{n} {q}" for n, q in row.get("ingredients") or []),
                ]).casefold().replace("ё", "е")
                if query not in hay:
                    continue
            rows.append(row)
        self._build_timer.stop()
        self._img_targets.clear()
        self._pending_rows = rows
        self._pending_idx = 0
        self.grid.clear()
        self.scroll.setVisible(bool(rows))
        self.empty.setVisible(not rows)
        if not rows:
            return
        self._build_timer.start()

    def _build_chunk(self):
        if self._pending_idx >= len(self._pending_rows):
            return
        end = min(len(self._pending_rows), self._pending_idx + CHUNK)
        cards = [CraftCard(self, row)
                 for row in self._pending_rows[self._pending_idx:end]]
        self._pending_idx = end
        self.grid.add_cards(cards)
        if self._pending_idx < len(self._pending_rows):
            self._build_timer.start()

    # --- фото: рынок (API) -> Wiki -> CDN по id предмета ---
    def _get_image_cache(self):
        if self._img_cache is not None:
            return self._img_cache
        with self._img_lock:
            if self._img_cache is None:
                try:
                    import image_cache as _ic
                    self._img_cache = _ic.ImageCache(
                        self.storage.root / "cache" / "images", workers=4)
                except Exception:
                    self._img_cache = None
        return self._img_cache

    def _image_urls(self, name, item_id=None):
        ident = str(item_id or self.item_id(name) or "").strip()
        key = (name.strip().casefold(), ident)
        if key in self._url_cache:
            return self._url_cache[key]
        bk = self.storage.bk
        raw = []
        item_url = self._item_images.get(wh.item_key(name), "")
        if item_url:
            raw.append(item_url)
        try:
            market_url = self._market_images.get(bk.market_item_key(name), "")
        except Exception:
            market_url = ""
        kassa = getattr(self.storage, "kassa", None)
        if kassa is not None and name:
            try:
                wkey = bk.wiki_image_key(name)
                row = kassa.db.execute(
                    "SELECT url FROM wiki_images_map WHERE name_key=?",
                    (wkey,)).fetchone() if wkey else None
                wiki_url = str(row["url"] or "").strip() if row else ""
            except Exception:
                wiki_url = ""
            if wiki_url:
                raw.append(wiki_url)
        if ident and ident.lower() not in ("none", "null"):
            try:
                url = bk.market_cdn_url(ident, "items")
                if not url:
                    url = bk.market_item_cdn_url(ident)
                if url:
                    raw.append(url)
            except Exception:
                pass
        if market_url:
            raw.append(market_url)
        try:
            urls = tuple(bk.market_image_candidates(raw, "", "items"))
        except Exception:
            urls = tuple(dict.fromkeys(u for u in raw if u))
        # медленные/закрытые анти-ботом URL Fletcher — только в последнюю очередь
        urls = (tuple(u for u in urls if "fletcher-wiki.ru" not in u)
                + tuple(u for u in urls if "fletcher-wiki.ru" in u))
        self._url_cache[key] = urls
        return urls

    def request_image(self, name, label, size=96, item_id=None):
        if not name:
            return
        urls = self._image_urls(name, item_id)
        if not urls:
            return
        cache = self._get_image_cache()
        if cache is None:
            return
        key = (urls, int(size))
        self._img_targets.setdefault(key, []).append(label)
        try:
            cache.load_async(
                list(urls), int(size), "items",
                lambda image, k=key: self._img_q.put((k, image)))
        except Exception:
            pass

    def _poll_images(self):
        for _ in range(30):
            try:
                key, image = self._img_q.get_nowait()
            except queue.Empty:
                break
            pix = pil_to_pixmap(image)
            if pix is None or pix.isNull():
                continue
            labels = self._img_targets.pop(key, [])
            for lbl in labels:
                try:
                    size = lbl.width()
                    lbl.setPixmap(pix.scaled(
                        size, lbl.height(),
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation))
                except RuntimeError:
                    pass
