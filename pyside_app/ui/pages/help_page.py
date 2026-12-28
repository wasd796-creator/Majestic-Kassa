"""Страница «Помощь»: инструкция, горячие клавиши, FAQ, безопасность и версия."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

from ...core.theme import palette
from ..hotkeys import HOTKEYS

VERSION = "v5.1.0"
GITHUB_URL = "https://github.com/wasd796-creator/Majestic-Kassa"

FAQ_ITEMS = (
    ("Почему оверлей не виден в игре?",
     "Проверь, что оверлей включён в «Настройках», а игра запущена — по умолчанию "
     "оверлей показывается только при работающем GTA5.exe. Режим поверх окон и "
     "прозрачность настраиваются в «Оформлении», переключается оверлей по Ctrl+Alt+H."),
    ("Как сделать резервную копию базы?",
     "Открой «Настройки» → блок «Обслуживание данных» → «Создать резервную копию». "
     "Копии складываются в папку backups/ (хранятся последние 10). Там же — экспорт "
     "операций в CSV и сброс данных текущего профиля."),
    ("Где хранятся мои данные?",
     "В локальных файлах рядом с программой: каждый профиль — отдельная база "
     "kassa_*.db. Данные никуда не отправляются, кроме запросов цен Маркетплейса "
     "по официальному API Majestic RP."),
)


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


class HelpPage(QWidget):
    def __init__(self, storage=None, parent=None):
        super().__init__(parent)
        self.storage = storage
        self.on_start_tutorial = None
        self._build()

    def _build(self):
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 20, 24, 20)
        outer.setSpacing(10)
        titles = QVBoxLayout()
        titles.setSpacing(2)
        title = QLabel("Помощь")
        title.setObjectName("pageTitle")
        subtitle = QLabel("Инструкция, горячие клавиши, FAQ и безопасность")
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

        # --- инструкция ---
        steps_card, steps_lay = _card(
            "КАК ПОЛЬЗОВАТЬСЯ ПРОГРАММОЙ",
            "Три шага, чтобы начать вести учёт:")
        steps = (
            ("1. Выбери профиль и сервер",
             "В карточке слева укажи профиль (отдельная база kassa_*.db) и сервер. "
             "Создавать, переименовывать и удалять профили можно в «Настройках»."),
            ("2. Вноси деньги вручную",
             "На вкладке «Обзор» нажми «+ Доход» или «− Расход» (или Ctrl+Alt+M / "
             "Ctrl+Alt+N). Переводы между наличными и банком идут через «Банкомат»."),
            ("3. Смотри аналитику и цены",
             "«Мониторинг» считает время в игре, «Аналитика» — доходы и расходы, "
             "«Маркетплейс» показывает живые цены серверов по официальному API "
             "(нужен API-ключ с majestic-files.net)."),
        )
        for head, text in steps:
            head_lbl = QLabel(head)
            head_lbl.setStyleSheet("font-size:13px;font-weight:600;")
            steps_lay.addWidget(head_lbl)
            body = QLabel(text)
            body.setObjectName("muted")
            body.setWordWrap(True)
            steps_lay.addWidget(body)
        self.tutorial_btn = QPushButton("Пройти обучение заново")
        self.tutorial_btn.setObjectName("primary")
        self.tutorial_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.tutorial_btn.clicked.connect(self._start_tutorial)
        steps_lay.addSpacing(4)
        steps_lay.addWidget(self.tutorial_btn)
        box.addWidget(steps_card)

        # --- горячие клавиши ---
        keys_card, keys_lay = _card("ГОРЯЧИЕ КЛАВИШИ")
        for _hotkey_id, (combo, desc) in HOTKEYS.items():
            row = QHBoxLayout()
            key_lbl = QLabel(combo)
            key_lbl.setObjectName("keyBadge")
            row.addWidget(key_lbl)
            row.addWidget(QLabel(desc))
            row.addStretch(1)
            keys_lay.addLayout(row)
        box.addWidget(keys_card)

        # --- FAQ ---
        faq_card, faq_lay = _card("FAQ: ОВЕРЛЕЙ И БЭКАПЫ")
        for question, answer in FAQ_ITEMS:
            q_lbl = QLabel("• " + question)
            q_lbl.setStyleSheet("font-size:13px;font-weight:600;")
            q_lbl.setWordWrap(True)
            faq_lay.addWidget(q_lbl)
            a_lbl = QLabel(answer)
            a_lbl.setObjectName("muted")
            a_lbl.setWordWrap(True)
            faq_lay.addWidget(a_lbl)
        box.addWidget(faq_card)

        # --- безопасность ---
        safe_card, safe_lay = _card(
            "БЕЗОПАСНОСТЬ",
            "Легальная фанатская утилита личного учёта для игроков GTA 5 RP "
            "(Majestic RP).")
        for line in (
            "Программа не читает память GTA5.exe, не инжектится в процесс игры "
            "и не смотрит на экран.",
            "Игровые действия не автоматизируются: все деньги вносятся вручную.",
            "Онлайн-мониторинг использует только системный список процессов "
            "Windows, чтобы понять, запущена ли GTA5.exe.",
            "Все данные хранятся локально в kassa_*.db рядом с программой.",
        ):
            lbl = QLabel("✓  " + line)
            lbl.setWordWrap(True)
            lbl.setObjectName("greenText")
            safe_lay.addWidget(lbl)
        box.addWidget(safe_card)

        # --- версия и ссылка ---
        foot_card, foot_lay = _card("О ПРОГРАММЕ")
        ver = QLabel(f"Majestic Helper {VERSION}")
        ver.setStyleSheet("font-size:15px;font-weight:600;")
        foot_lay.addWidget(ver)
        self.link_label = QLabel()
        self.link_label.setOpenExternalLinks(True)
        self.link_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        foot_lay.addWidget(self.link_label)
        box.addWidget(foot_card)
        box.addStretch(1)
        self.refresh()

    def _start_tutorial(self):
        if callable(self.on_start_tutorial):
            self.on_start_tutorial()

    def refresh(self):
        key = "majestic"
        if self.storage is not None:
            try:
                key = str(self.storage.get_setting("ui_theme", "majestic") or "majestic")
            except Exception:
                pass
        pal = palette(key)
        self.link_label.setText(
            f'Исходный код и обновления: '
            f'<a style="color:{pal["accent"]};" href="{GITHUB_URL}">GitHub</a>')
