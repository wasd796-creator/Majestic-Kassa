"""Страница «Обзор»: KPI-карточки, цель, онлайн, быстрая запись и таблица операций."""
from __future__ import annotations

from datetime import date, timedelta

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QButtonGroup, QComboBox, QDialog, QDialogButtonBox,
    QFormLayout, QFrame, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit, QProgressBar, QPushButton, QTableView, QVBoxLayout,
    QWidget,
)

from ...core.theme import palette
from ..frameless import (
    FramelessDialog, FramelessInputDialog as QInputDialog,
    FramelessMessageBox as QMessageBox,
)
from ..icons import icon

COLUMNS = [
    ("ts", "Дата"),
    ("kind", "Тип"),
    ("account", "Счёт"),
    ("category", "Категория"),
    ("amount", "Сумма"),
    ("item", "Что / предмет"),
]
ACCOUNT_LABEL = {"cash": "Наличные", "bank": "Банк"}


def fmt(n):
    return f"{int(n):,}".replace(",", " ")


def fmt_signed(n):
    return ("+" if n > 0 else "−" if n < 0 else "") + fmt(abs(n))


class OpsModel(QAbstractTableModel):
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
        if not index.isValid():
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
                return row.get("item") or row.get("note") or "—"
        if role == Qt.ItemDataRole.UserRole:
            if key == "amount":
                return amount if kind == "in" else -amount
            if key == "kind":
                return 0 if kind == "in" else 1
            if key == "account":
                return ACCOUNT_LABEL.get(row.get("account"), "")
            return str(row.get(key) or "").lower()
        if role == Qt.ItemDataRole.ForegroundRole and key == "amount":
            return QColor(self.pal["green"] if kind == "in" else self.pal["red"])
        if role == Qt.ItemDataRole.TextAlignmentRole and key == "amount":
            return Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        if role == Qt.ItemDataRole.ToolTipRole and row.get("note"):
            return row.get("note")
        return None


