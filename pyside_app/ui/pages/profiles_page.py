"""Страница «Профили и базы»: управление базами kassa_*.db и обслуживание данных."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QFrame, QHBoxLayout, QHeaderView, QLabel,
    QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout,
    QWidget,
)

from ..frameless import (
    FramelessInputDialog as QInputDialog, FramelessMessageBox as QMessageBox,
)

ACCENT = "#E11D48"
GREEN = "#10B981"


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


class ProfilesPage(QWidget):
    def __init__(self, storage, parent=None, embedded=False):
        super().__init__(parent)
        self.storage = storage
        self.embedded = embedded
        self.on_profiles_changed = None
        self.on_profile_switched = None
        self._build()
        self.refresh()

    def _build(self):
        outer = QVBoxLayout(self)
        if self.embedded:
            outer.setContentsMargins(0, 0, 0, 0)
            outer.setSpacing(14)
        else:
            outer.setContentsMargins(24, 20, 24, 20)
            outer.setSpacing(10)
            titles = QVBoxLayout()
            titles.setSpacing(2)
            title = QLabel("Профили и базы")
            title.setObjectName("pageTitle")
            subtitle = QLabel("Каждый профиль — отдельная база kassa_*.db рядом с программой")
            subtitle.setObjectName("pageSubtitle")
            titles.addWidget(title)
            titles.addWidget(subtitle)
            outer.addLayout(titles)

        card, lay = _card(
            "ПРОФИЛИ",
            "Переключение профиля меняет активную базу. Действия применяются "
            "к выбранному профилю.")
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Профиль", "Файл", "Размер", "Изменён"])
        self.table.horizontalHeaderItem(2).setTextAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(32)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        header.resizeSection(0, 180)
        header.resizeSection(2, 110)
        header.resizeSection(3, 160)
        self.table.setMinimumHeight(200)
        lay.addWidget(self.table)

        row = QHBoxLayout()
        row.setSpacing(8)
        for text, slot in (
            ("Открыть", self._open),
            ("+ Новый", self._new),
            ("Переименовать", self._rename),
            ("Удалить", self._delete),
        ):
            btn = QPushButton(text)
            btn.clicked.connect(slot)
            row.addWidget(btn)
        row.addStretch(1)
        lay.addLayout(row)
        outer.addWidget(card)

        data_card, data_lay = _card(
            "ОБСЛУЖИВАНИЕ ДАННЫХ",
            "Резервная копия сохраняется в папку backups/ (хранятся последние 10 копий). "
            "Сброс очищает операции, сессии, цены, правила и настройки текущего профиля.")
        row2 = QHBoxLayout()
        row2.setSpacing(8)
        backup_btn = QPushButton("Создать резервную копию")
        backup_btn.clicked.connect(self._backup)
        export_btn = QPushButton("Экспорт операций в CSV")
        export_btn.clicked.connect(self._export)
        reset_btn = QPushButton("Сбросить все данные…")
        reset_btn.setObjectName("danger")
        reset_btn.clicked.connect(self._reset)
        row2.addWidget(backup_btn)
        row2.addWidget(export_btn)
        row2.addWidget(reset_btn)
        row2.addStretch(1)
        data_lay.addLayout(row2)
        self.data_note = QLabel("")
        self.data_note.setObjectName("muted")
        self.data_note.setWordWrap(True)
        data_lay.addWidget(self.data_note)
        outer.addWidget(data_card)
        if not self.embedded:
            outer.addStretch(1)

    def refresh(self):
        profiles = self.storage.profiles()
        self.table.setRowCount(0)
        for name, path in profiles.items():
            row = self.table.rowCount()
            self.table.insertRow(row)
            path = Path(path)
            size = 0
            mtime = ""
            try:
                stat = path.stat()
                size = stat.st_size
                mtime = datetime.fromtimestamp(stat.st_mtime).strftime("%d.%m.%Y %H:%M")
            except OSError:
                pass
            values = [
                name + ("  (активный)" if name == self.storage.profile else ""),
                str(path),
                f"{size / 1024:.0f} КБ",
                mtime or "—",
            ]
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                if col == 0:
                    item.setData(Qt.ItemDataRole.UserRole, name)
                if col == 1:
                    item.setToolTip(value)
                if col == 2:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(row, col, item)
            if name == self.storage.profile:
                self.table.selectRow(row)

    def _selected(self):
        row = self.table.currentRow()
        if row < 0:
            return None
        item = self.table.item(row, 0)
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _notify_switch(self):
        self.refresh()
        if callable(self.on_profiles_changed):
            self.on_profiles_changed()
        if callable(self.on_profile_switched):
            self.on_profile_switched()

    def _open(self):
        name = self._selected()
        if not name or name == self.storage.profile:
            return
        self.storage.open_profile(name)
        self._notify_switch()

    def _new(self):
        name, ok = QInputDialog.getText(self, "Новый профиль", "Название профиля:")
        if not ok or not name.strip():
            return
        clean = self.storage.clean_profile_name(name)
        if not clean:
            QMessageBox.warning(self, "Профиль", "Некорректное название профиля.")
            return
        if clean in self.storage.profiles():
            QMessageBox.warning(self, "Профиль", "Профиль с таким названием уже есть.")
            return
        if self.storage.new_profile(clean) is None:
            QMessageBox.warning(self, "Профиль", "Не удалось создать профиль.")
            return
        self._notify_switch()

    def _rename(self):
        old = self._selected()
        if not old:
            return
        new, ok = QInputDialog.getText(self, "Переименовать профиль",
                                       "Новое название:", text=old)
        if not ok or not new.strip() or new.strip() == old:
            return
        if not self.storage.rename_profile(old, new.strip()):
            QMessageBox.warning(self, "Профиль", "Не удалось переименовать профиль.")
            return
        self._notify_switch()

    def _delete(self):
        name = self._selected()
        if not name:
            return
        if len(self.storage.profiles()) <= 1:
            QMessageBox.information(self, "Профиль",
                                    "Нельзя удалить единственный профиль.")
            return
        answer = QMessageBox.question(
            self, "Удалить профиль",
            f"Удалить профиль «{name}» вместе с его базой? Действие необратимо.")
        if answer != QMessageBox.StandardButton.Yes:
            return
        if not self.storage.delete_profile(name):
            QMessageBox.warning(self, "Профиль", "Не удалось удалить профиль.")
            return
        self._notify_switch()

    def _backup(self):
        try:
            path = self.storage.backup()
        except Exception as exc:
            path = None
            self.data_note.setText(f"Ошибка резервной копии: {exc}")
            return
        if path:
            self.data_note.setText(f"Резервная копия создана: {Path(path).name}")
        else:
            self.data_note.setText("База пуста — резервную копию создавать не из чего.")

    def _export(self):
        try:
            path = self.storage.export_csv()
        except Exception as exc:
            self.data_note.setText(f"Ошибка экспорта: {exc}")
            return
        if path:
            self.data_note.setText(f"Экспортировано в {Path(path).name}")
        else:
            self.data_note.setText("Экспорт не удался.")

    def _reset(self):
        answer = QMessageBox.question(
            self, "Сброс данных",
            "Точно сбросить ВСЕ данные текущего профиля? "
            "Сначала лучше сделать резервную копию.")
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.storage.reset_all()
        self.data_note.setText("Данные профиля сброшены.")
        if callable(self.on_profile_switched):
            self.on_profile_switched()
