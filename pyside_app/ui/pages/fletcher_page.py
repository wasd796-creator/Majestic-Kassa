"""Страница «Флетчер»: база цен и справочники fletcher-wiki на PySide6."""
from __future__ import annotations

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox,
    QDoubleSpinBox, QFormLayout, QFrame, QGridLayout, QHBoxLayout, QHeaderView,
    QLabel, QLineEdit, QMenu, QScrollArea, QTabWidget,
    QTableView, QVBoxLayout, QWidget,
)

import fletcher_helper as fh

from ...core.theme import palette
from ..frameless import FramelessDialog, FramelessMessageBox as QMessageBox

MONEY_COLUMNS = {"min", "max", "pmin", "pmax", "std", "prem"}
NUM_COLUMNS = {"weight", "id"}
RARITY_COLORS = {
    "Обычный": "#C9CED9",
    "Необычный": "#22C55E",
    "Редкий": "#3B82F6",
    "Эпический": "#A855F7",
    "Легендарный": "#F59E0B",
}
RARITY_ORDER = ("Обычный", "Необычный", "Редкий", "Эпический", "Легендарный")


def fmt_money(value):
    return fh._fmt_money(value)


class FletcherModel(QAbstractTableModel):
    def __init__(self, columns, parent=None):
        super().__init__(parent)
        self.columns = columns
        self.rows = []

    def set_rows(self, rows):
        self.beginResetModel()
        self.rows = list(rows)
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.columns)

    @staticmethod
    def _is_right(key):
        return key in MONEY_COLUMNS or key in NUM_COLUMNS or key == "weight"

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal:
            if role == Qt.ItemDataRole.DisplayRole:
                return self.columns[section][1]
            if role == Qt.ItemDataRole.TextAlignmentRole:
                key = self.columns[section][0]
                align = (Qt.AlignmentFlag.AlignRight if self._is_right(key)
                         else Qt.AlignmentFlag.AlignLeft)
                return align | Qt.AlignmentFlag.AlignVCenter
        return None

    def _display(self, key, row):
        value = row.get(key)
        if key == "dir":
            return "▲ Покупает" if value == "buy" else "▼ Продаёт"
        if key == "weight":
            return fh._fmt_weight(value)
        if key in MONEY_COLUMNS:
            return fmt_money(value)
        return "—" if value is None or value == "" else str(value)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or index.row() >= len(self.rows):
            return None
        row = self.rows[index.row()]
        key = self.columns[index.column()][0]
        if role == Qt.ItemDataRole.DisplayRole:
            return self._display(key, row)
        if role == Qt.ItemDataRole.UserRole:
            if key == "weight":
                kg = fh._weight_kg(row.get("weight"))
                if kg is None:
                    kg = fh._sort_num(row.get("weight"))
                return kg if kg is not None else -1.0
            if key in NUM_COLUMNS:
                n = fh._sort_num(row.get(key))
                return n if n is not None else -1.0
            return str(row.get(key) or "").lower()
        if role == Qt.ItemDataRole.TextAlignmentRole:
            align = (Qt.AlignmentFlag.AlignRight if self._is_right(key)
                     else Qt.AlignmentFlag.AlignLeft)
            return align | Qt.AlignmentFlag.AlignVCenter
        if role == Qt.ItemDataRole.ToolTipRole and key == "name":
            return str(row.get("desc") or row.get("name") or "")
        if role == Qt.ItemDataRole.ForegroundRole and key == "rarity":
            name = str(row.get("rarity") or "").strip()
            return QColor(RARITY_COLORS.get(name, "#C9CED9"))
        if role == Qt.ItemDataRole.FontRole and key == "rarity":
            font = None
            name = str(row.get("rarity") or "").strip()
            if name in RARITY_COLORS:
                from PySide6.QtGui import QFont
                font = QFont()
                font.setBold(True)
            return font
        return None