class OpsFilterProxy(QSortFilterProxyModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.search = ""
        self.kind_filter = "all"
        self.account_filter = "all"
        self.setSortRole(Qt.ItemDataRole.UserRole)
        self.setDynamicSortFilter(True)

    def set_search(self, text):
        self.search = (text or "").strip().casefold()
        self.invalidateFilter()

    def set_kind(self, kind):
        self.kind_filter = kind
        self.invalidateFilter()

    def set_account(self, account):
        self.account_filter = account
        self.invalidateFilter()

    def filterAcceptsRow(self, source_row, source_parent):
        model = self.sourceModel()
        if source_row >= len(model.rows):
            return False
        row = model.rows[source_row]
        if self.kind_filter in ("in", "out") and row.get("kind") != self.kind_filter:
            return False
        if self.account_filter in ("cash", "bank") and row.get("account") != self.account_filter:
            return False
        if self.search:
            hay = " ".join(str(row.get(k) or "") for k in
                           ("item", "category", "note", "ts")).casefold()
            if self.search not in hay:
                return False
        return True


class KassaPage(QWidget):
    def __init__(self, storage, parent=None):
        super().__init__(parent)
        self.storage = storage
        self.on_profile_changed = None
        self._kind = "in"
        self._account = "cash"
        self._build()
        self.refresh()

    # --- построение ---
    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        # Шапка: заголовок + быстрый выбор профиля.
        head = QHBoxLayout()
        titles = QVBoxLayout()
        titles.setSpacing(2)
        title_row = QHBoxLayout()
        title_row.setSpacing(6)
        title = QLabel("Обзор")
        title.setObjectName("pageTitle")
        info = QLabel("i")
        info.setObjectName("infoBadge")
        info.setAlignment(Qt.AlignmentFlag.AlignCenter)
        info.setToolTip("Баланс, итоги дня и быстрая запись операции")
        title_row.addWidget(title)
        title_row.addWidget(info)
        title_row.addStretch(1)
        titles.addLayout(title_row)
        subtitle = QLabel("Баланс, итоги дня и быстрая запись операции")
        subtitle.setObjectName("pageSubtitle")
        titles.addWidget(subtitle)
        head.addLayout(titles)
        head.addStretch(1)

        prof_cap = QLabel("Профиль")
        prof_cap.setObjectName("muted")
        head.addWidget(prof_cap)
        self.profile_combo = QComboBox()
        self.profile_combo.setMinimumWidth(130)
        self._fill_profile_combo()
        self.profile_combo.currentTextChanged.connect(self._change_profile)
        head.addWidget(self.profile_combo)
        new_btn = QPushButton("+ новый")
        new_btn.clicked.connect(self._new_profile)
        head.addWidget(new_btn)
        rename_btn = QPushButton()
        rename_btn.setObjectName("iconButton")
        rename_btn.setIcon(icon("profile", 16, "#9CA3AF"))
        rename_btn.setToolTip("Переименовать профиль")
        rename_btn.setFixedSize(30, 30)
        rename_btn.clicked.connect(self._rename_profile)
        head.addWidget(rename_btn)
        del_btn = QPushButton()
        del_btn.setObjectName("iconButton")
        del_btn.setIcon(icon("trash", 16, "#9CA3AF"))
        del_btn.setToolTip("Удалить профиль")
        del_btn.setFixedSize(30, 30)
        del_btn.clicked.connect(self._delete_profile)
        head.addWidget(del_btn)
        root.addLayout(head)

        # 4 KPI-карточки.
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(12)
        self.kpi_cash, self.kpi_cash_sub = self._kpi_card(kpi_row, "НАЛИЧНЫЕ")
        self.kpi_bank, self.kpi_bank_sub = self._kpi_card(kpi_row, "БАНК")
        self.kpi_total, self.kpi_total_sub = self._kpi_card(kpi_row, "ОБЩИЙ КАПИТАЛ")
        self.kpi_today, self.kpi_today_sub = self._kpi_card(kpi_row, "ИТОГ ЗА ДЕНЬ")
        root.addLayout(kpi_row)

        # Панель быстрых действий.
        actions_card = QFrame()
        actions_card.setObjectName("card")
        actions = QHBoxLayout(actions_card)
        actions.setContentsMargins(14, 10, 14, 10)
        actions.setSpacing(8)
        quick_in = QPushButton("+ Доход")
        quick_in.setObjectName("primary")
        quick_in.clicked.connect(lambda: self.focus_amount("in"))
        actions.addWidget(quick_in)
        quick_out = QPushButton("− Расход")
        quick_out.setObjectName("danger")
        quick_out.clicked.connect(lambda: self.focus_amount("out"))
        actions.addWidget(quick_out)
        transfer_btn = QPushButton(" Перевод / Банкомат")
        transfer_btn.setIcon(icon("transfer", 15, "#9CA3AF"))
        transfer_btn.clicked.connect(self._open_transfer)
        actions.addWidget(transfer_btn)
        actions.addStretch(1)
        hint = QLabel("Ctrl+Alt+M — быстрая запись в игре")
        hint.setObjectName("muted")
        actions.addWidget(hint)
        balance_btn = QPushButton("Поправить баланс")
        balance_btn.clicked.connect(self._adjust_balance)
        actions.addWidget(balance_btn)
        root.addWidget(actions_card)

        # Средний ряд: цель / онлайн / последние операции (50% / 25% / 25%).
        middle = QHBoxLayout()
        middle.setSpacing(12)
        middle.addWidget(self._build_goal_card(), 2)
        middle.addWidget(self._build_online_card(), 1)
        middle.addWidget(self._build_recent_card(), 1)
        root.addLayout(middle)

        root.addWidget(self._build_quick_form())
        root.addLayout(self._build_filters())

        self.model = OpsModel(self)
        self.proxy = OpsFilterProxy(self)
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
        header = self.table.horizontalHeader()
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        self.table.sortByColumn(0, Qt.SortOrder.DescendingOrder)
        root.addWidget(self.table, 1)

    def _kpi_card(self, row_layout, title):
        card = QFrame()
        card.setObjectName("card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(4)
        cap = QLabel(title)
        cap.setObjectName("kpiLabel")
        value = QLabel("0 $")
        value.setObjectName("kpiValue")
        sub = QLabel("")
        sub.setObjectName("kpiSub")
        lay.addWidget(cap)
        lay.addWidget(value)
        lay.addWidget(sub)
        card.setMinimumHeight(108)
        row_layout.addWidget(card, 1)
        return value, sub

    def _build_goal_card(self):
        card = QFrame()
        card.setObjectName("card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(8)
        top = QHBoxLayout()
        cap = QLabel("ФИНАНСОВАЯ ЦЕЛЬ")
        cap.setObjectName("kpiLabel")
        top.addWidget(cap)
        top.addStretch(1)
        edit_btn = QPushButton("Изменить цель")
        edit_btn.clicked.connect(self._edit_goal)
        top.addWidget(edit_btn)
        lay.addLayout(top)
        self.goal_title = QLabel("Цель не выбрана")
        self.goal_title.setObjectName("goalTitle")
        self.goal_title.setWordWrap(True)
        lay.addWidget(self.goal_title)
        self.goal_bar = QProgressBar()
        self.goal_bar.setRange(0, 100)
        self.goal_bar.setValue(0)
        self.goal_bar.setTextVisible(False)
        self.goal_bar.setFixedHeight(8)
        lay.addWidget(self.goal_bar)
        self.goal_detail = QLabel("")
        self.goal_detail.setObjectName("muted")
        self.goal_detail.setWordWrap(True)
        lay.addWidget(self.goal_detail)
        lay.addStretch(1)
        card.setMinimumHeight(150)
        return card

    def _build_online_card(self):
        card = QFrame()
        card.setObjectName("card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(6)
        cap = QLabel("ОНЛАЙН")
        cap.setObjectName("kpiLabel")
        lay.addWidget(cap)
        self.online_today = QLabel("Сегодня: 0 мин")
        self.online_hour = QLabel("За час: 0 / 60 мин")
        self.online_month = QLabel("За месяц: 0 мин")
        for lbl in (self.online_today, self.online_hour, self.online_month):
            lbl.setObjectName("onlineLine")
            lay.addWidget(lbl)
        lay.addStretch(1)
        card.setMinimumHeight(150)
        return card

    def _build_recent_card(self):
        card = QFrame()
        card.setObjectName("card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(6)
        cap = QLabel("ПОСЛЕДНИЕ ОПЕРАЦИИ")
        cap.setObjectName("kpiLabel")
        lay.addWidget(cap)
        self.recent_box = QVBoxLayout()
        self.recent_box.setSpacing(4)
        lay.addLayout(self.recent_box)
        lay.addStretch(1)
        card.setMinimumHeight(150)
        return card

    def _build_quick_form(self):
        card = QFrame()
        card.setObjectName("card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)

        caption = QLabel("ЗАПИСАТЬ ОПЕРАЦИЮ ВРУЧНУЮ")
        caption.setObjectName("kpiLabel")
        lay.addWidget(caption)

        form = QHBoxLayout()
        form.setSpacing(6)

        self.amount_edit = QLineEdit()
        self.amount_edit.setPlaceholderText("Сумма, $")
        self.amount_edit.setFixedWidth(110)
        form.addWidget(self.amount_edit)

        self.btn_in = QPushButton("Доход")
        self.btn_out = QPushButton("Расход")
        self.btn_in.setObjectName("toggleKind")
        self.btn_out.setObjectName("toggleKind")
        self.btn_in.setProperty("kind", "in")
        self.btn_out.setProperty("kind", "out")
        for btn in (self.btn_in, self.btn_out):
            btn.setCheckable(True)
            btn.setMinimumWidth(74)
        self.btn_in.setChecked(True)
        group = QButtonGroup(self)
        group.setExclusive(True)
        group.addButton(self.btn_in)
        group.addButton(self.btn_out)
        self.btn_in.clicked.connect(lambda: self._set_kind("in"))
        self.btn_out.clicked.connect(lambda: self._set_kind("out"))
        form.addWidget(self.btn_in)
        form.addWidget(self.btn_out)

        self.category_combo = QComboBox()
        self.category_combo.setEditable(True)
        self.category_combo.setFixedWidth(150)
        form.addWidget(self.category_combo)

        self.item_edit = QLineEdit()
        self.item_edit.setPlaceholderText("Что / предмет")
        form.addWidget(self.item_edit, 1)

        self.btn_cash = QPushButton("Наличные")
        self.btn_bank = QPushButton("Банк")
        for btn in (self.btn_cash, self.btn_bank):
            btn.setObjectName("toggleAcc")
            btn.setCheckable(True)
            btn.setMinimumWidth(72)
        self.btn_cash.setChecked(True)
        acc_group = QButtonGroup(self)
        acc_group.setExclusive(True)
        acc_group.addButton(self.btn_cash)
        acc_group.addButton(self.btn_bank)
        self.btn_cash.clicked.connect(lambda: self._set_account("cash"))
        self.btn_bank.clicked.connect(lambda: self._set_account("bank"))
        form.addWidget(self.btn_cash)
        form.addWidget(self.btn_bank)

        add_btn = QPushButton("Записать операцию")
        add_btn.setObjectName("primary")
        add_btn.clicked.connect(self._add)
        form.addWidget(add_btn)
        lay.addLayout(form)

        self.amount_edit.returnPressed.connect(self._add)
        self.item_edit.returnPressed.connect(self._add)
        self._set_kind("in", initial=True)
        return card

    def _build_filters(self):
        row = QHBoxLayout()
        row.setSpacing(8)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Поиск по операциям…")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setFixedWidth(280)
        self.search_edit.textChanged.connect(self._apply_filters)
        row.addWidget(self.search_edit)

        self.kind_filter = QComboBox()
        self.kind_filter.addItem("Все типы", "all")
        self.kind_filter.addItem("Доходы", "in")
        self.kind_filter.addItem("Расходы", "out")
        self.kind_filter.setFixedWidth(130)
        self.kind_filter.currentIndexChanged.connect(self._apply_filters)
        row.addWidget(self.kind_filter)

        self.account_filter_combo = QComboBox()
        self.account_filter_combo.addItem("Все счета", "all")
        self.account_filter_combo.addItem("Наличные", "cash")
        self.account_filter_combo.addItem("Банк", "bank")
        self.account_filter_combo.setFixedWidth(130)
        self.account_filter_combo.currentIndexChanged.connect(self._apply_filters)
        row.addWidget(self.account_filter_combo)

        row.addStretch(1)
        self.count_label = QLabel("")
        self.count_label.setObjectName("muted")
        row.addWidget(self.count_label)
        return row

    # --- профили ---
    def _fill_profile_combo(self):
        if not hasattr(self, "profile_combo"):
            return
        self.profile_combo.blockSignals(True)
        self.profile_combo.clear()
        names = list(self.storage.profiles().keys())
        self.profile_combo.addItems(names)
        idx = self.profile_combo.findText(self.storage.profile)
        if idx >= 0:
            self.profile_combo.setCurrentIndex(idx)
        self.profile_combo.blockSignals(False)

    def _change_profile(self, name):
        if not name or name == self.storage.profile or self.storage.kassa is None:
            return
        self.storage.open_profile(name)
        self._notify_profile_changed()

    def _notify_profile_changed(self):
        self._fill_profile_combo()
        callback = getattr(self, "on_profile_changed", None)
        if callable(callback):
            callback()
        else:
            self.refresh()

    def _new_profile(self):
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
        self._notify_profile_changed()

    def _rename_profile(self):
        old = self.storage.profile
        if not old:
            return
        new, ok = QInputDialog.getText(
            self, "Переименовать профиль", "Новое название:", text=old)
        if not ok or not new.strip() or new.strip() == old:
            return
        if not self.storage.rename_profile(old, new.strip()):
            QMessageBox.warning(self, "Профиль", "Не удалось переименовать профиль.")
            return
        self._notify_profile_changed()

    def _delete_profile(self):
        name = self.storage.profile
        if not name:
            return
        if len(self.storage.profiles()) <= 1:
            QMessageBox.information(
                self, "Профиль", "Нельзя удалить единственный профиль.")
            return
        answer = QMessageBox.question(
            self, "Удалить профиль",
            f"Удалить профиль «{name}» вместе с его базой? Действие необратимо.")
        if answer != QMessageBox.StandardButton.Yes:
            return
        if not self.storage.delete_profile(name):
            QMessageBox.warning(self, "Профиль", "Не удалось удалить профиль.")
            return
        self._notify_profile_changed()

    # --- логика ---
    def _set_kind(self, kind, initial=False):
        self._kind = kind
        current = self.category_combo.currentText().strip()
        self.category_combo.blockSignals(True)
        self.category_combo.clear()
        self.category_combo.addItems(self.storage.categories(kind))
        if current:
            idx = self.category_combo.findText(current)
            if idx >= 0:
                self.category_combo.setCurrentIndex(idx)
            else:
                self.category_combo.setEditText(current)
        self.category_combo.blockSignals(False)

    def _set_account(self, account):
        self._account = "bank" if account == "bank" else "cash"

    def _apply_filters(self, *_):
        self.proxy.set_search(self.search_edit.text())
        self.proxy.set_kind(self.kind_filter.currentData())
        self.proxy.set_account(self.account_filter_combo.currentData())
        self._update_count()

    def _update_count(self):
        total = len(self.model.rows)
        shown = self.proxy.rowCount()
        if shown == total:
            self.count_label.setText(f"Операций: {total}")
        else:
            self.count_label.setText(f"Показано {shown} из {total}")

    def focus_amount(self, kind=None):
        if kind in ("in", "out"):
            self._set_kind(kind)
            (self.btn_in if kind == "in" else self.btn_out).setChecked(True)
        self.amount_edit.setFocus()
        self.amount_edit.selectAll()

    def _open_transfer(self):
        if self.storage.kassa is None:
            return
        dlg = FramelessDialog(self)
        dlg.setWindowTitle("Перевод между счетами")
        dlg.setMinimumWidth(360)
        lay = QVBoxLayout(dlg)
        form = QFormLayout()
        amount = QLineEdit()
        amount.setPlaceholderText("Сумма, $")
        from_combo = QComboBox()
        from_combo.addItem("Наличные", "cash")
        from_combo.addItem("Банк", "bank")
        to_combo = QComboBox()
        to_combo.addItem("Банк", "bank")
        to_combo.addItem("Наличные", "cash")
        form.addRow("Сумма, $", amount)
        form.addRow("Откуда", from_combo)
        form.addRow("Куда", to_combo)
        lay.addLayout(form)
        hint = QLabel("Перевод между своими счетами не влияет на доходы и расходы.")
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        lay.addWidget(buttons)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        raw = amount.text().strip().replace(" ", "").replace(",", ".").replace("$", "")
        try:
            value = int(round(float(raw or 0)))
        except ValueError:
            value = 0
        if value <= 0:
            QMessageBox.warning(self, "Перевод", "Введите сумму больше нуля.")
            return
        if from_combo.currentData() == to_combo.currentData():
            QMessageBox.warning(self, "Перевод", "Выберите разные счета.")
            return
        self.storage.add_transfer(value, from_combo.currentData(), to_combo.currentData())
        self.refresh()

    def _adjust_balance(self):
        if self.storage.kassa is None:
            return
        account, ok = QInputDialog.getItem(
            self, "Поправить баланс", "Счёт:", ["Наличные", "Банк"], 0, False)
        if not ok:
            return
        acc = "cash" if account == "Наличные" else "bank"
        current = self.storage.balance(acc)
        raw, ok = QInputDialog.getText(
            self, "Поправить баланс",
            f"Новый баланс «{account}» (сейчас {fmt(current)} $):",
            text=str(current))
        if not ok:
            return
        raw = raw.strip().replace(" ", "").replace(",", ".").replace("$", "")
        try:
            value = int(round(float(raw or 0)))
        except ValueError:
            QMessageBox.warning(self, "Баланс", "Введите число.")
            return
        self.storage.kassa.set_balance(acc, value)
        self.refresh()

    def _add(self):
        if self.storage.kassa is None:
            return
        raw = self.amount_edit.text().strip().replace(" ", "").replace(",", ".")
        raw = raw.replace("$", "")
        try:
            amount = int(round(float(raw)))
        except ValueError:
            amount = 0
        if amount <= 0:
            QMessageBox.warning(self, "Касса", "Введите сумму больше нуля.")
            self.amount_edit.setFocus()
            self.amount_edit.selectAll()
            return
        category = self.category_combo.currentText().strip() or "Другое"
        item = self.item_edit.text().strip() or category
        account = self._account or "cash"
        self.storage.add(self._kind, amount, account, category, item)
        self.amount_edit.clear()
        self.item_edit.clear()
        self.refresh()
        self.amount_edit.setFocus()

    # --- цель / онлайн / последние операции ---
    def _update_goal(self):
        if self.storage.kassa is None or not hasattr(self, "goal_title"):
            return
        title = str(self.storage.get_setting("goal_title", "") or "").strip()
        try:
            amount = max(0, int(float(str(
                self.storage.get_setting("goal_amount", "0") or "0").replace(",", "."))))
        except (TypeError, ValueError):
            amount = 0
        total = self.storage.balance("cash") + self.storage.balance("bank")
        if not title or amount <= 0:
            self.goal_title.setText("Цель не выбрана")
            self.goal_bar.setValue(0)
            self.goal_bar.setStyleSheet("")
            self.goal_detail.setText(
                "Нажмите «Изменить цель», чтобы выбрать товар или сумму накоплений.")
            return
        pct = total / amount if amount > 0 else 0.0
        reached = total >= amount
        self.goal_title.setText(title)
        self.goal_bar.setValue(int(max(0.0, min(1.0, pct)) * 100))
        if reached:
            self.goal_bar.setStyleSheet(
                f"QProgressBar::chunk{{background:{self._pal()['green']};border-radius:4px;}}")
            self.goal_detail.setText(
                f"Накоплено {fmt(total)} $ из {fmt(amount)} $ — цель достигнута!")
        else:
            self.goal_bar.setStyleSheet("")
            self.goal_detail.setText(
                f"Накоплено {fmt(total)} $ из {fmt(amount)} $ · "
                f"{pct * 100:.0f}% · осталось {fmt(max(0, amount - total))} $")

    def _edit_goal(self):
        if self.storage.kassa is None:
            return
        dlg = FramelessDialog(self)
        dlg.setWindowTitle("Финансовая цель")
        dlg.setMinimumWidth(400)
        lay = QVBoxLayout(dlg)
        form = QFormLayout()
        title_edit = QLineEdit(str(self.storage.get_setting("goal_title", "") or ""))
        title_edit.setPlaceholderText("Например: Sultan RS")
        amount_edit = QLineEdit(str(self.storage.get_setting("goal_amount", "") or ""))
        amount_edit.setPlaceholderText("Сумма цели, $")
        form.addRow("Название", title_edit)
        form.addRow("Сумма цели, $", amount_edit)
        lay.addLayout(form)
        hint = QLabel("Считается по сумме наличных и банка.")
        hint.setObjectName("muted")
        lay.addWidget(hint)
        buttons = QHBoxLayout()
        clear_btn = QPushButton("Очистить")
        clear_btn.clicked.connect(lambda: dlg.done(2))
        buttons.addWidget(clear_btn)
        buttons.addStretch(1)
        cancel_btn = QPushButton("Отмена")
        cancel_btn.clicked.connect(dlg.reject)
        buttons.addWidget(cancel_btn)
        save_btn = QPushButton("Сохранить")
        save_btn.setObjectName("primary")
        save_btn.clicked.connect(lambda: dlg.done(1))
        buttons.addWidget(save_btn)
        lay.addLayout(buttons)
        result = dlg.exec()
        if result == 2:
            self.storage.set_setting("goal_title", "")
            self.storage.set_setting("goal_amount", "0")
            self._update_goal()
            return
        if result != 1:
            return
        title = title_edit.text().strip()
        digits = "".join(ch for ch in amount_edit.text() if ch.isdigit())
        amount = int(digits) if digits else 0
        if not title or amount <= 0:
            QMessageBox.information(
                self, "Финансовая цель", "Укажите название цели и сумму больше нуля.")
            return
        self.storage.set_setting("goal_title", title)
        self.storage.set_setting("goal_amount", str(amount))
        self._update_goal()

    def _update_online(self):
        if self.storage.kassa is None or not hasattr(self, "online_today"):
            return
        today = date.today()
        try:
            today_sec = self.storage.online_day(today)[1]
            month_sec = self.storage.online_seconds_between(
                date(today.year, today.month, 1), today + timedelta(days=1))
            hour_sec = (self.storage.online_hour_seconds()
                        if hasattr(self.storage, "online_hour_seconds") else 0)
        except Exception:
            today_sec = month_sec = hour_sec = 0
        self.online_today.setText(f"Сегодня: {int(today_sec // 60)} мин")
        self.online_hour.setText(
            f"За час: {min(60, int(hour_sec // 60))} / 60 мин")
        self.online_month.setText(f"За месяц: {int(month_sec // 60)} мин")

    def _update_recent(self):
        if not hasattr(self, "recent_box"):
            return
        while self.recent_box.count():
            item = self.recent_box.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
        rows = sorted(self.model.rows, key=lambda r: str(r.get("ts") or ""),
                      reverse=True)[:5]
        if not rows:
            empty = QLabel("Пока нет операций")
            empty.setObjectName("muted")
            self.recent_box.addWidget(empty)
            return
        for row in rows:
            holder = QWidget()
            line = QHBoxLayout(holder)
            line.setContentsMargins(0, 0, 0, 0)
            line.setSpacing(6)
            kind = row.get("kind", "in")
            amount = int(row.get("amount") or 0)
            item_text = row.get("item") or row.get("note") or row.get("category") or "—"
            title = QLabel(str(item_text))
            title.setToolTip(str(item_text))
            date_lbl = QLabel(str(row.get("ts") or "")[:16])
            date_lbl.setObjectName("muted")
            total = QLabel(("+" if kind == "in" else "−") + fmt(amount) + " $")
            pal = self._pal()
            total.setStyleSheet(
                f"color:{pal['green'] if kind == 'in' else pal['red']};font-weight:600;")
            line.addWidget(title)
            line.addWidget(date_lbl)
            line.addStretch(1)
            line.addWidget(total)
            self.recent_box.addWidget(holder)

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
        self.model.pal = pal
        self.model.set_rows(self.storage.ops())
        self._update_count()
        self._fill_profile_combo()
        s = self.storage
        cash, bank, assets = s.balance("cash"), s.balance("bank"), s.assets_total()
        total = cash + bank + assets
        inc, exp, _ = s.today_stats()
        net = inc - exp
        self.kpi_cash.setText(f"{fmt(cash)} $")
        self.kpi_cash_sub.setText("Наличные на руках")
        self.kpi_bank.setText(f"{fmt(bank)} $")
        self.kpi_bank_sub.setText("Деньги на банковском счёте")
        self.kpi_total.setText(f"{fmt(total)} $")
        self.kpi_total_sub.setText(
            f"Наличные + банк + активы {fmt(assets)} $" if assets else "Наличные + банк")
        self.kpi_today.setText(f"{fmt_signed(net)} $")
        self.kpi_today.setStyleSheet(
            f"color: {pal['green'] if net >= 0 else pal['red']};")
        self.kpi_today_sub.setText(f"Пришло +{fmt(inc)} · ушло −{fmt(exp)}")
        self._update_goal()
        self._update_online()
        self._update_recent()
