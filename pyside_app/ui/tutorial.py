"""Интерактивный гайд новичка: подсветка элементов и подсказки по шагам."""
from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget,
)

# (ключ раздела/элемента или None, заголовок, короткое описание)
STEPS = (
    (None, "Добро пожаловать в Majestic Helper",
     "Короткий тур по разделам. Слева — профиль (отдельная база), сервер и "
     "меню разделов. В любой момент тур можно пропустить, а потом пройти "
     "заново в разделе «Помощь»."),
    ("kassa", "Обзор",
     "Главный экран учёта: кнопки «+ Доход» и «− Расход», переводы через "
     "«Банкомат», баланс и цель накоплений. Из любого места работают "
     "Ctrl+Alt+M (доход) и Ctrl+Alt+N (расход)."),
    ("history", "Операции",
     "Вся история доходов и расходов: фильтры по типу, категории и дате, "
     "поиск, редактирование и удаление записей."),
    ("stats", "Аналитика",
     "Графики и сводки по периодам: откуда приходят деньги, на что уходят, "
     "динамика баланса."),
    ("online", "Мониторинг",
     "Учёт времени в игре: программа сама отмечает онлайн-сессии, а "
     "показывает статистику по дням."),
    ("assets", "Имущество",
     "Список твоего имущества (машины, дома и т. п.) с оценкой стоимости — "
     "видно, сколько денег вложено в активы."),
    ("market", "Маркетплейс",
     "Живые цены серверов из официального API Majestic RP: категории, "
     "поиск и история цен. Нужен API-ключ с majestic-files.net — он "
     "указывается в «Настройках»."),
    ("calc", "Калькулятор",
     "Расчёты флипа, крафта и окупаемости вложений: подставляет цены и "
     "считает прибыль до покупки."),
    ("timers", "Таймеры",
     "Повторяющиеся дела и напоминания: чек-лист на день, кастомные "
     "таймеры с уведомлениями."),
    ("wiki_jobs", "База знаний",
     "Справочник по игре: таблицы работ, готовки и крафтов, законы и RP, "
     "MIN & MAX цен, ограбления, оружие и навыки. Переключай вкладки "
     "внутри раздела."),
    ("winter_btn", "Зимний пропуск",
     "Отдельная страница с расчётом Зимнего пропуска: уровни, награды, "
     "пулы предметов и фото."),
    ("appearance", "Оформление",
     "Темы интерфейса (Majestic, тёмная, светлая), свои цвета и настройка "
     "игрового оверлея: угол, прозрачность, поверх окон."),
    ("settings", "Настройки",
     "Профили, сервер по умолчанию, API-ключ Маркетплейса, горячие "
     "клавиши, автозапуск, резервные копии и экспорт в CSV."),
    ("help", "Помощь",
     "Инструкция, горячие клавиши, FAQ и безопасность. Здесь же кнопка "
     "«Пройти обучение заново», чтобы вернуться к этому туру."),
)


class TutorialOverlay(QWidget):
    """Полупрозрачный слой поверх главного окна с подсветкой цели и карточкой шага."""

    finished = Signal()

    def __init__(self, window, resolve_target, settle_target=None):
        super().__init__(window)
        self._window = window
        self._resolve_target = resolve_target
        self._settle_target = settle_target
        self._index = 0
        self._key = None
        self._target = None
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._build_panel()
        self.hide()

    def _build_panel(self):
        panel = QFrame(self)
        panel.setObjectName("card")
        panel.setFixedWidth(380)
        lay = QVBoxLayout(panel)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(8)
        self._counter = QLabel()
        self._counter.setObjectName("muted")
        lay.addWidget(self._counter)
        self._title = QLabel()
        self._title.setStyleSheet("font-size:16px;font-weight:600;")
        self._title.setWordWrap(True)
        lay.addWidget(self._title)
        self._body = QLabel()
        self._body.setObjectName("muted")
        self._body.setWordWrap(True)
        lay.addWidget(self._body)
        row = QHBoxLayout()
        row.setSpacing(8)
        self._skip_btn = QPushButton("Пропустить")
        self._skip_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._skip_btn.clicked.connect(self._finish)
        row.addWidget(self._skip_btn)
        row.addStretch(1)
        self._back_btn = QPushButton("Назад")
        self._back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._back_btn.clicked.connect(self._prev)
        row.addWidget(self._back_btn)
        self._next_btn = QPushButton("Далее")
        self._next_btn.setObjectName("primary")
        self._next_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._next_btn.clicked.connect(self._next)
        row.addWidget(self._next_btn)
        lay.addLayout(row)
        self._panel = panel

    def start(self):
        self._index = 0
        self.setGeometry(self._window.rect())
        self.show()
        self.raise_()
        self.setFocus()
        self._apply_step()

    def sync(self):
        if not self.isVisible():
            return
        self.setGeometry(self._window.rect())
        self._position_panel()
        self.update()

    def _apply_step(self):
        key, title, text = STEPS[self._index]
        self._key = key
        self._target = self._resolve_target(key)
        self._counter.setText(f"Шаг {self._index + 1} из {len(STEPS)}")
        self._title.setText(title)
        self._body.setText(text)
        self._back_btn.setVisible(self._index > 0)
        self._next_btn.setText("Готово" if self._index == len(STEPS) - 1 else "Далее")
        self._position_panel()
        self.update()
        # Развёрнутая секция сайдбара раскладывается после обработки событий —
        # уточняем прокрутку и позицию подсветки, когда layout устоится.
        QTimer.singleShot(0, self._settle)
        QTimer.singleShot(80, self.sync)

    def _settle(self):
        if not self.isVisible():
            return
        if callable(self._settle_target):
            self._settle_target(self._key)
        self.sync()

    def _position_panel(self):
        self._panel.layout().activate()
        self._panel.adjustSize()
        w, h = self._panel.width(), self._panel.height()
        win_w, win_h = self.width(), self.height()
        hole = self._hole_rect()
        if hole is not None and hole.right() + 16 + w <= win_w - 12:
            x = hole.right() + 16
        elif hole is not None and hole.left() - 16 - w >= 12:
            x = hole.left() - 16 - w
        else:
            x = (win_w - w) // 2
        x = max(12, min(x, win_w - w - 12))
        y = (win_h - h) // 2
        if hole is not None:
            y = hole.center().y() - h // 2
        y = max(48, min(y, win_h - h - 16))
        self._panel.move(x, y)

    def _hole_rect(self):
        target = self._target
        if target is None or not target.isVisible():
            return None
        top_left = target.mapTo(self._window, QPoint(0, 0))
        return QRect(top_left, target.size()).adjusted(-5, -5, 5, 5)

    def _next(self):
        if self._index >= len(STEPS) - 1:
            self._finish()
            return
        self._index += 1
        self._apply_step()

    def _prev(self):
        if self._index <= 0:
            return
        self._index -= 1
        self._apply_step()

    def _finish(self):
        self.hide()
        self._target = None
        self.finished.emit()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self._finish()
            return
        super().keyPressEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        hole = self._hole_rect()
        path = QPainterPath()
        path.setFillRule(Qt.FillRule.OddEvenFill)
        path.addRect(QRectF(self.rect()))
        if hole is not None:
            path.addRoundedRect(QRectF(hole), 10, 10)
        painter.fillPath(path, QColor(0, 0, 0, 155))
        if hole is not None:
            try:
                accent = self._window._pal()["accent"]
            except Exception:
                accent = "#E11D48"
            painter.setPen(QPen(QColor(accent), 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(QRectF(hole), 10, 10)
        painter.end()
