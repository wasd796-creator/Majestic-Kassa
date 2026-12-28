"""Страница «История операций»: полная таблица, фильтры, правка, удаление, CSV."""
from __future__ import annotations

import csv

from PySide6.QtCore import (
    QAbstractTableModel, QDate, QModelIndex, QSortFilterProxyModel, Qt,
)
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDateEdit, QDialog, QDialogButtonBox,
    QFileDialog, QFormLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QMenu, QPushButton, QTableView, QVBoxLayout, QWidget,
)

from ...core.theme import palette
from ..frameless import FramelessDialog, FramelessMessageBox as QMessageBox
from ..icons import icon

COLUMNS = [
    ("ts", "Дата"),
    ("kind", "Тип"),
    ("account", "Счёт"),
    ("category", "Категория"),
    ("amount", "Сумма"),
    ("item", "Что / предмет"),
    ("note", "Комментарий"),
]
ACCOUNT_LABEL = {"cash": "Наличные", "bank": "Банк"}


def fmt(n):
    return f"{int(n):,}".replace(",", " ")


class HistoryModel(QAbstractTableModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows = []
        self.pal = palette("majestic")

    def set_rows(self, rows):
        self.beginResetModel()
        self.rows = list(rows)
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(COLUMNS)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal:
            if role == Qt.ItemDataRole.DisplayRole:
                return COLUMNS[section][1]
            if role == Qt.ItemDataRole.TextAlignmentRole:
                align = (Qt.AlignmentFlag.AlignRight
                         if COLUMNS[section][0] == "amount" else Qt.AlignmentFlag.AlignLeft)
                return align | Qt.AlignmentFlag.AlignVCenter
        return None

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or index.row() >= len(self.rows):
            return None
        row = self.rows[index.row()]
        key = COLUMNS[index.column()][0]
        kind = row.get("kind", "in")
        amount = int(row.get("amount") or 0)
        if role == Qt.ItemDataRole.DisplayRole:
            if key == "ts":
                return row.get("ts") or ""
            if key == "kind":
                return "Доход" if kind == "in" else "Расход"
            if key == "account":
                return ACCOUNT_LABEL.get(row.get("account"), row.get("account") or "—")
            if key == "category":
                return row.get("category") or "—"
            if key == "amount":
                return ("+" if kind == "in" else "−") + fmt(amount) + " $"
            if key == "item":
                return row.get("item") or "—"
            if key == "note":
                return row.get("note") or ""
        if role == Qt.ItemDataRole.UserRole:
            if key == "amount":
                return amount if kind == "in" else -amount
            if key == "kind":
                return 0 if kind == "in" else 1
            return str(row.get(key) or "").lower()
        if role == Qt.ItemDataRole.ForegroundRole and key == "amount":
            return QColor(self.pal["green"] if kind == "in" else self.pal["red"])
        if role == Qt.ItemDataRole.TextAlignmentRole and key == "amount":
            return Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        return None


class HistoryProxy(QSortFilterProxyModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.search = ""
        self.kind_filter = "all"
        self.category_filter = "all"
        self.date_on = False
        self.date_from = ""
        self.date_to = ""
        self.setSortRole(Qt.ItemDataRole.UserRole)
        self.setDynamicSortFilter(True)

    def filterAcceptsRow(self, source_row, source_parent):
        model = self.sourceModel()
        if source_row >= len(model.rows):
            return False
        row = model.rows[source_row]
        if self.kind_filter in ("in", "out") and row.get("kind") != self.kind_filter:
            return False
        if self.category_filter != "all" and (row.get("category") or "") != self.category_filter:
            return False
        if self.date_on:
            day = str(row.get("ts") or "")[:10]
            if self.date_from and day < self.date_from:
                return False
            if self.date_to and day > self.date_to:
                return False
        if self.search:
            hay = " ".join(str(row.get(k) or "") for k in
                           ("item", "category", "note", "ts", "account")).casefold()
            if self.search not in hay:
                return False
        return True


class EditOpDialog(FramelessDialog):
    def __init__(self, storage, row, parent=None):
        super().__init__(parent)
        self.storage = storage
        self.row = row
        self.setWindowTitle("Редактировать операцию")
        self.setMinimumWidth(420)
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.kind_combo = QComboBox()
        self.kind_combo.addItem("Доход", "in")
        self.kind_combo.addItem("Расход", "out")
        idx = self.kind_combo.findData(row.get("kind") or "in")
        if idx >= 0:
            self.kind_combo.setCurrentIndex(idx)
        self.amount_edit = QLineEdit(str(int(row.get("amount") or 0)))
        self.account_combo = QComboBox()
        self.account_combo.addItem("Наличные", "cash")
        self.account_combo.addItem("Банк", "bank")
        a_idx = self.account_combo.findData(row.get("account") or "cash")
        if a_idx >= 0:
            self.account_combo.setCurrentIndex(a_idx)
        self.category_combo = QComboBox()
        self.category_combo.setEditable(True)
        self.item_edit = QLineEdit(row.get("item") or "")
        self.item_edit.setPlaceholderText("Что / предмет")
        form.addRow("Тип", self.kind_combo)
        form.addRow("Сумма, $", self.amount_edit)
        form.addRow("Счёт", self.account_combo)
        form.addRow("Категория", self.category_combo)
        form.addRow("Что / предмет", self.item_edit)
        self._load_categories()
        self.kind_combo.currentIndexChanged.connect(self._load_categories)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save |
                                   QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        lay.addLayout(form)
        lay.addWidget(buttons)

    def _load_categories(self, *_):
        current = self.category_combo.currentText().strip()
        categories = self.storage.categories(self.kind_combo.currentData() or "in")
        self.category_combo.blockSignals(True)
        self.category_combo.clear()
        existing = self.row.get("category")
        for name in categories + ([existing] if existing and existing not in categories else []):
            self.category_combo.addItem(name)
        if current:
            i = self.category_combo.findText(current)
            if i >= 0:
                self.category_combo.setCurrentIndex(i)
            else:
                self.category_combo.setEditText(current)
        else:
            i = self.category_combo.findText(existing or "")
            if i >= 0:
                self.category_combo.setCurrentIndex(i)
        self.category_combo.blockSignals(False)

    def _save(self):
        raw = self.amount_edit.text().strip().replace(" ", "").replace(",", ".")
        try:
            amount = int(round(float(raw.replace("$", ""))))
        except ValueError:
            amount = 0
        if amount <= 0:
            QMessageBox.warning(self, "История операций", "Введите сумму больше нуля.")
            return
        kind = self.kind_combo.currentData() or "in"
        category = self.category_combo.currentText().strip() or "Другое"
        item = self.item_edit.text().strip() or category
        account = self.account_combo.currentData() or "cash"
        if self.storage.kassa is None:
            self.reject()
            return
        self.storage.kassa.update_op(int(self.row["id"]), kind, amount, account, category, item)
        self.accept()


class HistoryPage(QWidget):
    def __init__(self, storage, parent=None):
        super().__init__(parent)
        self.storage = storage
        self._build()
        self.refresh()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        head = QHBoxLayout()
        titles = QVBoxLayout()
        titles.setSpacing(2)
        title = QLabel("История операций")
        title.setObjectName("pageTitle")
        subtitle = QLabel("Полный журнал доходов и расходов из базы профиля")
        subtitle.setObjectName("pageSubtitle")
        titles.addWidget(title)
        titles.addWidget(subtitle)
        head.addLayout(titles)
        head.addStretch(1)
        export_btn = QPushButton("Экспорт CSV")
        export_btn.setIcon(icon("profile", 16, "#A1A5B4"))
        export_btn.clicked.connect(self._export_csv)
        head.addWidget(export_btn)
        refresh_btn = QPushButton("Обновить")
        refresh_btn.setIcon(icon("refresh", 16, "#A1A5B4"))
        refresh_btn.clicked.connect(self.refresh)
        head.addWidget(refresh_btn)
        root.addLayout(head)

        filters = QHBoxLayout()
        filters.setSpacing(8)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Поиск по комментарию / предмету…")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setFixedWidth(260)
        self.search_edit.textChanged.connect(self._apply_filters)
        filters.addWidget(self.search_edit)

        self.kind_filter = QComboBox()
        self.kind_filter.addItem("Все типы", "all")
        self.kind_filter.addItem("Доходы", "in")
        self.kind_filter.addItem("Расходы", "out")
        self.kind_filter.setFixedWidth(125)
        self.kind_filter.currentIndexChanged.connect(self._apply_filters)
        filters.addWidget(self.kind_filter)

        self.category_filter = QComboBox()
        self.category_filter.addItem("Все категории", "all")
        self.category_filter.setFixedWidth(170)
        self.category_filter.currentIndexChanged.connect(self._apply_filters)
        filters.addWidget(self.category_filter)

        self.date_check = QCheckBox("За период")
        self.date_check.stateChanged.connect(self._apply_filters)
        filters.addWidget(self.date_check)
        self.date_from = QDateEdit()
        self.date_from.setCalendarPopup(True)
        self.date_from.setDisplayFormat("dd.MM.yyyy")
        self.date_from.setDate(QDate.currentDate().addMonths(-1))
        self.date_from.dateChanged.connect(self._apply_filters)
        filters.addWidget(self.date_from)
        self.date_to = QDateEdit()
        self.date_to.setCalendarPopup(True)
        self.date_to.setDisplayFormat("dd.MM.yyyy")
        self.date_to.setDate(QDate.currentDate())
        self.date_to.dateChanged.connect(self._apply_filters)
        filters.addWidget(self.date_to)
        filters.addStretch(1)
        self.count_label = QLabel("")
        self.count_label.setObjectName("muted")
        filters.addWidget(self.count_label)
        root.addLayout(filters)

        self.model = HistoryModel(self)
        self.proxy = HistoryProxy(self)
        self.proxy.setSourceModel(self.model)
        self.table = QTableView()
        self.table.setModel(self.proxy)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setSortingEnabled(True)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(32)
        self.table.doubleClicked.connect(self._on_double_click)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._context_menu)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(6, QHeaderView.ResizeMode.Stretch)
        self.table.sortByColumn(0, Qt.SortOrder.DescendingOrder)
        root.addWidget(self.table, 1)

    def _apply_filters(self, *_):
        self.proxy.search = self.search_edit.text().strip().casefold()
        self.proxy.kind_filter = self.kind_filter.currentData()
        self.proxy.category_filter = self.category_filter.currentData()
        self.proxy.date_on = self.date_check.isChecked()
        self.proxy.date_from = self.date_from.date().toString("yyyy-MM-dd")
        self.proxy.date_to = self.date_to.date().toString("yyyy-MM-dd")
        self.proxy.invalidateFilter()
        self._update_count()

    def _update_count(self):
        total = len(self.model.rows)
        shown = self.proxy.rowCount()
        self.count_label.setText(f"Операций: {total}" if shown == total
                                 else f"Показано {shown} из {total}")

    def _selected_row(self):
        idx = self.table.currentIndex()
        if not idx.isValid():
            return None
        src = self.proxy.mapToSource(idx)
        if 0 <= src.row() < len(self.model.rows):
            return self.model.rows[src.row()]
        return None

    def _on_double_click(self, _index):
        row = self._selected_row()
        if row is not None:
            self._edit_row(row)

    def _context_menu(self, pos):
        row = self._selected_row()
        if row is None:
            return
        menu = QMenu(self)
        act_edit = menu.addAction("Редактировать")
        act_delete = menu.addAction("Удалить")
        act_copy = menu.addAction("Копировать строку")
        action = menu.exec(self.table.viewport().mapToGlobal(pos))
        if action == act_edit:
            self._edit_row(row)
        elif action == act_delete:
            self._delete_row(row)
        elif action == act_copy:
            from PySide6.QtWidgets import QApplication
            text = " | ".join(str(v) for v in (
                row.get("ts"), row.get("kind"), row.get("account"),
                row.get("category"), row.get("amount"), row.get("item"),
                row.get("note")))
            QApplication.clipboard().setText(text)

    def _edit_row(self, row):
        dlg = EditOpDialog(self.storage, row, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.refresh()

    def _delete_row(self, row):
        answer = QMessageBox.question(
            self, "Удалить операцию",
            f"Удалить операцию «{row.get('item') or row.get('category') or '—'}» "
            f"на {fmt(row.get('amount') or 0)} $?")
        if answer != QMessageBox.StandardButton.Yes:
            return
        if self.storage.kassa is None:
            return
        self.storage.kassa.delete_op(int(row["id"]))
        self.refresh()

    def _export_csv(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Экспорт истории", "history.csv", "CSV (*.csv)")
        if not path:
            return
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as fh:
                writer = csv.writer(fh, delimiter=";")
                writer.writerow(["Дата", "Тип", "Счёт", "Категория", "Сумма", "Что", "Комментарий"])
                for r in range(self.proxy.rowCount()):
                    row = self.model.rows[self.proxy.mapToSource(
                        self.proxy.index(r, 0)).row()]
                    writer.writerow([
                        row.get("ts") or "",
                        "Доход" if row.get("kind") == "in" else "Расход",
                        ACCOUNT_LABEL.get(row.get("account"), row.get("account") or ""),
                        row.get("category") or "",
                        row.get("amount") or 0,
                        row.get("item") or "",
                        row.get("note") or "",
                    ])
            QMessageBox.information(self, "Экспорт", f"Сохранено: {path}")
        except OSError as exc:
            QMessageBox.warning(self, "Экспорт", f"Не удалось сохранить файл: {exc}")

    def refresh(self):
        if self.storage.kassa is None:
            return
        try:
            key = str(self.storage.get_setting("ui_theme", "majestic") or "majestic")
        except Exception:
            key = "majestic"
        self.model.pal = palette(key)
        rows = self.storage.ops()
        self.model.set_rows(rows)
        current = self.category_filter.currentData()
        categories = sorted({str(r.get("category") or "") for r in rows if r.get("category")})
        self.category_filter.blockSignals(True)
        self.category_filter.clear()
        self.category_filter.addItem("Все категории", "all")
        for cat in categories:
            self.category_filter.addItem(cat, cat)
        idx = self.category_filter.findData(current)
        self.category_filter.setCurrentIndex(idx if idx >= 0 else 0)
        self.category_filter.blockSignals(False)
        self._apply_filters()