class RowFilterProxy(QSortFilterProxyModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.query = ""
        self.rarity = None
        self.wmin = None
        self.wmax = None
        self.setSortRole(Qt.ItemDataRole.UserRole)
        self.setDynamicSortFilter(True)

    def set_query(self, text):
        self.query = (text or "").strip().casefold().replace("ё", "е")
        self.invalidateFilter()

    def set_filters(self, rarity=None, wmin=None, wmax=None):
        self.rarity = rarity or None
        self.wmin = wmin
        self.wmax = wmax
        self.invalidateFilter()

    def filterAcceptsRow(self, source_row, source_parent):
        model = self.sourceModel()
        if source_row >= len(model.rows):
            return False
        row = model.rows[source_row]
        if self.rarity and str(row.get("rarity") or "").strip() != self.rarity:
            return False
        if self.wmin is not None or self.wmax is not None:
            kg = fh._weight_kg(row.get("weight"))
            if kg is None:
                kg = fh._sort_num(row.get("weight"))
            if kg is None:
                kg = 0.0
            if self.wmin is not None and kg < self.wmin:
                return False
            if self.wmax is not None and kg > self.wmax:
                return False
        if not self.query:
            return True
        hay = " ".join(str(v or "") for v in row.values()).casefold().replace("ё", "е")
        return self.query in hay


class PriceDialog(FramelessDialog):
    def __init__(self, dataset, row, profile, server_code, parent=None):
        super().__init__(parent)
        self.dataset = dataset
        self.row = row
        self.values = {}
        self.setWindowTitle("Изменить цены")
        lay = QVBoxLayout(self)
        title = QLabel(str(row.get("name") or "Предмет"))
        title.setObjectName("pageTitle")
        lay.addWidget(title)
        sub = QLabel(f"Профиль: {profile}  ·  сервер: {server_code}")
        sub.setObjectName("muted")
        lay.addWidget(sub)
        form = QFormLayout()
        fields = fh.EDITABLE[dataset]
        titles = {"min": "Мин (стандарт)", "max": "Макс (стандарт)",
                  "std": "Стандарт", "prem": "Premium"}
        self.spins = {}
        for field in fields:
            spin = QDoubleSpinBox()
            spin.setRange(0, 999999999)
            spin.setDecimals(2)
            try:
                spin.setValue(float(row.get(field) or 0))
            except (TypeError, ValueError):
                spin.setValue(0)
            self.spins[field] = spin
            form.addRow(titles.get(field, field), spin)
        lay.addLayout(form)
        if dataset == "minmax":
            hint = QLabel("Мин/Макс Premium пересчитываются × 1.25.")
            hint.setObjectName("muted")
            lay.addWidget(hint)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save |
                                   QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def _accept(self):
        values = {field: round(spin.value(), 2) for field, spin in self.spins.items()}
        if self.dataset == "minmax":
            values["pmin"] = round(values["min"] * 1.25, 2)
            values["pmax"] = round(values["max"] * 1.25, 2)
        self.values = values
        self.accept()


class SkillGrid(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(12)
        self.cards = []
        self._cols = 0

    def set_cards(self, rows, pal=None):
        pal = pal or palette("majestic")
        while self.grid.count():
            item = self.grid.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
        self.cards = []
        for row in rows:
            card = QFrame()
            card.setObjectName("card")
            lay = QVBoxLayout(card)
            lay.setContentsMargins(16, 14, 16, 14)
            lay.setSpacing(6)
            top = QHBoxLayout()
            name = QLabel(str(row.get("name") or "Навык"))
            name.setStyleSheet(
                f"font-size:15px;font-weight:600;color:{pal['text']};")
            top.addWidget(name, 1)
            maximum = QLabel(f"до {row.get('max') or '—'}")
            maximum.setStyleSheet(f"color:{pal['accent']};font-weight:600;")
            top.addWidget(maximum)
            lay.addLayout(top)
            code = QLabel(str(row.get("code") or "—"))
            code.setObjectName("muted")
            lay.addWidget(code)
            cap1 = QLabel("ЧТО ДАЁТ ПРОКАЧКА")
            cap1.setObjectName("kpiLabel")
            lay.addWidget(cap1)
            desc = QLabel(str(row.get("desc") or "—"))
            desc.setObjectName("pageSubtitle")
            desc.setWordWrap(True)
            lay.addWidget(desc)
            cap2 = QLabel("СПОСОБ ПРОКАЧКИ")
            cap2.setObjectName("kpiLabel")
            lay.addWidget(cap2)
            method = QLabel(str(row.get("method") or "—"))
            method.setWordWrap(True)
            method.setStyleSheet(f"color:{pal['green']};")
            lay.addWidget(method)
            lay.addStretch(1)
            card.setMinimumWidth(260)
            self.cards.append(card)
        self._cols = 0
        self._relayout()

    def _relayout(self):
        if not self.cards:
            return
        width = max(1, self.width())
        cols = max(1, min(3, width // 320))
        if cols != self._cols:
            self._cols = cols
            while self.grid.count():
                self.grid.takeAt(0)
            for i, card in enumerate(self.cards):
                self.grid.addWidget(card, i // cols, i % cols)
            for c in range(3):
                self.grid.setColumnStretch(c, 1 if c < cols else 0)
        gap = self.grid.horizontalSpacing() if cols > 1 else 0
        col_w = max(120, (width - gap * (cols - 1)) // cols)
        heights = []
        for card in self.cards:
            h = card.heightForWidth(col_w)
            if h < 0:
                h = card.sizeHint().height()
            heights.append(h)
        target = max(heights) if heights else 0
        for card in self.cards:
            if card.height() != target:
                card.setFixedHeight(target)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._relayout()


DATASET_COLUMNS = {
    "minmax": [
        ("name", "Предмет"), ("dir", "Бот"), ("min", "Мин"), ("max", "Макс"),
        ("pmin", "Мин Premium"), ("pmax", "Макс Premium"),
    ],
    "robbery": [
        ("name", "Предмет"), ("rarity", "Редкость"), ("weight", "Вес, кг"),
        ("std", "Стандарт"), ("prem", "Premium"),
    ],
    "weapons": [
        ("name", "Оружие"), ("code", "Код"), ("id", "ID"), ("head", "Урон: голова"),
        ("body", "Урон: тело"), ("ammo", "Патроны"), ("weight", "Вес"), ("size", "Клетки"),
    ],
}
PREMIUM_KEYS = {"minmax": ("pmin", "pmax"), "robbery": ("prem",)}


class FletcherPage(QWidget):
    def __init__(self, storage, parent=None):
        super().__init__(parent)
        self.storage = storage
        self.data = fh.load_seed()
        self.cache = {}
        self.models = {}
        self.proxies = {}
        self.tables = {}
        self.dataset_widgets = {}
        self.skill_grid = None
        self.refresh()
        self._build()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(10)
        head = QHBoxLayout()
        titles = QVBoxLayout()
        titles.setSpacing(2)
        title = QLabel("Флетчер")
        title.setObjectName("pageTitle")
        subtitle = QLabel("База цен и справочники · источник: fletcher-wiki.ru (локальный кэш)")
        subtitle.setObjectName("pageSubtitle")
        titles.addWidget(title)
        titles.addWidget(subtitle)
        head.addLayout(titles)
        head.addStretch(1)
        root.addLayout(head)

        self.tabs = QTabWidget()
        self.tabs.tabBar().hide()  # навигация идёт через боковое меню
        root.addWidget(self.tabs, 1)
        for dataset, title_text in fh.DATASETS:
            if dataset == "skills":
                self.tabs.addTab(self._build_skills_tab(), title_text)
            else:
                self.tabs.addTab(self._build_table_tab(dataset), title_text)
        self.tabs.currentChanged.connect(lambda _i: self._refresh_current())
        self.refresh()

    def _toolbar(self, page, dataset):
        bar = QHBoxLayout()
        bar.setSpacing(8)
        search = QLineEdit()
        search.setPlaceholderText("Поиск…")
        search.setClearButtonEnabled(True)
        search.setFixedWidth(260)
        bar.addWidget(search)
        premium = QCheckBox("Premium (×1.25)")
        premium.setChecked(True)
        bar.addWidget(premium)
        if dataset == "robbery":
            bar.addSpacing(8)
            rarity = QComboBox()
            rarity.addItem("Все редкости", None)
            for name in RARITY_ORDER:
                rarity.addItem(name, name)
            rarity.setFixedWidth(150)
            bar.addWidget(rarity)
            wmin = QLineEdit()
            wmin.setPlaceholderText("Вес от")
            wmin.setFixedWidth(78)
            bar.addWidget(wmin)
            wmax = QLineEdit()
            wmax.setPlaceholderText("Вес до")
            wmax.setFixedWidth(78)
            bar.addWidget(wmax)
            self._robbery_widgets = {
                "rarity": rarity, "wmin": wmin, "wmax": wmax}
        bar.addStretch(1)
        note = QLabel("")
        note.setObjectName("muted")
        bar.addWidget(note)
        page.layout().addLayout(bar)
        return search, premium, note

    def _build_table_tab(self, dataset):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 12, 0, 0)
        lay.setSpacing(8)
        search, premium, note = self._toolbar(page, dataset)
        columns = DATASET_COLUMNS[dataset]
        model = FletcherModel(columns, self)
        proxy = RowFilterProxy(self)
        proxy.setSourceModel(model)
        table = QTableView()
        table.setModel(proxy)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setAlternatingRowColors(True)
        table.setShowGrid(False)
        table.setSortingEnabled(True)
        table.verticalHeader().setVisible(False)
        if dataset == "minmax":
            table.verticalHeader().setDefaultSectionSize(38)
            table.setStyleSheet(
                "QTableView{font-size:14px;}"
                "QTableView::item{padding:0 10px;}"
                "QHeaderView::section{font-size:11px;padding:10px 10px;}")
        else:
            table.verticalHeader().setDefaultSectionSize(36 if dataset == "robbery" else 32)
        table.doubleClicked.connect(lambda _idx, d=dataset: self._edit_selected(d))
        table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        table.customContextMenuRequested.connect(
            lambda pos, d=dataset, t=table: self._context_menu(d, t, pos))
        table.setWordWrap(False)
        header = table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        for col, (key, _title) in enumerate(columns):
            if key == "name":
                header.setSectionResizeMode(col, QHeaderView.ResizeMode.Stretch)
            else:
                header.resizeSection(col, 150 if key in ("dir", "rarity") else 130)
        table.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        lay.addWidget(table, 1)
        self.models[dataset] = model
        self.proxies[dataset] = proxy
        self.tables[dataset] = table
        self.dataset_widgets[dataset] = {
            "page": page, "search": search, "premium": premium, "note": note,
        }
        search.textChanged.connect(lambda text, d=dataset: self._search(d, text))
        premium.toggled.connect(lambda checked, d=dataset: self._toggle_premium(d, checked))
        if dataset == "robbery":
            widgets = self._robbery_widgets
            widgets["rarity"].currentIndexChanged.connect(
                lambda _i, d=dataset: self._apply_robbery_filters(d))
            widgets["wmin"].textChanged.connect(
                lambda _t, d=dataset: self._apply_robbery_filters(d))
            widgets["wmax"].textChanged.connect(
                lambda _t, d=dataset: self._apply_robbery_filters(d))
        return page

    def _apply_robbery_filters(self, dataset):
        widgets = self._robbery_widgets

        def parse_float(text):
            raw = str(text or "").strip().replace(",", ".")
            if not raw:
                return None
            try:
                return float(raw)
            except ValueError:
                return None

        self.proxies[dataset].set_filters(
            rarity=widgets["rarity"].currentData(),
            wmin=parse_float(widgets["wmin"].text()),
            wmax=parse_float(widgets["wmax"].text()))

    def _build_skills_tab(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 12, 0, 0)
        lay.setSpacing(8)
        search, premium, note = self._toolbar(page, "skills")
        premium.setVisible(False)
        note.setText("Только навыки персонажа")
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.skill_grid = SkillGrid()
        scroll.setWidget(self.skill_grid)
        lay.addWidget(scroll, 1)
        self.dataset_widgets["skills"] = {
            "page": page, "search": search, "premium": premium, "note": note,
        }
        search.textChanged.connect(lambda text: self._search("skills", text))
        return page

    def open_tab(self, index):
        if hasattr(self, "tabs") and 0 <= int(index) < self.tabs.count():
            self.tabs.setCurrentIndex(int(index))

    # --- данные ---
    def _profile(self):
        return self.storage.profile or "Основной"

    def _server(self):
        return str(self.storage.config_get("default_server_id", "RU1") or "RU1")

    def _rows(self, dataset):
        overrides = fh._bucket(self.cache, self._profile(), self._server(), dataset)
        out = []
        for item in self.data.get(dataset) or []:
            if dataset == "skills" and item.get("code") not in fh.CHARACTER_SKILL_CODES:
                continue
            row = dict(item)
            row.update(overrides.get(item.get("name"), {}) or {})
            out.append(row)
        return out

    def _search(self, dataset, text):
        if dataset == "skills":
            query = (text or "").strip().casefold().replace("ё", "е")
            rows = self._rows("skills")
            if query:
                rows = [r for r in rows if query in " ".join(
                    str(v or "") for v in r.values()).casefold().replace("ё", "е")]
            key = str(self.storage.get_setting("ui_theme", "majestic") or "majestic")
            self.skill_grid.set_cards(rows, palette(key))
        else:
            self.proxies[dataset].set_query(text)

    def _toggle_premium(self, dataset, checked):
        table = self.tables.get(dataset)
        if table is None:
            return
        for i, (key, _title) in enumerate(DATASET_COLUMNS[dataset]):
            if key in PREMIUM_KEYS.get(dataset, ()):
                table.setColumnHidden(i, not checked)

    def _refresh_current(self):
        dataset = fh.DATASETS[self.tabs.currentIndex()][0]
        if dataset == "skills":
            self._search("skills", self.dataset_widgets["skills"]["search"].text())
        else:
            self._reload_dataset(dataset)

    def _reload_dataset(self, dataset):
        rows = self._rows(dataset)
        self.models[dataset].set_rows(rows)
        self._toggle_premium(dataset, self.dataset_widgets[dataset]["premium"].isChecked())
        note = self.dataset_widgets[dataset]["note"]
        if dataset == "minmax":
            note.setText("Двойной клик — изменить Мин/Макс (Premium × 1.25)")
        elif dataset == "robbery":
            note.setText("Двойной клик — изменить Стандарт/Premium")

    def _selected_row(self, dataset):
        table = self.tables[dataset]
        idx = table.currentIndex()
        if not idx.isValid():
            return None
        src = self.proxies[dataset].mapToSource(idx)
        model = self.models[dataset]
        if 0 <= src.row() < len(model.rows):
            return model.rows[src.row()]
        return None

    def _edit_selected(self, dataset):
        if dataset not in fh.EDITABLE:
            return
        row = self._selected_row(dataset)
        if row is None:
            return
        dlg = PriceDialog(dataset, row, self._profile(), self._server(), self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        bucket = fh._bucket(self.cache, self._profile(), self._server(), dataset, create=True)
        bucket[str(row.get("name"))] = dlg.values
        if not fh.save_cache(str(self.storage.root), self.cache):
            QMessageBox.warning(self, "Флетчер", "Не удалось сохранить кэш цен.")
        self._reload_dataset(dataset)

    def _context_menu(self, dataset, table, pos):
        row = self._selected_row(dataset)
        if row is None:
            return
        menu = QMenu(self)
        act_reset = menu.addAction("Сбросить к данным сайта") if dataset in fh.EDITABLE else None
        act_copy = menu.addAction("Копировать название")
        action = menu.exec(table.viewport().mapToGlobal(pos))
        if act_reset is not None and action == act_reset:
            bucket = fh._bucket(self.cache, self._profile(), self._server(), dataset)
            if str(row.get("name")) in bucket:
                bucket.pop(str(row.get("name")), None)
                fh.save_cache(str(self.storage.root), self.cache)
            self._reload_dataset(dataset)
        elif action == act_copy:
            from PySide6.QtWidgets import QApplication
            QApplication.clipboard().setText(str(row.get("name") or ""))

    def refresh(self):
        self.cache = fh.load_cache(str(self.storage.root))
        if not hasattr(self, "tabs"):
            return
        for dataset, _title in fh.DATASETS:
            if dataset == "skills":
                self._search("skills", self.dataset_widgets["skills"]["search"].text())
            else:
                self._reload_dataset(dataset)
