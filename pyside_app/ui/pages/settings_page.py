"""Страница «Настройки»: профили и базы, запуск, оверлей, горячие клавиши и правила."""
from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from ..frameless import (
    FramelessInputDialog as QInputDialog, FramelessMessageBox as QMessageBox,
)
from ..hotkeys import HOTKEYS
from ..overlay import OVERLAY_DEFAULT_POS, POSITIONS, normalize_position
from .profiles_page import ProfilesPage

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


class SettingsPage(QWidget):
    def __init__(self, storage, parent=None):
        super().__init__(parent)
        self.storage = storage
        self.on_overlay_changed = None
        self.on_profiles_changed = None
        self.on_profile_switched = None
        self.profiles = ProfilesPage(self.storage, embedded=True)
        self.profiles.on_profiles_changed = self._emit_profiles_changed
        self.profiles.on_profile_switched = self._emit_profile_switched
        self._build()
        self.refresh()

    def _emit_profiles_changed(self):
        if callable(self.on_profiles_changed):
            self.on_profiles_changed()

    def _emit_profile_switched(self):
        if callable(self.on_profile_switched):
            self.on_profile_switched()

    def _build(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 20, 24, 20)
        outer.setSpacing(10)
        titles = QVBoxLayout()
        titles.setSpacing(2)
        title = QLabel("Настройки")
        title.setObjectName("pageTitle")
        subtitle = QLabel(
            "Профили и базы, параметры запуска, оверлей, горячие клавиши и правила")
        subtitle.setObjectName("pageSubtitle")
        titles.addWidget(title)
        titles.addWidget(subtitle)
        outer.addLayout(titles)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        box = QVBoxLayout(content)
        box.setContentsMargins(0, 0, 8, 0)
        box.setSpacing(14)
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)
        self._content_box = box

        box.addWidget(self._build_launch())
        box.addWidget(self._build_overlay())
        box.addWidget(self._build_hotkeys())
        box.addWidget(self.profiles)
        box.addWidget(self._build_rules())
        box.addStretch(1)

    def _build_launch(self):
        card, lay = _card("ПАРАМЕТРЫ ЗАПУСКА ПРОГРАММЫ")
        row = QHBoxLayout()
        lbl = QLabel("Состояние окна при запуске")
        lbl.setObjectName("muted")
        self.window_combo = QComboBox()
        self.window_combo.addItem("Развёрнуто на весь экран", "maximized")
        self.window_combo.addItem("Свёрнуто в трей", "tray")
        self.window_combo.currentIndexChanged.connect(self._launch_changed)
        row.addWidget(lbl)
        row.addWidget(self.window_combo)
        row.addStretch(1)
        lay.addLayout(row)

        self.autostart_box = QCheckBox("Запускать вместе с Windows (автозагрузка)")
        self.autostart_box.toggled.connect(self._autostart_changed)
        lay.addWidget(self.autostart_box)

        self.with_game_box = QCheckBox(
            "Начинать учёт онлайна только при запущенной GTA5.exe")
        self.with_game_box.toggled.connect(self._launch_changed)
        lay.addWidget(self.with_game_box)

        limit_row = QHBoxLayout()
        limit_lbl = QLabel("Дневной лимит трат, $ (0 — без лимита)")
        limit_lbl.setObjectName("muted")
        self.limit_edit = QLineEdit()
        self.limit_edit.setFixedWidth(140)
        self.limit_edit.editingFinished.connect(self._save_limit)
        limit_row.addWidget(limit_lbl)
        limit_row.addWidget(self.limit_edit)
        limit_row.addStretch(1)
        lay.addLayout(limit_row)
        return card

    def _build_overlay(self):
        card, lay = _card(
            "ОВЕРЛЕЙ",
            "Небольшое окно поверх игры с наличными, банком и итогом за день.")
        self.overlay_box = QCheckBox("Показывать оверлей")
        self.overlay_box.toggled.connect(self._overlay_changed)
        lay.addWidget(self.overlay_box)

        self.overlay_game_box = QCheckBox("Показывать только когда запущена GTA5.exe")
        self.overlay_game_box.toggled.connect(self._overlay_changed)
        lay.addWidget(self.overlay_game_box)

        self.overlay_drag_box = QCheckBox("Разрешить перетаскивать оверлей мышью")
        self.overlay_drag_box.toggled.connect(self._overlay_changed)
        lay.addWidget(self.overlay_drag_box)

        row = QHBoxLayout()
        pos_lbl = QLabel("Позиция")
        pos_lbl.setObjectName("muted")
        self.pos_combo = QComboBox()
        for name in POSITIONS:
            self.pos_combo.addItem(name)
        self.pos_combo.currentIndexChanged.connect(self._overlay_changed)
        row.addWidget(pos_lbl)
        row.addWidget(self.pos_combo)
        row.addStretch(1)
        lay.addLayout(row)
        return card

    def _build_hotkeys(self):
        card, lay = _card(
            "ГОРЯЧИЕ КЛАВИШИ",
            "Глобальные сочетания работают даже когда окно свёрнуто в трей.")
        for _hotkey_id, (combo, desc) in HOTKEYS.items():
            row = QHBoxLayout()
            key_lbl = QLabel(combo)
            key_lbl.setObjectName("keyBadge")
            row.addWidget(key_lbl)
            text = QLabel(desc)
            row.addWidget(text)
            row.addStretch(1)
            lay.addLayout(row)
        note = QLabel("Ctrl+Alt+M — быстрый доход, Ctrl+Alt+N — быстрый расход, "
                      "Ctrl+Alt+H — показать/скрыть оверлей.")
        note.setObjectName("muted")
        note.setWordWrap(True)
        lay.addWidget(note)
        return card

    def _build_rules(self):
        card, lay = _card(
            "ПРАВИЛА АВТОКАТЕГОРИЙ",
            "Если в названии предмета встречается шаблон — при ручном вводе "
            "подставляется нужная категория.")
        self.rules_list = QListWidget()
        self.rules_list.setMaximumHeight(160)
        lay.addWidget(self.rules_list)
        row = QHBoxLayout()
        add_btn = QPushButton("+ Добавить правило")
        add_btn.clicked.connect(self._add_rule)
        del_btn = QPushButton("Удалить выбранное")
        del_btn.clicked.connect(self._delete_rule)
        row.addWidget(add_btn)
        row.addWidget(del_btn)
        row.addStretch(1)
        lay.addLayout(row)
        return card

    # --- обновление состояния ---
    def refresh(self):
        if self.storage.kassa is None:
            return
        s = self.storage
        self._loading = True
        win = str(s.launch_setting("launch_window", "maximized") or "maximized")
        self.window_combo.setCurrentIndex(max(0, self.window_combo.findData(win)))
        self.autostart_box.setChecked(s.autostart_enabled())
        self.with_game_box.setChecked(str(s.launch_setting("launch_with_game", "0")) == "1")
        self.limit_edit.setText(str(s.get_setting("limit_day", "0") or "0"))
        self.overlay_box.setChecked(str(s.get_setting("overlay_on", "0")) == "1")
        self.overlay_game_box.setChecked(str(s.get_setting("overlay_only_game", "1")) == "1")
        self.overlay_drag_box.setChecked(str(s.get_setting("overlay_drag_enabled", "0")) == "1")
        pos = normalize_position(s.get_setting("overlay_pos", OVERLAY_DEFAULT_POS))
        self.pos_combo.setCurrentIndex(max(0, self.pos_combo.findText(pos)))
        self._load_rules()
        if hasattr(self, "profiles"):
            self.profiles.refresh()
        self._loading = False

    def _load_rules(self):
        self.rules_list.clear()
        for rule in self.storage.rules():
            self.rules_list.addItem(f"{rule.get('pattern') or ''}  →  "
                                    f"{rule.get('category') or ''}")

    # --- обработчики ---
    def _launch_changed(self):
        if getattr(self, "_loading", False) or self.storage.kassa is None:
            return
        self.storage.save_launch_setting("launch_window",
                                         self.window_combo.currentData() or "maximized")
        self.storage.save_launch_setting(
            "launch_with_game", "1" if self.with_game_box.isChecked() else "0")

    def _autostart_changed(self, checked):
        if getattr(self, "_loading", False) or self.storage.kassa is None:
            return
        if not self.storage.set_autostart(checked):
            self.autostart_box.blockSignals(True)
            self.autostart_box.setChecked(not checked)
            self.autostart_box.blockSignals(False)
            QMessageBox.warning(self, "Настройки", "Не удалось изменить автозагрузку.")

    def _save_limit(self):
        if self.storage.kassa is None:
            return
        raw = self.limit_edit.text().strip().replace(" ", "").replace(",", ".")
        try:
            value = max(0, int(round(float(raw or 0))))
        except ValueError:
            value = 0
        self.storage.set_setting("limit_day", str(value))
        self.limit_edit.setText(str(value))

    def _overlay_changed(self, *_):
        if getattr(self, "_loading", False) or self.storage.kassa is None:
            return
        s = self.storage
        s.set_setting("overlay_on", "1" if self.overlay_box.isChecked() else "0")
        s.set_setting("overlay_only_game", "1" if self.overlay_game_box.isChecked() else "0")
        s.set_setting("overlay_drag_enabled", "1" if self.overlay_drag_box.isChecked() else "0")
        s.set_setting("overlay_pos", self.pos_combo.currentText())
        if callable(self.on_overlay_changed):
            self.on_overlay_changed()

    def _add_rule(self):
        pattern, ok = QInputDialog.getText(self, "Новое правило", "Если в предмете есть:")
        if not ok or not pattern.strip():
            return
        categories = sorted(set(self.storage.bk.INCOME_CATS + self.storage.bk.EXPENSE_CATS))
        category, ok = QInputDialog.getItem(
            self, "Новое правило", "Ставить категорию:", categories, 0, True)
        if not ok or not category.strip():
            return
        self.storage.add_rule(pattern.strip(), category.strip())
        self._load_rules()

    def _delete_rule(self):
        item = self.rules_list.currentItem()
        if item is None:
            return
        pattern = item.text().split("  →  ")[0].strip()
        if not pattern:
            return
        self.storage.delete_rule(pattern)
        self._load_rules()
