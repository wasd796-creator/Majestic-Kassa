"""Страница «Справочник»: работы, готовка, крафты, законы и шаблоны RP."""
from __future__ import annotations

from datetime import datetime, timedelta

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QButtonGroup, QCheckBox, QComboBox, QFrame, QGridLayout,
    QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMenu, QPushButton, QScrollArea, QSizePolicy, QSplitter, QTabWidget, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

import wiki_helper as wh

from ...core.theme import palette
from .cooking_tab import CookingTab
from .craft_tab import CraftTab


def fmt_int(value):
    return f"{int(round(float(value or 0))):,}".replace(",", " ")


def _num(value):
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def fmt_countdown(seconds):
    seconds = max(0, int(seconds))
    hours, rest = divmod(seconds, 3600)
    minutes, sec = divmod(rest, 60)
    if hours:
        return f"{hours:02d}:{minutes:02d}:{sec:02d}"
    return f"{minutes:02d}:{sec:02d}"


class WikiPage(QWidget):
    def __init__(self, storage, parent=None):
        super().__init__(parent)
        self.storage = storage
        self.seed = wh.load_seed() or {}
        self.jobs = wh.jobs_data(self.seed)
        self._rank_cache = {}
        self._job_avg_base = {}
        self._top_level_by_name = {}
        self._compute_job_stats()
        self._shown = []
        self._current = None
        self._buffs = set()
        self._timers = {}
        self._law_code = "ДК"
        self._build()
        self._fill_list()
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(12)
        head = QVBoxLayout()
        head.setSpacing(2)
        title = QLabel("Справочник")
        title.setObjectName("pageTitle")
        subtitle = QLabel("Профессии, готовка, крафты, законы и шаблоны RP")
        subtitle.setObjectName("pageSubtitle")
        head.addWidget(title)
        head.addWidget(subtitle)
        root.addLayout(head)

        self.tabs = QTabWidget()
        self.tabs.tabBar().hide()  # навигация идёт через боковое меню
        root.addWidget(self.tabs, 1)
        self.tabs.addTab(self._build_jobs_tab(), "Работы")
        self.tabs.addTab(self._build_recipes_tab(), "Готовка")
        self.tabs.addTab(self._build_crafts_tab(), "Крафты")
        self.tabs.addTab(self._build_laws_tab(), "Законы и RP")
        self.tabs.currentChanged.connect(self._on_tab_changed)

    def _on_tab_changed(self, index):
        if index == 1 and hasattr(self, "cooking_tab"):
            self.cooking_tab.activate()
        elif index == 2 and hasattr(self, "craft_tab"):
            self.craft_tab.activate()

    # --- работы ---
    def _build_jobs_tab(self):
        jobs_page = QWidget()
        jobs_lay = QVBoxLayout(jobs_page)
        jobs_lay.setContentsMargins(0, 10, 0, 0)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        jobs_lay.addWidget(splitter, 1)

        left = QWidget()
        left_lay = QVBoxLayout(left)
        left_lay.setContentsMargins(0, 0, 8, 0)
        left_lay.setSpacing(8)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Поиск профессии…")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(self._fill_list)
        left_lay.addWidget(self.search_edit)
        self.kind_filter = QComboBox()
        self.kind_filter.addItem("Все профессии", "all")
        self.kind_filter.addItem("Легальные", "legal")
        self.kind_filter.addItem("Нелегальные", "illegal")
        self.kind_filter.currentIndexChanged.connect(self._fill_list)
        left_lay.addWidget(self.kind_filter)
        self.top_only = QCheckBox("Только лучшие по уровням")
        self.top_only.toggled.connect(self._fill_list)
        left_lay.addWidget(self.top_only)
        self.rank_filter = QComboBox()
        self.rank_filter.addItem("Все ранги (среднее)", 0)
        for rank in range(1, 11):
            self.rank_filter.addItem(f"Мой ранг: {rank}", rank)
        self.rank_filter.currentIndexChanged.connect(self._fill_list)
        left_lay.addWidget(self.rank_filter)
        self.buffs_btn = QPushButton("Бафы: выкл")
        self.buffs_btn.setToolTip("Бафы выбранной профессии: влияют на доход")
        self.buffs_menu = QMenu(self.buffs_btn)
        self.buffs_btn.setMenu(self.buffs_menu)
        left_lay.addWidget(self.buffs_btn)
        self.list_widget = QListWidget()
        self.list_widget.setSpacing(4)
        self.list_widget.setAlternatingRowColors(False)
        self.list_widget.setStyleSheet(
            "QListWidget{border:none;background:transparent;padding:0;}"
            "QListWidget::item{border:none;border-bottom:none;border-radius:10px;"
            "padding:10px 12px;margin:0;background:transparent;}"
            "QListWidget::item:hover{background:rgba(255,255,255,0.05);}"
            "QListWidget::item:selected{background:rgba(225,29,72,0.22);color:#F4F4F5;}")
        self.list_widget.currentRowChanged.connect(self._select_job)
        left_lay.addWidget(self.list_widget, 1)
        splitter.addWidget(left)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.detail = QWidget()
        self.detail_lay = QVBoxLayout(self.detail)
        self.detail_lay.setContentsMargins(8, 0, 8, 0)
        self.detail_lay.setSpacing(10)
        self.scroll.setWidget(self.detail)
        splitter.addWidget(self.scroll)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 2)
        splitter.setSizes([300, 700])
        self._show_empty()
        return jobs_page

    def _show_empty(self):
        placeholder = QLabel("Выберите профессию слева, чтобы открыть досье.")
        placeholder.setObjectName("muted")
        self.detail_lay.addWidget(placeholder)
        self.detail_lay.addStretch(1)

    def _clear_detail(self):
        while self.detail_lay.count():
            item = self.detail_lay.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
            elif item.layout() is not None:
                self._clear_layout(item.layout())

    @staticmethod
    def _clear_layout(layout):
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
            elif item.layout() is not None:
                WikiPage._clear_layout(item.layout())
        layout.deleteLater()

    def _base_ranks(self, job):
        key = id(job)
        if key not in self._rank_cache:
            try:
                rows = wh.build_job_ranks_table(job, False, False) or []
            except Exception:
                rows = []
            self._rank_cache[key] = list(rows)
        return self._rank_cache[key]

    def _hourly_base(self, row):
        value = _num(row.get("salary_buffed"))
        return value if value > 0 else _num(row.get("salary_base"))

    def _compute_job_stats(self):
        best_by_level = {}
        for job in self.jobs:
            rows = self._base_ranks(job)
            hours = [self._hourly_base(row) for row in rows]
            if hours:
                avg = sum(hours) / len(hours)
                top = max(hours)
            else:
                avg = top = 0.0
            name = str(job.get("name") or "")
            self._job_avg_base[name] = avg
            try:
                level = int(job.get("level") or 1)
            except (TypeError, ValueError):
                level = 1
            prev = best_by_level.get(level)
            if prev is None or top > prev[1]:
                best_by_level[level] = (name, top)
        self._top_level_by_name = {
            name: level for level, (name, _top) in best_by_level.items() if name}

    def _is_top_job(self, job):
        return str(job.get("name") or "") in self._top_level_by_name

    def _matches(self, job, query, kind):
        if kind == "legal" and not job.get("is_legal"):
            return False
        if kind == "illegal" and job.get("is_legal"):
            return False
        if not query:
            return True
        q = query.casefold().replace("ё", "е")
        hay = " ".join(str(job.get(k) or "") for k in
                       ("name", "description", "licenses", "require", "cooldown"))
        return q in hay.casefold().replace("ё", "е")

    def _job_buff_entries(self, job):
        """Доходные бафы профессии: (ключ, подпись, прибавка к множителю)."""
        prem_pct = int(_num(job.get("premium_pct")) or 25)
        entries = [
            ("premium", f"Premium (+{prem_pct}%)", prem_pct / 100.0),
            ("quest", "Мировой квест (×2)", 1.0),
        ]
        group = int(_num(job.get("group_pct")))
        if group > 0:
            entries.append(("group", f"Работа в группе (+{group}%)", group / 100.0))
        time_pct = int(_num(job.get("time_pct")))
        if time_pct > 0:
            entries.append(("time", f"Рабочие часы (+{time_pct}%)", time_pct / 100.0))
        equip = int(_num(job.get("add_eq")))
        if equip > 0:
            entries.append(("equip", f"Доп. экипировка (+{equip}%)", equip / 100.0))
        for item in job.get("extra") or []:
            if not item.get("salary"):
                continue
            text = str(item.get("text") or "").casefold()
            if "шанс" in text:
                continue
            title = str(item.get("title") or "").strip()
            if not title:
                continue
            lo = _num(item.get("from"))
            hi = _num(item.get("to"))
            if lo == 0 and hi == 0:
                continue
            pct = (lo + hi) / 2.0 if hi else lo
            pct_text = f"{int(lo)}–{int(hi)}%" if hi else f"{int(lo)}%"
            key = "extra:" + title.casefold().replace("ё", "е")
            entries.append((key, f"{title} (+{pct_text})", pct / 100.0))
        return entries

    def _job_multiplier(self, job):
        mult = 1.0
        for key, _label, delta in self._job_buff_entries(job):
            if key in self._buffs:
                mult *= 1.0 + delta
        return mult

    def _job_hourly(self, job, rank):
        rows = self._base_ranks(job)
        if not rows:
            return 0.0
        if rank:
            row = next((r for r in rows if int(r.get("rank") or 0) == rank), None)
            if row is None:
                lower = [r for r in rows if int(r.get("rank") or 0) <= rank]
                row = lower[-1] if lower else rows[0]
            value = self._hourly_base(row)
        else:
            value = self._job_avg_base.get(str(job.get("name") or ""), 0.0)
        return value * self._job_multiplier(job)

    def _set_buff(self, key, checked):
        if checked:
            self._buffs.add(key)
        else:
            self._buffs.discard(key)
        self._update_buffs_button()
        QTimer.singleShot(0, self._fill_list)

    def _update_buffs_button(self):
        self.buffs_btn.setText(
            f"Бафы: {len(self._buffs)}" if self._buffs else "Бафы: выкл")

    def _rebuild_buffs_menu(self, job):
        self.buffs_menu.clear()
        entries = self._job_buff_entries(job) if job else []
        if not entries:
            act = self.buffs_menu.addAction("Выберите профессию")
            act.setEnabled(False)
        for key, label, _delta in entries:
            act = self.buffs_menu.addAction(label)
            act.setCheckable(True)
            act.setChecked(key in self._buffs)
            act.toggled.connect(lambda checked, k=key: self._set_buff(k, checked))
        self._update_buffs_button()

    def _fill_list(self, *_):
        query = self.search_edit.text().strip()
        kind = self.kind_filter.currentData()
        rank = int(self.rank_filter.currentData() or 0)
        current_name = self._current.get("name") if self._current else None
        self._shown = [j for j in self.jobs if self._matches(j, query, kind)]
        if self.top_only.isChecked():
            self._shown = [j for j in self._shown if self._is_top_job(j)]

        def sort_key(job):
            name = str(job.get("name") or "")
            try:
                level = int(job.get("level") or 1)
            except (TypeError, ValueError):
                level = 1
            return (level, 0 if self._is_top_job(job) else 1, name.casefold())

        self._shown.sort(key=sort_key)
        pal = palette(str(self.storage.get_setting("ui_theme", "majestic") or "majestic"))
        self.list_widget.setStyleSheet(
            "QListWidget{border:none;background:transparent;padding:0;outline:0;}"
            "QListWidget::item{border:none;border-radius:10px;padding:10px 12px;"
            f"margin:0;background:transparent;color:{pal['text']};}}"
            f"QListWidget::item:hover{{background:{pal['hover']};}}"
            f"QListWidget::item:selected{{background:{pal['select']};"
            f"color:{pal['on_select']};}}")
        self.list_widget.blockSignals(True)
        self.list_widget.clear()
        select_row = 0 if self._shown else -1
        for i, job in enumerate(self._shown):
            name = str(job.get("name") or "—")
            level = job.get("level") or 1
            avg = self._job_hourly(job, rank)
            is_top = self._is_top_job(job)
            text = f"{'★  ' if is_top else ''}{name}  ·  {level} ур."
            if avg > 0:
                suffix = f" ({rank} ур.)" if rank else ""
                text += f"  ·  ≈ {fmt_int(avg)} $/ч{suffix}"
            item = QListWidgetItem(text)
            item.setSizeHint(QSize(0, 38))
            tip = str(job.get("description") or "")
            if is_top:
                tip = f"★ Лучшая работа на {level} уровне\n{tip}".strip()
                font = item.font()
                font.setBold(True)
                item.setFont(font)
                item.setForeground(QColor(pal["amber"]))
            item.setToolTip(tip)
            self.list_widget.addItem(item)
            if current_name and job.get("name") == current_name:
                select_row = i
        self.list_widget.blockSignals(False)
        if self._shown:
            self.list_widget.setCurrentRow(select_row)
            self._select_job(select_row)
        else:
            self._current = None
            self._clear_detail()
            lbl = QLabel("По фильтру ничего не найдено")
            lbl.setObjectName("muted")
            self.detail_lay.addWidget(lbl)
            self.detail_lay.addStretch(1)

    def _select_job(self, row):
        if row < 0 or row >= len(self._shown):
            return
        self._current = self._shown[row]
        self._render_dossier()

    def _render_dossier(self):
        job = self._current
        if not job:
            return
        self._clear_detail()

        title = QLabel(str(job.get("name") or "Профессия"))
        title.setObjectName("pageTitle")
        self.detail_lay.addWidget(title)

        badges = QHBoxLayout()
        badges.setSpacing(6)
        legal = "Легальная" if job.get("is_legal") else "Нелегальная"
        prem_pct = int(_num(job.get("premium_pct")) or 25)
        for text in (
            f"Уровень: {job.get('level') or 1}",
            legal,
            f"Откат: {job.get('cooldown') or '—'}",
            f"Premium: +{prem_pct}%",
        ):
            badge = QLabel(text)
            badge.setObjectName("placeholderBadge")
            badges.addWidget(badge)
        name = str(job.get("name") or "")
        top_level = self._top_level_by_name.get(name)
        if top_level is not None:
            top_badge = QLabel(f"★ Лучшая работа на {top_level} уровне")
            top_badge.setObjectName("topBadge")
            badges.addWidget(top_badge)
        badges.addStretch(1)
        self.detail_lay.addLayout(badges)

        meta = QLabel(f"Требования: {job.get('require') or '—'}  ·  "
                      f"Лицензии: {job.get('licenses') or '—'}")
        meta.setObjectName("muted")
        meta.setWordWrap(True)
        self.detail_lay.addWidget(meta)

        desc = QLabel(str(job.get("description") or "Описание отсутствует."))
        desc.setWordWrap(True)
        self.detail_lay.addWidget(desc)
        self._rebuild_buffs_menu(job)

        timer_card = QFrame()
        timer_card.setObjectName("card")
        timer_card.setFixedHeight(46)
        timer_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        timer_lay = QHBoxLayout(timer_card)
        timer_lay.setContentsMargins(14, 6, 10, 6)
        timer_lay.setSpacing(10)
        self.timer_label = QLabel("")
        self.timer_label.setStyleSheet(
            "font-size:14px;font-weight:600;background:transparent;border:none;")
        timer_lay.addWidget(self.timer_label)
        timer_lay.addStretch(1)
        minutes = int(job.get("cooldown_min") or 0)
        self.timer_btn = QPushButton(f"Запустить таймер ({minutes} мин)")
        self.timer_btn.setFixedHeight(30)
        self.timer_btn.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self.timer_btn.setEnabled(minutes > 0)
        if minutes <= 0:
            self.timer_btn.setToolTip("У этой работы нет отката")
        self.timer_btn.clicked.connect(self._start_timer)
        timer_lay.addWidget(self.timer_btn)
        self.detail_lay.addWidget(timer_card)
        self._update_timer_label()

        avg_card = QFrame()
        avg_card.setObjectName("card")
        avg_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        avg_grid = QGridLayout(avg_card)
        avg_grid.setContentsMargins(14, 10, 14, 10)
        avg_grid.setHorizontalSpacing(14)
        avg_grid.setVerticalSpacing(2)
        avg_title = QLabel("СРЕДНИЙ ЗАРАБОТОК ПО ПРОФЕССИИ (в среднем по рангам)")
        avg_title.setObjectName("kpiLabel")
        avg_grid.addWidget(avg_title, 0, 0, 1, 4)
        base_avg = self._job_avg_base.get(str(job.get("name") or ""), 0.0)
        prem_factor = 1.0 + prem_pct / 100.0
        avg_variants = (
            ("Без бафов", base_avg),
            (f"Premium (+{prem_pct}%)", base_avg * prem_factor),
            ("Мировой квест (×2.0)", base_avg * 2.0),
            ("Premium + квест", base_avg * prem_factor * 2.0),
        )
        self._avg_value_labels = []
        for col, (caption_text, value) in enumerate(avg_variants):
            cap = QLabel(caption_text)
            cap.setObjectName("muted")
            cap.setStyleSheet("font-size:10px;background:transparent;border:none;")
            val = QLabel(f"{fmt_int(value)} $/ч")
            val.setStyleSheet(
                "font-size:14px;font-weight:600;background:transparent;border:none;")
            avg_grid.addWidget(cap, 1, col)
            avg_grid.addWidget(val, 2, col)
            avg_grid.setColumnStretch(col, 1)
            self._avg_value_labels.append(val)
        self.buffed_label = QLabel("")
        self.buffed_label.setStyleSheet(
            "font-size:12px;font-weight:600;background:transparent;border:none;")
        avg_grid.addWidget(self.buffed_label, 3, 0, 1, 4)
        self.detail_lay.addWidget(avg_card)

        ranks_cap = QLabel(
            "Доход по рангам, $/ч (ставка без бафов, Premium и Мировой квест — отдельно)")
        ranks_cap.setObjectName("muted")
        self.detail_lay.addWidget(ranks_cap)

        self.ranks_table = QTableWidget(0, 8)
        self.ranks_table.setHorizontalHeaderLabels(
            ["Ранг", "Опыт", "Время", "За точку",
             "Без бафов", "Premium", "Квест", "Premium + квест"])
        self.ranks_table.verticalHeader().setVisible(False)
        self.ranks_table.verticalHeader().setDefaultSectionSize(30)
        header = self.ranks_table.horizontalHeader()
        header.setDefaultAlignment(
            Qt.AlignmentFlag.AlignCenter | Qt.AlignmentFlag.AlignVCenter)
        header.setMinimumSectionSize(52)
        header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        for col, tip in enumerate((
            "Ранг профессии",
            "Нужно опыта для перехода на следующий ранг",
            "Время прокачки до следующего ранга",
            "Разовая выплата за точку, $",
            "Заработок в час без бафов",
            f"Заработок в час с Premium (+{prem_pct}%)",
            "Заработок в час с Мировым квестом (×2)",
            "Заработок в час с Premium и Мировым квестом",
        )):
            item = self.ranks_table.horizontalHeaderItem(col)
            if item is not None:
                item.setToolTip(tip)
        self.ranks_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.ranks_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.ranks_table.setAlternatingRowColors(True)
        self.ranks_table.setShowGrid(False)
        self.ranks_table.setWordWrap(False)
        self.ranks_table.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.ranks_table.verticalHeader().setDefaultAlignment(
            Qt.AlignmentFlag.AlignCenter)
        self.ranks_table.setMinimumHeight(360)
        self.detail_lay.addWidget(self.ranks_table, 1)
        self._render_ranks()

    def _render_ranks(self, *_):
        job = self._current
        if not job or not hasattr(self, "ranks_table"):
            return
        premium = "premium" in self._buffs
        quest = "quest" in self._buffs
        prem_factor = 1.0 + (int(_num(job.get("premium_pct")) or 25)) / 100.0
        selected = (2 if quest else 0) + (1 if premium else 0)
        pal = palette(str(self.storage.get_setting("ui_theme", "majestic") or "majestic"))
        for i, lbl in enumerate(getattr(self, "_avg_value_labels", [])):
            lbl.setStyleSheet(
                "font-size:14px;font-weight:600;background:transparent;border:none;"
                + (f"color:{pal['accent']};" if i == selected else ""))
        rank = int(self.rank_filter.currentData() or 0)
        hourly = self._job_hourly(job, rank)
        where = f"на {rank} ранге" if rank else "в среднем по рангам"
        self.buffed_label.setText(
            f"С выбранными бафами ({where}): {fmt_int(hourly)} $/ч")
        rows = self._base_ranks(job)
        self.ranks_table.setRowCount(len(rows))
        for i, row in enumerate(rows):
            rank = int(row.get("rank") or i + 1)
            rank_text = f"{rank} ур."
            exp_text = row.get("exp_text")
            if not exp_text:
                exp_text = ("Старт" if rank == 1 and int(row.get("exp_needed") or 0) == 0
                            else f"{fmt_int(row.get('exp_needed'))} EXP")
            time_text = row.get("upgrade_time") or row.get("hours_to_reach") or "—"
            base_hour = self._hourly_base(row)
            base_payout = row.get("payout_text")
            if not base_payout or base_payout == "—":
                base_payout = f"{fmt_int(row.get('salary_base'))} $"
            variants = (
                base_hour,
                base_hour * prem_factor,
                base_hour * 2.0,
                base_hour * prem_factor * 2.0,
            )
            values = [rank_text, exp_text, time_text, base_payout]
            values += [fmt_int(value) for value in variants]
            for col, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                item.setTextAlignment(
                    Qt.AlignmentFlag.AlignCenter | Qt.AlignmentFlag.AlignVCenter)
                if col >= 4:
                    prefix = ("Без бафов", "Premium", "Мировой квест", "Premium + квест")[col - 4]
                    item.setToolTip(f"{prefix}: {fmt_int(variants[col - 4])} $/ч")
                    if col - 4 == selected:
                        font = item.font()
                        font.setBold(True)
                        item.setFont(font)
                        item.setForeground(QColor(pal["accent"]))
                if col == 0 and row.get("name"):
                    item.setToolTip(str(row["name"]))
                self.ranks_table.setItem(i, col, item)
        self.ranks_table.resizeRowsToContents()

    # --- готовка ---
    def _build_recipes_tab(self):
        self.cooking_tab = CookingTab(self.storage, self.seed, self)
        return self.cooking_tab

    # --- крафты (карточки с шансами и фото рынка) ---
    def _build_crafts_tab(self):
        self.craft_tab = CraftTab(self.storage, self.seed, self)
        return self.craft_tab

    # --- законы и RP ---
    def _build_laws_tab(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 10, 0, 0)
        lay.setSpacing(8)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.law_search = QLineEdit()
        self.law_search.setPlaceholderText("Поиск по статьям, штрафам и шаблонам RP…")
        self.law_search.setClearButtonEnabled(True)
        row.addWidget(self.law_search, 1)
        self.law_group = QButtonGroup(self)
        self.law_group.setExclusive(True)
        self.law_buttons = {}
        for code, title in (("ДК", "ДК · Дорожный"), ("УК", "УК · Уголовный"),
                            ("АК", "АК · Административный")):
            btn = QPushButton(title)
            btn.setObjectName("segButton")
            btn.setCheckable(True)
            btn.setChecked(code == self._law_code)
            btn.clicked.connect(lambda _=False, c=code: self._set_law_code(c))
            self.law_group.addButton(btn)
            self.law_buttons[code] = btn
            row.addWidget(btn)
        lay.addLayout(row)

        splitter = QSplitter(Qt.Orientation.Vertical)
        lay.addWidget(splitter, 1)
        self.laws_table = self._make_guide_table(
            ["Кодекс", "Статья", "Нарушение", "Наказание", "Детали"],
            column_widths={0: 70, 1: 80, 2: 260, 3: 220}, stretch_col=4)
        self.laws_table.verticalHeader().setDefaultSectionSize(34)
        splitter.addWidget(self.laws_table)

        rp_host = QWidget()
        rp_lay = QVBoxLayout(rp_host)
        rp_lay.setContentsMargins(0, 0, 0, 0)
        rp_lay.setSpacing(6)
        rp_cap = QLabel("ШАБЛОНЫ RP")
        rp_cap.setObjectName("kpiLabel")
        rp_lay.addWidget(rp_cap)
        self.rp_list = QListWidget()
        rp_lay.addWidget(self.rp_list, 1)
        copy_btn = QPushButton("Копировать шаблон в буфер")
        copy_btn.clicked.connect(self._copy_rp)
        rp_lay.addWidget(copy_btn)
        splitter.addWidget(rp_host)
        splitter.setSizes([360, 220])

        self.law_search.textChanged.connect(self._filter_laws_rp)
        self._fill_laws("")
        self._fill_rp("")
        return page

    def _filter_laws_rp(self, text):
        self._fill_laws(text)
        self._fill_rp(text)

    def _set_law_code(self, code):
        self._law_code = code
        for c, btn in self.law_buttons.items():
            btn.setChecked(c == code)
        self._fill_laws(self.law_search.text())

    def _fill_laws(self, query):
        q = (query or "").strip().casefold().replace("ё", "е")
        rows = []
        for row in wh.LAWS:
            if str(row.get("code") or "") != self._law_code:
                continue
            hay = " ".join(str(row.get(k) or "")
                           for k in ("code", "article", "title", "penalty", "detail"))
            if q and q not in hay.casefold().replace("ё", "е"):
                continue
            rows.append(row)
        self.laws_table.setRowCount(len(rows))
        for i, row in enumerate(rows):
            values = [row.get("code") or "", row.get("article") or "",
                      row.get("title") or "", row.get("penalty") or "",
                      row.get("detail") or ""]
            for col, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                if col == 3:
                    pal = palette(str(self.storage.get_setting("ui_theme", "majestic") or "majestic"))
                    item.setForeground(QColor(pal["red"]))
                self.laws_table.setItem(i, col, item)
        self.laws_table.resizeRowsToContents()

    def _fill_rp(self, query):
        q = (query or "").strip().casefold().replace("ё", "е")
        self.rp_list.clear()
        for row in wh.RP_TEMPLATES:
            text = row.get("text") or ""
            title = row.get("title") or ""
            if q and q not in f"{title} {text}".casefold().replace("ё", "е"):
                continue
            item = QListWidgetItem(f"{title}\n{text}")
            item.setData(Qt.ItemDataRole.UserRole, text)
            self.rp_list.addItem(item)

    def _copy_rp(self):
        item = self.rp_list.currentItem()
        if item is not None:
            QApplication.clipboard().setText(str(item.data(Qt.ItemDataRole.UserRole) or ""))

    # --- таблицы ---
    @staticmethod
    def _make_guide_table(headers, column_widths=None, stretch_col=None):
        table = QTableWidget(0, len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.verticalHeader().setVisible(False)
        table.verticalHeader().setDefaultSectionSize(32)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        table.setAlternatingRowColors(True)
        table.setShowGrid(False)
        table.setWordWrap(False)
        table.setTextElideMode(Qt.TextElideMode.ElideRight)
        header = table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        header.setStretchLastSection(False)
        widths = column_widths or {}
        if stretch_col is None:
            stretch_col = len(headers) - 1
        for col in range(len(headers)):
            if col == stretch_col:
                header.setSectionResizeMode(col, QHeaderView.ResizeMode.Stretch)
            else:
                header.resizeSection(col, widths.get(col, 130))
        return table

    # --- таймер отката ---
    def _start_timer(self):
        job = self._current
        if not job:
            return
        minutes = int(job.get("cooldown_min") or 0)
        if minutes <= 0:
            return
        self._timers[str(job.get("name"))] = datetime.now() + timedelta(minutes=minutes)
        self._update_timer_label()

    def _tick(self):
        now = datetime.now()
        for name in list(self._timers):
            if self._timers[name] <= now:
                self._timers.pop(name, None)
        self._update_timer_label()

    def _update_timer_label(self):
        if not hasattr(self, "timer_label") or not self._current:
            return
        name = str(self._current.get("name"))
        end = self._timers.get(name)
        if end is None:
            minutes = int(self._current.get("cooldown_min") or 0)
            self.timer_label.setText(
                f"Откат: {minutes} мин" if minutes > 0 else "Откат не требуется")
        else:
            left = (end - datetime.now()).total_seconds()
            self.timer_label.setText(f"Доступно через {fmt_countdown(left)}")

    def open_tab(self, index):
        if hasattr(self, "tabs") and 0 <= int(index) < self.tabs.count():
            self.tabs.setCurrentIndex(int(index))

    def refresh(self):
        index = self.tabs.currentIndex()
        if index == 0:
            self._fill_list()
        elif index == 1 and hasattr(self, "cooking_tab"):
            self.cooking_tab.refresh()
        elif index == 2 and hasattr(self, "craft_tab"):
            self.craft_tab.refresh()
