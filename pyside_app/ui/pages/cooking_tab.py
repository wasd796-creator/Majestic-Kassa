"""Вкладка «Готовка»: карточки блюд, фильтры, цены, мультиготовка и таймеры."""
from __future__ import annotations

import json
import queue
import threading
from bisect import bisect_left
from datetime import datetime, timedelta

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QCheckBox, QComboBox, QFrame, QGridLayout,
    QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea,
    QSizePolicy, QSlider, QSpinBox, QStackedWidget, QVBoxLayout, QWidget,
)

import wiki_helper as wh

from .market_page import draw_placeholder, pil_to_pixmap

MOD_COUNT = 3
CARD_CHUNK = 1
_PLACEHOLDERS = {}


def _placeholder(size, category="items"):
    key = (int(size), category)
    pix = _PLACEHOLDERS.get(key)
    if pix is None:
        pix = draw_placeholder(size, category)
        _PLACEHOLDERS[key] = pix
    return pix


def load_price_data(storage, names):
    """(цены, картинки, id предметов) рынка текущего сервера + Fletcher minmax."""
    price_cache = {}
    market_images = {}
    market_ids = {}
    try:
        from ...core.storage import load_seed as load_seed_file
        flet = load_seed_file("fletcher_seed") or {}
    except Exception:
        flet = {}
    for row in flet.get("minmax") or []:
        name = str(row.get("name") or "").strip()
        if not name:
            continue
        lo = _fnum(row.get("min"))
        hi = _fnum(row.get("max"))
        if lo <= 0 and hi <= 0:
            continue
        if hi < lo:
            lo, hi = hi, lo
        price_cache[name] = (lo, hi, (lo + hi) / 2.0, "fletcher")
    kassa = storage.kassa
    if kassa is None:
        return price_cache, market_images, market_ids
    try:
        server = str(storage.config_get("default_server_id", "RU1") or "RU1")
    except Exception:
        server = "RU1"
    clean_names = {str(n or "") for n in names}
    clean_names.discard("")
    bk = storage.bk
    try:
        db_rows = kassa.db.execute(
            "SELECT item_name, item_id, min_price, avg_price, max_price, image_url "
            "FROM market_prices WHERE server_id=?", (server,)).fetchall()
    except Exception:
        db_rows = []
    by_key = {}
    for row in db_rows:
        key = bk.market_item_key(row["item_name"])
        if not key:
            continue
        image_url = str(row["image_url"] or "").strip()
        if image_url and key not in market_images:
            market_images[key] = image_url
        ident = str(row["item_id"] or "").strip()
        if ident and key not in market_ids:
            market_ids[key] = ident
        prev = by_key.get(key)
        if prev is None or _fnum(row["avg_price"]) > _fnum(prev["avg_price"]):
            by_key[key] = row
    keys_by_len = sorted(by_key, key=len)
    key_lens = [len(k) for k in keys_by_len]
    for name in clean_names:
        key = bk.market_item_key(name)
        if not key:
            continue
        row = by_key.get(key)
        if row is None:
            # Кандидат короче искомого ключа не может его содержать.
            for candidate in keys_by_len[bisect_left(key_lens, len(key)):]:
                if key in candidate:
                    row = by_key[candidate]
                    break
        if row is None:
            continue
        lo = _fnum(row["min_price"])
        hi = _fnum(row["max_price"])
        avg = _fnum(row["avg_price"])
        if hi <= 0 and avg > 0:
            hi = avg
        if lo <= 0 and avg > 0:
            lo = avg
        if hi < lo:
            lo, hi = hi, lo
        if avg <= 0:
            avg = (lo + hi) / 2.0
        if hi > 0:
            price_cache[name] = (lo, hi, avg, "market")
    return price_cache, market_images, market_ids


def _fnum(value):
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def fmt_int(value):
    return f"{int(round(float(value or 0))):,}".replace(",", " ")


def fmt_money(value):
    return fmt_int(value) + " $"


def fmt_range(lo, hi):
    if hi <= 0 and lo <= 0:
        return "—"
    if hi < lo:
        lo, hi = hi, lo
    return f"{fmt_int(lo)} – {fmt_int(hi)} $"


def fmt_countdown(seconds):
    seconds = max(0, int(seconds))
    hours, rest = divmod(seconds, 3600)
    minutes, sec = divmod(rest, 60)
    if hours:
        return f"{hours:02d}:{minutes:02d}:{sec:02d}"
    return f"{minutes:02d}:{sec:02d}"


def _repolish(widget):
    try:
        widget.style().unpolish(widget)
        widget.style().polish(widget)
    except Exception:
        pass


class ElidedLabel(QLabel):
    """Однострочная надпись с многоточием: длинный текст не раздувает карточку."""

    def __init__(self, text="", parent=None):
        super().__init__(parent)
        self._full = ""
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setText(text)

    def setText(self, text):
        self._full = str(text or "")
        self._elide()

    def _elide(self):
        width = max(0, self.width() - 2)
        super().setText(self.fontMetrics().elidedText(
            self._full, Qt.TextElideMode.ElideRight, width))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._elide()

    def minimumSizeHint(self):
        return QSize(0, super().minimumSizeHint().height())


