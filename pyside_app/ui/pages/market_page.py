"""Страница «Маркетплейс»: цены серверов, фото предметов и карточка товара."""
from __future__ import annotations

import queue
import threading

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import (
    QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap,
)
from PySide6.QtWidgets import (
    QAbstractItemView, QButtonGroup, QCheckBox, QComboBox, QFrame,
    QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPushButton, QSizePolicy, QTableView, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from ...core.theme import palette
from ..frameless import FramelessDialog
from ..icons import icon

CATEGORY_LABELS = {
    "all": "Все категории",
    "vehicles": "Транспорт",
    "realty": "Недвижимость",
    "houses": "Дома",
    "apartments": "Квартиры",
    "clothes": "Одежда",
    "items": "Предметы",
    "weapons": "Оружие",
    "accessories": "Аксессуары",
    "warehouses": "Склады",
    "offices": "Офисы",
    "storage": "Склады и офисы",
}
REALTY_KEYS = {"realty", "houses", "apartments", "warehouses", "offices", "storage"}


def category_label(code):
    raw = str(code or "").strip()
    if not raw:
        return "—"
    return CATEGORY_LABELS.get(raw.casefold(), raw)


def filter_label(key, fallback=""):
    key = str(key or "").strip().casefold()
    if key == "all":
        return "Все"
    if key in CATEGORY_LABELS:
        return CATEGORY_LABELS[key]
    text = str(fallback or "").strip()
    if text and all(ord(ch) < 128 for ch in text):
        return CATEGORY_LABELS.get(text.casefold(), text)
    return text or key


def draw_placeholder(size, category="items"):
    """Векторная карточка-заглушка на QPainter (домик, авто, вещь и т.д.)."""
    key = str(category or "items").strip().casefold()
    if key in REALTY_KEYS:
        top, bottom, accent, glyph = "#14523C", "#0A241C", "#34D399", "overview"
    elif key == "vehicles":
        top, bottom, accent, glyph = "#1D3557", "#0F1E33", "#60A5FA", "car"
    elif key == "clothes":
        top, bottom, accent, glyph = "#3B2354", "#1D1230", "#C084FC", "shirt"
    elif key == "weapons":
        top, bottom, accent, glyph = "#4A1D24", "#241014", "#FB7185", "crosshair"
    elif key == "accessories":
        top, bottom, accent, glyph = "#4A3618", "#241B0D", "#FBBF24", "bag"
    else:
        top, bottom, accent, glyph = "#242A3A", "#141824", "#F472B6", "market"

    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    radius = max(4.0, size * 0.18)
    grad = QLinearGradient(0, 0, size, size)
    grad.setColorAt(0.0, QColor(top))
    grad.setColorAt(1.0, QColor(bottom))
    path = QPainterPath()
    path.addRoundedRect(QRectF(0.5, 0.5, size - 1, size - 1), radius, radius)
    p.fillPath(path, grad)
    p.setPen(QPen(QColor(accent), max(1.0, size / 48.0)))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(path)
    # мягкий световой блик
    p.setPen(Qt.PenStyle.NoPen)
    glow = QColor(255, 255, 255, 14)
    p.setBrush(glow)
    p.drawEllipse(QRectF(-size * 0.25, -size * 0.35, size * 0.9, size * 0.85))
    glyph_size = max(12, int(size * 0.54))
    glyph_pix = icon(glyph, glyph_size, accent).pixmap(glyph_size, glyph_size)
    gx = (size - glyph_size) / 2.0
    gy = (size - glyph_size) / 2.0
    p.drawPixmap(QRectF(gx, gy, glyph_size, glyph_size), glyph_pix,
                 QRectF(glyph_pix.rect()))
    p.end()
    return pix

COLUMNS = [
    ("item_name", "Предмет"),
    ("category", "Категория"),
    ("min_price", "Мин. цена"),
    ("avg_price", "Средняя"),
    ("max_price", "Макс. цена"),
    ("listings_count", "Объявлений"),
    ("purchase", "Мои покупки"),
]


def fmt(n):
    return f"{int(n or 0):,}".replace(",", " ")


def pil_to_pixmap(image):
    """PIL.Image -> QPixmap (вызывать только в GUI-потоке)."""
    if image is None:
        return None
    try:
        img = image if getattr(image, "mode", "") == "RGBA" else image.convert("RGBA")
        w, h = img.size
        data = img.tobytes("raw", "RGBA")
        qimg = QImage(data, w, h, w * 4, QImage.Format.Format_RGBA8888).copy()
        return QPixmap.fromImage(qimg)
    except Exception:
        return None


class MarketModel(QAbstractTableModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows = []
        self.purchases = {}
        self.thumbs = {}
        self.placeholders = {}
        self._url_rows = {}
        self._display = []
        self._user = {}
        self.set_palette(palette("majestic"))

    def set_palette(self, pal):
        self.pal = pal
        self._green = QColor(pal["green"])
        self._red = QColor(pal["red"])

    def set_data(self, rows, purchases, thumbs=None, placeholders=None):
        self.beginResetModel()
        self.rows = list(rows)
        self.purchases = dict(purchases or {})
        if thumbs is not None:
            self.thumbs = thumbs
        if placeholders is not None:
            self.placeholders = placeholders
        self._url_rows = {}
        self._display = []
        self._user = {}
        for i, row in enumerate(self.rows):
            url = str(row.get("image_url") or "").strip()
            if url:
                self._url_rows.setdefault(url, []).append(i)
            name = row.get("item_name") or "—"
            info = self._purchase(row.get("item_name"))
            if info:
                purchase_text = f"{fmt(info.get('avg'))} $ · {info.get('count')} шт."
                purchase_total = float(info.get("total") or 0)
            else:
                purchase_text = "—"
                purchase_total = -1.0
            self._display.append({
                "item_name": name,
                "category": category_label(row.get("category")),
                "min_price": fmt(row.get("min_price")) + " $",
                "avg_price": fmt(row.get("avg_price")) + " $",
                "max_price": fmt(row.get("max_price")) + " $",
                "listings_count": fmt(row.get("listings_count")),
                "purchase": purchase_text,
            })
            self._user[i] = {
                "item_name": str(row.get("item_name") or "").casefold(),
                "category": str(row.get("category") or "").casefold(),
                "purchase": purchase_total,
                "min_price": float(row.get("min_price") or 0),
                "avg_price": float(row.get("avg_price") or 0),
                "max_price": float(row.get("max_price") or 0),
                "listings_count": float(row.get("listings_count") or 0),
            }
        self.endResetModel()

    def set_thumbs(self, items):
        rows = set()
        for url, pixmap in items:
            self.thumbs[url] = pixmap
            rows.update(self._url_rows.get(url, ()))
        if rows:
            self.dataChanged.emit(
                self.index(min(rows), 0), self.index(max(rows), 0),
                [Qt.ItemDataRole.DecorationRole])

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(COLUMNS)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal:
            if role == Qt.ItemDataRole.DisplayRole:
                return COLUMNS[section][1]
            if role == Qt.ItemDataRole.TextAlignmentRole:
                right = section >= 2
                align = Qt.AlignmentFlag.AlignRight if right else Qt.AlignmentFlag.AlignLeft
                return align | Qt.AlignmentFlag.AlignVCenter
        return None

    def _purchase(self, name):
        key = str(name or "").strip().casefold()
        return self.purchases.get(key)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        row = self.rows[index.row()]
        key = COLUMNS[index.column()][0]
        if role == Qt.ItemDataRole.DecorationRole and key == "item_name":
            url = str(row.get("image_url") or "").strip()
            pix = self.thumbs.get(url) if url else None
            if pix is None:
                cat = row.get("category") or "items"
                pix = self.placeholders.get(cat) or self.placeholders.get("items")
            return pix
        if role == Qt.ItemDataRole.DisplayRole:
            return self._display[index.row()][key]
        if role == Qt.ItemDataRole.UserRole:
            return self._user[index.row()][key]
        if role == Qt.ItemDataRole.ToolTipRole:
            if key == "item_name":
                return "Двойной клик — открыть карточку товара"
            return None
        if role == Qt.ItemDataRole.TextAlignmentRole:
            if key in ("min_price", "avg_price", "max_price", "listings_count", "purchase"):
                return Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        if role == Qt.ItemDataRole.ForegroundRole and key == "min_price":
            return self._green
        if role == Qt.ItemDataRole.ForegroundRole and key == "max_price":
            return self._red
        return None


class ShowcaseFrame(QFrame):
    """Витрина фото с декоративными уголками."""

    corner_color = "#FFFFFF"

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        color = QColor(self.corner_color)
        color.setAlpha(190)
        p.setPen(QPen(color, 2))
        w, h, m, s = self.width(), self.height(), 12, 18
        for x, y, dx, dy in (
            (m, m, 1, 1), (w - m, m, -1, 1),
            (m, h - m, 1, -1), (w - m, h - m, -1, -1),
        ):
            p.drawLine(x, y, x + dx * s, y)
            p.drawLine(x, y, x, y + dy * s)
        p.end()


class MarketProductDialog(FramelessDialog):
    """Карточка товара: витрина, характеристики, цель и цены по серверам."""

    def __init__(self, storage, row, page, parent=None):
        super().__init__(parent)
        self.storage = storage
        self.row = dict(row)
        self.page = page
        self.name = str(row.get("item_name") or "—")
        self._closed = False
        self._photo_q = queue.Queue()
        self._compare_q = queue.Queue()
        self._compare_data = []
        self._compare_table_pending = True
        self._photo_pending = False
        self._compare_done = False
        try:
            self._base_avg = float(row.get("avg_price") or row.get("min_price") or 0)
        except (TypeError, ValueError):
            self._base_avg = 0.0
        self.setWindowTitle(self.name)
        self.setModal(True)
        self.resize(900, 720)
        self.setMinimumSize(780, 620)
        self._build()
        self._load_photo()
        threading.Thread(target=self._compare_worker, daemon=True).start()
        self._timer = QTimer(self)
        self._timer.setInterval(80)
        self._timer.timeout.connect(self._poll)
        self._timer.start()

    def _build(self):
        try:
            key = str(self.storage.get_setting("ui_theme", "majestic") or "majestic")
        except Exception:
            key = "majestic"
        pal = palette(key)
        self.pal = pal
        self.setObjectName("productDialog")
        self.setStyleSheet(f"""
            #productDialog {{ background: {pal['dialog']}; border: 1px solid {pal['line']}; }}
            #productDialog QLabel {{ background: transparent; border: none; }}
            #productShowcase {{ background: {pal['card']}; border: 1px solid {pal['line']};
                               border-radius: 14px; }}
            #productCaption {{ color: {pal['muted']}; font-size: 11px; font-weight: 600; }}
            #productTitle {{ color: {pal['text']}; font-size: 23px; font-weight: 700; }}
            #productStatCap {{ color: {pal['dim']}; font-size: 12px; }}
            #productStatVal {{ color: {pal['text']}; font-size: 12px; font-weight: 600; }}
            #productStatLine {{ background: {pal['line']}; border: none; }}
            #goalButton {{ background: {pal['text']}; color: {pal['bg']}; border: none;
                          border-radius: 10px; padding: 11px 16px; font-size: 13px;
                          font-weight: 700; }}
            #goalButton:hover {{ background: {pal['muted']}; }}
            #goalButton:pressed {{ background: {pal['dim']}; }}
            #goalButton:disabled {{ background: {pal['card2']}; color: {pal['dim']}; }}
            #productSectionCap {{ color: {pal['muted']}; font-size: 10px; font-weight: 700;
                                 letter-spacing: 1px; }}
            #productSummary {{ color: {pal['muted']}; font-size: 11px; }}
            #productDialog QCheckBox {{ color: {pal['muted']}; font-size: 11px; }}
            #productDialog QTableWidget {{ background: {pal['card']}; color: {pal['text']};
                alternate-background-color: {pal['row_alt']}; border: 1px solid {pal['line']};
                border-radius: 10px; gridline-color: transparent; font-size: 11px; }}
            #productDialog QHeaderView::section {{ background: {pal['head']}; color: {pal['muted']};
                border: none; padding: 7px 8px; font-size: 10px; font-weight: 600; }}
        """)
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 20)
        root.setSpacing(12)

        top = QHBoxLayout()
        top.setSpacing(20)

        left = QVBoxLayout()
        left.setSpacing(10)
        cat_text = category_label(self.row.get("category"))
        showcase = ShowcaseFrame()
        showcase.corner_color = pal["text"]
        showcase.setObjectName("productShowcase")
        showcase.setFixedSize(300, 300)
        show_lay = QVBoxLayout(showcase)
        show_lay.setContentsMargins(16, 14, 16, 10)
        show_lay.setSpacing(6)
        self.photo_label = QLabel()
        self.photo_label.setFixedSize(244, 244)
        self.photo_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.photo_label.setPixmap(draw_placeholder(244, self.row.get("category")))
        show_lay.addWidget(self.photo_label, 1, Qt.AlignmentFlag.AlignCenter)
        caption = QLabel(cat_text.upper())
        caption.setObjectName("productCaption")
        caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
        show_lay.addWidget(caption)
        left.addWidget(showcase)
        left.addStretch(1)
        top.addLayout(left, 0)

        right = QVBoxLayout()
        right.setSpacing(8)
        title = QLabel(self.name)
        title.setObjectName("productTitle")
        title.setWordWrap(True)
        right.addWidget(title)
        row = self.row
        stats = QVBoxLayout()
        stats.setSpacing(0)

        def add_stat(label, value):
            line_lay = QHBoxLayout()
            line_lay.setContentsMargins(0, 6, 0, 6)
            line_lay.setSpacing(12)
            cap = QLabel(str(label))
            cap.setObjectName("productStatCap")
            val = QLabel(str(value))
            val.setObjectName("productStatVal")
            val.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            val.setWordWrap(True)
            line_lay.addWidget(cap)
            line_lay.addStretch(1)
            line_lay.addWidget(val, 1)
            stats.addLayout(line_lay)
            sep = QFrame()
            sep.setObjectName("productStatLine")
            sep.setFixedHeight(1)
            stats.addWidget(sep)
            return val

        sub = str(row.get("sub_category") or "").strip()
        currency = str(row.get("wiki_currency") or "").strip()
        wiki_val = "—"
        if row.get("wiki_price"):
            wiki_val = fmt(row.get("wiki_price")) + (" " + currency if currency else " $")
        add_stat(
            "Категория и тип",
            cat_text + (f" · {sub}" if sub else ""))
        add_stat("Минимальная цена", fmt(row.get("min_price")) + " $")
        add_stat("Средняя цена (30 дн.)", fmt(row.get("avg_price")) + " $")
        add_stat("Максимальная цена", fmt(row.get("max_price")) + " $")
        add_stat("Продаж за 30 дней", fmt(row.get("listings_count")))
        add_stat("Гос. цена (Wiki)", wiki_val)
        self.best_diff_val = add_stat("Лучшая разница по серверам", "Считаем…")

        for key, label in (
            ("vehicle_class", "Класс транспорта"), ("max_speed", "Макс. скорость"),
            ("trunk", "Багажник"), ("fuel", "Топливо"),
        ):
            if row.get(key):
                add_stat(label, row.get(key))
        info = self.page.model._purchase(self.name)
        if info:
            add_stat(
                "Мои покупки",
                f"{fmt(info.get('avg'))} $ в среднем · {info.get('count')} шт. · "
                f"последняя {fmt(info.get('last'))} $")
        right.addLayout(stats)
        right.addStretch(1)

        current_goal = str(self.storage.get_setting("goal_title", "") or "").strip()
        bound = current_goal.casefold() == self.name.casefold()
        self.goal_btn = QPushButton("Цель уже выбрана" if bound else "Сделать финансовой целью")
        self.goal_btn.setObjectName("goalButton")
        self.goal_btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.goal_btn.setMinimumHeight(42)
        self.goal_btn.setEnabled(not bound)
        self.goal_btn.clicked.connect(self._set_goal)
        right.addWidget(self.goal_btn)
        top.addLayout(right, 1)
        root.addLayout(top)

        cap_row = QHBoxLayout()
        cap = QLabel("СРАВНЕНИЕ ПО 19 СЕРВЕРАМ")
        cap.setObjectName("productSectionCap")
        self.hide_empty = QCheckBox("Скрыть серверы без продаж")
        self.hide_empty.toggled.connect(self._rebuild_compare)
        cap_row.addWidget(cap)
        cap_row.addStretch(1)
        cap_row.addWidget(self.hide_empty)
        root.addLayout(cap_row)

        self.compare_summary = QLabel("Загружаем цены серверов…")
        self.compare_summary.setObjectName("productSummary")
        self.compare_summary.setWordWrap(True)
        root.addWidget(self.compare_summary)

        self.compare_table = QTableWidget(0, 7)
        self.compare_table.setHorizontalHeaderLabels(
            ["Сервер", "Средняя", "Мин", "Макс", "Продаж", "Разница %", "Разница $"])
        self.compare_table.verticalHeader().setVisible(False)
        self.compare_table.verticalHeader().setDefaultSectionSize(28)
        self.compare_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.compare_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.compare_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.compare_table.setAlternatingRowColors(True)
        self.compare_table.setShowGrid(False)
        header = self.compare_table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col in range(1, 7):
            header.resizeSection(col, 104)
        self.compare_table.setMinimumHeight(210)
        root.addWidget(self.compare_table, 1)

    def _load_photo(self):
        url = str(self.row.get("image_url") or "").strip()
        cache = self.page._get_image_cache() if url else None
        if not url or cache is None:
            return
        category = self.row.get("category") or "items"
        # Сначала показываем уже загруженную миниатюру из списка, затем
        # приоритетный запрос большого фото (не стоит в очереди за таблицей).
        thumb = self.page.thumbs.get(url)
        if thumb is not None and not thumb.isNull():
            self.photo_label.setPixmap(thumb.scaled(
                244, 244, Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation))
        self._photo_pending = True
        try:
            cache.load_async(
                url, 232, category, None,
                report=lambda image, found: self._photo_q.put((image, found)),
                priority=True)
        except Exception:
            self._photo_pending = False

    def _set_goal(self):
        name = self.name
        try:
            amount = int(float(
                self.row.get("avg_price") or self.row.get("min_price")
                or self.row.get("wiki_price") or 0))
        except (TypeError, ValueError):
            amount = 0
        amount = max(1, amount)
        self.storage.set_setting("goal_title", name)
        self.storage.set_setting("goal_amount", str(amount))
        self.goal_btn.setText("Цель уже выбрана")
        self.goal_btn.setEnabled(False)

    def _compare_worker(self):
        name_key = self.name.casefold()
        try:
            servers = list(self.storage.servers())
        except Exception:
            servers = []
        for code, city in servers:
            if self._closed:
                return
            match = None
            try:
                data = self.storage.market_page(
                    code, query=self.name, filter_key="all",
                    sort="avg_price", desc=True)
                for row in data.get("rows") or []:
                    if str(row.get("item_name") or "").casefold() == name_key:
                        match = dict(row)
                        break
            except Exception:
                match = None
            self._compare_q.put((code, city, match))
        self._compare_q.put(None)

    def _poll(self):
        while True:
            try:
                image, found = self._photo_q.get_nowait()
            except queue.Empty:
                break
            self._photo_pending = False
            pix = pil_to_pixmap(image) if found else None
            if pix is None or pix.isNull():
                pix = draw_placeholder(244, self.row.get("category"))
            else:
                pix = pix.scaled(
                    244, 244, Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation)
            self.photo_label.setPixmap(pix)
        changed = False
        while True:
            try:
                item = self._compare_q.get_nowait()
            except queue.Empty:
                break
            if item is None:
                self._compare_done = True
                continue
            self._compare_data.append(item)
            changed = True
        if changed or (self._compare_done and self._compare_table_pending):
            self._rebuild_compare()
        if self._compare_done and not self._photo_pending:
            self._timer.stop()

    def _rebuild_compare(self, *_):
        if not hasattr(self, "compare_table"):
            return
        self._compare_table_pending = not self._compare_done
        code_cur = self._current_server_code()
        baseline = self._base_avg
        if baseline <= 0:
            for code, _city, match in self._compare_data:
                if code == code_cur and match:
                    baseline = float(match.get("avg_price") or 0)
                    break
        best = None
        rows = []
        for code, city, match in self._compare_data:
            avg = float(match.get("avg_price") or 0) if match else 0.0
            listings = int(match.get("listings_count") or 0) if match else 0
            has_sales = bool(match) and avg > 0
            if self.hide_empty.isChecked() and not has_sales:
                continue
            diff_pct = diff_val = None
            if has_sales and baseline > 0:
                diff_val = avg - baseline
                diff_pct = diff_val / baseline * 100.0
            rows.append((code, city, match, avg, listings, diff_val, diff_pct))
            if has_sales and (best is None or avg < best[3]):
                best = (code, city, match, avg, listings, diff_val, diff_pct)
        self.compare_table.setRowCount(len(rows))
        for r, (code, city, match, avg, listings, diff_val, diff_pct) in enumerate(rows):
            values = [f"{code} · {city}"]
            if match:
                values += [
                    fmt(match.get("avg_price")) + " $",
                    fmt(match.get("min_price")) + " $",
                    fmt(match.get("max_price")) + " $",
                    fmt(listings),
                    f"{diff_pct:+.1f} %" if diff_pct is not None else "—",
                    f"{int(round(diff_val)):+,} $".replace(",", " ")
                    if diff_val is not None else "—",
                ]
            else:
                values += ["—", "—", "—", "—", "—", "—"]
            current = code == code_cur
            for col, value in enumerate(values):
                cell = QTableWidgetItem(str(value))
                if col >= 1:
                    cell.setTextAlignment(
                        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                if col >= 5 and diff_val is not None:
                    cell.setForeground(QColor(
                        self.pal["green"] if diff_val < 0 else self.pal["red"]))
                if current:
                    font = cell.font()
                    font.setBold(True)
                    cell.setFont(font)
                self.compare_table.setItem(r, col, cell)
        if best is not None:
            cheap_code, cheap_city, _m, cheap_avg = best[0], best[1], best[2], best[3]
            most = max((item for item in rows if item[2] and item[3] > 0),
                       key=lambda item: item[3], default=None)
            summary = f"Дешевле всего: {cheap_code} · {cheap_city} — {fmt(cheap_avg)} $"
            if most is not None:
                summary += (f"   ·   Дороже всего: {most[0]} · {most[1]} — "
                            f"{fmt(most[3])} $")
            if self._compare_done and self.hide_empty.isChecked():
                total_hidden = len(self._compare_data) - len(rows)
                if total_hidden:
                    summary += f"   ·   Скрыто серверов: {total_hidden}"
            self.compare_summary.setText(summary)
            if best[5] is not None:
                prefix = "дешевле" if best[5] < 0 else "дороже"
                self.best_diff_val.setText(
                    f"{int(round(abs(best[5]))):,} $ ({prefix}) · {best[0]}".replace(",", " "))
            else:
                self.best_diff_val.setText(f"{fmt(cheap_avg)} $ · {best[0]}")
        elif self._compare_done:
            self.compare_summary.setText("Нет продаж ни на одном сервере.")
            self.best_diff_val.setText("—")
        else:
            self.compare_summary.setText("Загружаем цены серверов…")

    def _current_server_code(self):
        try:
            return str(self.page._server() or "RU1")
        except Exception:
            return str(self.storage.config_get("default_server_id", "RU1") or "RU1")

    def done(self, result):
        self._closed = True
        if hasattr(self, "_timer"):
            self._timer.stop()
        super().done(result)

    def closeEvent(self, event):
        self._closed = True
        if hasattr(self, "_timer"):
            self._timer.stop()
        super().closeEvent(event)


class MarketPage(QWidget):
    def __init__(self, storage, parent=None):
        super().__init__(parent)
        self.storage = storage
        self.busy = False
        self.note = ""
        self.q = queue.Queue()
        self._token = 0
        self._img_cache = None
        self._img_import_tried = False
        self._ImageCache = None
        self._pil_placeholder = None
        self._requested = set()
        self.thumbs = {}
        self._placeholders = {}
        self._build()
        self.poll = QTimer(self)
        self.poll.timeout.connect(self._poll)
        self.poll.start(120)

    # --- кеш изображений ---
    def _get_image_cache(self):
        if not self._img_import_tried:
            self._img_import_tried = True
            try:
                import image_cache as _ic
                self._ImageCache = _ic.ImageCache
                self._pil_placeholder = _ic.placeholder
            except Exception:
                self._ImageCache = None
        if self._ImageCache is None:
            return None
        if self._img_cache is None:
            try:
                self._img_cache = self._ImageCache(
                    self.storage.root / "cache" / "images", workers=4)
            except Exception:
                self._ImageCache = None
                return None
        return self._img_cache

    def _placeholder_for(self, category):
        cat = category or "items"
        if cat not in self._placeholders:
            pix = draw_placeholder(36, cat)
            if pix is None or pix.isNull():
                pix = icon("market", 36, "#5B6070").pixmap(36, 36)
            self._placeholders[cat] = pix
        return self._placeholders[cat]

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(12)

        head = QHBoxLayout()
        titles = QVBoxLayout()
        titles.setSpacing(2)
        title = QLabel("Маркетплейс")
        title.setObjectName("pageTitle")
        subtitle = QLabel("Цены и фото с fletcher-wiki.ru (marketplace-prices)")
        subtitle.setObjectName("pageSubtitle")
        titles.addWidget(title)
        titles.addWidget(subtitle)
        head.addLayout(titles)
        head.addStretch(1)
        self.api_toggle = QPushButton(" Настройка API")
        self.api_toggle.setIcon(icon("gear", 14, "#8A8F9E"))
        self.api_toggle.setObjectName("segButton")
        self.api_toggle.setCheckable(True)
        self.api_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.api_toggle.toggled.connect(self._toggle_api)
        self.api_toggle.setVisible(False)
        head.addWidget(self.api_toggle)
        root.addLayout(head)

        card = QFrame()
        card.setObjectName("card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)

        self.api_panel = QWidget()
        key_row = QHBoxLayout(self.api_panel)
        key_row.setContentsMargins(0, 0, 0, 0)
        key_row.setSpacing(8)
        key_lbl = QLabel("API-ключ")
        key_lbl.setObjectName("kpiLabel")
        self.key_edit = QLineEdit(str(self.storage.config_get("majestic_api_key", "") or ""))
        self.key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.key_edit.setPlaceholderText("Ключ с majestic-files.net (config.json)")
        self.key_edit.setMinimumHeight(34)
        self.key_edit.returnPressed.connect(self._save_key)
        save_key = QPushButton("Сохранить ключ")
        save_key.setMinimumHeight(34)
        save_key.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        save_key.clicked.connect(self._save_key)
        key_row.addWidget(key_lbl)
        key_row.addWidget(self.key_edit, 1)
        key_row.addWidget(save_key)
        self.api_panel.setVisible(False)
        lay.addWidget(self.api_panel)

        # Строка 1: сервер + кнопки обновления (без пустых колонок-подписей).
        actions = QHBoxLayout()
        actions.setSpacing(8)
        server_cap = QLabel("Сервер")
        server_cap.setObjectName("kpiLabel")
        actions.addWidget(server_cap)
        self.server_combo = QComboBox()
        self.server_combo.setToolTip("Сервер")
        self.server_combo.setMinimumHeight(34)
        self.server_combo.setFixedWidth(190)
        self.server_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.server_combo.setCursor(Qt.CursorShape.PointingHandCursor)
        current = str(self.storage.config_get("default_server_id", "RU1") or "RU1")
        select_idx = 0
        for i, (code, city) in enumerate(self.storage.servers()):
            self.server_combo.addItem(f"{code} · {city}", code)
            if code == current:
                select_idx = i
        self.server_combo.setCurrentIndex(select_idx)
        self.server_combo.currentIndexChanged.connect(self.load)
        actions.addWidget(self.server_combo)
        self.refresh_btn = QPushButton("Обновить цены сервера")
        self.refresh_btn.setObjectName("primary")
        self.refresh_btn.clicked.connect(self._fetch)
        self.refresh_all_btn = QPushButton("Обновить все серверы")
        self.refresh_all_btn.clicked.connect(self._fetch_all)
        self.catalog_btn = QPushButton("Обновить фото-каталог")
        self.catalog_btn.clicked.connect(self._fetch_catalog)
        for btn in (self.refresh_btn, self.refresh_all_btn, self.catalog_btn):
            btn.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
            btn.setMinimumHeight(34)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            actions.addWidget(btn)
        actions.addStretch(1)
        lay.addLayout(actions)
        self.status = QLabel("")
        self.status.setObjectName("muted")
        self.status.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.status.setWordWrap(True)
        lay.addWidget(self.status)

        # Строка 2: чипсы-фильтры категорий слева, поиск справа (как в референсе).
        filt = QHBoxLayout()
        filt.setSpacing(6)
        self._filter_key = "all"
        self.filter_group = QButtonGroup(self)
        self.filter_group.setExclusive(True)
        self.filter_buttons = {}
        for key, label, _cats in self.storage.bk.MARKET_FILTERS:
            btn = QPushButton(filter_label(key, label))
            btn.setObjectName("filterPill")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _=False, k=key: self._set_filter(k))
            self.filter_group.addButton(btn)
            self.filter_buttons[key] = btn
            filt.addWidget(btn)
        self.filter_buttons["all"].setChecked(True)
        filt.addStretch(1)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Поиск по названию…")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumHeight(34)
        self.search.setFixedWidth(260)
        self.search.returnPressed.connect(self.load)
        filt.addWidget(self.search)
        lay.addLayout(filt)

        # Подфильтры «Одежды»: видны только при выбранном чипсе «Одежда».
        self._clothes_gender = "all"
        self._clothes_type = "all"
        self._clothes_gov = False
        self.clothes_panel = QWidget()
        cpl = QVBoxLayout(self.clothes_panel)
        cpl.setContentsMargins(0, 4, 0, 0)
        cpl.setSpacing(6)

        def make_group(options, current, on_pick):
            group = QButtonGroup(self)
            group.setExclusive(True)
            buttons = {}
            for value, text in options:
                btn = QPushButton(text)
                btn.setObjectName("segButton")
                btn.setCheckable(True)
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.clicked.connect(lambda _=False, v=value: on_pick(v))
                group.addButton(btn)
                buttons[value] = btn
            buttons[current].setChecked(True)
            return group, buttons

        gender_row = QHBoxLayout()
        gender_row.setSpacing(6)
        g_cap = QLabel("Пол")
        g_cap.setObjectName("kpiLabel")
        g_cap.setFixedWidth(72)
        gender_row.addWidget(g_cap)
        self._clothes_gender_group, self._clothes_gender_btns = make_group(
            [("all", "Все"), ("male", "Мужская"), ("female", "Женская")],
            "all", self._set_clothes_gender)
        for value, _text in (("all", ""), ("male", ""), ("female", "")):
            gender_row.addWidget(self._clothes_gender_btns[value])
        self.clothes_gov_cb = QCheckBox("Только разрешённые в гос. структурах")
        self.clothes_gov_cb.toggled.connect(self._set_clothes_gov)
        gender_row.addSpacing(10)
        gender_row.addWidget(self.clothes_gov_cb)
        gender_row.addStretch(1)
        cpl.addLayout(gender_row)

        types = tuple(getattr(self.storage.bk, "CLOTHES_TYPES", ()) or ())
        type_opts = [("all", "Все")] + [(t, t) for t in types]
        self._clothes_type_group = QButtonGroup(self)
        self._clothes_type_group.setExclusive(True)
        self._clothes_type_btns = {}
        for start in (0, 7):
            chunk = type_opts[start:start + 7]
            if not chunk:
                continue
            row = QHBoxLayout()
            row.setSpacing(6)
            if start == 0:
                cap = QLabel("Категория")
                cap.setObjectName("kpiLabel")
                cap.setFixedWidth(72)
                row.addWidget(cap)
            else:
                row.addSpacing(72 + 6)
            for value, text in chunk:
                btn = QPushButton(text)
                btn.setObjectName("segButton")
                btn.setCheckable(True)
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.clicked.connect(lambda _=False, v=value: self._set_clothes_type(v))
                self._clothes_type_group.addButton(btn)
                self._clothes_type_btns[value] = btn
                row.addWidget(btn)
            row.addStretch(1)
            cpl.addLayout(row)
        self._clothes_type_btns["all"].setChecked(True)
        self.clothes_panel.setVisible(False)
        lay.addWidget(self.clothes_panel)
        root.addWidget(card)

        self.model = MarketModel(self)
        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setSortingEnabled(True)
        self.table.setIconSize(QSize(36, 36))
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(48)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        fixed_widths = {1: 150, 2: 120, 3: 120, 4: 120, 5: 110, 6: 150}
        for col, width in fixed_widths.items():
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.Fixed)
            header.resizeSection(col, width)
        self.table.doubleClicked.connect(self._show_detail)
        root.addWidget(self.table, 1)

    def _set_filter(self, key):
        self._filter_key = key
        panel = getattr(self, "clothes_panel", None)
        if panel is not None:
            panel.setVisible(key == "clothes")
        self.load()

    def _set_clothes_gender(self, value):
        self._clothes_gender = value
        self.load()

    def _set_clothes_type(self, value):
        self._clothes_type = value
        self.load()

    def _set_clothes_gov(self, checked):
        self._clothes_gov = bool(checked)
        self.load()

    def _toggle_api(self, checked):
        self.api_panel.setVisible(bool(checked))
        self.api_toggle.setText(
            "Скрыть настройку API" if checked else " Настройка API")

    def _save_key(self):
        key = str(self.key_edit.text() or "").strip()
        self.storage.config_set("majestic_api_key", key)
        self.status.setText("API-ключ сохранён." if key else "Пустой ключ сохранён.")

    def _server(self):
        combo = getattr(self, "server_combo", None)
        code = combo.currentData() if combo is not None else None
        if not code:
            code = str(self.storage.config_get("default_server_id", "RU1") or "RU1")
        return code if code in self.storage.bk.MARKET_SERVER_LABEL else "RU1"

    def _set_busy(self, busy):
        self.busy = bool(busy)
        for btn in (self.refresh_btn, self.refresh_all_btn, self.catalog_btn):
            btn.setEnabled(not busy)

    def _api_key(self):
        key = str(self.key_edit.text() or "").strip()
        if not key:
            self.status.setText("Сначала укажи API-ключ.")
            self.api_toggle.blockSignals(True)
            self.api_toggle.setChecked(True)
            self.api_toggle.blockSignals(False)
            self._toggle_api(True)
            return ""
        self._save_key()
        return key

    def _fetch(self):
        if self.busy:
            return
        server = self._server()
        self._set_busy(True)
        self.status.setText(f"Загружаю цены с Fletcher Wiki ({server})…")
        threading.Thread(
            target=self._worker, args=("", [server]), daemon=True).start()

    def _fetch_all(self):
        if self.busy:
            return
        codes = [code for code, _city in self.storage.servers()]
        if not codes:
            codes = [self._server()]
        self._set_busy(True)
        self.status.setText(f"Загружаю цены с Fletcher Wiki: серверов {len(codes)}…")
        threading.Thread(
            target=self._worker, args=("", codes), daemon=True).start()

    def _fetch_catalog(self):
        if self.busy:
            return
        self._set_busy(True)
        self.status.setText("Обновляю фото-каталог…")
        threading.Thread(target=self._catalog_worker, daemon=True).start()

    def _catalog_worker(self):
        try:
            import image_cache as _ic
            cache = self._get_image_cache()
            done = False
            for target in (cache, _ic):
                fn = getattr(target, "sync_catalog_images", None)
                if callable(fn):
                    fn()
                    done = True
                    break
            if not done:
                parse = getattr(_ic, "parse_catalog_images", None)
                if not callable(parse):
                    raise RuntimeError("метод обновления фото-каталога не найден")
                try:
                    parse(vehicles=True)
                except TypeError:
                    parse()
            self.q.put(("catalog_done",))
        except Exception as exc:
            self.q.put(("error", str(exc)))

    def _worker(self, key, servers):
        categories = self.storage.bk.MARKET_CATEGORIES
        try:
            for server in servers:
                for category, label, _stats in categories:
                    self.q.put(("note", f"{server} · {label}: запрос…"))
                    rows = self.storage.market_fetch(
                        key, server, category,
                        note=lambda text, s=server: self.q.put(("note", f"{s} · {text}")))
                    self.storage.market_save(server, category, rows)
                    self.q.put(("saved", f"{server} · {label}"))
            self.q.put(("done",))
        except Exception as exc:
            self.q.put(("error", str(exc)))

    def _poll(self):
        thumbs = []
        try:
            while True:
                msg = self.q.get(block=False)
                if msg[0] == "note":
                    self.status.setText(msg[1])
                elif msg[0] == "saved":
                    self.status.setText(f"{msg[1]}: сохранено в базе.")
                elif msg[0] == "done":
                    self._set_busy(False)
                    self.load()
                elif msg[0] == "catalog_done":
                    self._set_busy(False)
                    self.status.setText("Фото-каталог обновлён.")
                elif msg[0] == "error":
                    self._set_busy(False)
                    self.status.setText(f"Ошибка: {msg[1]}")
                elif msg[0] == "page":
                    token, data = msg[1], msg[2]
                    if token == self._token:
                        self._apply_page(data)
                elif msg[0] == "thumb":
                    if len(thumbs) >= 24:
                        self.q.put(msg)
                        break
                    url, image = msg[1], msg[2]
                    pix = pil_to_pixmap(image)
                    if pix is not None and not pix.isNull():
                        self.thumbs[url] = pix
                        thumbs.append((url, pix))
        except queue.Empty:
            pass
        if thumbs:
            self.model.set_thumbs(thumbs)

    def load(self, *_):
        if self.busy:
            return
        if self.storage.kassa is None:
            return
        self._token += 1
        token = self._token
        server = self._server()
        filter_key = getattr(self, "_filter_key", "all")
        query = self.search.text().strip()
        clothes_gender = (getattr(self, "_clothes_gender", "all")
                          if filter_key == "clothes" else "all")
        clothes_type = (getattr(self, "_clothes_type", "all")
                        if filter_key == "clothes" else "all")
        clothes_gov = (bool(getattr(self, "_clothes_gov", False))
                       if filter_key == "clothes" else False)
        self.status.setText("Загрузка списка…")
        threading.Thread(
            target=self._load_worker,
            args=(token, server, query, filter_key,
                  clothes_gender, clothes_type, clothes_gov), daemon=True).start()

    def _load_worker(self, token, server, query, filter_key,
                     clothes_gender="all", clothes_type="all", clothes_gov=False):
        try:
            data = self.storage.market_page(
                server, query=query, filter_key=filter_key,
                sort="avg_price", desc=True,
                clothes_gender=clothes_gender, clothes_type=clothes_type,
                clothes_gov=clothes_gov)
            self.q.put(("page", token, data))
        except Exception as exc:
            self.q.put(("page", token, {"error": str(exc)}))

    def _apply_page(self, data):
        if data.get("error"):
            self.status.setText(f"Не удалось загрузить таблицу: {data['error']}")
            return
        server = self._server()
        city = self.storage.bk.MARKET_SERVER_LABEL.get(server, server)
        rows = data.get("rows") or []
        total = int(data.get("total") or len(rows))
        updated = data.get("updated") or ""
        note = f"{city} · найдено {fmt(total)} позиций"
        if updated and len(updated) >= 16:
            note += f" · обновлено {updated[8:10]}.{updated[5:7]} {updated[11:16]}"
        self._placeholder_for("items")
        for row in rows:
            cat = row.get("category") or "items"
            if cat not in self._placeholders:
                self._placeholder_for(cat)
        self.model.set_data(
            rows, data.get("purchases") or {}, self.thumbs, self._placeholders)
        self.table.sortByColumn(3, Qt.SortOrder.DescendingOrder)
        cache = self._get_image_cache()
        if cache is not None:
            for row in rows:
                url = str(row.get("image_url") or "").strip()
                if not url or url in self.thumbs or url in self._requested:
                    continue
                self._requested.add(url)
                cat = row.get("category") or "items"
                try:
                    cache.load_async(
                        url, 36, cat,
                        lambda image, u=url: self.q.put(("thumb", u, image)))
                except Exception:
                    pass
        if not rows:
            note += " · цены ещё не собраны — нажми «Обновить сервер»"
        self.status.setText(note)

    def _show_detail(self, index):
        if not index.isValid():
            return
        row = self.model.rows[index.row()]
        dialog = MarketProductDialog(self.storage, row, self, self)
        dialog.exec()

    def refresh(self):
        try:
            key = str(self.storage.get_setting("ui_theme", "majestic") or "majestic")
        except Exception:
            key = "majestic"
        self.model.set_palette(palette(key))
        self.load()
        self._auto_fetch()

    def _auto_fetch(self):
        if self.busy or self.storage.kassa is None:
            return
        try:
            if self.storage.market_is_fresh(self._server(), minutes=60):
                return
        except Exception:
            return
        self._fetch()
