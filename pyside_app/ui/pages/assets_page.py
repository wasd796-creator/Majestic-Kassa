"""Страница «Имущество»: учёт активов (транспорт, дома, бизнес и т. п.)."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
    QFrame, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from ..frameless import FramelessDialog, FramelessMessageBox as QMessageBox

ACCENT = "#E11D48"
GREEN = "#10B981"

ASSET_KINDS = (
    ("transport", "Транспорт"), ("house", "Дом"), ("apartment", "Квартира"),
    ("business", "Бизнес"), ("warehouse", "Склад"), ("other", "Другое"),
)
KIND_LABEL = dict(ASSET_KINDS)
BREAKDOWN = (
    ("Транспорт", ("transport",)),
    ("Недвижимость", ("house", "apartment", "warehouse")),
    ("Бизнес", ("business",)),
    ("Другое", ("other",)),
)


def fmt(n):
    return f"{int(n or 0):,}".replace(",", " ")


class AssetDialog(FramelessDialog):
    def __init__(self, parent=None, data=None):
        super().__init__(parent)
        self.setWindowTitle("Имущество")
        self.setMinimumWidth(380)
        self.data = data or {}
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.kind = QComboBox()
        for key, label in ASSET_KINDS:
            self.kind.addItem(label, key)
        idx = self.kind.findData(self.data.get("kind") or "other")
        self.kind.setCurrentIndex(max(0, idx))
        self.name = QLineEdit(str(self.data.get("name") or ""))
        self.name.setPlaceholderText("Например: Sultan RS")
        self.value = QLineEdit(str(self.data.get("value") or ""))
        self.value.setPlaceholderText("Стоимость, $")
        self.note = QLineEdit(str(self.data.get("note") or ""))
        self.note.setPlaceholderText("Заметка (необязательно)")
        form.addRow("Тип", self.kind)
        form.addRow("Название", self.name)
        form.addRow("Стоимость, $", self.value)
        form.addRow("Заметка", self.note)
        lay.addLayout(form)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

    def values(self):
        raw = self.value.text().strip().replace(" ", "").replace(",", ".")
        try:
            value = max(0, int(round(float(raw or 0))))
        except ValueError:
            value = 0
        return {
            "kind": self.kind.currentData() or "other",
            "name": self.name.text().strip(),
            "value": value,
            "note": self.note.text().strip(),
        }


class AssetsPage(QWidget):
    def __init__(self, storage, parent=None):
        super().__init__(parent)
        self.storage = storage
        self._build()
        self.refresh()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(12)

        head = QHBoxLayout()
        titles = QVBoxLayout()
        titles.setSpacing(2)
        title = QLabel("Имущество")
        title.setObjectName("pageTitle")
        subtitle = QLabel("Транспорт, недвижимость и бизнес — входят в общий капитал")
        subtitle.setObjectName("pageSubtitle")
        titles.addWidget(title)
        titles.addWidget(subtitle)
        head.addLayout(titles)
        head.addStretch(1)
        add_btn = QPushButton("+ Добавить имущество")
        add_btn.setObjectName("primary")
        add_btn.clicked.connect(self._add)
        head.addWidget(add_btn)
        root.addLayout(head)

        kpi = QFrame()
        kpi.setObjectName("card")
        kl = QHBoxLayout(kpi)
        kl.setContentsMargins(20, 16, 20, 16)
        kl.setSpacing(12)
        total_col = QVBoxLayout()
        total_col.setSpacing(4)
        cap = QLabel("ОБЩАЯ СТОИМОСТЬ ИМУЩЕСТВА")
        cap.setObjectName("kpiLabel")
        self.total_label = QLabel("0 $")
        self.total_label.setObjectName("kpiValueAccent")
        self.total_label.setStyleSheet("font-size:32px;")
        total_col.addWidget(cap)
        total_col.addWidget(self.total_label)
        kl.addLayout(total_col)
        kl.addStretch(1)
        self.count_label = QLabel("Объектов: 0")
        self.count_label.setObjectName("muted")
        self.count_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        kl.addWidget(self.count_label)
        root.addWidget(kpi)

        breakdown_row = QHBoxLayout()
        breakdown_row.setSpacing(12)
        self.breakdown_labels = {}
        for title, _kinds in BREAKDOWN:
            tile = QFrame()
            tile.setObjectName("card")
            tl = QVBoxLayout(tile)
            tl.setContentsMargins(16, 12, 16, 12)
            tl.setSpacing(3)
            tcap = QLabel(title.upper())
            tcap.setObjectName("kpiLabel")
            tval = QLabel("0 $")
            tval.setStyleSheet("font-size:18px;font-weight:600;")
            tsub = QLabel("0 объектов")
            tsub.setObjectName("muted")
            tl.addWidget(tcap)
            tl.addWidget(tval)
            tl.addWidget(tsub)
            breakdown_row.addWidget(tile, 1)
            self.breakdown_labels[title] = (tval, tsub)
        root.addLayout(breakdown_row)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Тип", "Название", "Стоимость", "Заметка"])
        self.table.horizontalHeaderItem(2).setTextAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.verticalHeader().setDefaultSectionSize(44)
        table_font = QFont(self.table.font())
        table_font.setPointSizeF(10.5)
        self.table.setFont(table_font)
        header = self.table.horizontalHeader()
        header_font = QFont(header.font())
        header_font.setPointSizeF(9.5)
        header.setFont(header_font)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        header.resizeSection(0, 150)
        header.resizeSection(2, 180)
        header.resizeSection(3, 300)
        self.table.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.table.doubleClicked.connect(lambda _i: self._edit())
        root.addWidget(self.table, 1)

        self.empty_label = QLabel(
            "Имущества пока нет.\nНажми «+ Добавить имущество», чтобы учесть "
            "транспорт, недвижимость или бизнес.")
        self.empty_label.setObjectName("muted")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setWordWrap(True)
        self.empty_label.hide()
        root.addWidget(self.empty_label, 1)

        row = QHBoxLayout()
        edit_btn = QPushButton("Изменить")
        edit_btn.clicked.connect(self._edit)
        del_btn = QPushButton("Удалить")
        del_btn.clicked.connect(self._delete)
        row.addWidget(edit_btn)
        row.addWidget(del_btn)
        row.addStretch(1)
        root.addLayout(row)

    def _selected(self):
        row = self.table.currentRow()
        if row < 0:
            return None
        item = self.table.item(row, 0)
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _add(self):
        dlg = AssetDialog(self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        data = dlg.values()
        if not data["name"]:
            QMessageBox.information(self, "Имущество", "Укажи название.")
            return
        self.storage.add_asset(data["kind"], data["name"], data["value"], data["note"])
        self.refresh()

    def _edit(self):
        rows = {row["id"]: row for row in self.storage.assets()}
        asset_id = self._selected()
        if asset_id is None or asset_id not in rows:
            return
        dlg = AssetDialog(self, rows[asset_id])
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        data = dlg.values()
        if not data["name"]:
            QMessageBox.information(self, "Имущество", "Укажи название.")
            return
        self.storage.update_asset(asset_id, data["kind"], data["name"],
                                  data["value"], data["note"])
        self.refresh()

    def _delete(self):
        asset_id = self._selected()
        if asset_id is None:
            return
        answer = QMessageBox.question(self, "Имущество", "Удалить выбранное имущество?")
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.storage.delete_asset(asset_id)
        self.refresh()

    def refresh(self):
        if self.storage.kassa is None:
            return
        rows = self.storage.assets()
        self.table.setRowCount(0)
        for row in rows:
            idx = self.table.rowCount()
            self.table.insertRow(idx)
            values = [
                KIND_LABEL.get(row.get("kind"), "Другое"),
                row.get("name") or "",
                fmt(row.get("value")) + " $",
                row.get("note") or "",
            ]
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                if col == 0:
                    item.setData(Qt.ItemDataRole.UserRole, row.get("id"))
                if col == 2:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(idx, col, item)
        total = sum(int(r.get("value") or 0) for r in rows)
        self.total_label.setText(f"{fmt(total)} $")
        self.count_label.setText(f"Объектов: {len(rows)}")
        self.table.setVisible(bool(rows))
        self.empty_label.setVisible(not rows)
        for title, kinds in BREAKDOWN:
            subset = [r for r in rows if (r.get("kind") or "other") in kinds]
            value = sum(int(r.get("value") or 0) for r in subset)
            tval, tsub = self.breakdown_labels[title]
            tval.setText(f"{fmt(value)} $")
            tsub.setText(f"{len(subset)} объектов")
