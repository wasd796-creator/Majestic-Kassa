"""Главное окно PySide6: сворачиваемый сайдбар с аккордеонами и QStackedWidget."""
from __future__ import annotations

import sys
import threading
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QAction, QGuiApplication, QIcon, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QComboBox, QFrame, QHBoxLayout, QLabel,
    QMainWindow, QMenu, QPushButton, QScrollArea, QSizePolicy, QStackedWidget,
    QSystemTrayIcon, QVBoxLayout, QWidget,
)

from ..core.storage import Storage
from ..core.theme import stylesheet
from .frameless import (
    HTCAPTION, WM_NCHITTEST, WM_NCLBUTTONDBLCLK, is_caption_hit, message_id,
    native_resize_hit, start_system_move,
)
from .hotkeys import HotkeyFilter
from .icons import icon
from .overlay import OverlayWindow
from .rounded import install_rounded_tables
from .tutorial import TutorialOverlay
from .pages.appearance_page import AppearancePage
from .pages.assets_page import AssetsPage
from .pages.bp_page import BpPage
from .pages.calc_page import CalcPage
from .pages.fletcher_page import FletcherPage
from .pages.help_page import HelpPage
from .pages.history_page import HistoryPage
from .pages.kassa_page import KassaPage
from .pages.market_page import MarketPage
from .pages.online_page import OnlinePage
from .pages.settings_page import SettingsPage
from .pages.stats_page import StatsPage
from .pages.tools_page import ToolsPage
from .pages.wiki_page import WikiPage

ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
SIDEBAR_EXPANDED = 244
SIDEBAR_COLLAPSED = 68
NAV_IDLE = "#9CA3AF"
NAV_ACTIVE = "#F4F4F5"

# (key, подпись, иконка, целевая страница, вкладка страницы или None)
SECTIONS = [
    ("Финансы", [
        ("kassa", "Обзор", "overview", "kassa", None),
        ("history", "Операции", "history", "history", None),
        ("stats", "Аналитика", "chart", "stats", None),
        ("online", "Мониторинг", "pulse", "online", None),
        ("assets", "Имущество", "briefcase", "assets", None),
        ("market", "Маркетплейс", "bag", "market", None),
    ]),
    ("Инструменты", [
        ("calc", "Калькулятор", "calc", "calc", None),
        ("timers", "Таймеры", "stopwatch", "timers", None),
    ]),
    ("База знаний", [
        ("wiki_jobs", "Таблица работ", "profile", "guide", 0),
        ("wiki_cook", "Таблица готовки", "cooking", "guide", 1),
        ("wiki_craft", "Таблица крафтов", "wrench", "guide", 2),
        ("wiki_laws", "Законы и RP", "scales", "guide", 3),
        ("flet_minmax", "MIN & MAX цен", "minmax", "fletcher", 0),
        ("flet_robbery", "Таблица ограблений", "mask", "fletcher", 1),
        ("flet_weapons", "Таблица оружия", "crosshair", "fletcher", 2),
        ("flet_skills", "Таблица навыков", "lightning", "fletcher", 3),
    ]),
    ("Система", [
        ("appearance", "Оформление", "palette", "appearance", None),
        ("settings", "Настройки", "gear", "settings", None),
        ("help", "Помощь", "help", "help", None),
    ]),
]


def _app_icon():
    """Иконка программы из icon.ico/icon.png, иначе запасная векторная."""
    result = QIcon()
    for name in ("icon.ico", "icon.png"):
        path = ROOT / name
        if path.exists():
            result.addFile(str(path))
    return result if not result.isNull() else icon("wallet", 24, "#E11D48")


