"""Страница «Боевой пропуск»: калькулятор опыта, задания и лента наград."""
from __future__ import annotations

import bisect

from PySide6.QtCore import (
    QAbstractAnimation, QEasingCurve, QEvent, QPointF, QPropertyAnimation,
    QRectF, QSize, Qt, QTimer, Signal,
)
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QFrame, QGridLayout,
    QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPushButton, QProgressBar,
    QScrollArea, QSizePolicy, QSpinBox, QTableWidget, QTableWidgetItem,
    QTabWidget, QVBoxLayout, QWidget,
)

import bp_helper as bp
from ..frameless import FramelessDialog
from ..icons import icon
from .market_page import pil_to_pixmap

GREEN = "#10B981"
RED = "#EF4444"
RARITY_COLORS = {
    "gray": "#8A9AA8", "blue": "#4FA3FF", "purple": "#A879FF",
    "red": "#FF5A6E", "gold": "#F5C451", "unique": "#FF9B4A",
}

# Геометрия ленты (7 уровней на страницу, как в старом проекте).
TRACK_COLS = 7
FLAG_H = 20
NODE_H = 44
TOP_GAP = 6
LANE_H = 170
LANE_GAP = 10
TRACK_H = FLAG_H + NODE_H + TOP_GAP + LANE_H + LANE_GAP + LANE_H
LINE_Y = FLAG_H + NODE_H // 2
GUTTER_W = 84

BP_ACCENT = "#5AC8FA"
BP_ACCENT2 = "#8BE1FF"
BP_GOLD = "#F5C451"
BP_ICE = "#EAF8FF"
BP_DONE = "#8FD2F2"
BP_PANEL = "#13253E"
BP_LINE = "#24425F"
BP_MUTED = "#8FAAC6"
BP_INK = "#071523"


def fmt(value):
    try:
        return f"{int(round(float(value))):,}".replace(",", " ")
    except (TypeError, ValueError):
        return "0"


def _repolish(widget):
    try:
        widget.style().unpolish(widget)
        widget.style().polish(widget)
    except Exception:
        pass


class _ElidedLabel(QLabel):
    """QLabel в одну строку: длинный текст обрезается многоточием."""

    def __init__(self, text="", parent=None):
        super().__init__(parent)
        self._full = text or ""
        self.setSizePolicy(QSizePolicy.Policy.Ignored,
                           QSizePolicy.Policy.Preferred)
        self._update_text()

    def set_full_text(self, text):
        self._full = text or ""
        self._update_text()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._update_text()

    def _update_text(self):
        width = max(12, self.width())
        self.setText(self.fontMetrics().elidedText(
            self._full, Qt.TextElideMode.ElideRight, width))


class _ClickLabel(QLabel):
    clicked = Signal()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


class _TrackColumn(QFrame):
    """Колонка уровня: рисует линию трека на высоте узла."""

    def __init__(self, line_color, parent=None):
        super().__init__(parent)
        self._line_color = line_color

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(QPen(QColor(self._line_color), 3))
        painter.drawLine(QPointF(0, LINE_Y), QPointF(self.width(), LINE_Y))


class _LevelNode(QPushButton):
    """Круглый узел уровня с кольцами цели/текущего/фокуса и счётчиком."""

    def __init__(self, level, parent=None):
        super().__init__(str(level), parent)
        self.level = int(level)
        self.done = False
        self.planned = False
        self.current = False
        self.target = False
        self.focused = False
        self.sel_count = 0
        self.setFixedSize(40, 40)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setStyleSheet("background: transparent; border: none; padding: 0;")

    def set_state(self, *, done=False, planned=False, current=False,
                  target=False, focused=False, sel_count=0):
        self.done = bool(done)
        self.planned = bool(planned)
        self.current = bool(current)
        self.target = bool(target)
        self.focused = bool(focused)
        self.sel_count = int(sel_count)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        cx, cy = self.width() / 2.0, self.height() / 2.0
        no_brush = Qt.BrushStyle.NoBrush
        if self.target:
            painter.setBrush(no_brush)
            painter.setPen(QPen(QColor(BP_GOLD), 2.4))
            painter.drawEllipse(QPointF(cx, cy), 18.4, 18.4)
        if self.focused:
            painter.setBrush(no_brush)
            painter.setPen(QPen(QColor(BP_ACCENT), 2.0))
            painter.drawEllipse(QPointF(cx, cy), 17.4, 17.4)
        if self.current:
            painter.setBrush(no_brush)
            painter.setPen(QPen(QColor(BP_ICE), 1.8))
            painter.drawEllipse(QPointF(cx, cy), 16.0, 16.0)
        elif self.planned and not self.done:
            painter.setBrush(no_brush)
            painter.setPen(QPen(QColor(BP_ACCENT2), 1.4))
            painter.drawEllipse(QPointF(cx, cy), 16.5, 16.5)
        if self.done:
            fill, ink = BP_DONE, BP_INK
        elif self.planned:
            fill, ink = BP_ACCENT, BP_INK
        else:
            fill, ink = "#162B46", BP_MUTED
        painter.setBrush(QColor(fill))
        painter.setPen(QPen(QColor(BP_ACCENT if self.focused else BP_LINE), 1.2))
        painter.drawEllipse(QPointF(cx, cy), 14.2, 14.2)
        font = QFont(self.font())
        font.setBold(True)
        font.setPixelSize(11 if self.level < 100 else 9)
        painter.setFont(font)
        painter.setPen(QColor(ink))
        painter.drawText(QRectF(0, 0, self.width(), self.height()),
                         int(Qt.AlignmentFlag.AlignCenter), str(self.level))
        if self.sel_count:
            bx, by = cx + 12.5, cy - 11.5
            painter.setPen(QPen(QColor("#0B1628"), 1.5))
            painter.setBrush(QColor(BP_ACCENT))
            painter.drawEllipse(QPointF(bx, by), 7.5, 7.5)
            badge_font = QFont(self.font())
            badge_font.setBold(True)
            badge_font.setPixelSize(8)
            painter.setFont(badge_font)
            painter.setPen(QColor(BP_INK))
            painter.drawText(QRectF(bx - 7.5, by - 7.5, 15, 15),
                             int(Qt.AlignmentFlag.AlignCenter),
                             "9+" if self.sel_count > 9 else str(self.sel_count))