class CookGrid(QWidget):
    """Сетка карточек: 2 колонки на широком окне, 1 — на узком; высоты в ряду равны."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(12)
        self.grid.setVerticalSpacing(12)
        self.cards = []
        self._cols = 0
        self._stretch_rows = 0

    def clear(self):
        while self.grid.count():
            self.grid.takeAt(0)
        for card in self.cards:
            card.hide()
            card.deleteLater()
        self.cards = []
        self._stretch_rows = 0

    def set_cards(self, cards):
        self.clear()
        self.add_cards(cards)

    def add_cards(self, cards):
        new_cards = list(cards)
        if not new_cards:
            return
        start = len(self.cards)
        for card in new_cards:
            card.setSizePolicy(QSizePolicy.Policy.Expanding,
                               QSizePolicy.Policy.Expanding)
            self.cards.append(card)
        cols = 2 if max(1, self.width()) >= 760 else 1
        if self._cols != cols:
            self._relayout()
            return
        for i, card in enumerate(new_cards, start=start):
            self.grid.addWidget(card, i // cols, i % cols)
        self._update_stretch(cols)

    def _update_stretch(self, cols):
        for c in range(2):
            self.grid.setColumnStretch(c, 1 if c < cols else 0)
        row_count = (len(self.cards) + cols - 1) // cols
        last = max(getattr(self, "_stretch_rows", 0), row_count)
        for r in range(last + 1):
            self.grid.setRowStretch(r, 1 if r == row_count else 0)
        self._stretch_rows = row_count

    def _relayout(self):
        cols = 2 if max(1, self.width()) >= 760 else 1
        while self.grid.count():
            self.grid.takeAt(0)
        for i, card in enumerate(self.cards):
            self.grid.addWidget(card, i // cols, i % cols)
        self._update_stretch(cols)
        self._cols = cols

    def resizeEvent(self, event):
        super().resizeEvent(event)
        cols = 2 if max(1, self.width()) >= 760 else 1
        if cols != self._cols:
            self._relayout()


class RecipeCard(QFrame):
    def __init__(self, tab, recipe, favorite):
        super().__init__()
        self.tab = tab
        self.recipe = recipe
        self.recipe_name = str(recipe.get("name") or "")
        self.setObjectName("card")

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        # --- шапка: фото, название/описание/методы, требования ---
        top = QHBoxLayout()
        top.setSpacing(10)
        photo = QLabel()
        photo.setFixedSize(64, 64)
        photo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        photo.setPixmap(_placeholder(64, "items"))
        top.addWidget(photo, 0, Qt.AlignmentFlag.AlignTop)
        tab.request_image(self.recipe_name, photo, 64,
                          item_id=self.recipe.get("id"))

        info = QVBoxLayout()
        info.setSpacing(3)
        title_row = QHBoxLayout()
        title_row.setSpacing(4)
        name = ElidedLabel(self.recipe_name or "Блюдо")
        name.setStyleSheet("font-size:15px;font-weight:700;")
        name.setToolTip(self._tooltip_text())
        title_row.addWidget(name, 1)
        self.star_btn = QPushButton("★" if favorite else "☆")
        self.star_btn.setObjectName("cookStarBtn")
        self.star_btn.setCheckable(True)
        self.star_btn.setChecked(bool(favorite))
        self.star_btn.setFixedSize(26, 26)
        self.star_btn.setToolTip("В избранное")
        self.star_btn.toggled.connect(self._toggle_favorite)
        title_row.addWidget(self.star_btn)
        info.addLayout(title_row)

        desc = QLabel(str(recipe.get("note") or "—"))
        desc.setObjectName("muted")
        desc.setWordWrap(True)
        desc.setMaximumHeight(54)
        desc.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        desc.setToolTip(self._tooltip_text())
        info.addWidget(desc)

        chips = QHBoxLayout()
        chips.setSpacing(4)
        methods = recipe.get("methods") or ()
        method_chip = ElidedLabel(" · ".join(str(m) for m in methods) or "Готовка")
        method_chip.setObjectName("cookChip")
        method_chip.setToolTip("Методы: " + ", ".join(str(m) for m in methods))
        chips.addWidget(method_chip, 1)
        buffs = recipe.get("buffs") or []
        if buffs:
            buff_chip = ElidedLabel("Бафф: " + ", ".join(str(b) for b in buffs))
            buff_chip.setObjectName("cookChipBuff")
            buff_chip.setToolTip(self._buff_text())
            chips.addWidget(buff_chip, 1)
        info.addLayout(chips)
        info.addStretch(1)
        top.addLayout(info, 1)

        req = QFrame()
        req.setObjectName("cookReq")
        req.setFixedWidth(168)
        req_lay = QVBoxLayout(req)
        req_lay.setContentsMargins(10, 8, 10, 8)
        req_lay.setSpacing(5)
        req_cap = QLabel("Требования")
        req_cap.setObjectName("kpiLabel")
        req_lay.addWidget(req_cap)
        cook_lvl = int(recipe.get("cook_level") or 0)
        kitchen_lvl = int(recipe.get("kitchen_level") or 0)
        req_lay.addWidget(self._req_row(
            f"Навык {cook_lvl} ур." if cook_lvl else "Навык не требуется"))
        req_lay.addWidget(self._req_row(
            f"Кухня {kitchen_lvl} ур." if kitchen_lvl else "Кухня не требуется"))
        top.addWidget(req, 0, Qt.AlignmentFlag.AlignTop)
        root.addLayout(top)

        # --- тело: ингредиенты слева, цена/время/таймер справа ---
        body = QHBoxLayout()
        body.setSpacing(10)

        ing_panel = QFrame()
        ing_panel.setObjectName("cookPanel")
        ing_lay = QVBoxLayout(ing_panel)
        ing_lay.setContentsMargins(8, 8, 8, 8)
        ing_lay.setSpacing(5)
        ing_head = QHBoxLayout()
        ing_cap = QLabel("ИНГРЕДИЕНТЫ")
        ing_cap.setObjectName("kpiLabel")
        ing_head.addWidget(ing_cap)
        ing_head.addStretch(1)
        rows = recipe.get("ingredient_rows") or [
            {"name": n, "qty": q, "source": ""}
            for n, q in recipe.get("ingredients") or ()
        ]
        count = QLabel(str(len(rows)))
        count.setObjectName("cookCount")
        ing_head.addWidget(count)
        ing_lay.addLayout(ing_head)
        for ing in rows:
            ing_lay.addWidget(self._ingredient_row(ing))
        ing_lay.addStretch(1)
        body.addWidget(ing_panel, 1)

        right = QVBoxLayout()
        right.setSpacing(5)
        price_head = QHBoxLayout()
        price_cap = QLabel("Цена в барах")
        price_cap.setObjectName("kpiLabel")
        price_head.addWidget(price_cap)
        price_head.addStretch(1)
        self.price_src = QLabel("")
        self.price_src.setObjectName("cookNote")
        price_head.addWidget(self.price_src)
        right.addLayout(price_head)

        price_box = QFrame()
        price_box.setObjectName("cookPanel")
        price_lay = QVBoxLayout(price_box)
        price_lay.setContentsMargins(8, 6, 8, 6)
        price_lay.setSpacing(4)
        self.std_row, self.price_std = self._price_row("Стандарт $")
        self.prem_row, self.price_prem = self._price_row("Premium $")
        price_lay.addWidget(self.std_row)
        price_lay.addWidget(self.prem_row)
        right.addWidget(price_box)

        time_head = QHBoxLayout()
        time_cap = QLabel("Время")
        time_cap.setObjectName("kpiLabel")
        time_head.addWidget(time_cap)
        time_head.addStretch(1)
        time_note = QLabel("Без учёта ускорений")
        time_note.setObjectName("cookNote")
        time_head.addWidget(time_note)
        right.addLayout(time_head)

        self.time_widgets = []
        for _ in range(MOD_COUNT):
            row_frame = QFrame()
            row_frame.setObjectName("cookTimeRow")
            row_lay = QHBoxLayout(row_frame)
            row_lay.setContentsMargins(8, 4, 8, 4)
            row_lay.setSpacing(6)
            qty_lbl = QLabel("")
            qty_lbl.setStyleSheet("font-weight:700;font-size:11px;")
            row_lay.addWidget(qty_lbl)
            time_lbl = QLabel("")
            time_lbl.setObjectName("muted")
            row_lay.addWidget(time_lbl)
            row_lay.addStretch(1)
            exp_lbl = QLabel("")
            exp_lbl.setObjectName("cookExp")
            row_lay.addWidget(exp_lbl)
            right.addWidget(row_frame)
            self.time_widgets.append((qty_lbl, time_lbl, exp_lbl))

        self.timer_btn = QPushButton("⏱  Поставить таймер")
        self.timer_btn.setObjectName("cookTimerBtn")
        self.timer_btn.clicked.connect(
            lambda _=False, r=recipe: self.tab.timer_click(r))
        right.addWidget(self.timer_btn)

        right_host = QWidget()
        right_host.setFixedWidth(212)
        right_host.setLayout(right)
        right_host.layout().setContentsMargins(0, 0, 0, 0)
        body.addWidget(right_host, 0)
        root.addLayout(body, 1)

        self.update_modifiers()
        self.update_timer()

    def _tooltip_text(self):
        parts = [self.recipe_name]
        if self.recipe.get("note"):
            parts.append(str(self.recipe["note"]))
        buffs = self._buff_text()
        if buffs:
            parts.append(buffs)
        return "\n".join(parts)

    def _buff_text(self):
        descs = self.recipe.get("buff_descs") or {}
        lines = []
        for buff in self.recipe.get("buffs") or []:
            text = str(descs.get(buff) or "").strip()
            lines.append(f"{buff}: {text}" if text else str(buff))
        return "\n".join(lines)

    @staticmethod
    def _req_row(text):
        lbl = QLabel(text)
        lbl.setObjectName("muted")
        lbl.setStyleSheet("font-size:11px;")
        return lbl

    def _ingredient_row(self, ing):
        name = str(ing.get("name") or "")
        qty = int(ing.get("qty") or 0)
        source = str(ing.get("source") or "")
        row = QFrame()
        row.setObjectName("cookRow")
        row.setFixedHeight(38)
        lay = QHBoxLayout(row)
        lay.setContentsMargins(6, 3, 4, 3)
        lay.setSpacing(6)
        thumb = QLabel()
        thumb.setFixedSize(28, 28)
        thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        thumb.setPixmap(_placeholder(28, "items"))
        lay.addWidget(thumb)
        self.tab.request_image(name, thumb, 28, item_id=ing.get("id"))
        texts = QVBoxLayout()
        texts.setSpacing(0)
        name_lbl = ElidedLabel(name)
        name_lbl.setStyleSheet("font-size:12px;font-weight:600;")
        name_lbl.setToolTip(name)
        texts.addWidget(name_lbl)
        src_lbl = ElidedLabel(source or "—")
        src_lbl.setObjectName("muted")
        src_lbl.setStyleSheet("font-size:10px;")
        src_lbl.setToolTip(source)
        texts.addWidget(src_lbl)
        lay.addLayout(texts, 1)
        qty_lbl = QLabel(f"x{qty}")
        qty_lbl.setObjectName("cookQty")
        lay.addWidget(qty_lbl)
        copy_btn = QPushButton("›")
        copy_btn.setObjectName("cookIconBtn")
        copy_btn.setToolTip("Копировать ингредиент")
        copy_btn.clicked.connect(
            lambda _=False, n=name, q=qty:
            QApplication.clipboard().setText(f"{n} — {q} шт."))
        lay.addWidget(copy_btn)
        return row

    @staticmethod
    def _price_row(tag):
        row = QFrame()
        row.setObjectName("cookPriceRow")
        row.setProperty("active", "false")
        lay = QHBoxLayout(row)
        lay.setContentsMargins(8, 5, 8, 5)
        lay.setSpacing(6)
        tag_lbl = QLabel(tag)
        tag_lbl.setObjectName("cookPriceTag")
        lay.addWidget(tag_lbl)
        lay.addStretch(1)
        value_lbl = ElidedLabel("—")
        value_lbl.setObjectName("cookPriceValue")
        value_lbl.setAlignment(Qt.AlignmentFlag.AlignRight
                               | Qt.AlignmentFlag.AlignVCenter)
        lay.addWidget(value_lbl)
        return row, value_lbl

    def _toggle_favorite(self, checked):
        self.star_btn.setText("★" if checked else "☆")
        self.tab.toggle_favorite(self.recipe_name, checked)
        if self.tab.view_mode == "favorites" and not checked:
            QTimer.singleShot(0, lambda: self.tab._apply_filters(force=True))

    def update_modifiers(self):
        rng = self.tab.dish_price_range(self.recipe)
        quality = self.tab.quality / 100.0
        if rng:
            lo, hi, source = rng
            std_lo, std_hi = lo * quality, hi * quality
            std_text = fmt_range(std_lo, std_hi)
            prem_text = fmt_range(std_lo * 1.25, std_hi * 1.25)
            self.price_std.setText(std_text)
            self.price_prem.setText(prem_text)
            self.price_std.setToolTip(std_text)
            self.price_prem.setToolTip(prem_text)
            self.price_src.setText("рынок" if source != "estimate"
                                   else "≈ по ингредиентам")
        else:
            self.price_std.setText("—")
            self.price_prem.setText("—")
            self.price_src.setText("нет цен")
        for row, active in ((self.std_row, not self.tab.premium),
                            (self.prem_row, self.tab.premium)):
            state = "true" if active else "false"
            if row.property("active") != state:
                row.setProperty("active", state)
                _repolish(row)
            tag = row.findChild(QLabel, "cookPriceTag")
            if tag is not None:
                if tag.property("active") != state:
                    tag.setProperty("active", state)
                    _repolish(tag)

        output = max(1, int(self.recipe.get("output") or 1))
        base_exp = int(self.recipe.get("exp") or 0)
        for i, (qty_lbl, time_lbl, exp_lbl) in enumerate(self.time_widgets):
            batches = i + 1
            qty_lbl.setText(f"x{output * batches} шт")
            minutes = wh.cook_minutes(self.recipe.get("minutes"), batches,
                                      self.tab.kitchen)
            time_lbl.setText(wh._fmt_minutes(minutes))
            exp_lbl.setText(f"+{base_exp * batches} EXP")

    def update_timer(self):
        state = self.tab.timer_state(self.recipe_name)
        if state:
            kind, text = state
            self.timer_btn.setText(text)
            running = "true" if kind == "running" else "false"
            self.timer_btn.setToolTip(
                "Нажмите, чтобы снять таймер" if kind == "running"
                else "Нажмите, чтобы запустить заново")
        else:
            self.timer_btn.setText("⏱  Поставить таймер")
            running = "false"
            self.timer_btn.setToolTip("Таймер на одну партию с учётом кухни")
        if self.timer_btn.property("running") != running:
            self.timer_btn.setProperty("running", running)
            _repolish(self.timer_btn)


class CookingTab(QWidget):
    def __init__(self, storage, seed, parent=None):
        super().__init__(parent)
        self.storage = storage
        self.recipes = wh.seed_recipes(seed)
        self._item_images = wh.seed_item_images(seed)
        self._price_cache = {}
        self._market_images = {}
        self._url_cache = {}
        self._img_cache = None
        self._img_lock = threading.Lock()
        self._img_q = queue.Queue()
        self._img_targets = {}
        self._pending_rows = []
        self._pending_idx = 0
        self._filter_key = None
        self.timers = {}
        self._activated = False
        self.view_mode = "table"
        self.favorites = self._load_favorites()
        self.quality = self._load_int("cook_quality", 100, 10, 100)
        self.kitchen = self._load_int("cook_kitchen", 1, 1, 5)
        self.premium = self._load_setting("cook_premium", "0") in ("1", "true", "True")
        _placeholder(64, "items")
        _placeholder(28, "items")
        self._build()
        self._build_timer = QTimer(self)
        self._build_timer.setSingleShot(True)
        self._build_timer.setInterval(0)
        self._build_timer.timeout.connect(self._build_chunk)
        self._img_timer = QTimer(self)
        self._img_timer.setInterval(120)
        self._img_timer.timeout.connect(self._poll_images)
        self._img_timer.start()
        self._clock = QTimer(self)
        self._clock.setInterval(1000)
        self._clock.timeout.connect(self._tick)
        self._clock.start()
        # прогрев импорта PIL/кеша в фоне, чтобы первое открытие не подвисало
        threading.Thread(target=self._get_image_cache, daemon=True).start()

    # --- настройки ---
    def _load_setting(self, key, default):
        try:
            value = self.storage.get_setting(key, default)
        except Exception:
            return default
        return default if value is None else value

    def _save_setting(self, key, value):
        try:
            self.storage.set_setting(key, str(value))
        except Exception:
            pass

    def _load_int(self, key, default, lo, hi):
        try:
            value = int(float(self._load_setting(key, default)))
        except (TypeError, ValueError):
            value = default
        return max(lo, min(hi, value))

    def _load_favorites(self):
        raw = self._load_setting("cook_favorites", "[]")
        try:
            data = json.loads(raw) if isinstance(raw, str) else raw
        except (TypeError, ValueError):
            data = []
        return {str(x) for x in (data or []) if x}

    # --- сборка ---
    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 10, 0, 0)
        root.setSpacing(10)

        head = QHBoxLayout()
        head.setSpacing(8)
        title = QLabel("Таблица и Калькулятор готовки")
        title.setObjectName("cookTitle")
        head.addWidget(title)
        head.addStretch(1)
        self.view_buttons = {}
        self.view_group = QButtonGroup(self)
        self.view_group.setExclusive(True)
        for key, text in (("table", "Таблица"), ("calc", "Калькулятор"),
                          ("favorites", "Избранное")):
            btn = QPushButton(text)
            btn.setObjectName("segButton")
            btn.setCheckable(True)
            btn.setChecked(key == "table")
            btn.clicked.connect(lambda _=False, k=key: self._on_view(k))
            self.view_group.addButton(btn)
            self.view_buttons[key] = btn
            head.addWidget(btn)
        root.addLayout(head)

        root.addLayout(self._build_modifiers())

        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_table_page())
        self.stack.addWidget(self._build_calc_page())
        root.addWidget(self.stack, 1)

    def _build_modifiers(self):
        row = QHBoxLayout()
        row.setSpacing(10)

        # качество
        quality_mod = QFrame()
        quality_mod.setObjectName("cookMod")
        ql = QVBoxLayout(quality_mod)
        ql.setContentsMargins(12, 9, 12, 9)
        ql.setSpacing(4)
        qtop = QHBoxLayout()
        qcap = QLabel("Качество блюда")
        qcap.setObjectName("cookModTitle")
        qtop.addWidget(qcap)
        qtop.addStretch(1)
        self.quality_value = QLabel(f"{self.quality}%")
        self.quality_value.setObjectName("cookModValue")
        qtop.addWidget(self.quality_value)
        ql.addLayout(qtop)
        qsub = QLabel("Влияет на расчёт цен")
        qsub.setObjectName("cookNote")
        ql.addWidget(qsub)
        self.quality_slider = QSlider(Qt.Orientation.Horizontal)
        self.quality_slider.setRange(10, 100)
        self.quality_slider.setSingleStep(5)
        self.quality_slider.setPageStep(10)
        self.quality_slider.setValue(self.quality)
        self.quality_slider.valueChanged.connect(self._on_quality)
        ql.addWidget(self.quality_slider)
        row.addWidget(quality_mod, 3)

        # уровень кухни
        kitchen_mod = QFrame()
        kitchen_mod.setObjectName("cookMod")
        kl = QVBoxLayout(kitchen_mod)
        kl.setContentsMargins(12, 9, 12, 9)
        kl.setSpacing(4)
        ktop = QHBoxLayout()
        kcap = QLabel("Уровень кухни")
        kcap.setObjectName("cookModTitle")
        ktop.addWidget(kcap)
        ktop.addStretch(1)
        self.kitchen_value = QLabel(f"{self.kitchen} ур.")
        self.kitchen_value.setObjectName("cookModValue")
        ktop.addWidget(self.kitchen_value)
        kl.addLayout(ktop)
        ksub = QLabel("Влияет на время готовки")
        ksub.setObjectName("cookNote")
        kl.addWidget(ksub)
        krow = QHBoxLayout()
        krow.setSpacing(4)
        self.level_buttons = {}
        for lvl in range(1, 6):
            btn = QPushButton(str(lvl))
            btn.setObjectName("cookLevelBtn")
            btn.setCheckable(True)
            btn.setChecked(lvl == self.kitchen)
            btn.clicked.connect(lambda _=False, l=lvl: self._on_kitchen(l))
            self.level_buttons[lvl] = btn
            krow.addWidget(btn, 1)
        kl.addLayout(krow)
        row.addWidget(kitchen_mod, 3)

        # премиум
        prem_mod = QFrame()
        prem_mod.setObjectName("cookMod")
        pl = QVBoxLayout(prem_mod)
        pl.setContentsMargins(12, 9, 12, 9)
        pl.setSpacing(4)
        pcap = QLabel("Бонус за 100 дней Premium")
        pcap.setObjectName("cookModTitle")
        pcap.setWordWrap(True)
        pl.addWidget(pcap)
        psub = QLabel("Влияет на премиум-цену (×1.25)")
        psub.setObjectName("cookNote")
        pl.addWidget(psub)
        self.premium_check = QCheckBox("Учитывать Premium-цену")
        self.premium_check.setChecked(self.premium)
        self.premium_check.toggled.connect(self._on_premium)
        pl.addWidget(self.premium_check)
        pl.addStretch(1)
        row.addWidget(prem_mod, 2)
        return row

    def _build_table_page(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)

        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(8)
        self.sort_combo = self._combo([
            ("none", "Без сортировки"),
            ("level", "Сначала низкий навык"),
            ("time", "Сначала быстрые"),
            ("price", "Сначала дорогие"),
            ("exp", "Больше опыта"),
            ("name", "По названию А–Я"),
        ])
        self.skill_combo = self._combo(
            [("all", "Навык: все")]
            + [(str(lvl), f"Повар {lvl} ур.") for lvl in range(1, 10)])
        self.kitchen_combo = self._combo(
            [("all", "Кухня: все"), ("none", "Без кухни")]
            + [(str(lvl), f"Кухня {lvl} ур.") for lvl in range(1, 6)])
        methods = sorted({str(m) for r in self.recipes
                          for m in r.get("methods") or ()})
        self.method_combo = self._combo(
            [("all", "Метод готовки: все")] + [(m, m) for m in methods])
        buffs = sorted({str(b) for r in self.recipes
                        for b in r.get("buffs") or ()})
        self.buff_combo = self._combo(
            [("all", "Бафф блюда: все"), ("any", "С баффами")]
            + [(b, b) for b in buffs])
        outputs = sorted({int(r.get("output") or 1) for r in self.recipes})
        self.output_combo = self._combo(
            [("all", "Выход: все")]
            + [(str(o), f"{o} шт") for o in outputs])
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Поиск по блюдам и ингредиентам…")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(
            lambda _t: self._apply_filters() if self._activated else None)

        grid.addWidget(self.sort_combo, 0, 0)
        grid.addWidget(self.skill_combo, 0, 1)
        grid.addWidget(self.kitchen_combo, 0, 2)
        grid.addWidget(self.method_combo, 0, 3)
        grid.addWidget(self.search_edit, 1, 0, 1, 2)
        grid.addWidget(self.buff_combo, 1, 2)
        grid.addWidget(self.output_combo, 1, 3)
        for col in range(4):
            grid.setColumnStretch(col, 1)
        lay.addLayout(grid)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.grid = CookGrid()
        self.scroll.setWidget(self.grid)
        lay.addWidget(self.scroll, 1)
        return page

    def _combo(self, items):
        combo = QComboBox()
        for data, label in items:
            combo.addItem(label, data)
        combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        combo.currentIndexChanged.connect(
            lambda _i: self._apply_filters() if self._activated else None)
        return combo

    def _build_calc_page(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        cap = QLabel("Блюдо")
        cap.setObjectName("kpiLabel")
        bar.addWidget(cap)
        self.calc_combo = QComboBox()
        self.calc_combo.setSizePolicy(QSizePolicy.Policy.Expanding,
                                      QSizePolicy.Policy.Fixed)
        ordered = sorted(range(len(self.recipes)),
                         key=lambda i: (int(self.recipes[i].get("cook_level") or 0),
                                        str(self.recipes[i].get("name") or "")))
        for idx in ordered:
            r = self.recipes[idx]
            self.calc_combo.addItem(
                f"{r.get('name') or 'Блюдо'} · "
                f"{int(r.get('cook_level') or 0)} ур.", idx)
        self.calc_combo.currentIndexChanged.connect(
            lambda _i: self._update_calc() if self._activated else None)
        bar.addWidget(self.calc_combo, 1)
        qcap = QLabel("Партий")
        qcap.setObjectName("kpiLabel")
        bar.addWidget(qcap)
        self.calc_qty = QSpinBox()
        self.calc_qty.setRange(1, 999)
        self.calc_qty.setValue(1)
        self.calc_qty.setFixedWidth(78)
        self.calc_qty.valueChanged.connect(
            lambda _v: self._update_calc() if self._activated else None)
        bar.addWidget(self.calc_qty)
        lay.addLayout(bar)

        self.calc_result = QFrame()
        self.calc_result.setObjectName("card")
        self.calc_result_lay = QVBoxLayout(self.calc_result)
        self.calc_result_lay.setContentsMargins(16, 14, 16, 14)
        self.calc_result_lay.setSpacing(10)
        lay.addWidget(self.calc_result)
        lay.addStretch(1)
        scroll.setWidget(page)
        return scroll

    # --- активация / обновление ---
    def activate(self):
        if self._activated:
            return
        self._activated = True
        self._load_prices()
        self._apply_filters()
        self._update_calc()

    def refresh(self):
        if not self._activated or self._pending_idx < len(self._pending_rows):
            return
        old_favorites = set(self.favorites)
        self.favorites = self._load_favorites()
        changed = self._load_prices()
        if self.favorites != old_favorites:
            self._apply_filters(force=True)
        elif changed:
            self._update_cards()

    def _on_view(self, key):
        self.view_mode = key
        self.stack.setCurrentIndex(1 if key == "calc" else 0)
        if key == "calc":
            self._update_calc()
        elif self._activated:
            self._apply_filters()

    def _on_quality(self, value):
        self.quality = max(10, min(100, int(value)))
        self.quality_value.setText(f"{self.quality}%")
        self._save_setting("cook_quality", self.quality)
        self._update_cards()

    def _on_kitchen(self, lvl):
        self.kitchen = max(1, min(5, int(lvl)))
        for i, btn in self.level_buttons.items():
            btn.setChecked(i == self.kitchen)
        self.kitchen_value.setText(f"{self.kitchen} ур.")
        self._save_setting("cook_kitchen", self.kitchen)
        self._update_cards()

    def _on_premium(self, checked):
        self.premium = bool(checked)
        self._save_setting("cook_premium", "1" if self.premium else "0")
        self._update_cards()

    def _update_cards(self):
        for card in self.grid.cards:
            fn = getattr(card, "update_modifiers", None)
            if callable(fn):
                fn()
        if self.view_mode == "calc":
            self._update_calc()

    # --- цены ---
    def _load_prices(self):
        names = {str(r.get("name") or "") for r in self.recipes}
        names |= {str(i.get("name") or "") for r in self.recipes
                  for i in r.get("ingredient_rows") or []}
        prices, images, _ids = load_price_data(self.storage, names)
        changed = (prices != self._price_cache
                   or images != self._market_images)
        self._price_cache, self._market_images = prices, images
        if changed:
            self._url_cache = {}
        return changed

    def dish_price_range(self, recipe):
        """(min, max, источник): рынок/флетчер для блюда или оценка по ингредиентам."""
        cached = self._price_cache.get(str(recipe.get("name") or ""))
        if cached and (cached[0] > 0 or cached[1] > 0):
            return cached[0], cached[1], cached[3]
        lo = hi = 0.0
        found = False
        for ing in recipe.get("ingredient_rows") or []:
            price = self._price_cache.get(str(ing.get("name") or ""))
            if not price:
                continue
            qty = max(0, int(ing.get("qty") or 0))
            if qty <= 0 or (price[0] <= 0 and price[1] <= 0):
                continue
            lo += price[0] * qty
            hi += price[1] * qty
            found = True
        if found and (lo > 0 or hi > 0):
            return lo, hi, "estimate"
        return None

    def price_avg(self, recipe):
        rng = self.dish_price_range(recipe)
        if not rng:
            return 0.0
        return (rng[0] + rng[1]) / 2.0

    # --- фильтры и карточки ---
    def _apply_filters(self, force=False):
        if not self._activated:
            return
        query = self.search_edit.text().strip().casefold().replace("ё", "е")
        sort_key = self.sort_combo.currentData() or "none"
        skill = self.skill_combo.currentData()
        kitchen = self.kitchen_combo.currentData()
        method = self.method_combo.currentData()
        buff = self.buff_combo.currentData()
        output = self.output_combo.currentData()
        key = (self.view_mode, query, sort_key, skill, kitchen,
               method, buff, output)
        if (not force and key == self._filter_key
                and (self.grid.cards or self._pending_rows)):
            return
        self._filter_key = key

        rows = []
        for recipe in self.recipes:
            name = str(recipe.get("name") or "")
            if self.view_mode == "favorites" and name not in self.favorites:
                continue
            if skill not in (None, "all") and int(recipe.get("cook_level") or 0) != int(skill):
                continue
            if kitchen == "none":
                if int(recipe.get("kitchen_level") or 0) != 0:
                    continue
            elif kitchen not in (None, "all"):
                if int(recipe.get("kitchen_level") or 0) != int(kitchen):
                    continue
            if method not in (None, "all") and method not in (recipe.get("methods") or ()):
                continue
            buffs = [str(b) for b in (recipe.get("buffs") or [])]
            if buff == "any":
                if not buffs:
                    continue
            elif buff not in (None, "all") and str(buff) not in buffs:
                continue
            if output not in (None, "all") and int(recipe.get("output") or 1) != int(output):
                continue
            if query:
                ing_text = " ".join(
                    f"{i.get('name') or ''} {i.get('source') or ''}"
                    for i in recipe.get("ingredient_rows") or [])
                hay = " ".join([
                    name, str(recipe.get("note") or ""),
                    " ".join(str(m) for m in recipe.get("methods") or ()),
                    " ".join(buffs), ing_text,
                ]).casefold().replace("ё", "е")
                if query not in hay:
                    continue
            rows.append(recipe)

        if sort_key == "level":
            rows.sort(key=lambda r: (int(r.get("cook_level") or 0),
                                     str(r.get("name") or "").casefold()))
        elif sort_key == "time":
            rows.sort(key=lambda r: (int(r.get("minutes") or 0),
                                     str(r.get("name") or "").casefold()))
        elif sort_key == "price":
            rows.sort(key=lambda r: -self.price_avg(r))
        elif sort_key == "exp":
            rows.sort(key=lambda r: (-int(r.get("exp") or 0),
                                     str(r.get("name") or "").casefold()))
        elif sort_key == "name":
            rows.sort(key=lambda r: str(r.get("name") or "").casefold())

        self._build_timer.stop()
        self._img_targets.clear()
        self._pending_rows = rows
        self._pending_idx = 0
        self.grid.clear()
        if not rows:
            empty = QLabel("Ничего не найдено. Измените фильтры или поиск.")
            empty.setObjectName("muted")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setMinimumHeight(90)
            self.grid.add_cards([empty])
            return
        self._build_timer.start()

    def _build_chunk(self):
        if self._pending_idx >= len(self._pending_rows):
            return
        end = min(len(self._pending_rows), self._pending_idx + CARD_CHUNK)
        cards = [
            RecipeCard(self, recipe,
                       str(recipe.get("name") or "") in self.favorites)
            for recipe in self._pending_rows[self._pending_idx:end]
        ]
        self._pending_idx = end
        self.grid.add_cards(cards)
        if self._pending_idx < len(self._pending_rows):
            self._build_timer.start()

    # --- избранное ---
    def toggle_favorite(self, name, checked):
        if checked:
            self.favorites.add(name)
        else:
            self.favorites.discard(name)
        self._save_setting("cook_favorites",
                           json.dumps(sorted(self.favorites), ensure_ascii=False))

    # --- таймеры ---
    def timer_click(self, recipe):
        name = str(recipe.get("name") or "")
        current = self.timers.get(name)
        if current and not current.get("done"):
            self.timers.pop(name, None)
        else:
            minutes = wh.cook_minutes(recipe.get("minutes"), 1, self.kitchen)
            if minutes <= 0:
                return
            self.timers[name] = {
                "end": datetime.now() + timedelta(minutes=minutes),
                "done": False,
            }
        self._refresh_card_timer(name)

    def timer_state(self, name):
        entry = self.timers.get(name)
        if not entry:
            return None
        if entry.get("done"):
            return "done", "Готово ✓"
        left = (entry["end"] - datetime.now()).total_seconds()
        if left <= 0:
            entry["done"] = True
            try:
                QApplication.beep()
            except Exception:
                pass
            return "done", "Готово ✓"
        return "running", "⏱ " + fmt_countdown(left)

    def _refresh_card_timer(self, name):
        for card in self.grid.cards:
            if getattr(card, "recipe_name", None) == name:
                card.update_timer()

    def _tick(self):
        if not self.timers:
            return
        now = datetime.now()
        for name, entry in list(self.timers.items()):
            if entry.get("done"):
                continue
            if entry["end"] <= now:
                entry["done"] = True
                try:
                    QApplication.beep()
                except Exception:
                    pass
                self._refresh_card_timer(name)
            else:
                self._refresh_card_timer(name)

    # --- калькулятор ---
    def _update_calc(self):
        if not hasattr(self, "calc_result_lay"):
            return
        old = getattr(self, "calc_info", None)
        if old is not None:
            self.calc_result_lay.removeWidget(old)
            old.deleteLater()
        self.calc_info = None
        idx = self.calc_combo.currentData()
        if idx is None or not (0 <= int(idx) < len(self.recipes)):
            return
        recipe = self.recipes[int(idx)]
        batches = int(self.calc_qty.value())
        price_map = {name: p[2] for name, p in self._price_cache.items()
                     if p and p[2] > 0}
        rng = self.dish_price_range(recipe)
        name = str(recipe.get("name") or "")
        if name not in price_map and rng:
            price_map[name] = (rng[0] + rng[1]) / 2.0
        calc = wh.calc_cooking_card(recipe, batches, self.quality,
                                    self.kitchen, self.premium, price_map)

        info = QWidget()
        lay = QVBoxLayout(info)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        title = QLabel(name or "Блюдо")
        title.setObjectName("cookTitle")
        title.setWordWrap(True)
        lay.addWidget(title)
        methods = " · ".join(str(m) for m in recipe.get("methods") or ())
        sub = QLabel(
            f"Повар {int(recipe.get('cook_level') or 0)} ур. · "
            f"Кухня {int(recipe.get('kitchen_level') or 0)} ур. · "
            f"{methods or 'Готовка'}")
        sub.setObjectName("muted")
        sub.setWordWrap(True)
        lay.addWidget(sub)

        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(6)
        grid.setColumnStretch(1, 1)
        exp_total = int(recipe.get("exp") or 0) * batches
        rows = [
            ("Выход", f"{calc['produced']} шт", None),
            ("Время", calc["time"], None),
            ("Опыт", f"+{exp_total} EXP", "green"),
            ("Себестоимость", fmt_money(calc["batch_cost"]), None),
            ("Продажа (Стандарт)", fmt_money(calc["standard"]), None),
            ("Продажа (Premium)", fmt_money(calc["premium"]), None),
            ("Прибыль (Стандарт)", fmt_money(calc["standard_profit"]),
             "green" if calc["standard_profit"] >= 0 else "red"),
            ("Прибыль (Premium)", fmt_money(calc["premium_profit"]),
             "green" if calc["premium_profit"] >= 0 else "red"),
        ]
        for row_idx, (cap, value, color) in enumerate(rows):
            c = QLabel(cap)
            c.setObjectName("muted")
            grid.addWidget(c, row_idx, 0)
            v = QLabel(value)
            v.setStyleSheet(
                "font-weight:700;font-size:14px;"
                + (f"color:{self._color(color)};" if color else ""))
            v.setAlignment(Qt.AlignmentFlag.AlignRight
                           | Qt.AlignmentFlag.AlignVCenter)
            grid.addWidget(v, row_idx, 1)
        lay.addLayout(grid)

        if not calc.get("has_sell_price"):
            note = QLabel("Цена блюда не найдена — прибыль не рассчитана. "
                          "Обновите маркетплейс или задайте цены во вкладке "
                          "«MIN & MAX цен».")
            note.setObjectName("cookNote")
            note.setWordWrap(True)
            lay.addWidget(note)
        elif rng and rng[2] == "estimate" and name not in {
                k for k, p in self._price_cache.items() if p[3] == "market"}:
            note = QLabel("Цена блюда на рынке не найдена — "
                          "показана оценка по ценам ингредиентов.")
            note.setObjectName("cookNote")
            note.setWordWrap(True)
            lay.addWidget(note)

        cap = QLabel("ИНГРЕДИЕНТЫ НА ПАРТИЮ")
        cap.setObjectName("kpiLabel")
        lay.addWidget(cap)
        ing_grid = QGridLayout()
        ing_grid.setHorizontalSpacing(12)
        ing_grid.setVerticalSpacing(4)
        ing_grid.setColumnStretch(0, 1)
        for i, (ing_name, need, price) in enumerate(calc["rows"]):
            left = QLabel(f"{ing_name} × {need}")
            left.setObjectName("muted")
            ing_grid.addWidget(left, i, 0)
            right = QLabel(fmt_money(price * need) if price > 0 else "—")
            right.setAlignment(Qt.AlignmentFlag.AlignRight
                               | Qt.AlignmentFlag.AlignVCenter)
            ing_grid.addWidget(right, i, 1)
        lay.addLayout(ing_grid)

        copy_btn = QPushButton("Копировать состав")
        copy_btn.setObjectName("segButton")
        copy_btn.clicked.connect(lambda _=False, r=recipe: self._copy_recipe(r))
        lay.addWidget(copy_btn, 0, Qt.AlignmentFlag.AlignLeft)

        self.calc_info = info
        self.calc_result_lay.addWidget(info)

    def _color(self, kind):
        try:
            key = str(self.storage.get_setting("ui_theme", "majestic") or "majestic")
            from ...core.theme import palette
            pal = palette(key)
            return pal.get(kind, pal["text"])
        except Exception:
            return "#10B981" if kind == "green" else "#EF4444"

    @staticmethod
    def _copy_recipe(recipe):
        lines = [str(recipe.get("name") or "")]
        for row in recipe.get("ingredient_rows") or []:
            lines.append(f"{row.get('name') or ''} — {int(row.get('qty') or 0)} шт.")
        QApplication.clipboard().setText("\n".join(lines))

    # --- фото ---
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
        """URL-кандидаты фото: рынок/API -> Wiki -> CDN по id предмета из seed."""
        ident = str(item_id or "").strip()
        key = (name.strip().casefold(), ident)
        if key in self._url_cache:
            return self._url_cache[key]
        bk = self.storage.bk
        raw = []
        try:
            market_url = self._market_images.get(bk.market_item_key(name), "")
        except Exception:
            market_url = ""
        item_url = self._item_images.get(wh.item_key(name), "")
        if item_url:
            raw.append(item_url)
        kassa = self.storage.kassa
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

    def request_image(self, name, label, size=64, item_id=None):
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