def _rounded_logo(size=44, radius=10):
    """icon.png из корня, обрезанный по центру в квадрат со скруглением."""
    path = ROOT / "icon.png"
    if not path.exists():
        return icon("wallet", size, "#E11D48").pixmap(size, size)
    src = QPixmap(str(path))
    if src.isNull():
        return icon("wallet", size, "#E11D48").pixmap(size, size)
    src = src.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                     Qt.TransformationMode.SmoothTransformation)
    x = max(0, (src.width() - size) // 2)
    y = max(0, (src.height() - size) // 2)
    src = src.copy(x, y, size, size)
    out = QPixmap(size, size)
    out.fill(Qt.GlobalColor.transparent)
    painter = QPainter(out)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    clip = QPainterPath()
    clip.addRoundedRect(0, 0, size, size, radius, radius)
    painter.setClipPath(clip)
    painter.drawPixmap(0, 0, src)
    painter.end()
    return out


class _TitleBar(QFrame):
    """Свой заголовок главного окна, слитый с фоном приложения."""

    def __init__(self, window, title):
        super().__init__(window)
        self._win = window
        self.setObjectName("titleBar")
        self.setFixedHeight(36)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 0, 8, 0)
        lay.setSpacing(4)
        self.title_label = QLabel(title)
        self.title_label.setObjectName("titleBarTitle")
        lay.addWidget(self.title_label)
        lay.addStretch(1)
        self.min_btn = self._button("—", "Свернуть")
        self.min_btn.clicked.connect(window.showMinimized)
        self.max_btn = self._button("□", "Развернуть")
        self.max_btn.clicked.connect(window.toggle_maximize)
        self.close_btn = self._button("✕", "Закрыть", "winClose")
        self.close_btn.clicked.connect(window.close)
        for btn in (self.min_btn, self.max_btn, self.close_btn):
            lay.addWidget(btn)

    def _button(self, text, tooltip, name="winButton"):
        btn = QPushButton(text)
        btn.setObjectName(name)
        btn.setFixedSize(30, 24)
        btn.setToolTip(tooltip)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        return btn

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and not self._win.is_maximized():
            start_system_move(self)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._win.toggle_maximize()
            return
        super().mouseDoubleClickEvent(event)


class MainWindow(QMainWindow):
    def __init__(self, storage: Storage, parent=None, on_progress=None):
        super().__init__(parent)
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        self.storage = storage
        self._on_progress = on_progress
        self.collapsed = False
        self._maximized = False
        self._restore_geo = None
        self.open_sections = {"Финансы", "Инструменты", "База знаний"}
        self.nav_buttons = {}
        self.nav_targets = {}
        self.pages = {}
        self.section_headers = {}
        self.section_bodies = {}
        self._online_active = False
        self._quitting = False
        self._nav_key = None
        self._tutorial_auto = False

        self.setWindowTitle(f"Majestic Helper — {storage.profile}")
        self.setWindowIcon(_app_icon())
        self.setMinimumSize(1024, 680)
        self.resize(1280, 820)
        self._center_on_screen()
        self._rounded_tables = install_rounded_tables(self)
        self._build()
        self._build_tray()
        self.overlay = OverlayWindow(storage)
        self.overlay.apply_settings()
        self._setup_callbacks()
        self._setup_hotkeys()
        self._tutorial = TutorialOverlay(
            self, self._tutorial_target, self._tutorial_settle)
        self._tutorial.finished.connect(self._finish_tutorial)
        self._navigate("kassa")
        self._start_online_monitor()
        self._start_image_warmup()

    def _start_image_warmup(self):
        threading.Thread(target=self._warm_images, name="img-warmup",
                         daemon=True).start()

    def _warm_images(self):
        """Фоновая догрузка фото в дисковый кэш, чтобы разделы открывались сразу."""
        try:
            import image_cache as ic
            kassa = getattr(self.storage, "kassa", None)
            if kassa is None:
                return
            cache = ic.ImageCache(self.storage.root / "cache" / "images", workers=2)
            urls = set()
            try:
                server = str(self.storage.config_get("default_server_id", "RU1") or "RU1")
            except Exception:
                server = "RU1"
            conn = None
            try:
                conn = kassa._connect_external()
                for row in conn.execute(
                        "SELECT DISTINCT image_url FROM market_prices "
                        "WHERE server_id=? AND image_url<>'' LIMIT 3000", (server,)):
                    urls.add(str(row["image_url"]).strip())
            except Exception:
                pass
            finally:
                if conn is not None:
                    conn.close()
            try:
                seed = self.storage.load_seed("wiki_data_seed") or {}
                for url in (seed.get("item_images") or {}).values():
                    if url:
                        urls.add(str(url).strip())
            except Exception:
                pass
            for url in urls:
                if url and "fletcher-wiki.ru" not in url.lower():
                    cache.load_async(url, 96, "items", None)
        except Exception:
            pass

    def _center_on_screen(self):
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        geo = screen.availableGeometry()
        self.move(geo.center().x() - self.width() // 2,
                  geo.center().y() - self.height() // 2)

    # --- построение ---
    def _build(self):
        central = QWidget()
        central.setObjectName("root")
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        root.addWidget(self._build_sidebar())

        content = QWidget()
        content_lay = QVBoxLayout(content)
        content_lay.setContentsMargins(0, 0, 0, 0)
        content_lay.setSpacing(0)
        self.titlebar = _TitleBar(self, self.windowTitle())
        content_lay.addWidget(self.titlebar)
        self.stack = QStackedWidget()
        self._build_pages()
        content_lay.addWidget(self.stack, 1)
        root.addWidget(content, 1)
        self.setCentralWidget(central)

    def _build_sidebar(self):
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(SIDEBAR_EXPANDED)
        self.sidebar = sidebar
        lay = QVBoxLayout(sidebar)
        lay.setContentsMargins(12, 14, 10, 12)
        lay.setSpacing(8)

        # Шапка: иконка + Majestic / HELPER.
        top = QHBoxLayout()
        top.setSpacing(8)
        self.logo_label = QLabel()
        self.logo_label.setFixedSize(44, 44)
        self.logo_label.setPixmap(_rounded_logo(44, 10))
        top.addWidget(self.logo_label)
        brand = QVBoxLayout()
        brand.setSpacing(0)
        self.title_label = QLabel("Majestic")
        self.title_label.setObjectName("brandTitle")
        self.brand_sub = QLabel("HELPER")
        self.brand_sub.setObjectName("brandSub")
        brand.addWidget(self.title_label)
        brand.addWidget(self.brand_sub)
        top.addLayout(brand)
        top.addStretch(1)
        self.collapse_btn = QPushButton()
        self.collapse_btn.setObjectName("iconButton")
        self.collapse_btn.setIcon(icon("menu", 14, "#9CA3AF"))
        self.collapse_btn.setToolTip("Свернуть / развернуть меню")
        self.collapse_btn.setFixedSize(24, 24)
        self.collapse_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.collapse_btn.clicked.connect(self._toggle_sidebar)
        top.addWidget(self.collapse_btn)
        lay.addLayout(top)

        # Карточка «Профиль / Сервер» в две колонки.
        self.selectors = QFrame()
        self.selectors.setObjectName("sideCard")
        sel = QVBoxLayout(self.selectors)
        sel.setContentsMargins(10, 8, 10, 10)
        sel.setSpacing(8)

        prof_col = QVBoxLayout()
        prof_col.setSpacing(3)
        prof_cap = QLabel("ПРОФИЛЬ")
        prof_cap.setObjectName("sideFieldLabel")
        prof_col.addWidget(prof_cap)
        self.profile_combo = QComboBox()
        self.profile_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.profile_combo.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.profile_combo.setToolTip("Профиль (база kassa_*.db)")
        self._fill_profiles()
        self.profile_combo.currentTextChanged.connect(self._change_profile)
        prof_col.addWidget(self.profile_combo)
        sel.addLayout(prof_col)

        srv_col = QVBoxLayout()
        srv_col.setSpacing(3)
        srv_cap = QLabel("СЕРВЕР")
        srv_cap.setObjectName("sideFieldLabel")
        srv_col.addWidget(srv_cap)
        self.server_combo = QComboBox()
        self.server_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.server_combo.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.server_combo.setToolTip("Сервер по умолчанию")
        for code, city in self.storage.servers():
            self.server_combo.addItem(f"{code} · {city}", code)
        current_server = str(self.storage.config_get("default_server_id", "RU1") or "RU1")
        s_idx = self.server_combo.findData(current_server)
        if s_idx >= 0:
            self.server_combo.setCurrentIndex(s_idx)
        self.server_combo.currentIndexChanged.connect(self._change_server)
        srv_col.addWidget(self.server_combo)
        sel.addLayout(srv_col)
        lay.addWidget(self.selectors)

        divider = QFrame()
        divider.setObjectName("sideDivider")
        divider.setFixedHeight(1)
        lay.addWidget(divider)

        self.winter_btn = QPushButton("Зимний пропуск")
        self.winter_btn.setIcon(icon("snowflake", 16, "#5AC8FA"))
        self.winter_btn.setIconSize(QSize(16, 16))
        self.winter_btn.setObjectName("winterBtn")
        self.winter_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.winter_btn.clicked.connect(lambda: self._navigate("bp"))
        lay.addWidget(self.winter_btn)

        # Навигация с аккордеонами.
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet(
            "QScrollArea{background:transparent;border:none;}"
            "QScrollArea>QWidget>QWidget{background:transparent;}")
        nav = QWidget()
        nav_lay = QVBoxLayout(nav)
        nav_lay.setContentsMargins(0, 0, 0, 0)
        nav_lay.setSpacing(2)
        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)

        for section_name, items in SECTIONS:
            header = QPushButton(section_name.upper())
            header.setObjectName("sectionButton")
            header.setCursor(Qt.CursorShape.PointingHandCursor)
            header.clicked.connect(lambda _=False, name=section_name: self._toggle_section(name))
            nav_lay.addWidget(header)
            self.section_headers[section_name] = header

            body = QWidget()
            body_lay = QVBoxLayout(body)
            body_lay.setContentsMargins(0, 0, 0, 4)
            body_lay.setSpacing(2)
            for key, label, icon_name, target, tab_index in items:
                btn = QPushButton(label)
                btn.setObjectName("navButton")
                btn.setCheckable(True)
                btn.setIcon(icon(icon_name, 18, NAV_IDLE))
                btn.setIconSize(QSize(18, 18))
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.setMinimumHeight(38)
                btn.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
                btn.setToolTip(label)
                btn.setProperty("navLabel", label)
                btn.setProperty("navIcon", icon_name)
                btn.clicked.connect(lambda _=False, k=key: self._navigate(k))
                self.nav_group.addButton(btn)
                self.nav_buttons[key] = btn
                self.nav_targets[key] = (target, tab_index)
                body_lay.addWidget(btn)
            nav_lay.addWidget(body)
            self.section_bodies[section_name] = body

        nav_lay.addStretch(1)
        scroll.setWidget(nav)
        self.nav_scroll = scroll
        lay.addWidget(scroll, 1)

        # Подвал сайдбара.
        self.side_footer = QWidget()
        foot = QVBoxLayout(self.side_footer)
        foot.setContentsMargins(2, 4, 2, 0)
        foot.setSpacing(6)
        self.status_pill = QLabel("● Не в сети")
        self.status_pill.setObjectName("statusPill")
        self.status_pill.setProperty("online", False)
        self.status_pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
        foot.addWidget(self.status_pill)
        source_lbl = QLabel("Данные получены с majestic-rp.ru")
        source_lbl.setObjectName("muted")
        source_lbl.setWordWrap(True)
        foot.addWidget(source_lbl)
        version_lbl = QLabel("Majestic Helper · v5.1.0")
        version_lbl.setObjectName("muted")
        foot.addWidget(version_lbl)
        lay.addWidget(self.side_footer)

        self._apply_accordion()
        return sidebar

    def _fill_profiles(self):
        self.profile_combo.blockSignals(True)
        self.profile_combo.clear()
        names = list(self.storage.profiles().keys())
        self.profile_combo.addItems(names)
        idx = self.profile_combo.findText(self.storage.profile)
        if idx >= 0:
            self.profile_combo.setCurrentIndex(idx)
        self.profile_combo.blockSignals(False)

    def _build_pages(self):
        builders = {
            "kassa": lambda: KassaPage(self.storage),
            "history": lambda: HistoryPage(self.storage),
            "stats": lambda: StatsPage(self.storage),
            "online": lambda: OnlinePage(self.storage),
            "assets": lambda: AssetsPage(self.storage),
            "calc": lambda: CalcPage(self.storage),
            "timers": lambda: ToolsPage(self.storage),
            "guide": lambda: WikiPage(self.storage),
            "market": lambda: MarketPage(self.storage),
            "bp": lambda: BpPage(self.storage),
            "fletcher": lambda: FletcherPage(self.storage),
            "appearance": lambda: AppearancePage(self.storage),
            "settings": lambda: SettingsPage(self.storage),
            "help": lambda: HelpPage(self.storage),
        }
        total = len(builders)
        for done, (key, builder) in enumerate(builders.items(), 1):
            page = builder()
            self.pages[key] = page
            self.stack.addWidget(page)
            if callable(self._on_progress):
                self._on_progress(done, total)

    def _setup_callbacks(self):
        calc = self.pages.get("calc")
        if calc is not None:
            calc.on_data_changed = self._refresh_data_pages
        appearance = self.pages.get("appearance")
        if appearance is not None:
            appearance.on_theme_changed = self._apply_theme_key
            appearance.on_overlay_changed = self.overlay.apply_settings
        settings = self.pages.get("settings")
        if settings is not None:
            settings.on_overlay_changed = self.overlay.apply_settings
            settings.on_profiles_changed = self._sync_profile_combo
            settings.on_profile_switched = self._after_profile_switch
        kassa = self.pages.get("kassa")
        if kassa is not None:
            kassa.on_profile_changed = self._after_kassa_profile_change
        help_page = self.pages.get("help")
        if help_page is not None:
            help_page.on_start_tutorial = self.start_tutorial

    # --- обучение новичков ---
    def _tutorial_done(self):
        try:
            return str(self.storage.config_get("tutorial_done", "0")) == "1"
        except Exception:
            return True

    def _maybe_start_tutorial(self):
        if not self.isVisible() or self._tutorial.isVisible() or self._tutorial_done():
            return
        self.start_tutorial()

    def start_tutorial(self):
        if self.collapsed:
            self._toggle_sidebar()
        self._tutorial.start()

    def _finish_tutorial(self):
        try:
            self.storage.config_set("tutorial_done", "1")
        except Exception:
            pass

    def _tutorial_target(self, key):
        if key is None:
            return self.sidebar
        if key == "winter_btn":
            return self.winter_btn
        btn = self.nav_buttons.get(key)
        if btn is None:
            return None
        for section_name, items in SECTIONS:
            if any(item[0] == key for item in items):
                if section_name not in self.open_sections:
                    self.open_sections.add(section_name)
                    self._apply_accordion()
                break
        self._navigate(key)
        nav = self.nav_scroll.widget()
        if nav is not None and nav.layout() is not None:
            nav.layout().activate()
        self.nav_scroll.ensureWidgetVisible(btn, 0, 30)
        return btn

    def _tutorial_settle(self, key):
        btn = self.nav_buttons.get(key)
        if btn is not None and btn.isVisible():
            self.nav_scroll.ensureWidgetVisible(btn, 0, 30)

    def _after_kassa_profile_change(self):
        self._sync_profile_combo()
        self._after_profile_switch()

    def _refresh_data_pages(self):
        for key in ("kassa", "history", "stats", "assets", "online"):
            page = self.pages.get(key)
            refresh = getattr(page, "refresh", None)
            if callable(refresh):
                refresh()
        self.overlay.refresh()

    def _apply_theme_key(self, key):
        # QSS на окно, а не на QApplication: setStyleSheet у приложения
        # пересоздаёт глобальный стиль и полирует все виджеты ~4 с на смену цвета.
        qss = stylesheet(key)
        if qss:
            self.setStyleSheet(qss)
        # скрытые страницы обновятся в _navigate() при показе
        page = self.stack.currentWidget()
        refresh = getattr(page, "refresh", None)
        if callable(refresh):
            try:
                refresh()
            except Exception:
                pass
        self._refresh_nav_icons()
        self.update()

    # --- горячие клавиши ---
    def _setup_hotkeys(self):
        self._hotkey_filter = HotkeyFilter(self._on_hotkey)
        app = QApplication.instance()
        if app is not None:
            app.installNativeEventFilter(self._hotkey_filter)
        self._hotkey_filter.register()

    def _on_hotkey(self, hotkey_id):
        if hotkey_id in (1, 2):
            self._show_from_tray()
            self._navigate("kassa")
            page = self.pages.get("kassa")
            if page is not None:
                page.focus_amount("in" if hotkey_id == 1 else "out")
        elif hotkey_id == 3:
            new_state = not self.overlay.enabled
            self.overlay.set_enabled(new_state)
            settings = self.pages.get("settings")
            if settings is not None:
                settings.refresh()

    # --- трей ---
    def _build_tray(self):
        self.tray = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        tray = QSystemTrayIcon(self)
        tray.setIcon(_app_icon())
        tray.setToolTip("Majestic Helper")
        menu = QMenu(self)

        def add(text, slot):
            action = QAction(text, self)
            action.triggered.connect(slot)
            menu.addAction(action)

        add("Открыть", self._show_from_tray)
        menu.addSeparator()
        add("Доход  (Ctrl+Alt+M)", lambda: self._on_hotkey(1))
        add("Расход  (Ctrl+Alt+N)", lambda: self._on_hotkey(2))
        add("Оверлей  (Ctrl+Alt+H)", lambda: self._on_hotkey(3))
        menu.addSeparator()
        add("Настройки", lambda: self._tray_open_page("settings"))
        add("Выход", self._quit_from_tray)
        tray.setContextMenu(menu)
        tray.activated.connect(self._tray_activated)
        tray.show()
        self.tray = tray

    def _tray_open_page(self, key):
        self._show_from_tray()
        self._navigate(key)

    def _show_from_tray(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _tray_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            if self.isVisible() and not self.isMinimized():
                self.hide()
            else:
                self._show_from_tray()

    def _quit_from_tray(self):
        self._quitting = True
        self.close()

    # --- онлайн-мониторинг ---
    def _start_online_monitor(self):
        try:
            self.storage.discard_stale_open()
        except Exception:
            pass
        self.online_timer = QTimer(self)
        self.online_timer.timeout.connect(self._online_tick)
        self.online_timer.start(5000)
        self._online_tick()

    def _online_tick(self):
        if self.storage.kassa is None:
            return
        try:
            only_game = str(self.storage.launch_setting("launch_with_game", "0")) == "1"
            running = (not only_game) or self.storage.game_running()
            if running and not self._online_active:
                self.storage.start_online()
                self._online_active = True
            elif not running and self._online_active:
                self.storage.end_online()
                self._online_active = False
            self._set_online_status(running)
        except Exception:
            pass

    def _set_online_status(self, online):
        if not hasattr(self, "status_pill"):
            return
        self.status_pill.setText("● В сети" if online else "● Не в сети")
        self.status_pill.setProperty("online", bool(online))
        style = self.status_pill.style()
        style.unpolish(self.status_pill)
        style.polish(self.status_pill)

    # --- навигация ---
    def _apply_accordion(self):
        for name, body in self.section_bodies.items():
            opened = name in self.open_sections
            body.setVisible(opened)
            header = self.section_headers.get(name)
            if header is not None:
                header.setText(f"{'▼' if opened else '▶'}  {name.upper()}")

    def _toggle_section(self, name):
        if name in self.open_sections:
            self.open_sections.discard(name)
        else:
            self.open_sections.add(name)
        self._apply_accordion()

    def _navigate(self, key):
        target, tab_index = self.nav_targets.get(key, (key, None))
        page = self.pages.get(target)
        if page is None:
            return
        if self._nav_key == key and self.stack.currentWidget() is page:
            return
        self._nav_key = key
        self.stack.setCurrentWidget(page)
        if tab_index is not None:
            opener = getattr(page, "open_tab", None)
            if callable(opener):
                opener(tab_index)
        btn = self.nav_buttons.get(key)
        if btn is None:
            self.nav_group.setExclusive(False)
            for nav_btn in self.nav_buttons.values():
                nav_btn.setChecked(False)
            self.nav_group.setExclusive(True)
        elif not btn.isChecked():
            btn.setChecked(True)
        self._refresh_nav_icons()
        refresh = getattr(page, "refresh", None)
        if callable(refresh):
            refresh()

    def _pal(self):
        try:
            key = str(self.storage.get_setting("ui_theme", "majestic") or "majestic")
        except Exception:
            key = "majestic"
        from ..core.theme import palette
        return palette(key)

    def _refresh_nav_icons(self):
        pal = self._pal()
        for nav_btn in self.nav_buttons.values():
            color = pal["text"] if nav_btn.isChecked() else pal["muted"]
            nav_btn.setIcon(icon(nav_btn.property("navIcon"), 18, color))
        if hasattr(self, "collapse_btn"):
            self.collapse_btn.setIcon(icon("menu", 14, pal["muted"]))

    # --- сайдбар ---
    def _toggle_sidebar(self):
        self.collapsed = not self.collapsed
        self.sidebar.setFixedWidth(SIDEBAR_COLLAPSED if self.collapsed else SIDEBAR_EXPANDED)
        self.logo_label.setVisible(not self.collapsed)
        self.title_label.setVisible(not self.collapsed)
        self.brand_sub.setVisible(not self.collapsed)
        self.selectors.setVisible(not self.collapsed)
        self.winter_btn.setVisible(not self.collapsed)
        self.side_footer.setVisible(not self.collapsed)
        for header in self.section_headers.values():
            header.setVisible(not self.collapsed)
        for btn in self.nav_buttons.values():
            label = btn.property("navLabel")
            if self.collapsed:
                btn.setText("")
                btn.setToolTip(label)
                btn.setStyleSheet("text-align: center; padding: 8px;")
            else:
                btn.setText(label)
                btn.setToolTip("")
                btn.setStyleSheet("")
        if self.collapsed:
            for body in self.section_bodies.values():
                body.setVisible(True)
        else:
            self._apply_accordion()

    # --- профиль и сервер ---
    def _change_profile(self, name):
        if not name or name == self.storage.profile or self.storage.kassa is None:
            return
        self.storage.open_profile(name)
        self._after_profile_switch()

    def _after_profile_switch(self):
        self.setWindowTitle(f"Majestic Helper — {self.storage.profile}")
        if hasattr(self, "titlebar"):
            self.titlebar.title_label.setText(self.windowTitle())
        self._online_active = False
        self._refresh_data_pages()
        for key, page in self.pages.items():
            if key in ("kassa", "history", "stats", "assets", "online"):
                continue
            refresh = getattr(page, "refresh", None)
            if callable(refresh):
                refresh()
        self.overlay.apply_settings()

    def _sync_profile_combo(self):
        self._fill_profiles()

    def _change_server(self, _index):
        code = self.server_combo.currentData()
        if code:
            self.storage.config_set("default_server_id", code)
            market = self.pages.get("market")
            if market is not None and self.stack.currentWidget() is market:
                market.refresh()

    # --- своя рамка окна ---
    def is_maximized(self):
        return self._maximized

    def toggle_maximize(self):
        if self._maximized:
            self._maximized = False
            if self._restore_geo is not None:
                self.setGeometry(self._restore_geo)
            self.titlebar.max_btn.setText("□")
            self.titlebar.max_btn.setToolTip("Развернуть")
        else:
            screen = self.screen() or QGuiApplication.primaryScreen()
            if screen is None:
                return
            self._restore_geo = self.geometry()
            self._maximized = True
            self.setGeometry(screen.availableGeometry())
            self.titlebar.max_btn.setText("❐")
            self.titlebar.max_btn.setToolTip("Свернуть в окно")

    def showMaximized(self):
        if not self.isVisible():
            self.show()
        if not self._maximized:
            self.toggle_maximize()

    def nativeEvent(self, eventType, message):
        if eventType == b"windows_generic_MSG":
            mid = message_id(message)
            if mid == WM_NCHITTEST:
                if not self._maximized:
                    code = native_resize_hit(self, message)
                    if code:
                        return True, code
                    if is_caption_hit(self, self.titlebar):
                        return True, HTCAPTION
            elif mid == WM_NCLBUTTONDBLCLK and is_caption_hit(self, self.titlebar):
                self.toggle_maximize()
                return True, 0
        return super().nativeEvent(eventType, message)

    def showEvent(self, event):
        super().showEvent(event)
        if not self._tutorial_auto:
            self._tutorial_auto = True
            QTimer.singleShot(450, self._maybe_start_tutorial)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        tutorial = getattr(self, "_tutorial", None)
        if tutorial is not None:
            tutorial.sync()

    def closeEvent(self, event):
        if self.tray is not None and not self._quitting and self.tray.isVisible():
            event.ignore()
            self.hide()
            return
        if self.storage.kassa is not None:
            try:
                self.storage.end_online()
            except Exception:
                pass
        self.overlay.hide()
        try:
            self._hotkey_filter.unregister()
            app = QApplication.instance()
            if app is not None:
                app.removeNativeEventFilter(self._hotkey_filter)
        except Exception:
            pass
        if self.tray is not None:
            self.tray.hide()
        self.storage.close()
        super().closeEvent(event)