class _PageScroll(QScrollArea):
    """Вертикальная прокрутка страницы без видимой полосы сбоку."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("bpPageScroll")
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def wheelEvent(self, event):
        bar = self.verticalScrollBar()
        if bar.maximum() > bar.minimum():
            delta = event.angleDelta().y() or event.angleDelta().x()
            if delta:
                bar.setValue(bar.value() - int(delta / 120.0 * 96))
                event.accept()
                return
        super().wheelEvent(event)


class _TrackScroll(QScrollArea):
    """Горизонтальная лента уровней: колесо мыши листает уровни."""

    wheelStep = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("bpTrackScroll")
        self.setWidgetResizable(False)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFixedHeight(TRACK_H)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def wheelEvent(self, event):
        delta = event.angleDelta().y() or event.angleDelta().x()
        if delta:
            self.wheelStep.emit(-1 if delta > 0 else 1)
            event.accept()
            return
        super().wheelEvent(event)


class _BpMinimap(QWidget):
    """Мини-карта уровней: синее окно можно тащить мышью."""

    scrolled = Signal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(20)
        self.setMinimumWidth(200)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.total = 0
        self.cur = -1
        self.fin = -1
        self.tgt = -1
        self.win0 = 0.0
        self.win1 = 7.0
        self._drag_offset = None

    def set_state(self, total, cur, fin, tgt, win0, win1):
        self.total = int(total)
        self.cur = int(cur)
        self.fin = int(fin)
        self.tgt = int(tgt)
        self.win0 = float(win0)
        self.win1 = float(win1)
        self.update()

    def _x(self, pos):
        pad = 4.0
        return pad + (self.width() - 2 * pad) * (
            pos / float(max(1, self.total)))

    def _pos_at(self, x):
        pad = 4.0
        span = max(1.0, self.width() - 2 * pad)
        return max(0.0, min(float(self.total),
                            (x - pad) / span * self.total))

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = self.width(), self.height()
        painter.setPen(QPen(QColor(BP_LINE), 1))
        painter.setBrush(QColor(BP_PANEL))
        painter.drawRoundedRect(QRectF(0.5, 2.5, w - 1.0, h - 5.0),
                                7.5, 7.5)
        if self.total <= 0:
            return
        if self.cur >= 0:
            x0, x1 = self._x(0.0), self._x(self.cur + 0.5)
            if x1 > x0 + 1:
                painter.setPen(QPen(Qt.PenStyle.NoPen))
                painter.setBrush(QColor(BP_DONE))
                painter.drawRoundedRect(
                    QRectF(x0, 5.0, x1 - x0, h - 10.0), 4.5, 4.5)
        if self.fin > self.cur and self.fin >= 0:
            x0 = self._x(max(self.cur + 0.5, 0.0))
            x1 = self._x(self.fin + 0.5)
            if x1 > x0 + 1:
                painter.setPen(QPen(Qt.PenStyle.NoPen))
                painter.setBrush(QColor(BP_ACCENT))
                painter.drawRoundedRect(
                    QRectF(x0, 5.0, x1 - x0, h - 10.0), 4.5, 4.5)
        if 0 <= self.tgt < self.total:
            xt = self._x(self.tgt + 0.5)
            painter.setPen(QPen(QColor(BP_GOLD), 2))
            painter.drawLine(QPointF(xt, 1.5), QPointF(xt, h - 1.5))
        x0 = self._x(max(0.0, self.win0))
        x1 = self._x(min(float(self.total), self.win1))
        painter.setPen(QPen(QColor(BP_ACCENT2), 1.6))
        painter.setBrush(QColor(90, 200, 250, 36))
        painter.drawRoundedRect(
            QRectF(x0, 2.0, max(12.0, x1 - x0), h - 4.0), 7.0, 7.0)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.total > 0:
            pos = self._pos_at(event.position().x())
            if self.win0 <= pos <= self.win1:
                self._drag_offset = pos - self.win0
            else:
                self._drag_offset = (self.win1 - self.win0) / 2.0
            self.setCursor(Qt.CursorShape.SizeHorCursor)
            self._drag_to(pos - self._drag_offset)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if (self._drag_offset is not None
                and event.buttons() & Qt.MouseButton.LeftButton):
            pos = self._pos_at(event.position().x())
            self._drag_to(pos - self._drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._drag_offset is not None:
            self._drag_offset = None
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def _drag_to(self, start):
        visible = max(0.5, self.win1 - self.win0)
        start = max(0.0, min(float(self.total) - visible, start))
        self.scrolled.emit(start)


class BpPage(QWidget):
    def __init__(self, storage, parent=None):
        super().__init__(parent)
        self.storage = storage
        self.seed = bp.load_seed() or {}
        self.cache = {}
        self.selected_items = {}
        self.daily_done = {}
        self.data = dict(bp.DEFAULT_DATA)
        self._loading = False
        self._levels = []
        self._selected_level = 0
        self._level_page = 0
        self._last_res = None
        self._track_sig = None
        self._col_w = 160.0
        self._visible_cols = {}
        self._track_state = {}
        self._scroll_anim = None
        self._ui = {}
        self._restoring_ui = False
        self._ui_save_timer = QTimer(self)
        self._ui_save_timer.setSingleShot(True)
        self._ui_save_timer.setInterval(350)
        self._ui_save_timer.timeout.connect(self._flush_ui)
        self._build()
        self.refresh()

    # --- построение ---
    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 18, 24, 18)
        root.setSpacing(10)
        head = QHBoxLayout()
        titles = QVBoxLayout()
        titles.setSpacing(2)
        season = self.seed.get("season") or "Зимний пропуск"
        title = QLabel("Калькулятор Зимнего пропуска")
        title.setObjectName("pageTitle")
        self.status_label = QLabel(f"Опыт и распыление наград · {season}")
        self.status_label.setObjectName("pageSubtitle")
        titles.addWidget(title)
        titles.addWidget(self.status_label)
        head.addLayout(titles)
        head.addStretch(1)
        root.addLayout(head)

        if not self.seed or not self.seed.get("rewards"):
            empty = QLabel("Не найден файл данных bp_seed.json.gz")
            empty.setObjectName("muted")
            root.addWidget(empty, 1)
            return

        self.tabs = QTabWidget()
        root.addWidget(self.tabs, 1)
        self.tabs.addTab(self._wrap_page_scroll(self._build_track_tab()),
                         "Лента пропуска")
        self.tabs.addTab(self._wrap_page_scroll(self._build_tasks_tab()),
                         "Задания")
        self.tabs.addTab(self._wrap_page_scroll(self._build_data_tab()),
                         "Данные и расчёт")
        self.tabs.currentChanged.connect(self._on_tab_changed)

    @staticmethod
    def _wrap_page_scroll(page):
        scroll = _PageScroll()
        scroll.setWidget(page)
        return scroll

    # --- вкладка «Лента пропуска» ---
    def _build_track_tab(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 12, 0, 0)
        lay.setSpacing(10)
        lay.addWidget(self._build_hero())

        # Панель управления лентой.
        ctrl = QHBoxLayout()
        ctrl.setSpacing(8)
        self._sex_buttons = {}
        for sex, text in (("male", "Мужская ветка"), ("female", "Женская ветка")):
            btn = QPushButton(text)
            btn.setObjectName("segButton")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _=False, s=sex: self._set_sex(s))
            self._sex_buttons[sex] = btn
            ctrl.addWidget(btn)
        self._sex_buttons["male"].setChecked(True)
        hint = QLabel("Цвет полоски — редкость · «Распылить» — отметить распылённую награду")
        hint.setObjectName("muted")
        ctrl.addSpacing(6)
        ctrl.addWidget(hint)
        ctrl.addStretch(1)
        clear_btn = QPushButton("Снять все галочки")
        clear_btn.clicked.connect(self._clear_checks)
        ctrl.addWidget(clear_btn)
        wipe_btn = QPushButton("Очистить всё")
        wipe_btn.setObjectName("danger")
        wipe_btn.clicked.connect(self._clear_all)
        ctrl.addWidget(wipe_btn)
        auto_btn = QPushButton("Автораспыление")
        auto_btn.setObjectName("primary")
        auto_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        auto_btn.clicked.connect(self._open_auto_dialog)
        ctrl.addWidget(auto_btn)
        lay.addLayout(ctrl)

        # Поиск/переход по уровню и листание страниц.
        nav_card = QFrame()
        nav_card.setObjectName("card")
        nav = QVBoxLayout(nav_card)
        nav.setContentsMargins(12, 10, 12, 10)
        nav.setSpacing(8)

        jump_row = QHBoxLayout()
        jump_row.setSpacing(6)
        jump_lbl = QLabel("Уровень:")
        jump_lbl.setObjectName("muted")
        jump_row.addWidget(jump_lbl)
        self.jump_edit = QLineEdit()
        self.jump_edit.setPlaceholderText("№, например 120")
        self.jump_edit.setFixedWidth(150)
        self.jump_edit.returnPressed.connect(self._jump_to_level)
        jump_row.addWidget(self.jump_edit)
        jump_btn = QPushButton("Найти")
        jump_btn.clicked.connect(self._jump_to_level)
        jump_row.addWidget(jump_btn)
        current_btn = QPushButton("К текущему")
        current_btn.clicked.connect(self._jump_to_current)
        jump_row.addWidget(current_btn)
        jump_row.addStretch(1)
        self.level_title = QLabel("Выбран: —")
        self.level_title.setObjectName("goalTitle")
        jump_row.addWidget(self.level_title)
        self.level_goal_btn = QPushButton("Сделать целью")
        self.level_goal_btn.clicked.connect(self._open_reward_level)
        jump_row.addWidget(self.level_goal_btn)
        nav.addLayout(jump_row)

        page_row = QHBoxLayout()
        page_row.setSpacing(6)
        self.level_prev_btn = QPushButton("‹ Назад")
        self.level_prev_btn.clicked.connect(lambda: self._turn_level_page(-1))
        page_row.addWidget(self.level_prev_btn)
        self.level_page_label = QLabel("")
        self.level_page_label.setObjectName("muted")
        page_row.addWidget(self.level_page_label)
        self.level_next_btn = QPushButton("Вперёд ›")
        self.level_next_btn.clicked.connect(lambda: self._turn_level_page(1))
        page_row.addWidget(self.level_next_btn)
        page_row.addStretch(1)
        wheel_hint = QLabel("Колесо мыши над лентой — листать · "
                            "синее окно на мини-карте можно тянуть")
        wheel_hint.setObjectName("muted")
        page_row.addWidget(wheel_hint)
        nav.addLayout(page_row)
        lay.addWidget(nav_card)

        self.minimap = _BpMinimap()
        self.minimap.scrolled.connect(self._on_minimap_scroll)
        lay.addWidget(self.minimap)

        # Лента батлпасса: желоб веток + горизонтальная прокрутка уровней.
        self.track_card = QFrame()
        self.track_card.setObjectName("bpTrack")
        track_lay = QHBoxLayout(self.track_card)
        track_lay.setContentsMargins(14, 12, 14, 12)
        track_lay.setSpacing(10)

        gutter = QWidget()
        gutter.setFixedWidth(GUTTER_W)
        gl = QVBoxLayout(gutter)
        gl.setContentsMargins(0, 0, 0, 0)
        gl.setSpacing(0)
        gl.addSpacing(FLAG_H + NODE_H + TOP_GAP)
        gl.addWidget(self._gutter_lane("PREMIUM", "привилегия",
                                       "bpGutterPrem"))
        gl.addSpacing(LANE_GAP)
        gl.addWidget(self._gutter_lane("FREE", "бесплатно",
                                       "bpGutterFree"))
        track_lay.addWidget(gutter)

        self.track_scroll = _TrackScroll()
        self.track_scroll.wheelStep.connect(self._turn_level_page)
        self.track_canvas = QWidget()
        self.track_canvas.setFixedHeight(TRACK_H)
        self.track_scroll.setWidget(self.track_canvas)
        self.track_scroll.viewport().installEventFilter(self)
        self.track_scroll.horizontalScrollBar().valueChanged.connect(
            self._on_track_scroll)
        track_lay.addWidget(self.track_scroll, 1)
        lay.addWidget(self.track_card)

        legend = QLabel(
            "Клик по уровню — выбрать целью · клик по фото — увеличить · "
            "ПУЛ ▼ — выбрать вариант из пула · тяните синее окно на "
            "мини-карте — плавная прокрутка уровней")
        legend.setObjectName("muted")
        legend.setWordWrap(True)
        lay.addWidget(legend)
        lay.addStretch(1)
        return page

    def _gutter_lane(self, title, subtitle, title_name):
        box = QWidget()
        box.setFixedHeight(LANE_H)
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(1)
        lay.addStretch(1)
        cap = QLabel(title)
        cap.setObjectName(title_name)
        cap.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(cap)
        sub = QLabel(subtitle)
        sub.setObjectName("bpGutterSub")
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(sub)
        lay.addStretch(1)
        return box

    def _build_hero(self):
        card = QFrame()
        card.setObjectName("bpHero")
        body = QVBoxLayout(card)
        body.setContentsMargins(18, 14, 18, 14)
        body.setSpacing(8)
        season = str(self.seed.get("season") or "Боевой пропуск")
        top = QHBoxLayout()
        season_lbl = QLabel(season.upper())
        season_lbl.setObjectName("bpSeason")
        top.addWidget(season_lbl)
        top.addStretch(1)
        self.hero_status = QLabel("")
        self.hero_status.setObjectName("muted")
        top.addWidget(self.hero_status)
        body.addLayout(top)

        mid = QHBoxLayout()
        left = QVBoxLayout()
        left.setSpacing(2)
        cap = QLabel("СЕЙЧАС")
        cap.setObjectName("bpCap")
        left.addWidget(cap)
        line = QHBoxLayout()
        line.setSpacing(8)
        self.hero_cur = QLabel("0 lvl")
        self.hero_cur.setObjectName("bpLevel")
        line.addWidget(self.hero_cur)
        arrow = QLabel("→")
        arrow.setObjectName("muted")
        line.addWidget(arrow)
        self.hero_final = QLabel("0 lvl")
        self.hero_final.setObjectName("bpLevelAccent")
        line.addWidget(self.hero_final)
        self.hero_goal = QLabel("")
        self.hero_goal.setObjectName("bpGoal")
        line.addWidget(self.hero_goal)
        line.addStretch(1)
        left.addLayout(line)
        self.hero_level_sub = QLabel("")
        self.hero_level_sub.setObjectName("muted")
        left.addWidget(self.hero_level_sub)
        mid.addLayout(left, 1)

        right = QVBoxLayout()
        right.setSpacing(2)
        gain_cap = QLabel("ПОЛУЧИТЕ ОПЫТА")
        gain_cap.setObjectName("bpCap")
        gain_cap.setAlignment(Qt.AlignmentFlag.AlignRight)
        right.addWidget(gain_cap)
        self.hero_gain = QLabel("+0 exp")
        self.hero_gain.setObjectName("bpGain")
        self.hero_gain.setAlignment(Qt.AlignmentFlag.AlignRight)
        right.addWidget(self.hero_gain)
        self.hero_gain_sub = QLabel("")
        self.hero_gain_sub.setObjectName("muted")
        self.hero_gain_sub.setAlignment(Qt.AlignmentFlag.AlignRight)
        right.addWidget(self.hero_gain_sub)
        mid.addLayout(right, 0)
        body.addLayout(mid)

        self.hero_bar = QProgressBar()
        self.hero_bar.setObjectName("bpProgress")
        self.hero_bar.setRange(0, 1000)
        self.hero_bar.setValue(0)
        self.hero_bar.setTextVisible(False)
        self.hero_bar.setFixedHeight(10)
        body.addWidget(self.hero_bar)

        tiles = QHBoxLayout()
        tiles.setSpacing(8)
        self.hero_in_val, self.hero_in_sub = self._tile(tiles, "ОПЫТ В УРОВНЕ")
        self.hero_rem_val, self.hero_rem_sub = self._tile(tiles, "ОСТАНЕТСЯ ДО ЦЕЛИ")
        self.hero_buy_val, self.hero_buy_sub = self._tile(
            tiles, "ДОКУПКА СЛЕДУЮЩЕГО УРОВНЯ")
        self.hero_days_val, self.hero_days_sub = self._tile(tiles, "РАСЧЁТНЫХ ДНЕЙ")
        body.addLayout(tiles)

        self.breakdown_label = QLabel("")
        self.breakdown_label.setObjectName("muted")
        self.breakdown_label.setWordWrap(True)
        body.addWidget(self.breakdown_label)
        return card

    def _tile(self, row_layout, title):
        tile = QFrame()
        tile.setObjectName("bpTile")
        lay = QVBoxLayout(tile)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(1)
        cap = QLabel(title)
        cap.setObjectName("bpCap")
        val = QLabel("—")
        val.setObjectName("bpTileValue")
        sub = QLabel("")
        sub.setObjectName("kpiSub")
        sub.setWordWrap(True)
        lay.addWidget(cap)
        lay.addWidget(val)
        lay.addWidget(sub)
        row_layout.addWidget(tile, 1)
        return val, sub

    # --- лента: сборка колонок и карточек ---
    def _build_level_column(self, level, flags, flag_kind, cur, fin, tgt,
                            sel_count):
        if level <= cur and cur > 0:
            line_color = BP_DONE
        elif level <= fin and fin > 0:
            line_color = BP_ACCENT
        else:
            line_color = BP_LINE
        col = _TrackColumn(line_color)
        col.setFixedHeight(TRACK_H)
        col.setSizePolicy(QSizePolicy.Policy.Expanding,
                          QSizePolicy.Policy.Fixed)
        lay = QVBoxLayout(col)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        flag_row = QWidget()
        flag_row.setFixedHeight(FLAG_H)
        fl = QHBoxLayout(flag_row)
        fl.setContentsMargins(0, 0, 0, 0)
        fl.setSpacing(0)
        fl.addStretch(1)
        if flags:
            pill = QLabel(" · ".join(flags))
            pill.setObjectName("bpFlag")
            pill.setProperty("kind", flag_kind)
            pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
            fl.addWidget(pill)
        fl.addStretch(1)
        lay.addWidget(flag_row)

        node_row = QWidget()
        node_row.setFixedHeight(NODE_H)
        nl = QHBoxLayout(node_row)
        nl.setContentsMargins(0, 0, 0, 0)
        nl.setSpacing(0)
        nl.addStretch(1)
        node = _LevelNode(level)
        node.set_state(
            done=level <= cur and cur > 0,
            planned=level <= fin and fin > 0,
            current=cur > 0 and level == cur,
            target=tgt > 0 and level == tgt,
            focused=level == self._selected_level,
            sel_count=sel_count)
        node.setToolTip(f"Уровень {level} — выбрать целью")
        node.clicked.connect(
            lambda _=False, lvl=level: self._select_reward_level(lvl))
        nl.addWidget(node)
        nl.addStretch(1)
        lay.addWidget(node_row)
        lay.addSpacing(TOP_GAP)

        sex = self.sex_combo.currentData() or "male"
        level_data = ((self.seed.get("rewards") or {}).get(sex) or {}).get(
            str(level)) or {}
        lay.addWidget(self._build_lane(
            level, "premium", level_data.get("premium") or []))
        lay.addSpacing(LANE_GAP)
        lay.addWidget(self._build_lane(
            level, "free", level_data.get("free") or []))
        return col

    def _build_lane(self, level, branch, items):
        lane = QFrame()
        lane.setObjectName("bpLanePrem" if branch == "premium"
                           else "bpLaneFree")
        lane.setFixedHeight(LANE_H)
        lay = QVBoxLayout(lane)
        lay.setContentsMargins(5, 5, 5, 5)
        lay.setSpacing(4)
        if not items:
            none = QLabel("—")
            none.setObjectName("muted")
            none.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lay.addWidget(none, 1)
            return lane
        for idx, item in enumerate(items):
            lay.addWidget(self._build_reward_row(
                level, branch, idx, item), 1)
        return lane

    def _build_reward_row(self, level, branch, idx, item):
        key = f"{level}-{branch}-{idx}"
        state = self.selected_items.get(key) or {}
        is_sel = bool(state.get("selected"))
        variant_id = state.get("variant")
        is_pool = bp.is_pool_item(item)
        image_id = item.get("imageId") or ""
        title = str(item.get("title") or "Награда")
        if is_pool and variant_id:
            for variant in bp.pool_variants(item):
                if variant.get("id") == variant_id:
                    image_id = variant.get("imageId") or image_id
                    title = variant.get("title") or title
                    break
        xp = bp.item_xp(item, variant_id)
        xp_prefix = "≈ " if is_pool and not variant_id else "+"
        rarity = str(item.get("rarity") or "gray").strip().lower()

        row = QFrame()
        row.setObjectName("bpRewardRow")
        row.setProperty("selected", "1" if is_sel else "0")
        row.setToolTip(
            f"{title}\n{xp_prefix}{fmt(xp)} XP · "
            f"{'Premium' if branch == 'premium' else 'бесплатная'} ветка · "
            f"уровень {level}")
        lay = QHBoxLayout(row)
        lay.setContentsMargins(4, 3, 5, 3)
        lay.setSpacing(5)

        strip = QFrame()
        strip.setFixedWidth(3)
        strip.setStyleSheet(
            f"background: {RARITY_COLORS.get(rarity, '#8A9AA8')};"
            "border-radius: 1px; border: none;")
        lay.addWidget(strip)

        photo = bp.item_photo(image_id, 44)
        if photo is not None:
            pix = pil_to_pixmap(photo)
            photo_lbl = _ClickLabel()
            photo_lbl.setFixedSize(28, 28)
            photo_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            photo_lbl.setPixmap(pix.scaled(
                28, 28, Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation))
            photo_lbl.setCursor(Qt.CursorShape.PointingHandCursor)
            photo_lbl.setToolTip("Нажмите, чтобы увеличить")
            photo_lbl.clicked.connect(lambda k=key: self._open_preview(k))
        else:
            photo_lbl = QLabel()
            photo_lbl.setFixedSize(28, 28)
            photo_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            photo_lbl.setPixmap(
                icon("bp", 20, "#5B6070").pixmap(20, 20))
        lay.addWidget(photo_lbl, 0, Qt.AlignmentFlag.AlignVCenter)

        text_lay = QVBoxLayout()
        text_lay.setContentsMargins(0, 0, 0, 0)
        text_lay.setSpacing(0)
        title_lbl = _ElidedLabel(title)
        title_lbl.setObjectName("bpRowTitle")
        title_lbl.setToolTip(title)
        text_lay.addWidget(title_lbl)
        bottom = QHBoxLayout()
        bottom.setContentsMargins(0, 0, 0, 0)
        bottom.setSpacing(4)
        xp_lbl = QLabel(f"{xp_prefix}{fmt(xp)} XP")
        xp_lbl.setObjectName("bpRowXp")
        bottom.addWidget(xp_lbl)
        bottom.addStretch(1)
        if is_pool:
            pool_btn = QPushButton("ПУЛ ▼")
            pool_btn.setObjectName("bpPoolChip")
            pool_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            pool_btn.setToolTip("Выбрать вариант из пула")
            pool_btn.clicked.connect(
                lambda _=False, k=key: self._open_pool_dialog(k))
            bottom.addWidget(pool_btn)
        dust_btn = QPushButton()
        dust_btn.setObjectName("bpDustChip")
        dust_btn.setCheckable(True)
        dust_btn.setChecked(is_sel)
        dust_btn.setText("✓ Распылено" if is_sel else "Распылить")
        dust_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        dust_btn.setToolTip(
            "Отметить, что награда распылена, а не забрана. "
            "Нажмите ещё раз, чтобы снять отметку.")
        dust_btn.toggled.connect(
            lambda checked, btn=dust_btn: btn.setText(
                "✓ Распылено" if checked else "Распылить"))
        dust_btn.toggled.connect(
            lambda checked, k=key, l=level, b=branch, i=idx:
            self._toggle_reward(k, l, b, i, checked))
        if is_pool:
            # У пуловых наград мало места в нижней строке (XP + «ПУЛ»), выносим кнопку ниже.
            dust_row = QHBoxLayout()
            dust_row.setContentsMargins(0, 0, 0, 0)
            dust_row.addStretch(1)
            dust_row.addWidget(dust_btn)
            text_lay.addLayout(bottom)
            text_lay.addLayout(dust_row)
        else:
            bottom.addWidget(dust_btn)
            text_lay.addLayout(bottom)
        text_host = QWidget()
        text_host.setLayout(text_lay)
        text_host.setSizePolicy(QSizePolicy.Policy.Expanding,
                                QSizePolicy.Policy.Preferred)
        lay.addWidget(text_host, 1, Qt.AlignmentFlag.AlignVCenter)
        return row

    @staticmethod
    def _parse_key(key):
        try:
            level_s, branch, index_s = str(key).split("-", 2)
            return int(level_s), branch, int(index_s)
        except Exception:
            return None

    # --- уровни, поиск и листание ---
    def _fill_levels(self):
        if not hasattr(self, "track_scroll"):
            return
        sex = self.sex_combo.currentData() or "male"
        levels = list(bp.levels_for(self.seed, sex))
        levels_changed = levels != self._levels
        self._levels = levels
        if self._sex_buttons:
            for key, btn in self._sex_buttons.items():
                btn.blockSignals(True)
                btn.setChecked(key == sex)
                btn.blockSignals(False)
        cur = int(self.sp_cur_level.value() or 0)
        if self._selected_level not in self._levels:
            self._selected_level = cur if cur in self._levels else (
                self._levels[0] if self._levels else 0)
        if levels_changed:
            self._clear_track_columns()
        self._render_track(force=True)
        if self._levels:
            idx = (self._levels.index(self._selected_level)
                   if self._selected_level in self._levels else 0)
            start = max(0, min(idx, len(self._levels) - TRACK_COLS))
            self._scroll_to_col(start, animate=False)
            self._sync_visible_columns()

    def _render_track(self, force=False):
        if not hasattr(self, "track_scroll"):
            return
        levels = self._levels
        if not levels:
            self._clear_track_columns()
            self._track_state = {}
            self._track_sig = None
            self.level_page_label.setText("")
            self.level_title.setText("Выбран: —")
            self.level_prev_btn.setEnabled(False)
            self.level_next_btn.setEnabled(False)
            self.level_goal_btn.setEnabled(False)
            self.minimap.set_state(0, -1, -1, -1, 0.0, float(TRACK_COLS))
            return
        res = self._last_res or {}
        cur = int(res.get("current_level") or self.sp_cur_level.value() or 0)
        fin = int(res.get("final_level") or cur)
        tgt = int(res.get("target_level") or 0)
        selected_sig = tuple(sorted(
            (key, bool(st.get("selected")), st.get("variant") or "")
            for key, st in self.selected_items.items()
            if st.get("selected") or st.get("variant")))
        sex = self.sex_combo.currentData() or "male"
        sig = (sex, tuple(levels), cur, fin, tgt, self._selected_level,
               selected_sig)
        if not force and sig == self._track_sig:
            self._update_track_label()
            return
        self._track_sig = sig
        sel_per_level = {}
        for key, st in self.selected_items.items():
            if st.get("selected"):
                lvl_key = str(key).split("-", 1)[0]
                sel_per_level[lvl_key] = sel_per_level.get(lvl_key, 0) + 1
        self._track_state = {
            "levels": levels, "cur": cur, "fin": fin, "tgt": tgt,
            "sel": sel_per_level, "sex": sex,
        }
        hbar = self.track_scroll.horizontalScrollBar()
        scroll = hbar.value()
        # При скрытии сфокусированной кнопки Qt сам прокручивает ленту и шлёт
        # valueChanged, который меняет _visible_cols прямо во время пересборки.
        hbar.blockSignals(True)
        try:
            self._clear_track_columns()
            self._update_canvas_geometry()
            hbar.setValue(scroll)
        finally:
            hbar.blockSignals(False)
        self._sync_visible_columns()
        self._update_track_label()

    def _clear_track_columns(self):
        cols = list(self._visible_cols.values())
        self._visible_cols.clear()
        for col in cols:
            col.hide()
            col.deleteLater()

    def _update_canvas_geometry(self):
        if not hasattr(self, "track_scroll"):
            return
        viewport_w = self.track_scroll.viewport().width()
        if viewport_w < 80:
            viewport_w = 900
        col_w = viewport_w / float(TRACK_COLS)
        self._col_w = col_w
        total = max(1, len(self._levels))
        canvas_w = int(round(total * col_w))
        self.track_canvas.setFixedSize(canvas_w, TRACK_H)
        hbar = self.track_scroll.horizontalScrollBar()
        hbar.setPageStep(viewport_w)
        hbar.setSingleStep(max(1, int(col_w / 3)))
        hbar.setRange(0, max(0, canvas_w - viewport_w))
        for idx, col in self._visible_cols.items():
            self._place_column(idx, col)

    def _place_column(self, idx, col):
        col_w = max(1.0, self._col_w)
        x0 = int(round(idx * col_w))
        x1 = int(round((idx + 1) * col_w))
        col.setGeometry(x0, 0, max(1, x1 - x0), TRACK_H)

    def _make_column(self, idx):
        state = self._track_state
        levels = state.get("levels") or []
        if idx < 0 or idx >= len(levels):
            return None
        level = levels[idx]
        cur = int(state.get("cur") or 0)
        fin = int(state.get("fin") or 0)
        tgt = int(state.get("tgt") or 0)
        flags = []
        if level == cur and cur > 0:
            flags.append("СЕЙЧАС")
        if level == fin and fin > 0 and level != cur:
            flags.append("БУДЕТ")
        if level == tgt and tgt > 0:
            flags.append("ЦЕЛЬ")
        if "ЦЕЛЬ" in flags:
            kind = "target"
        elif "СЕЙЧАС" in flags:
            kind = "current"
        else:
            kind = "final"
        sel_count = (state.get("sel") or {}).get(str(level), 0)
        return self._build_level_column(
            level, flags, kind, cur, fin, tgt, sel_count)

    def _sync_visible_columns(self):
        if not hasattr(self, "track_scroll") or not self._levels:
            return
        levels = self._track_state.get("levels") or []
        if not levels:
            return
        viewport_w = max(1, self.track_scroll.viewport().width())
        col_w = max(1.0, self._col_w)
        scroll = self.track_scroll.horizontalScrollBar().value()
        first = max(0, int(scroll // col_w) - 1)
        last = min(len(levels) - 1,
                   int((scroll + viewport_w) // col_w) + 1)
        for idx in list(self._visible_cols):
            if idx < first or idx > last:
                col = self._visible_cols.pop(idx)
                col.hide()
                col.deleteLater()
        for idx in range(first, last + 1):
            if idx in self._visible_cols:
                continue
            col = self._make_column(idx)
            if col is None:
                continue
            col.setParent(self.track_canvas)
            self._visible_cols[idx] = col
            self._place_column(idx, col)
            col.show()

    def _update_track_label(self):
        if not hasattr(self, "track_scroll") or not self._levels:
            return
        levels = self._levels
        state = self._track_state
        cur = int(state.get("cur") or 0)
        fin = int(state.get("fin") or 0)
        tgt = int(state.get("tgt") or 0)
        viewport_w = max(1, self.track_scroll.viewport().width())
        col_w = max(1.0, self._col_w)
        hbar = self.track_scroll.horizontalScrollBar()
        scroll = hbar.value()
        first = max(0, int(scroll // col_w))
        last = min(len(levels) - 1,
                   int((scroll + viewport_w - 1) // col_w))
        if last < first:
            last = first
        self.level_page_label.setText(
            f"Показаны уровни {levels[first]}–{levels[last]} "
            f"из {len(levels)}")
        self.level_prev_btn.setEnabled(hbar.value() > hbar.minimum())
        self.level_next_btn.setEnabled(hbar.value() < hbar.maximum())
        if self._selected_level:
            self.level_title.setText(f"Выбран: {self._selected_level} lvl")
        else:
            self.level_title.setText("Выбран: —")
        self.level_goal_btn.setEnabled(bool(self._selected_level))

        def idx_of(level):
            if level <= 0:
                return -1
            return min(len(levels) - 1, bisect.bisect_left(levels, level))
        self.minimap.set_state(
            len(levels), idx_of(cur), idx_of(fin), idx_of(tgt),
            scroll / col_w, (scroll + viewport_w) / col_w)

    def _on_track_scroll(self, *_args):
        if not hasattr(self, "track_scroll"):
            return
        if not self._restoring_ui and not self._loading:
            hbar = self.track_scroll.horizontalScrollBar()
            self._ui["scroll_col"] = hbar.value() / max(1.0, self._col_w)
            self._ui_save_timer.start()
        self._update_track_label()
        self._sync_visible_columns()

    def eventFilter(self, obj, event):
        if (hasattr(self, "track_scroll")
                and obj is self.track_scroll.viewport()
                and event.type() == QEvent.Type.Resize):
            self._on_track_resize()
        return super().eventFilter(obj, event)

    def _on_track_resize(self):
        if not hasattr(self, "track_scroll") or not self._levels:
            return
        old_w = max(1.0, self._col_w)
        old_scroll = self.track_scroll.horizontalScrollBar().value()
        start_col = old_scroll / old_w
        self._update_canvas_geometry()
        hbar = self.track_scroll.horizontalScrollBar()
        target = int(round(start_col * self._col_w))
        hbar.setValue(max(hbar.minimum(), min(hbar.maximum(), target)))
        self._update_track_label()
        self._sync_visible_columns()

    def _scroll_to_col(self, start_col, animate=True):
        if not hasattr(self, "track_scroll") or not self._levels:
            return
        col_w = max(1.0, self._col_w)
        hbar = self.track_scroll.horizontalScrollBar()
        max_start = max(0.0, len(self._levels) - TRACK_COLS)
        start_col = max(0.0, min(max_start, float(start_col)))
        target = int(round(start_col * col_w))
        target = max(hbar.minimum(), min(hbar.maximum(), target))
        if self._scroll_anim is not None:
            self._scroll_anim.stop()
            self._scroll_anim = None
        if animate and abs(target - hbar.value()) > 1:
            anim = QPropertyAnimation(hbar, b"value", self)
            anim.setDuration(220)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            anim.setStartValue(hbar.value())
            anim.setEndValue(target)
            # DeleteWhenStopped удаляет C++-объект; сбрасываем ссылку, иначе stop() упадёт.
            anim.finished.connect(
                lambda a=anim: setattr(self, "_scroll_anim", None)
                if self._scroll_anim is a else None)
            self._scroll_anim = anim
            anim.start(QAbstractAnimation.DeleteWhenStopped)
        else:
            hbar.setValue(target)

    def _on_minimap_scroll(self, start_col):
        if not hasattr(self, "track_scroll") or not self._levels:
            return
        if self._scroll_anim is not None:
            self._scroll_anim.stop()
            self._scroll_anim = None
        hbar = self.track_scroll.horizontalScrollBar()
        target = int(round(float(start_col) * max(1.0, self._col_w)))
        hbar.setValue(max(hbar.minimum(), min(hbar.maximum(), target)))

    def _select_reward_level(self, level):
        if level not in self._levels:
            return
        self._selected_level = int(level)
        self._render_track(force=True)
        self._save_ui(level=self._selected_level)

    def _turn_level_page(self, delta):
        if not hasattr(self, "track_scroll") or not self._levels:
            return
        col_w = max(1.0, self._col_w)
        hbar = self.track_scroll.horizontalScrollBar()
        current_col = hbar.value() / col_w
        max_start = max(0.0, len(self._levels) - TRACK_COLS)
        target_col = max(0.0, min(max_start,
                                  current_col + int(delta) * TRACK_COLS))
        if abs(target_col - current_col) < 0.25:
            return
        self._scroll_to_col(target_col, animate=True)

    def _jump_to_level(self):
        text = "".join(ch for ch in self.jump_edit.text() if ch.isdigit())
        if not text or not self._levels:
            return
        value = int(text)
        index = bisect.bisect_left(self._levels, value)
        if index >= len(self._levels):
            index = len(self._levels) - 1
        self._jump_to_index(index)

    def _jump_to_current(self):
        res = self._last_res or {}
        cur = int(res.get("current_level") or 0)
        if not self._levels:
            return
        value = cur if cur > 0 else 1
        self.jump_edit.setText(str(value))
        self._jump_to_level()

    def _jump_to_index(self, index):
        if not self._levels:
            return
        index = max(0, min(int(index), len(self._levels) - 1))
        self._selected_level = self._levels[index]
        self._render_track(force=True)
        start = max(0, min(index, len(self._levels) - TRACK_COLS))
        self._scroll_to_col(start, animate=True)
        self._save_ui(level=self._selected_level)

    def _set_sex(self, sex):
        if sex not in ("male", "female"):
            return
        idx = self.sex_combo.findData(sex)
        if idx >= 0 and idx != self.sex_combo.currentIndex():
            self.sex_combo.setCurrentIndex(idx)
        else:
            for key, btn in self._sex_buttons.items():
                btn.setChecked(key == sex)

    # --- диалоги наград ---
    def _open_pool_dialog(self, key):
        parsed = self._parse_key(key)
        if not parsed:
            return
        level, branch, idx = parsed
        sex = self.sex_combo.currentData() or "male"
        item = bp.reward_item(self.seed, sex, level, branch, idx)
        if not item:
            return
        current_variant = (self.selected_items.get(key) or {}).get("variant")
        dlg = FramelessDialog(self)
        dlg.setWindowTitle("Выберите награду из пула")
        dlg.setModal(True)
        dlg.resize(500, 430)
        outer = QVBoxLayout(dlg)
        outer.setContentsMargins(18, 16, 18, 16)
        outer.setSpacing(8)
        title = QLabel(str(item.get("title") or "Пул наград"))
        title.setStyleSheet("font-size: 15px; font-weight: 700;")
        outer.addWidget(title)
        hint = QLabel(
            f"Уровень {level} · "
            f"{'Premium' if branch == 'premium' else 'бесплатная'} ветка. "
            "Можно оставить среднее значение или выбрать конкретный вариант.")
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        outer.addWidget(hint)

        def choose(variant_id):
            entry = self.selected_items.setdefault(key, {
                "selected": False, "variant": None,
                "level": level, "branch": branch, "index": idx,
            })
            entry["selected"] = True
            entry["variant"] = variant_id
            self._enable_dust_accounting()
            self.data = self._read_data()
            self._save_cache()
            self._recalc()
            dlg.accept()

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        host = QWidget()
        v = QVBoxLayout(host)
        v.setContentsMargins(0, 0, 4, 0)
        v.setSpacing(6)
        average_btn = QPushButton(
            f"Не выбирать вариант  ·  ≈ {fmt(bp.pool_average_xp(item))} XP "
            "(среднее)")
        average_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        if not current_variant:
            average_btn.setObjectName("primary")
        average_btn.clicked.connect(lambda: choose(None))
        v.addWidget(average_btn)
        base_image = item.get("imageId") or ""
        for variant in bp.pool_variants(item):
            vid = variant.get("id")
            vtitle = str(variant.get("title") or vid or "Вариант")
            vxp = int(variant.get("xp") or 0)
            btn = QPushButton(f"{vtitle}   ·   +{fmt(vxp)} XP")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setStyleSheet("text-align: left; padding: 8px 12px;")
            photo = bp.item_photo(variant.get("imageId") or base_image, 40)
            if photo is not None:
                btn.setIcon(QIcon(pil_to_pixmap(photo)))
                btn.setIconSize(QSize(26, 26))
            if current_variant == vid:
                btn.setObjectName("primary")
            btn.clicked.connect(lambda _=False, v_id=vid: choose(v_id))
            v.addWidget(btn)
        v.addStretch(1)
        scroll.setWidget(host)
        outer.addWidget(scroll, 1)

        btns = QHBoxLayout()
        btns.addStretch(1)
        close_btn = QPushButton("Закрыть")
        close_btn.clicked.connect(dlg.reject)
        btns.addWidget(close_btn)
        outer.addLayout(btns)
        dlg.exec()

    def _open_preview(self, key):
        parsed = self._parse_key(key)
        if not parsed:
            return
        level, branch, idx = parsed
        sex = self.sex_combo.currentData() or "male"
        item = bp.reward_item(self.seed, sex, level, branch, idx)
        if not item:
            return
        variant_id = (self.selected_items.get(key) or {}).get("variant")
        image_id = item.get("imageId") or ""
        title = str(item.get("title") or "Награда")
        if bp.is_pool_item(item) and variant_id:
            for variant in bp.pool_variants(item):
                if variant.get("id") == variant_id:
                    image_id = variant.get("imageId") or image_id
                    title = variant.get("title") or title
                    break
        photo = bp.item_preview_photo(image_id, 320)
        dlg = FramelessDialog(self)
        dlg.setWindowTitle("Просмотр награды")
        dlg.setModal(True)
        outer = QVBoxLayout(dlg)
        outer.setContentsMargins(18, 16, 18, 16)
        outer.setSpacing(8)
        if photo is not None:
            photo_lbl = QLabel()
            photo_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            photo_lbl.setPixmap(pil_to_pixmap(photo))
            outer.addWidget(photo_lbl)
        else:
            none = QLabel("Изображение недоступно")
            none.setObjectName("muted")
            none.setAlignment(Qt.AlignmentFlag.AlignCenter)
            outer.addWidget(none)
        title_lbl = QLabel(title)
        title_lbl.setStyleSheet("font-size: 15px; font-weight: 700;")
        title_lbl.setWordWrap(True)
        outer.addWidget(title_lbl)
        xp = bp.item_xp(item, variant_id)
        xp_prefix = "≈ " if bp.is_pool_item(item) and not variant_id else ""
        branch_name = ("Premium ветка" if branch == "premium"
                       else "Бесплатная ветка")
        meta = QLabel(f"Уровень {level} · {branch_name} · "
                      f"{xp_prefix}{fmt(xp)} XP")
        meta.setObjectName("muted")
        outer.addWidget(meta)
        close_btn = QPushButton("Закрыть")
        close_btn.clicked.connect(dlg.accept)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(close_btn)
        outer.addLayout(row)
        dlg.exec()

    def _load_selected(self, raw):
        out = {}
        for key, state in (raw or {}).items():
            if not isinstance(state, dict):
                continue
            parts = str(key).split("-")
            try:
                level = int(state.get("level")
                            if state.get("level") is not None else parts[0])
                branch = state.get("branch") or parts[1]
                index = int(state.get("index")
                            if state.get("index") is not None else parts[2])
            except (ValueError, IndexError):
                continue
            out[str(key)] = {
                "selected": bool(state.get("selected")),
                "variant": state.get("variant"),
                "level": level, "branch": branch, "index": index,
            }
        return out

    def _on_server_change(self, *_):
        if self._loading:
            return
        code = self.server_combo.currentData()
        self._ui_save_timer.stop()
        self._restoring_ui = True
        try:
            data = self._load_bucket()
            data["server_code"] = code
            self.data = data
            self._apply_data(data)
            self._on_change()
            self._restore_ui()
        finally:
            self._restoring_ui = False

    def _on_sex_change(self, *_):
        if self._loading:
            return
        sex = self.sex_combo.currentData() or "male"
        for key in list(self.selected_items):
            state = self.selected_items[key]
            if not bp.reward_item(self.seed, sex, state.get("level"),
                                  state.get("branch"), state.get("index")):
                self.selected_items.pop(key, None)
        for key, btn in self._sex_buttons.items():
            btn.blockSignals(True)
            btn.setChecked(key == sex)
            btn.blockSignals(False)
        self._fill_levels()
        self._save_cache()
        self._on_change()

    def _on_change(self, *_):
        if self._loading:
            return
        self.data = self._read_data()
        self._save_cache()
        self._recalc()

    def _recalc(self):
        if not hasattr(self, "hero_cur"):
            return
        try:
            res = bp.compute(self.seed, self.data)
        except Exception:
            return
        self._last_res = res
        self.hero_cur.setText(f"{res['current_level']} lvl")
        self.hero_final.setText(f"{res['final_level']} lvl")
        self.hero_goal.setText(
            f"цель {res['target_level']} lvl" if res["target_level"] > 0 else "")
        self.hero_level_sub.setText(
            f"в уровне: {fmt(res['in_level'])} / {fmt(res['need_next'])} exp")
        self.hero_gain.setText(f"+{fmt(res['gain'])} exp")
        self.hero_gain_sub.setText(
            "распыление учитывается" if self.data.get("use_table")
            else "распыление не учитывается")
        self.hero_in_val.setText(f"{fmt(res['in_level'])} exp")
        self.hero_in_sub.setText(
            f"из {fmt(res['need_next'])} до {res['final_level'] + 1} lvl")
        self.hero_rem_val.setText(f"{fmt(res['remaining'])} exp")
        self.hero_rem_sub.setText(
            f"до {res['target_level']} lvl" if res["target_level"] > 0
            else "цель не указана")
        self.hero_buy_val.setText(f"{res['coins']} монет")
        self.hero_buy_sub.setText(
            f"{fmt(res['short_next'])} exp = {res['final_level']} → "
            f"{res['final_level'] + 1} lvl")
        self.hero_days_val.setText(f"{res['days']} дн.")
        self.hero_days_sub.setText(f"до конца БП: {res['days_left']} дн.")
        total_levels = max(1, len(self._levels) or 150)
        frac = (res["final_level"]
                + min(1.0, res["in_level"] / max(1, res["need_next"]))) \
            / float(total_levels)
        self.hero_bar.setValue(max(0, min(1000, int(round(frac * 1000)))))
        status = (f"До конца сезона: {res['days_left']} дн.  ·  "
                  f"множитель ×{res['multiplier']:g}")
        self.status_label.setText(
            f"Опыт и распыление наград · "
            f"{self.seed.get('season', 'Зимний пропуск')}  ·  {status}")
        self.hero_status.setText(status)
        self.breakdown_label.setText("  ·  ".join((
            f"Задания: {fmt(res['tasks'])}",
            f"PayDay: {fmt(res['payday'])}",
            f"Распыление: {fmt(res['dusting'])}",
            f"Еженедельные: {fmt(res['weekly'])}",
            f"Королевский опыт: {fmt(res['royal'])}",
            f"Бонусные дни: {fmt(res['bonus'])}",
            f"Пряник: {fmt(res['gingerbread'])}",
        )))
        if hasattr(self, "detail_breakdown"):
            self.detail_breakdown.setText(
                f"Текущий уровень: {res['current_level']} · итоговый: "
                f"{res['final_level']} (цель {res['target_level'] or '—'})\n"
                f"Всего опыта сейчас: {fmt(res['current_total'])} · "
                f"прирост: {fmt(res['gain'])} · остаток до цели: "
                f"{fmt(res['remaining'])}\n"
                f"Выбрано к распылению: {res['selected_count']} шт. "
                f"({fmt(res['dusting'])} exp)")
        self._render_track()
        self._render_tasks(res)

    def _render_tasks(self, res):
        if not hasattr(self, "weekly_table"):
            return
        weekly = self.seed.get("weekly") or {}
        weeks = int(weekly.get("weeks") or 13)
        done = int(self.data.get("weekly_done") or 0)
        planned = max(done, int(self.data.get("weekly_planned") or 0))
        if hasattr(self, "daily_checks"):
            for key, box in self.daily_checks.items():
                box.blockSignals(True)
                box.setChecked(bool(self.daily_done.get(key)))
                box.blockSignals(False)
        self.tasks_summary.setText(
            f"Ежедневные задания: {self.data.get('xp_per_day', 0)} exp × "
            f"{res['days']} дн. = {fmt(res['tasks'])} exp\n"
            f"PayDays: {self.data.get('paydays', 0)} шт. → "
            f"{fmt(res['payday'])} exp\n"
            f"Еженедельные: сделано {done}, план {planned} → "
            f"{fmt(res['weekly'])} exp\n"
            f"Бонусные дни: {fmt(res['bonus'])} exp · пряник: "
            f"{fmt(res['gingerbread'])} exp")
        self.weekly_table.blockSignals(True)
        self.weekly_table.setRowCount(weeks)
        for i in range(1, weeks + 1):
            status = ("Выполнено" if i <= done else
                      ("Запланировано" if i <= planned else "Доступно"))
            exp = (weekly.get("bonus_xp")
                   if i in (weekly.get("bonus_weeks") or [])
                   else weekly.get("xp"))
            values = [f"Неделя {i}", fmt(exp), status]
            for col, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if col == 2:
                    item.setFlags(item.flags()
                                  | Qt.ItemFlag.ItemIsUserCheckable)
                    item.setCheckState(
                        Qt.CheckState.Checked if i <= done
                        else Qt.CheckState.Unchecked)
                self.weekly_table.setItem(i - 1, col, item)
        self.weekly_table.blockSignals(False)

    # --- вкладка «Задания» ---
    def _build_tasks_tab(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 12, 0, 0)
        lay.setSpacing(10)
        daily_card = QFrame()
        daily_card.setObjectName("card")
        daily_lay = QVBoxLayout(daily_card)
        daily_lay.setContentsMargins(16, 12, 16, 12)
        daily_lay.setSpacing(6)
        daily_cap = QLabel("ЕЖЕДНЕВНЫЕ ЗАДАНИЯ")
        daily_cap.setObjectName("bpSeason")
        daily_lay.addWidget(daily_cap)
        self.daily_checks = {}
        for key, text in (
            ("quests", "Ежедневные задания выполнены"),
            ("payday", "PayDay получен"),
            ("bonus", "Бонусные дни и пряник отмечены"),
        ):
            box = QCheckBox(text)
            box.toggled.connect(
                lambda checked, k=key: self._toggle_daily(k, checked))
            self.daily_checks[key] = box
            daily_lay.addWidget(box)
        lay.addWidget(daily_card)

        weekly_card = QFrame()
        weekly_card.setObjectName("card")
        weekly_lay = QVBoxLayout(weekly_card)
        weekly_lay.setContentsMargins(16, 12, 16, 12)
        weekly_lay.setSpacing(8)
        weekly_cap = QLabel("НЕДЕЛЬНЫЕ ЗАДАНИЯ")
        weekly_cap.setObjectName("bpSeason")
        weekly_lay.addWidget(weekly_cap)
        self.tasks_summary = QLabel("")
        self.tasks_summary.setWordWrap(True)
        self.tasks_summary.setObjectName("muted")
        weekly_lay.addWidget(self.tasks_summary)
        self.weekly_table = QTableWidget(0, 3)
        self.weekly_table.setHorizontalHeaderLabels(
            ["Неделя", "Опыт", "Статус"])
        self.weekly_table.verticalHeader().setVisible(False)
        self.weekly_table.verticalHeader().setDefaultSectionSize(32)
        self.weekly_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers)
        self.weekly_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows)
        self.weekly_table.setShowGrid(False)
        weekly_header = self.weekly_table.horizontalHeader()
        weekly_header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        weekly_header.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        weekly_header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        weekly_header.setDefaultAlignment(
            Qt.AlignmentFlag.AlignCenter | Qt.AlignmentFlag.AlignVCenter)
        weekly_header.resizeSection(0, 120)
        weekly_header.resizeSection(1, 140)
        self.weekly_table.itemChanged.connect(self._on_weekly_item_changed)
        weekly_lay.addWidget(self.weekly_table, 1)
        lay.addWidget(weekly_card, 1)
        return page

    def _toggle_daily(self, key, checked):
        if self._loading:
            return
        self.daily_done[key] = bool(checked)
        self._save_cache()

    def _on_weekly_item_changed(self, item):
        if self._loading or item is None or item.column() != 2:
            return
        week = item.row() + 1
        checked = item.checkState() == Qt.CheckState.Checked
        done = int(self.sp_weekly_done.value())
        if checked and week > done:
            self.sp_weekly_done.setValue(week)
            if self.sp_weekly_plan.value() < week:
                self.sp_weekly_plan.setValue(week)
        elif not checked and week <= done:
            self.sp_weekly_done.setValue(max(0, week - 1))

    # --- вкладка «Данные и расчёт» ---
    def _build_data_tab(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 12, 0, 0)
        lay.setSpacing(12)

        card = QFrame()
        card.setObjectName("card")
        body = QVBoxLayout(card)
        body.setContentsMargins(16, 14, 16, 14)
        body.setSpacing(10)
        cap = QLabel("ДАННЫЕ ДЛЯ РАСЧЁТА")
        cap.setObjectName("bpSeason")
        body.addWidget(cap)
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(10)

        self.server_combo = QComboBox()
        servers = self.seed.get("servers") or {}
        for code in sorted(servers,
                           key=lambda c: servers[c].get("raw_id", 999)):
            info = servers.get(code) or {}
            self.server_combo.addItem(
                f"{code} · {info.get('title', code)} "
                f"×{info.get('multiplier', 1):g}", code)
        self.server_combo.currentIndexChanged.connect(self._on_server_change)

        self.sex_combo = QComboBox()
        self.sex_combo.addItem("Мужской", "male")
        self.sex_combo.addItem("Женский", "female")
        self.sex_combo.currentIndexChanged.connect(self._on_change)
        self.sex_combo.currentIndexChanged.connect(self._on_sex_change)

        self.sp_target = self._spin(0, 500)
        self.sp_cur_level = self._spin(0, 500)
        self.sp_cur_xp = self._spin(0, 500000)
        self.sp_paydays = self._spin(0, 24)
        self.sp_xp_day = self._spin(0, 20000)
        self.sp_extra = self._spin(0, 2000000)
        self.sp_weekly_done = self._spin(0, 13)
        self.sp_weekly_plan = self._spin(0, 13)
        self.sp_bonus_days = self._spin(0, 100)
        self.sp_ginger = self._spin(0, 400)
        self.sp_custom_days = QLineEdit()
        self.sp_custom_days.setPlaceholderText("авто")
        self.sp_custom_days.setMinimumWidth(90)
        self.sp_custom_days.textChanged.connect(self._on_change)

        self.cb_bonus_hours = QComboBox()
        self.cb_bonus_hours.addItem("5 ч", 5)
        self.cb_bonus_hours.addItem("3 ч", 3)
        self.cb_bonus_hours.currentIndexChanged.connect(self._on_change)
        self.cb_table = self._check("Распыление наград")
        self.cb_royal = self._check("Королевский опыт")
        self.cb_today = self._check("Учитывать сегодня")

        fields = [
            ("Сервер", self.server_combo), ("Пол", self.sex_combo),
            ("Текущий уровень", self.sp_cur_level),
            ("Опыт в уровне", self.sp_cur_xp),
            ("Целевой уровень", self.sp_target), ("PayDays", self.sp_paydays),
            ("Опыт в день (задания)", self.sp_xp_day),
            ("Доп. опыт", self.sp_extra),
            ("Еженедельно сделано", self.sp_weekly_done),
            ("Еженедельно план", self.sp_weekly_plan),
            ("Бонусные дни", self.sp_bonus_days),
            ("Бонусные часы", self.cb_bonus_hours),
            ("Часы пряника", self.sp_ginger),
            ("Дней вручную", self.sp_custom_days),
        ]
        for i, (label_text, widget) in enumerate(fields):
            row, col = divmod(i, 3)
            block = QVBoxLayout()
            block.setSpacing(4)
            lbl = QLabel(label_text)
            lbl.setObjectName("muted")
            block.addWidget(lbl)
            block.addWidget(widget)
            grid.addLayout(block, row, col)
        body.addLayout(grid)
        checks = QHBoxLayout()
        checks.setSpacing(16)
        for box in (self.cb_table, self.cb_royal, self.cb_today):
            checks.addWidget(box)
        checks.addStretch(1)
        body.addLayout(checks)
        lay.addWidget(card)

        self.detail_breakdown = QLabel("")
        self.detail_breakdown.setObjectName("muted")
        self.detail_breakdown.setWordWrap(True)
        detail_card = QFrame()
        detail_card.setObjectName("card")
        dl = QVBoxLayout(detail_card)
        dl.setContentsMargins(16, 12, 16, 12)
        dcap = QLabel("РАСШИФРОВКА ОПЫТА")
        dcap.setObjectName("bpSeason")
        dl.addWidget(dcap)
        dl.addWidget(self.detail_breakdown)
        lay.addWidget(detail_card)
        lay.addStretch(1)
        return page

    def _spin(self, low, high, suffix=""):
        box = QSpinBox()
        box.setRange(low, high)
        if suffix:
            box.setSuffix(suffix)
        box.valueChanged.connect(self._on_change)
        return box

    def _check(self, text):
        box = QCheckBox(text)
        box.toggled.connect(self._on_change)
        return box

    # --- данные ---
    def _profile(self):
        return self.storage.profile or "Основной"

    def _server(self):
        return (self.server_combo.currentData()
                if hasattr(self, "server_combo") else "RU1")

    def _save_cache(self):
        bucket = bp._bucket(self.cache, self._profile(), self._server(),
                            create=True)
        bucket["data"] = dict(self.data)
        bucket["selected"] = self.selected_items
        bucket["daily"] = dict(self.daily_done)
        bp.save_cache(str(self.storage.root), self.cache)

    def _read_data(self):
        def integer(text):
            digits = "".join(ch for ch in str(text or "") if ch.isdigit())
            return int(digits) if digits else None
        custom_raw = self.sp_custom_days.text().strip()
        return {
            "server_code": self.server_combo.currentData() or "RU1",
            "sex": self.sex_combo.currentData() or "male",
            "target_level": self.sp_target.value(),
            "current_level": self.sp_cur_level.value(),
            "current_xp": self.sp_cur_xp.value(),
            "extra_xp": self.sp_extra.value(),
            "paydays": self.sp_paydays.value(),
            "xp_per_day": self.sp_xp_day.value(),
            "use_table": self.cb_table.isChecked(),
            "use_royal": self.cb_royal.isChecked(),
            "include_today": self.cb_today.isChecked(),
            "custom_days": (None if not custom_raw
                            else max(0, integer(custom_raw) or 0)),
            "bonus_days": self.sp_bonus_days.value(),
            "bonus_hours": self.cb_bonus_hours.currentData() or 5,
            "gingerbread_hours": self.sp_ginger.value(),
            "weekly_done": self.sp_weekly_done.value(),
            "weekly_planned": self.sp_weekly_plan.value(),
            "selected_items": self.selected_items,
        }

    def _apply_data(self, data):
        self._loading = True
        try:
            self.server_combo.blockSignals(True)
            idx = self.server_combo.findData(data.get("server_code") or "RU1")
            if idx < 0 and self.server_combo.count():
                idx = 0
            if idx >= 0:
                self.server_combo.setCurrentIndex(idx)
            self.server_combo.blockSignals(False)
            sex = (data.get("sex")
                   if data.get("sex") in ("male", "female") else "male")
            self.sex_combo.setCurrentIndex(
                max(0, self.sex_combo.findData(sex)))
            self.sp_target.setValue(int(data.get("target_level") or 0))
            self.sp_cur_level.setValue(int(data.get("current_level") or 0))
            self.sp_cur_xp.setValue(int(data.get("current_xp") or 0))
            self.sp_paydays.setValue(int(data.get("paydays") or 0))
            self.sp_xp_day.setValue(int(data.get("xp_per_day") or 0))
            self.sp_extra.setValue(int(data.get("extra_xp") or 0))
            self.sp_weekly_done.setValue(int(data.get("weekly_done") or 0))
            self.sp_weekly_plan.setValue(int(data.get("weekly_planned") or 0))
            self.sp_bonus_days.setValue(int(data.get("bonus_days") or 0))
            self.sp_ginger.setValue(int(data.get("gingerbread_hours") or 0))
            custom = data.get("custom_days")
            self.sp_custom_days.setText(
                "" if custom in (None, "") else str(custom))
            bh_idx = self.cb_bonus_hours.findData(
                int(data.get("bonus_hours") or 5))
            self.cb_bonus_hours.setCurrentIndex(
                bh_idx if bh_idx >= 0 else 0)
            self.cb_table.setChecked(bool(data.get("use_table", True)))
            self.cb_royal.setChecked(bool(data.get("use_royal")))
            self.cb_today.setChecked(bool(data.get("include_today", True)))
            self._fill_levels()
        finally:
            self._loading = False

    # --- массовые действия с лентой ---
    def _enable_dust_accounting(self):
        """Отметка «Распылено» должна сразу учитываться в расчёте опыта."""
        if hasattr(self, "cb_table") and not self.cb_table.isChecked():
            self.cb_table.blockSignals(True)
            self.cb_table.setChecked(True)
            self.cb_table.blockSignals(False)

    def _toggle_reward(self, key, level, branch, idx, checked):
        if self._loading:
            return
        state = self.selected_items.setdefault(key, {
            "selected": False, "variant": None,
            "level": level, "branch": branch, "index": idx,
        })
        state["selected"] = bool(checked)
        if checked:
            self._enable_dust_accounting()
        self.data = self._read_data()
        self._save_cache()
        self._recalc()

    def _clear_checks(self):
        if self._loading:
            return
        for state in self.selected_items.values():
            state["selected"] = False
        self._save_cache()
        self.data = self._read_data()
        self._recalc()

    def _clear_all(self):
        if self._loading:
            return
        self.selected_items.clear()
        self._save_cache()
        self.data = self._read_data()
        self._recalc()

    def _open_auto_dialog(self):
        sex = self.sex_combo.currentData() or "male"
        levels = self._levels or list(bp.levels_for(self.seed, sex))
        dlg = FramelessDialog(self)
        dlg.setWindowTitle("Автораспыление")
        dlg.setModal(True)
        dlg.setMinimumWidth(520)
        outer = QVBoxLayout(dlg)
        outer.setContentsMargins(18, 16, 18, 16)
        outer.setSpacing(10)
        cap = QLabel("АВТОМАТИЧЕСКОЕ РАСПЫЛЕНИЕ")
        cap.setObjectName("bpSeason")
        outer.addWidget(cap)
        hint = QLabel("Выберите категории и ветки, затем уровень.")
        hint.setObjectName("muted")
        outer.addWidget(hint)

        cats = list(bp.category_options(self.seed, sex) or [])
        cat_box = QScrollArea()
        cat_box.setWidgetResizable(True)
        cat_box.setFrameShape(QFrame.Shape.NoFrame)
        cat_box.setFixedHeight(220)
        cat_host = QWidget()
        cat_lay = QVBoxLayout(cat_host)
        cat_lay.setContentsMargins(4, 4, 4, 4)
        cat_lay.setSpacing(4)
        cat_vars = {}
        for cid, title in cats:
            box = QCheckBox(str(title))
            box.setChecked(True)
            cat_vars[cid] = box
            cat_lay.addWidget(box)
        cat_lay.addStretch(1)
        cat_box.setWidget(cat_host)
        outer.addWidget(cat_box)

        branch_row = QHBoxLayout()
        branch_row.setSpacing(16)
        cb_free = QCheckBox("Бесплатная ветка")
        cb_free.setChecked(True)
        cb_prem = QCheckBox("Премиум ветка")
        cb_prem.setChecked(True)
        branch_row.addWidget(cb_free)
        branch_row.addWidget(cb_prem)
        branch_row.addStretch(1)
        outer.addLayout(branch_row)

        lvl_row = QHBoxLayout()
        lvl_row.setSpacing(8)
        lvl_cap = QLabel("Распылить выбранные категории до уровня:")
        lvl_cap.setObjectName("muted")
        lvl_row.addWidget(lvl_cap)
        lvl_spin = QSpinBox()
        lvl_spin.setRange(1, max(levels) if levels else 150)
        default_level = int(self.sp_target.value() or 0)
        if default_level <= 0:
            default_level = max(levels) if levels else 150
        lvl_spin.setValue(min(default_level, lvl_spin.maximum()))
        lvl_row.addWidget(lvl_spin)
        lvl_row.addStretch(1)
        outer.addLayout(lvl_row)
        note = QLabel("Будут выбраны все предметы выбранных категорий "
                      "с 1 по указанный уровень.")
        note.setObjectName("muted")
        note.setWordWrap(True)
        outer.addWidget(note)
        err = QLabel("")
        err.setStyleSheet(f"color: {RED};")
        err.setWordWrap(True)
        outer.addWidget(err)

        btns = QHBoxLayout()
        btns.addStretch(1)
        close_btn = QPushButton("Закрыть")
        close_btn.clicked.connect(dlg.reject)
        btns.addWidget(close_btn)
        apply_btn = QPushButton("Автоматически распылить категории")
        apply_btn.setObjectName("primary")
        btns.addWidget(apply_btn)
        outer.addLayout(btns)

        def apply_auto():
            chosen = [cid for cid, box in cat_vars.items()
                      if box.isChecked()]
            branches = []
            if cb_free.isChecked():
                branches.append("free")
            if cb_prem.isChecked():
                branches.append("premium")
            if not chosen:
                err.setText("Сначала выберите категории для распыления.")
                return
            if not branches:
                err.setText("Необходимо выбрать ветку для распыления.")
                return
            max_level = int(lvl_spin.value())
            for level in levels:
                if level > max_level:
                    break
                for branch in branches:
                    items = ((self.seed.get("rewards") or {}).get(sex)
                             or {}).get(str(level), {}).get(branch) or []
                    for idx, item in enumerate(items):
                        if not bp.matches_categories(item, set(chosen)):
                            continue
                        key = f"{level}-{branch}-{idx}"
                        state = self.selected_items.setdefault(key, {
                            "selected": False, "variant": None,
                            "level": level, "branch": branch, "index": idx,
                        })
                        state["selected"] = True
            self._enable_dust_accounting()
            self.data = self._read_data()
            self._save_cache()
            self._recalc()
            dlg.accept()

        apply_btn.clicked.connect(apply_auto)
        dlg.exec()

    # --- цель ---
    def _open_reward_level(self):
        level = self._selected_level
        if not level:
            return
        self.sp_target.setValue(int(level))
        self.tabs.setCurrentIndex(0)

    @staticmethod
    def _clear_layout(layout):
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
            elif item.layout() is not None:
                BpPage._clear_layout(item.layout())

    # --- сохранение состояния интерфейса ---
    def _on_tab_changed(self, index):
        self._save_ui(tab=int(index))

    def _save_ui(self, **changes):
        if self._restoring_ui or self._loading:
            return
        self._ui.update(changes)
        self._flush_ui()

    def _flush_ui(self):
        self._ui_save_timer.stop()
        if not self._ui:
            return
        bucket = bp._bucket(self.cache, self._profile(), self._server(),
                            create=True)
        bucket["ui"] = dict(self._ui)
        bp.save_cache(str(self.storage.root), self.cache)

    def _restore_ui(self):
        if not hasattr(self, "tabs"):
            return
        tab = self._ui.get("tab")
        try:
            tab = int(tab)
        except (TypeError, ValueError):
            tab = None
        if tab is not None and 0 <= tab < self.tabs.count():
            self.tabs.blockSignals(True)
            self.tabs.setCurrentIndex(tab)
            self.tabs.blockSignals(False)
        level = self._ui.get("level")
        if level in self._levels:
            self._selected_level = int(level)
            self._render_track(force=True)
        sc = self._ui.get("scroll_col")
        try:
            sc = float(sc)
        except (TypeError, ValueError):
            sc = None
        if sc is not None and hasattr(self, "track_scroll") and self._levels:
            max_start = max(0.0, len(self._levels) - TRACK_COLS)
            sc = max(0.0, min(max_start, sc))
            hbar = self.track_scroll.horizontalScrollBar()
            hbar.blockSignals(True)
            try:
                hbar.setValue(int(round(sc * max(1.0, self._col_w))))
            finally:
                hbar.blockSignals(False)
            self._sync_visible_columns()
            self._update_track_label()

    # --- жизненный цикл ---
    def _load_bucket(self):
        self.cache = bp.load_cache(str(self.storage.root))
        bucket = bp._bucket(self.cache, self._profile(), self._server())
        stored = bucket.get("data") or {}
        data = dict(bp.DEFAULT_DATA)
        data.update(stored)
        if not stored.get("server_code"):
            data["server_code"] = self._server()
        self.selected_items = self._load_selected(bucket.get("selected") or {})
        self.daily_done = dict(bucket.get("daily") or {})
        ui = bucket.get("ui")
        self._ui = dict(ui) if isinstance(ui, dict) else {}
        return data

    def refresh(self):
        if not hasattr(self, "hero_cur"):
            return
        self._ui_save_timer.stop()
        self._restoring_ui = True
        try:
            data = self._load_bucket()
            self.data = data
            self._apply_data(data)
            self._on_change()
            self._restore_ui()
        finally:
            self._restoring_ui = False

    def hideEvent(self, event):
        if self._ui_save_timer.isActive():
            self._flush_ui()
        super().hideEvent(event)

    def closeEvent(self, event):
        if self._ui_save_timer.isActive():
            self._flush_ui()
        super().closeEvent(event)
