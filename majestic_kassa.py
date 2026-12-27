# Majestic Helper - помощник игрока Majestic RP (GTA V).
# Окно + настраиваемый оверлей. Ручной учёт денег, профили, графики,
# лимиты, правила категорий, онлайн-трекинг и цены маркетплейса.
# Ноль инжекта: только свои окна, список процессов и локальная база.
# Запуск: "Majestic Helper.exe" | Тест: python majestic_kassa.py --selftest
import calendar
import ctypes
import csv
import gc
import gzip
import hashlib
import io
import json
import math
import os
import queue
import re
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
import winreg
from ctypes import wintypes
from datetime import date, datetime, timedelta
from pathlib import Path
from tkinter import messagebox, ttk
from tkinter.filedialog import asksaveasfilename

# Тяжёлые библиотеки грузятся лениво, при первом реальном обращении:
# запуск окна не ждёт PIL и requests.
Image = ImageDraw = ImageFont = ImageTk = None
ImageChops = None
_PIL_TRIED = False


def _load_pil():
    global Image, ImageDraw, ImageFont, ImageTk, ImageChops, _PIL_TRIED
    if _PIL_TRIED:
        return Image is not None
    _PIL_TRIED = True
    try:
        from PIL import Image as _Image, ImageChops as _ImageChops
        from PIL import ImageDraw as _ImageDraw
        from PIL import ImageFont as _ImageFont
        from PIL import ImageTk as _ImageTk
        Image, ImageDraw, ImageFont = _Image, _ImageDraw, _ImageFont
        ImageTk, ImageChops = _ImageTk, _ImageChops
    except Exception:  # Pillow нужен только для скруглений и отрисовки оверлея
        pass
    return Image is not None


def _lanczos():
    """Фильтр LANCZOS из Pillow (совместимо со старыми и новыми версиями)."""
    if Image is None:
        return 0
    return getattr(getattr(Image, "Resampling", Image), "LANCZOS")



ColorPicker = None
parse_hex_color = None
_COLOR_PICKER_TRIED = False


def _load_color_picker():
    global ColorPicker, parse_hex_color, _COLOR_PICKER_TRIED
    if _COLOR_PICKER_TRIED:
        return ColorPicker is not None
    _COLOR_PICKER_TRIED = True
    try:
        from color_picker import ColorPicker as _ColorPicker, \
            parse_hex_color as _parse_hex_color
        ColorPicker, parse_hex_color = _ColorPicker, _parse_hex_color
    except Exception:
        pass
    return ColorPicker is not None


ImageCache = None
ServerEmblemCache = None
image_placeholder = None
parse_catalog_images = None
sync_catalog_images = None
CLOTHES_TYPES = ("Верх", "Низ", "Майки", "Обувь", "Часы", "Маски",
                 "Нашивки", "Аксессуары", "Головные уборы", "Рюкзаки",
                 "Очки", "Уши", "Перчатки")
_CACHE_MOD = None
_CACHE_TRIED = False


def _load_image_cache():
    global ImageCache, ServerEmblemCache, image_placeholder
    global parse_catalog_images, sync_catalog_images, CLOTHES_TYPES
    global _CACHE_MOD, _CACHE_TRIED
    if _CACHE_TRIED:
        return _CACHE_MOD
    _CACHE_TRIED = True
    try:
        import image_cache as _mod
        _CACHE_MOD = _mod
        ImageCache = _mod.ImageCache
        ServerEmblemCache = _mod.ServerEmblemCache
        image_placeholder = _mod.placeholder
        parse_catalog_images = _mod.parse_catalog_images
        sync_catalog_images = _mod.sync_catalog_images
        CLOTHES_TYPES = _mod.CLOTHES_TYPES
    except Exception:  # без модуля кеша интерфейс покажет заглушки-подписи
        _CACHE_MOD = None
    return _CACHE_MOD


def wiki_image_key(name):
    mod = _load_image_cache()
    if mod is not None:
        return mod.catalog_key(name)
    return re.sub(r"\s+", " ", str(name or "").strip().lower().replace("ё", "е"))


def clothes_gender(name="", hint=""):
    mod = _load_image_cache()
    if mod is not None:
        return mod.clothes_gender(name, hint)
    return ""


def clothes_type_of(name="", hint=""):
    mod = _load_image_cache()
    if mod is not None:
        return mod.clothes_type_of(name, hint)
    return ""


def clothes_meta(name, wiki_gender="", wiki_type=""):
    mod = _load_image_cache()
    if mod is not None:
        return mod.clothes_meta(name, wiki_gender, wiki_type)
    return wiki_gender or clothes_gender(name), wiki_type or clothes_type_of(name)


def fix_mojibake(text):
    """Чинит имена, попавшие в базу как UTF-8, прочитанный как latin-1."""
    text = str(text or "")
    if not any(ch in text for ch in ("Ð", "Ñ", "Ã")):
        return text
    try:
        fixed = text.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return text
    return fixed or text

APP = "Majestic Helper"
VERSION = "5.0"


def app_dir():
    """Папка программы: рядом с .exe, если собрано, иначе рядом со скриптом."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).parent


def resource_path(name):
    """Файл рядом с программой или внутри однофайловой сборки PyInstaller."""
    packed = getattr(sys, "_MEIPASS", None)
    if packed:
        p = Path(packed) / name
        if p.exists():
            return p
    return APP_DIR / name


APP_DIR = app_dir()


BASE = app_dir()
DB_PATH = BASE / "kassa.db"
BACKUP_DIR = BASE / "backups"
LAST_PROFILE = BASE / "last_profile.txt"
CLOTHES_SEED_NAME = "clothes_seed.json.gz"
SERVERS_SEED_NAME = "servers_seed.json.gz"


def save_clothes_seed(mapping, path=None):
    """Сжать каталог одежды в clothes_seed.json.gz для быстрого старта."""
    if not isinstance(mapping, dict):
        return False
    items = {name: value for name, value in mapping.items()
             if isinstance(value, dict) and value.get("is_clothes")
             and str(value.get("url") or "").strip()}
    if not items:
        return False
    path = Path(path or (BASE / CLOTHES_SEED_NAME))
    tmp = path.with_name(path.name + ".tmp")
    try:
        with gzip.open(tmp, "wt", encoding="utf-8") as fh:
            json.dump({"updated_at": now(), "items": items}, fh,
                      ensure_ascii=False)
        os.replace(tmp, path)
        return True
    except (OSError, ValueError, TypeError):
        try:
            tmp.unlink()
        except OSError:
            pass
        return False


MUTEX_HANDLE = None
TS = "%Y-%m-%d %H:%M:%S"

MOD_ALT, MOD_CONTROL = 0x0001, 0x0002
MOD_NOREPEAT = 0x4000
HOTKEYS = {
    1: (MOD_CONTROL | MOD_ALT, 0x4D, "Ctrl+Alt+M  записать операцию"),
    2: (MOD_CONTROL | MOD_ALT, 0x4E, "Ctrl+Alt+N  открыть окно"),
    3: (MOD_CONTROL | MOD_ALT, 0x48, "Ctrl+Alt+H  скрыть/показать оверлей"),
}
WM_HOTKEY = 0x0312

# --- маркетплейс Majestic RP: только официальное API, память игры не читается ---
MARKET_API = "https://api.majestic-files.net"
BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
              "AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/131.0.0.0 Safari/537.36")
MARKET_INTERVAL = 13.5          # жёсткий лимит: не чаще одного запроса в 13.5 с
MARKET_CACHE_MINUTES = 10
MARKET_SERVERS = (
    ("RU1", "New York"), ("RU2", "Detroit"), ("RU3", "Chicago"),
    ("RU4", "San Francisco"), ("RU5", "Atlanta"), ("RU6", "San Diego"),
    ("RU7", "Los Angeles"), ("RU8", "Miami"), ("RU9", "Las Vegas"),
    ("RU10", "Washington"), ("RU11", "Dallas"), ("RU12", "Boston"),
    ("RU13", "Houston"), ("RU14", "Seattle"), ("RU15", "Phoenix"),
    ("RU16", "Denver"), ("RU17", "Portland"), ("RU18", "Orlando"),
    ("RU19", "Memphis"),
)
MARKET_CATEGORIES = (
    ("items", "Предметы", "itemStatistics"),
    ("vehicles", "Транспорт", "vehicleStatistics"),
    ("houses", "Дома", "houseStatistics"),
    ("apartments", "Квартиры", "apartmentStatistics"),
    ("warehouses", "Склады", "warehouseStatistics"),
    ("offices", "Офисы", "officeStatistics"),
)
MARKET_CATEGORY_LABEL = {key: label for key, label, _stats in MARKET_CATEGORIES}
CLOTHES_CATEGORY = "Одежда"
MARKET_CATEGORY_LABEL[CLOTHES_CATEGORY] = CLOTHES_CATEGORY
MARKET_SERVER_LABEL = {code: city for code, city in MARKET_SERVERS}
MARKET_SERVER_BY_CITY = {city: code for code, city in MARKET_SERVERS}
MARKET_CREDIT = "Данные получены с majestic-rp.ru"
DISCLAIMER_TEXT = (
    "Majestic Helper — неофициальная фанатская утилита для личного учёта "
    "статистики. Не вмешивается в работу GTA5.exe, не автоматизирует "
    "действия и не даёт игрового преимущества. "
    "Данные получены с majestic-rp.ru")
MARKET_CDN = "https://majestic-files.net"
MARKET_CDN_STATIC = "https://cdn.majestic-files.net/public/master/static/img"
MARKET_CATEGORY_OP_LABEL = {
    "items": "Предметы", "vehicles": "Транспорт", "houses": "Дома",
    "apartments": "Квартиры", "warehouses": "Склады и офисы",
    "offices": "Склады и офисы",
}
MARKET_OP_CATEGORIES = ("Маркетплейс", "Покупка", "Предметы", "Транспорт",
                        "Дома", "Квартиры", "Склады и офисы")
MARKET_OP_SQL = ("('Маркетплейс','Покупка','Предметы','Транспорт',"
                 "'Дома','Квартиры','Склады и офисы')")
# Чипсы-фильтры над таблицей: подпись -> категории API (None = все).
MARKET_FILTERS = (
    ("all", "Все", None),
    ("vehicles", "Транспорт", ("vehicles",)),
    ("items", "Предметы", ("items",)),
    ("clothes", "Одежда", (CLOTHES_CATEGORY,)),
    ("houses", "Дома", ("houses",)),
    ("apartments", "Квартиры", ("apartments",)),
    ("storage", "Склады и офисы", ("warehouses", "offices")),
)
MARKET_FILTER_CATEGORIES = {key: cats for key, _label, cats in MARKET_FILTERS}
MARKET_FILTER_LABELS = {key: label for key, label, _cats in MARKET_FILTERS}
MARKET_CHUNK = 100        # строк таблицы цен за один тик after(20)
HISTORY_CHUNK = 60        # строк истории за один тик after(20)
MARKET_MAX_ROWS = 1500    # таблица не раздувает Tk: остальное доступно поиском/фильтром
MARKET_SORT_COLUMNS = ("item_name", "category", "min_price", "avg_price",
                       "max_price", "listings_count", "updated_at")
IMAGE_WIKI_REFRESH_HOURS = 24

# --- локальный конфиг: ключи и личные настройки не хранятся в коде/базе ---
CONFIG_PATH = BASE / "config.json"
CONFIG_EXAMPLE_PATH = resource_path("config.example.json")
CONFIG_DEFAULTS = {"majestic_api_key": "", "default_server_id": "RU1"}
_config_lock = threading.RLock()


def _normalize_config(data):
    cfg = dict(CONFIG_DEFAULTS)
    if isinstance(data, dict):
        for key, value in data.items():
            if isinstance(key, str) and not key.startswith("_"):
                cfg[key] = value if value is not None else ""
    key = clean_api_key(cfg.get("majestic_api_key", ""))
    cfg["majestic_api_key"] = key
    server = str(cfg.get("default_server_id") or "RU1").strip()
    if server not in MARKET_SERVER_LABEL:
        server = "RU1"
    cfg["default_server_id"] = server
    return cfg


def _write_config(cfg, path=None):
    path = Path(path or CONFIG_PATH)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
        tmp.write_text(json.dumps(_normalize_config(cfg), ensure_ascii=False,
                                  indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, path)
        return True
    except OSError:
        return False


def ensure_config(path=None, example=None):
    """Прочитать config.json; если его нет — скопировать config.example.json."""
    path = Path(path or CONFIG_PATH)
    example = Path(example) if example is not None else Path(CONFIG_EXAMPLE_PATH)
    with _config_lock:
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                return _normalize_config(data)
            except (OSError, ValueError):
                try:
                    backup = path.with_suffix(".json.bak")
                    backup.write_bytes(path.read_bytes())
                except OSError:
                    pass
        template = {}
        try:
            if example.exists():
                loaded = json.loads(example.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    template = loaded
        except (OSError, ValueError):
            template = {}
        cfg = _normalize_config(template)
        _write_config(cfg, path)
        return cfg


def config_get(key, default=None, path=None):
    cfg = ensure_config(path=path)
    value = cfg.get(key, default)
    return default if value is None else value


def config_set(key, value, path=None):
    path = Path(path or CONFIG_PATH)
    with _config_lock:
        cfg = ensure_config(path=path)
        cfg[key] = value
        cfg = _normalize_config(cfg)
        _write_config(cfg, path)
        return cfg


def migrate_config_from_db(kassa, path=None):
    """Перенести старые market_api_key/default_server_id из kassa.db в config.json."""
    path = Path(path or CONFIG_PATH)
    with _config_lock:
        cfg = ensure_config(path=path)
        db_key = kassa.get_setting("market_api_key")
        db_server = kassa.get_setting("default_server_id")
        changed = False
        if db_key and not clean_api_key(cfg.get("majestic_api_key", "")):
            cfg["majestic_api_key"] = clean_api_key(db_key)
            changed = True
        if db_server:
            db_server = str(db_server).strip()
            current = str(cfg.get("default_server_id") or "RU1").strip()
            if db_server in MARKET_SERVER_LABEL and (current == "RU1" or current not in MARKET_SERVER_LABEL):
                if db_server != current:
                    cfg["default_server_id"] = db_server
                    changed = True
        if changed:
            _write_config(cfg, path)
        try:
            kassa.db.execute(
                "DELETE FROM settings WHERE key IN ('market_api_key','default_server_id')")
            kassa.db.commit()
        except sqlite3.Error:
            pass
        return cfg

OVERLAY_CUSTOM_POS = "Своя позиция (мышкой)"
OVERLAY_DEFAULT_POS = "Сверху слева"
POSITIONS = {
    "Снизу справа": (2, 2), "Снизу слева": (0, 2),
    "Сверху справа": (2, 0), "Сверху слева": (0, 0),
}
OVERLAY_POSITION_OPTIONS = tuple(POSITIONS) + (OVERLAY_CUSTOM_POS,)
_OLD_OVERLAY_POSITIONS = {
    "Слева сверху": "Сверху слева", "Справа сверху": "Сверху справа",
    "Слева снизу": "Снизу слева", "Справа снизу": "Снизу справа",
    "Сверху центр": "Сверху слева", "Слева центр": "Сверху слева",
    "Центр": "Сверху слева", "Справа центр": "Сверху справа",
    "Снизу центр": "Снизу слева", "Своя позиция": OVERLAY_CUSTOM_POS,
}


def normalize_overlay_position(name):
    """Старые названия позиций оверлея -> понятные новые значения."""
    name = str(name or "").strip()
    if name in POSITIONS or name == OVERLAY_CUSTOM_POS:
        return name
    return _OLD_OVERLAY_POSITIONS.get(name, OVERLAY_DEFAULT_POS)
NEUTRAL_TRANSFER_CATEGORY = "Перевод между счетами (Банкомат)"
INCOME_CATS = ["Зарплата", "Работы", "Бизнес", "Маркетплейс", "Продажа",
               "Транспорт", "Фарм", "Клад", "Перевод", "Другое"]
EXPENSE_CATS = ["Покупка", "Маркетплейс", "Предметы", "Транспорт", "Дома",
                "Квартиры", "Склады и офисы", "Работы", "Аренда",
                "Топливо", "Ремонт", "Штраф", "Перевод", "Другое"]
RANGES = ("Сегодня", "7 дней", "Всё время")
STAT_PERIODS = (("day", "День"), ("week", "Неделя"), ("month", "Месяц"))
MONTHS = ("Январь", "Февраль", "Март", "Апрель", "Май", "Июнь", "Июль",
          "Август", "Сентябрь", "Октябрь", "Ноябрь", "Декабрь")
MONTHS_SHORT = ("Янв", "Фев", "Мар", "Апр", "Май", "Июн", "Июл", "Авг",
                "Сен", "Окт", "Ноя", "Дек")
WEEKDAYS = ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")


def fmt_duration(seconds):
    """Секунды -> «2 ч 15 мин» (для онлайна)."""
    minutes = int(round(max(0, seconds) / 60))
    hours, minutes = divmod(minutes, 60)
    if hours and minutes:
        return f"{hours} ч {minutes} мин"
    if hours:
        return f"{hours} ч"
    return f"{minutes} мин"


def fmt_duration_short(seconds):
    minutes = int(round(max(0, seconds) / 60))
    hours, minutes = divmod(minutes, 60)
    if hours and minutes:
        return f"{hours}ч {minutes:02d}м"
    if hours:
        return f"{hours}ч"
    return f"{minutes}м"


def online_day_slices(rows, day, now_dt=None):
    """Отрезки онлайна в пределах дня [(start, end), ...]; открытый — до now."""
    d0 = datetime.combine(day, datetime.min.time())
    d1 = d0 + timedelta(days=1)
    now_dt = now_dt or datetime.now()
    spans = []
    for row in rows:
        try:
            start = datetime.strptime(row["started_at"], TS)
            end = (datetime.strptime(row["ended_at"], TS)
                   if row["ended_at"] else now_dt)
        except (ValueError, TypeError, KeyError, IndexError):
            continue
        a, b = max(start, d0), min(end, d1)
        if b > a:
            spans.append((a, b))
    spans.sort()
    merged = []
    for a, b in spans:
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return merged


def online_seconds(spans):
    return sum((b - a).total_seconds() for a, b in spans)


def online_hour_slices(spans, day, hour):
    """Кусок онлайна внутри одного часа: для почасовой полосы и подсказки."""
    h0 = datetime.combine(day, datetime.min.time()) + timedelta(hours=hour)
    h1 = h0 + timedelta(hours=1)
    out = []
    for a, b in spans:
        start, end = max(a, h0), min(b, h1)
        if end > start:
            out.append((start, end))
    return out


def now():
    return datetime.now().strftime(TS)


def today_start():
    return datetime.now().strftime("%Y-%m-%d 00:00:00")


def fmt(n):
    return f"{int(n):,}".replace(",", " ")


def fmt_signed(n):
    return ("+" if n > 0 else "-" if n < 0 else "") + fmt(abs(n))


def signed(kind, amount):
    return amount if kind == "in" else -amount


# ---------------------------------------------------------------- база данных

def market_item_key(name):
    """«Жерех ×2» -> «жерех»: покупка из чата ищется в статистике API."""
    return re.sub(r"\s*×\s*\d+$", "", (name or "").strip()).strip().lower()


_CLOTHES_QUALIFIER_RE = re.compile(r"\([^)]*\)|\[[^\]]*\]|№\s*\S*")
_COLOR_STEMS = (
    "черн", "бел", "красн", "син", "зелен", "желт", "оранж", "фиолет",
    "розов", "коричнев", "сер", "темн", "светл", "голуб", "бордов", "бежев",
    "золот", "серебр", "бирюзов", "салатов", "малинов", "пурпур", "кремов",
    "песочн", "хаки", "графит", "медн", "бронзов", "рубинов", "изумруд",
    "сиренев", "лавандов", "камуфляж",
)


def clothes_match_key(name):
    """Название одежды без (пол/вариант), [М]/[Ж] и №N, в нижнем регистре."""
    text = str(name or "").replace("ё", "е").replace("Ё", "Е")
    return wiki_image_key(_CLOTHES_QUALIFIER_RE.sub(" ", text))


def clothes_base_key(name):
    """Базовая основа без цвета и уточнения «с …»: «Чёрная кобура с тазером» -> «кобура»."""
    text = clothes_match_key(name)
    tokens = [t for t in re.split(r"[\s/]+", text) if t]
    kept = [t for t in tokens
            if not any(t.startswith(stem) for stem in _COLOR_STEMS)]
    base = " ".join(kept or tokens).strip()
    if " с " in base:
        head = base.split(" с ", 1)[0].strip()
        if len(head) >= 3:
            base = head
    return base or text


def clothes_catalog_index(rows):
    """Индекс одежды Wiki: точные названия, основа без цвета и вхождение от 5 символов."""
    exact, partial, seen = {}, [], set()
    for row in rows:
        meta = {"name_key": row["name_key"], "url": row["url"] or "",
                "gender": row["gender"] or "",
                "sub_category": row["sub_category"] or ""}
        variants = {clothes_match_key(row["name"]), clothes_base_key(row["name"])}
        for base in variants:
            if not base:
                continue
            exact.setdefault(base, meta)
            if len(base) >= 5 and base not in seen:
                seen.add(base)
                partial.append((base, meta))
    partial.sort(key=lambda pair: len(pair[0]), reverse=True)
    return exact, partial


def match_clothes_catalog(name, index):
    """Подобрать вещь из одежды Wiki по названию товара из API."""
    exact, partial = index
    keys = [key for key in (clothes_match_key(name), clothes_base_key(name))
            if key]
    if not keys:
        return None
    for key in keys:
        hit = exact.get(key)
        if hit:
            return hit
    for key in keys:
        for base, meta in partial:
            if key.startswith(base) or base in key:
                return meta
    return None


def market_verdict(price, avg):
    """Сравнение цены покупки со средней сервера: (текст, выгодно ли)."""
    try:
        price, avg = float(price), float(avg)
    except (TypeError, ValueError):
        return "—", None
    if price <= 0 or avg <= 0:
        return "—", None
    diff = (price - avg) / avg * 100
    if abs(diff) < 1:
        return f"{diff:+.0f}% · как средняя", None
    if diff > 0:
        return f"{diff:+.0f}% · переплата", False
    return f"{diff:+.0f}% · выгодно", True


def fmt_money(n):
    return f"{fmt(n)} $"


def fmt_wiki_price(n, currency=""):
    """Цена из карточки Wiki с валютой: '1 250 MC' или '300 000 $'."""
    if not int(n or 0):
        return "—"
    if str(currency or "").upper() == "MC":
        return f"{fmt(n)} MC"
    return f"{fmt(n)} $"


def _wiki_only_price(row):
    """Цена позиции взята из карточки Wiki, а не из рынка."""
    return row.get("price_source") == "wiki"


def fmt_signed_money(n):
    n = int(n)
    sign = "+" if n > 0 else "−" if n < 0 else ""
    return f"{sign}{fmt(abs(n))} $"


# --- Ctrl+C/V/X/A при русской раскладке Windows ---------------------------
# event.keycode — физический VK-код клавиши, он одинаков для RU/EN раскладки.
CLIPBOARD_KEYCODES = {67: "copy", 86: "paste", 88: "cut", 65: "select_all"}
CLIPBOARD_KEYSYMS = {"c": "copy", "v": "paste", "x": "cut", "a": "select_all"}


def _text_target(widget):
    """Вернуть Entry/Text для поля ввода, включая внутренние виджеты CTk."""
    if widget is None:
        return None
    for attr in ("_entry", "_textbox"):
        inner = getattr(widget, attr, None)
        if isinstance(inner, (tk.Entry, tk.Text, ttk.Entry)):
            return inner
    if isinstance(widget, (tk.Entry, tk.Text, ttk.Entry)):
        return widget
    return None


def _text_editable(widget):
    if isinstance(widget, ttk.Widget):
        try:
            if widget.instate(["disabled"]) or widget.instate(["readonly"]):
                return False
            return True
        except tk.TclError:
            return True
    try:
        return str(widget.cget("state")) not in ("disabled", "readonly")
    except tk.TclError:
        return True


def _clipboard_set(widget, text):
    top = widget.winfo_toplevel()
    top.clipboard_clear()
    top.clipboard_append(text)


def clipboard_action(widget, action):
    """Выполнить copy/paste/cut/select_all для Entry/Text/CTkEntry/CTkTextbox."""
    target = _text_target(widget)
    if target is None:
        return None
    is_text = isinstance(target, tk.Text)
    if action == "copy":
        try:
            text = (target.get("sel.first", "sel.last") if is_text
                    else target.selection_get())
        except tk.TclError:
            return "break"
        if text:
            _clipboard_set(target, text)
        return "break"
    if action == "select_all":
        try:
            if is_text:
                target.tag_add("sel", "1.0", "end-1c")
                target.mark_set("insert", "end-1c")
                target.see("insert")
            else:
                target.selection_range(0, "end")
                target.icursor("end")
        except tk.TclError:
            pass
        return "break"
    if action == "cut":
        if not _text_editable(target):
            return "break"
        try:
            text = (target.get("sel.first", "sel.last") if is_text
                    else target.selection_get())
        except tk.TclError:
            return "break"
        if not text:
            return "break"
        _clipboard_set(target, text)
        try:
            target.delete("sel.first", "sel.last")
        except tk.TclError:
            pass
        return "break"
    if action == "paste":
        if not _text_editable(target):
            return "break"
        try:
            text = target.winfo_toplevel().clipboard_get()
        except tk.TclError:
            return "break"
        text = str(text).replace("\r\n", "\n").replace("\r", "\n")
        try:
            if is_text:
                if target.tag_ranges("sel"):
                    target.delete("sel.first", "sel.last")
                target.insert("insert", text)
            else:
                if target.selection_present():
                    target.delete("sel.first", "sel.last")
                target.insert("insert", text)
        except tk.TclError:
            pass
        return "break"
    return None


def clipboard_action_for_event(event):
    """Действие по физическому keycode (67=C, 86=V, 88=X, 65=A) или keysym."""
    try:
        keycode = int(getattr(event, "keycode", 0) or 0)
    except (TypeError, ValueError):
        keycode = 0
    action = CLIPBOARD_KEYCODES.get(keycode)
    if action is None:
        keysym = str(getattr(event, "keysym", "") or "").lower()
        action = CLIPBOARD_KEYSYMS.get(keysym)
    if action is None:
        return None
    widget = getattr(event, "widget", None)
    if widget is None:
        try:
            widget = tk._default_root.focus_get()
        except Exception:
            widget = None
    return clipboard_action(widget, action)


class Kassa:
    def __init__(self, path=DB_PATH):
        self.path = Path(path)
        self.last_manual = None
        self.db = sqlite3.connect(str(self.path), timeout=15.0)
        self.db.row_factory = sqlite3.Row
        self.db.create_function("py_lower", 1, lambda text: (text or "").lower())
        self.db.create_function("py_key", 1, lambda text: wiki_image_key(text) or "")
        self.db.execute("PRAGMA busy_timeout=15000")
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS sessions(
                id INTEGER PRIMARY KEY, started_at TEXT NOT NULL, ended_at TEXT);
            CREATE TABLE IF NOT EXISTS ops(
                id INTEGER PRIMARY KEY, ts TEXT NOT NULL, session_id INTEGER,
                kind TEXT NOT NULL, amount INTEGER NOT NULL, account TEXT NOT NULL,
                category TEXT, item TEXT, note TEXT, source TEXT DEFAULT 'manual');
            CREATE TABLE IF NOT EXISTS state(key TEXT PRIMARY KEY, value INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
            CREATE TABLE IF NOT EXISTS rules(pattern TEXT PRIMARY KEY, category TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS online(
                id INTEGER PRIMARY KEY, started_at TEXT NOT NULL, ended_at TEXT);
            CREATE TABLE IF NOT EXISTS market_prices(
                id INTEGER PRIMARY KEY, server_id TEXT NOT NULL,
                category TEXT NOT NULL, item_name TEXT NOT NULL,
                min_price INTEGER NOT NULL DEFAULT 0,
                avg_price INTEGER NOT NULL DEFAULT 0,
                max_price INTEGER NOT NULL DEFAULT 0,
                listings_count INTEGER NOT NULL DEFAULT 0,
                image_url TEXT NOT NULL DEFAULT '',
                sub_category TEXT NOT NULL DEFAULT '',
                gender TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL);
            CREATE UNIQUE INDEX IF NOT EXISTS market_prices_key
                ON market_prices(server_id, category, item_name);
            CREATE INDEX IF NOT EXISTS market_prices_name
                ON market_prices(server_id, item_name);
            CREATE INDEX IF NOT EXISTS idx_market_prices_server
                ON market_prices(server_id);
            CREATE INDEX IF NOT EXISTS idx_market_prices_item
                ON market_prices(item_name);
            CREATE INDEX IF NOT EXISTS idx_ops_ts ON ops(ts);
            CREATE INDEX IF NOT EXISTS idx_ops_item ON ops(item);
            CREATE INDEX IF NOT EXISTS idx_ops_session ON ops(session_id);
            CREATE INDEX IF NOT EXISTS idx_online_started ON online(started_at);
            CREATE INDEX IF NOT EXISTS idx_sessions_started ON sessions(started_at);
            CREATE TABLE IF NOT EXISTS wiki_images_map(
                name_key TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                url TEXT NOT NULL,
                source TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL,
                gender TEXT NOT NULL DEFAULT '',
                type TEXT NOT NULL DEFAULT '',
                sub_category TEXT NOT NULL DEFAULT '',
                is_clothes INTEGER NOT NULL DEFAULT 0,
                is_vehicle INTEGER NOT NULL DEFAULT 0,
                vehicle_class TEXT NOT NULL DEFAULT '',
                max_speed TEXT NOT NULL DEFAULT '',
                trunk TEXT NOT NULL DEFAULT '',
                fuel TEXT NOT NULL DEFAULT '',
                wiki_price INTEGER NOT NULL DEFAULT 0,
                wiki_currency TEXT NOT NULL DEFAULT '',
                gov_allowed TEXT NOT NULL DEFAULT '');
            CREATE TABLE IF NOT EXISTS assets(
                id INTEGER PRIMARY KEY, kind TEXT NOT NULL DEFAULT 'other',
                name TEXT NOT NULL, value INTEGER NOT NULL DEFAULT 0,
                note TEXT DEFAULT '', updated_at TEXT NOT NULL);
            INSERT OR IGNORE INTO state(key, value) VALUES ('cash', 0), ('bank', 0);
        """)
        cols = {r["name"] for r in self.db.execute("PRAGMA table_info(ops)")}
        if "source" not in cols:
            self.db.execute("ALTER TABLE ops ADD COLUMN source TEXT DEFAULT 'manual'")
        mcols = {r["name"] for r in self.db.execute("PRAGMA table_info(market_prices)")}
        if "image_url" not in mcols:
            self.db.execute(
                "ALTER TABLE market_prices ADD COLUMN image_url TEXT NOT NULL DEFAULT ''")
        if "item_id" not in mcols:
            self.db.execute(
                "ALTER TABLE market_prices ADD COLUMN item_id TEXT NOT NULL DEFAULT ''")
        if "sub_category" not in mcols:
            self.db.execute(
                "ALTER TABLE market_prices ADD COLUMN sub_category "
                "TEXT NOT NULL DEFAULT ''")
        if "gender" not in mcols:
            self.db.execute(
                "ALTER TABLE market_prices ADD COLUMN gender TEXT NOT NULL DEFAULT ''")
        wcols = {r["name"] for r in self.db.execute("PRAGMA table_info(wiki_images_map)")}
        if "gender" not in wcols:
            self.db.execute(
                "ALTER TABLE wiki_images_map ADD COLUMN gender TEXT NOT NULL DEFAULT ''")
        if "type" not in wcols:
            self.db.execute(
                "ALTER TABLE wiki_images_map ADD COLUMN type TEXT NOT NULL DEFAULT ''")
        if "sub_category" not in wcols:
            self.db.execute(
                "ALTER TABLE wiki_images_map ADD COLUMN sub_category "
                "TEXT NOT NULL DEFAULT ''")
        if "is_clothes" not in wcols:
            self.db.execute(
                "ALTER TABLE wiki_images_map ADD COLUMN is_clothes "
                "INTEGER NOT NULL DEFAULT 0")
            # Старый каталог не знал раздел: помечаем устаревшим, чтобы
            # фото-каталог пересобрался с точным флагом is_clothes.
            self.db.execute("UPDATE wiki_images_map SET updated_at=''")
        if "wiki_price" not in wcols:
            self.db.execute(
                "ALTER TABLE wiki_images_map ADD COLUMN wiki_price "
                "INTEGER NOT NULL DEFAULT 0")
        if "wiki_currency" not in wcols:
            self.db.execute(
                "ALTER TABLE wiki_images_map ADD COLUMN wiki_currency "
                "TEXT NOT NULL DEFAULT ''")
        if "gov_allowed" not in wcols:
            self.db.execute(
                "ALTER TABLE wiki_images_map ADD COLUMN gov_allowed "
                "TEXT NOT NULL DEFAULT ''")
            self.db.execute("UPDATE wiki_images_map SET updated_at=''")
        if "is_vehicle" not in wcols:
            self.db.execute(
                "ALTER TABLE wiki_images_map ADD COLUMN is_vehicle "
                "INTEGER NOT NULL DEFAULT 0")
            self.db.execute("UPDATE wiki_images_map SET updated_at=''")
        for vcol in ("vehicle_class", "max_speed", "trunk", "fuel"):
            if vcol not in wcols:
                self.db.execute(
                    f"ALTER TABLE wiki_images_map ADD COLUMN {vcol} "
                    "TEXT NOT NULL DEFAULT ''")
        self.db.execute(
            "UPDATE wiki_images_map SET sub_category=type "
            "WHERE sub_category='' AND type<>''")
        self.db.commit()
        if not self.get_setting("manual_only"):
            # 5.0: учёт только ручной; старые флаги экранного автоучёта чистим один раз.
            for key in ("ocr_on", "balance_poll_on", "lot_catch_on"):
                self.db.execute("DELETE FROM settings WHERE key=?", (key,))
            self.db.commit()
            self.set_setting("manual_only", "1")
        if self.get_setting("overlay_on") is None:
            self.set_setting("overlay_on", "0")

    @staticmethod
    def _wiki_index_conn(conn, is_clothes):
        rows = conn.execute(
            "SELECT name_key, name, url, gender, "
            "COALESCE(NULLIF(sub_category,''), type) sub_category "
            "FROM wiki_images_map WHERE is_clothes=? "
            "AND COALESCE(name,'')<>'' AND COALESCE(url,'')<>''",
            (1 if is_clothes else 0,)).fetchall()
        return clothes_catalog_index(rows)

    @staticmethod
    def _clothes_index_conn(conn):
        return Kassa._wiki_index_conn(conn, True)

    @staticmethod
    def _items_index_conn(conn):
        return Kassa._wiki_index_conn(conn, False)

    @staticmethod
    def _match_market_meta(name, clothes_index, items_index):
        """(категория, мета) для позиции: совпадение с is_clothes=0 — всегда Предметы."""
        item_meta = match_clothes_catalog(name, items_index)
        if item_meta:
            return "items", item_meta
        clothes_meta = match_clothes_catalog(name, clothes_index)
        if clothes_meta:
            return CLOTHES_CATEGORY, clothes_meta
        return None

    @staticmethod
    def _retag_clothes_conn(conn):
        """Жёстко разметить: Одежда — только is_clothes=1, Предметы — всё остальное."""
        clothes_index = Kassa._clothes_index_conn(conn)
        items_index = Kassa._items_index_conn(conn)
        rows = conn.execute(
            "SELECT id, item_name, category, image_url, sub_category, gender "
            "FROM market_prices WHERE category IN ('items', ?) "
            "AND COALESCE(item_name,'')<>''", (CLOTHES_CATEGORY,)).fetchall()
        pending = []
        changed = 0
        cur = conn.cursor()
        for row in rows:
            name = row["item_name"]
            matched = Kassa._match_market_meta(name, clothes_index, items_index)
            if matched and matched[0] == CLOTHES_CATEGORY:
                meta = matched[1]
                sub = meta["sub_category"] or clothes_type_of(name) or "Одежда"
                gender = meta["gender"] or clothes_gender(name)
                url = meta["url"] or row["image_url"] or ""
                new_category = CLOTHES_CATEGORY
            else:
                new_category = "items"
                sub = gender = ""
                url = ((matched[1] if matched else {}).get("url")
                       or row["image_url"] or "")
            if (row["category"] != new_category
                    or row["sub_category"] != sub
                    or row["gender"] != gender
                    or (url and row["image_url"] != url)):
                pending.append((new_category, sub, gender, url, row["id"]))
                changed += 1
                if len(pending) >= 500:
                    cur.executemany(
                        "UPDATE market_prices SET category=?, sub_category=?, "
                        "gender=?, image_url=? WHERE id=?", pending)
                    pending = []
                    time.sleep(0.03)
        if pending:
            cur.executemany(
                "UPDATE market_prices SET category=?, sub_category=?, "
                "gender=?, image_url=? WHERE id=?", pending)
        return changed

    def _market_tag_clothes(self):
        """Разметка одежды в market_prices по каталогу Wiki (в т.ч. при запуске)."""
        try:
            self._retag_clothes_conn(self.db)
            self.db.commit()
        except sqlite3.Error:
            pass

    def market_tag_clothes_bg(self):
        """То же обновление категории «Одежда», но из фонового потока (WAL)."""
        conn = self._connect_external()
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            changed = self._retag_clothes_conn(conn)
            conn.commit()
            return changed
        finally:
            conn.close()

    def _repair_wiki_names(self, conn=None):
        """Старые имена Wiki с битой кодировкой -> нормальные русские названия."""
        db = conn or self.db
        try:
            rows = db.execute(
                "SELECT name_key, name, url, source, updated_at, gender, type, "
                "sub_category, is_clothes, wiki_price, wiki_currency, gov_allowed "
                "FROM wiki_images_map").fetchall()
            broken = []
            for r in rows:
                fixed = fix_mojibake(r["name"])
                if fixed and fixed != r["name"]:
                    kind = r["sub_category"] or r["type"]
                    broken.append((r["name_key"], wiki_image_key(fixed), fixed,
                                   r["url"], r["source"], r["updated_at"],
                                   r["gender"], r["type"], kind,
                                   int(r["is_clothes"] or 0),
                                   int(r["wiki_price"] or 0),
                                   r["wiki_currency"] or "",
                                   r["gov_allowed"] or ""))
            if not broken:
                return
            deletes = [(item[0],) for item in broken]
            inserts = [(item[1], item[2], item[3], item[4], item[5], item[6],
                        item[7], item[8], item[9], item[10], item[11], item[12])
                       for item in broken]
            cur = db.cursor()
            for start in range(0, len(broken), 500):
                end = start + 500
                cur.executemany(
                    "DELETE FROM wiki_images_map WHERE name_key=?",
                    deletes[start:end])
                cur.executemany(
                    "INSERT OR REPLACE INTO wiki_images_map"
                    "(name_key, name, url, source, updated_at, gender, type, "
                    "sub_category, is_clothes, wiki_price, wiki_currency, "
                    "gov_allowed) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    inserts[start:end])
                if end < len(broken):
                    time.sleep(0.03)
            db.commit()
        except sqlite3.Error:
            pass

    CATALOG_MIGRATED_V = "4.2"

    def startup_maintenance_bg(self):
        """Тяжёлая разметка каталога Вики/одежды — в фоновом потоке после старта."""
        conn = self._connect_external()
        try:
            row = conn.execute(
                "SELECT value FROM settings WHERE key='catalog_migrated_v'"
            ).fetchone()
            if row is not None and str(row["value"]) == self.CATALOG_MIGRATED_V:
                return 0        # уже размечено в 4.2 — старт без нагрузки
            conn.execute("PRAGMA journal_mode=WAL")
            self._repair_wiki_names(conn)
            changed = Kassa._retag_clothes_conn(conn)
            conn.execute(
                "INSERT INTO settings(key, value) VALUES('catalog_migrated_v', ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (self.CATALOG_MIGRATED_V,))
            conn.commit()
            return changed
        except sqlite3.Error:
            return 0
        finally:
            conn.close()

    def close(self):
        self.db.commit()
        self.db.close()

    def reset_all(self):
        """Сброс к первому запуску: история, цены, фото-каталог, правила, настройки."""
        with self.db:
            for table in ("ops", "sessions", "online", "market_prices",
                          "wiki_images_map", "rules", "settings", "assets"):
                self.db.execute(f"DELETE FROM {table}")
            self.db.execute("UPDATE state SET value=0")
            self.db.execute(
                "INSERT INTO settings(key, value) VALUES('overlay_on', '0')")
        self.db.commit()

    # --- деньги ---
    def balance(self, acc):
        row = self.db.execute("SELECT value FROM state WHERE key=?", (acc,)).fetchone()
        return row["value"] if row else 0

    def set_balance(self, acc, value):
        self.db.execute("UPDATE state SET value=? WHERE key=?", (int(value), acc))
        self.db.commit()

    def _apply(self, account, delta):
        self.db.execute("UPDATE state SET value = value + ? WHERE key = ?", (delta, account))

    # --- настройки ---
    def get_setting(self, key, default=None):
        row = self.db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default

    def set_setting(self, key, value):
        self.db.execute(
            "INSERT INTO settings(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, str(value)))
        self.db.commit()

    # --- маркетплейс: кэш цен в своей базе ---
    def _connect_external(self):
        """Отдельное соединение для фоновых потоков (WAL + busy_timeout)."""
        conn = sqlite3.connect(str(self.path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout=15000")
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.create_function("py_lower", 1, lambda text: (text or "").lower())
        conn.create_function("py_key", 1, lambda text: wiki_image_key(text) or "")
        return conn

    @staticmethod
    def _market_save_conn(conn, server_id, category, rows):
        ts = now()
        is_items = category in ("items", CLOTHES_CATEGORY)
        clothes_index = items_index = None
        if is_items:
            clothes_index = Kassa._clothes_index_conn(conn)
            items_index = Kassa._items_index_conn(conn)
        data = []
        for row in rows:
            if not row["item_name"]:
                continue
            row_category = category
            sub_category = gender = ""
            image_url = row.get("image_url") or ""
            if is_items:
                matched = Kassa._match_market_meta(
                    row["item_name"], clothes_index, items_index)
                if matched:
                    meta_category, meta = matched
                    if meta_category == CLOTHES_CATEGORY:
                        row_category = CLOTHES_CATEGORY
                        sub_category = (meta["sub_category"]
                                        or clothes_type_of(row["item_name"]))
                        gender = (meta["gender"]
                                  or clothes_gender(row["item_name"]))
                    image_url = meta["url"] or image_url
            data.append((server_id, row_category, row["item_name"],
                         row["min_price"], row["avg_price"], row["max_price"],
                         row["listings_count"], image_url,
                         row.get("item_id") or "", sub_category, gender, ts))
        # Одна пакетная транзакция: DELETE + executemany всех позиций сразу.
        with conn:
            cursor = conn.cursor()
            if is_items:
                cursor.execute(
                    "DELETE FROM market_prices WHERE server_id=? AND category IN (?,?)",
                    (server_id, "items", CLOTHES_CATEGORY))
            else:
                cursor.execute(
                    "DELETE FROM market_prices WHERE server_id=? AND category=?",
                    (server_id, category))
            cursor.executemany(
                "INSERT OR REPLACE INTO market_prices(server_id, category, item_name, "
                "min_price, avg_price, max_price, listings_count, image_url, item_id, "
                "sub_category, gender, updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", data)

    def market_save(self, server_id, category, rows):
        self._market_save_conn(self.db, server_id, category, rows)

    def market_save_bg(self, server_id, category, rows):
        """Запись цен из фонового потока сбора — не блокирует GUI."""
        conn = self._connect_external()
        try:
            self._market_save_conn(conn, server_id, category, rows)
        finally:
            conn.close()

    def market_updated(self, server_id, category=None):
        sql = "SELECT MAX(updated_at) v FROM market_prices WHERE server_id=?"
        args = [server_id]
        if category:
            sql += " AND category=?"
            args.append(category)
        row = self.db.execute(sql, args).fetchone()
        return row["v"] if row else None

    def market_is_fresh(self, server_id, minutes=MARKET_CACHE_MINUTES):
        row = self.db.execute(
            "SELECT MAX(updated_at) v, COUNT(DISTINCT category) c "
            "FROM market_prices WHERE server_id=?", (server_id,)).fetchone()
        if not row or not row["v"] or row["c"] < len(MARKET_CATEGORIES):
            return False
        try:
            stamp = datetime.strptime(row["v"], TS)
        except ValueError:
            return False
        return datetime.now() - stamp < timedelta(minutes=minutes)

    def market_search(self, server_id, query="", limit=None, category=None):
        """Строки кэша; category — код, «storage» или список/кортеж кодов."""
        sql, args = "SELECT * FROM market_prices WHERE server_id=?", [server_id]
        if category:
            if isinstance(category, str):
                cats = list(MARKET_FILTER_CATEGORIES.get(category, (category,)))
            else:
                cats = [c for c in category if c]
            if cats:
                sql += " AND category IN (%s)" % ",".join("?" * len(cats))
                args.extend(cats)
        if query:
            sql += " AND py_lower(item_name) LIKE ?"
            args.append(f"%{query.lower()}%")
        sql += " ORDER BY avg_price DESC"
        if limit is not None:
            sql += " LIMIT ?"
            args.append(int(limit))
        return self.db.execute(sql, args).fetchall()

    def market_user_purchases(self):
        """Нормализованное имя -> (последняя цена покупки, дата) из ручных расходов."""
        result = {}
        rows = self.db.execute(
            "SELECT item, amount, ts FROM ops WHERE kind='out' "
            f"AND COALESCE(item,'')!='' AND category IN {MARKET_OP_SQL} "
            "ORDER BY ts, id").fetchall()
        for row in rows:
            key = market_item_key(row["item"])
            if key:
                result[key] = (int(row["amount"] or 0), row["ts"])
        return result

    def market_user_purchase_stats(self):
        """Нормализованное имя -> {avg, count, last, last_ts} по своим покупкам."""
        grouped = {}
        rows = self.db.execute(
            "SELECT item, amount, ts FROM ops WHERE kind='out' "
            f"AND COALESCE(item,'')!='' AND category IN {MARKET_OP_SQL} "
            "ORDER BY ts, id").fetchall()
        for row in rows:
            key = market_item_key(row["item"])
            amount = int(row["amount"] or 0)
            if not key or amount <= 0:
                continue
            group = grouped.setdefault(key, {"total": 0, "count": 0,
                                             "last": 0, "last_ts": ""})
            group["total"] += amount
            group["count"] += 1
            group["last"] = amount
            group["last_ts"] = row["ts"]
        return {key: {"avg": group["total"] / group["count"],
                      "count": group["count"], "last": group["last"],
                      "last_ts": group["last_ts"]}
                for key, group in grouped.items()}

    # --- фото-каталог Wiki Majestic RP ---
    def wiki_images_save_bg(self, mapping, source="wiki-catalog"):
        conn = self._connect_external()
        ts = now()
        saved = 0
        try:
            rich, plain = [], []
            for name, value in (mapping or {}).items():
                key = wiki_image_key(name)
                if not key:
                    continue
                if isinstance(value, dict):
                    url = str(value.get("url") or "").strip()
                    if not url.startswith(("http://", "https://")):
                        continue
                    gender = str(value.get("gender") or "").strip()
                    kind = str(value.get("type") or "").strip()
                    sub = str(value.get("sub_category") or kind or "").strip()
                    clothes = 1 if value.get("is_clothes") else 0
                    try:
                        wiki_price = max(0, int(value.get("wiki_price") or 0))
                    except (TypeError, ValueError):
                        wiki_price = 0
                    wiki_currency = str(value.get("wiki_currency") or "").strip()
                    if not wiki_price:
                        wiki_currency = ""
                    elif wiki_currency not in ("MC", "$"):
                        wiki_currency = "$"
                    gov_allowed = str(value.get("gov_allowed") or "").strip()
                    is_vehicle = 1 if value.get("is_vehicle") else 0
                    vcol = lambda k: str(value.get(k) or "").strip()
                    rich.append((key, str(name).strip(), url, source, ts, gender,
                                 kind, sub, clothes, is_vehicle, vcol("vehicle_class"),
                                 vcol("max_speed"), vcol("trunk"), vcol("fuel"),
                                 wiki_price, wiki_currency, gov_allowed))
                else:
                    url = str(value or "").strip()
                    if url.startswith(("http://", "https://")):
                        plain.append((key, str(name).strip(), url, source, ts))
            conn.executemany(
                "INSERT INTO wiki_images_map"
                "(name_key, name, url, source, updated_at, gender, type, "
                "sub_category, is_clothes, is_vehicle, vehicle_class, "
                "max_speed, trunk, fuel, wiki_price, wiki_currency, "
                "gov_allowed) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(name_key) DO UPDATE SET "
                "name=excluded.name, url=excluded.url, source=excluded.source, "
                "updated_at=excluded.updated_at, "
                "gender=excluded.gender, type=excluded.type, "
                "sub_category=excluded.sub_category, "
                "is_clothes=excluded.is_clothes, "
                "is_vehicle=excluded.is_vehicle, "
                "vehicle_class=excluded.vehicle_class, "
                "max_speed=excluded.max_speed, trunk=excluded.trunk, "
                "fuel=excluded.fuel, "
                "wiki_price=excluded.wiki_price, "
                "wiki_currency=excluded.wiki_currency, "
                "gov_allowed=excluded.gov_allowed",
                rich)
            # Строковое значение (только URL) не затирает метаданные из JSON.
            conn.executemany(
                "INSERT INTO wiki_images_map"
                "(name_key, name, url, source, updated_at) VALUES(?,?,?,?,?) "
                "ON CONFLICT(name_key) DO UPDATE SET "
                "name=excluded.name, url=excluded.url, source=excluded.source, "
                "updated_at=excluded.updated_at",
                plain)
            if rich or plain:
                self._retag_clothes_conn(conn)
                conn.commit()
                saved = len(rich) + len(plain)
            return saved
        finally:
            conn.close()

    def wiki_image_url(self, name):
        key = wiki_image_key(name)
        if not key:
            return ""
        row = self.db.execute(
            "SELECT url FROM wiki_images_map WHERE name_key=?", (key,)).fetchone()
        if row:
            return row["url"]
        try:
            meta = match_clothes_catalog(name, self._clothes_index_conn(self.db))
        except sqlite3.Error:
            return ""
        return meta["url"] if meta else ""

    def wiki_gov_allowed(self, name):
        key = wiki_image_key(name)
        if not key:
            return ""
        try:
            row = self.db.execute(
                "SELECT gov_allowed FROM wiki_images_map WHERE name_key=?",
                (key,)).fetchone()
        except sqlite3.Error:
            return ""
        return (row["gov_allowed"] or "") if row else ""

    def wiki_images_load_seed(self, path=None):
        """Мгновенно залить стартовый каталог одежды в пустую wiki_images_map."""
        try:
            if self.wiki_images_count() > 0:
                return 0
        except sqlite3.Error:
            return 0
        seed_path = Path(path) if path else resource_path(CLOTHES_SEED_NAME)
        if not seed_path.exists():
            return 0
        try:
            with gzip.open(seed_path, "rt", encoding="utf-8") as fh:
                payload = json.load(fh)
        except (OSError, ValueError, EOFError):
            return 0
        if isinstance(payload, dict) and isinstance(payload.get("items"), dict):
            mapping = payload["items"]
            seed_ts = str(payload.get("updated_at") or "").strip()
        else:
            mapping = payload
            seed_ts = ""
        if not isinstance(mapping, dict) or not mapping:
            return 0
        ts = seed_ts if len(seed_ts) >= 19 else now()
        rows = []
        for name, value in mapping.items():
            if not isinstance(value, dict):
                continue
            url = str(value.get("url") or "").strip()
            key = wiki_image_key(name)
            if not key or not url.startswith(("http://", "https://")):
                continue
            kind = str(value.get("type") or "").strip()
            try:
                wiki_price = max(0, int(value.get("wiki_price") or 0))
            except (TypeError, ValueError):
                wiki_price = 0
            rows.append((
                key, str(name).strip(), url, "wiki-seed", ts,
                str(value.get("gender") or "").strip(), kind,
                str(value.get("sub_category") or kind or "").strip(),
                1 if value.get("is_clothes") else 0, wiki_price,
                str(value.get("wiki_currency") or "").strip(),
                str(value.get("gov_allowed") or "").strip()))
        if not rows:
            return 0
        try:
            self.db.executemany(
                "INSERT OR IGNORE INTO wiki_images_map"
                "(name_key, name, url, source, updated_at, gender, type, "
                "sub_category, is_clothes, wiki_price, wiki_currency, "
                "gov_allowed) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", rows)
            self.db.commit()
            self._retag_clothes_conn(self.db)
            self.db.commit()
        except sqlite3.Error:
            return 0
        return len(rows)

    def wiki_images_count(self):
        row = self.db.execute("SELECT COUNT(*) n FROM wiki_images_map").fetchone()
        return row["n"] if row else 0

    def wiki_images_updated(self):
        row = self.db.execute("SELECT MAX(updated_at) v FROM wiki_images_map").fetchone()
        return row["v"] if row else None

    def market_lookup(self, server_id, item_name):
        key = market_item_key(item_name)
        if not key:
            return None
        row = self.db.execute(
            "SELECT * FROM market_prices WHERE server_id=? AND py_lower(item_name)=? "
            "ORDER BY avg_price DESC LIMIT 1", (server_id, key)).fetchone()
        if row:
            return row
        return self.db.execute(
            "SELECT * FROM market_prices WHERE server_id=? AND py_lower(item_name) LIKE ? "
            "ORDER BY LENGTH(item_name) LIMIT 1",
            (server_id, f"%{key}%")).fetchone()

    def market_compare(self, item_name, category=None):
        sql = "SELECT * FROM market_prices WHERE py_lower(item_name)=py_lower(?)"
        args = [item_name]
        if category:
            sql += " AND category=?"
            args.append(category)
        sql += " ORDER BY server_id"
        return self.db.execute(sql, args).fetchall()

    def market_prices_for_lookup(self, server_id):
        """Словарь «название в нижнем регистре -> средняя цена» для быстрой сверки истории."""
        prices = {}
        for row in self.db.execute(
                "SELECT item_name, avg_price FROM market_prices WHERE server_id=?",
                (server_id,)):
            key = (row["item_name"] or "").strip().lower()
            if row["avg_price"] > prices.get(key, 0):
                prices[key] = row["avg_price"]
        return prices

    def market_image_any(self, item_name, category=None):
        """Фото той же позиции с любого сервера (в базе бывают строки без image_url)."""
        if not item_name:
            return ""
        try:
            cats = (("items", CLOTHES_CATEGORY)
                    if category in ("items", CLOTHES_CATEGORY) else None)
            sql = ("SELECT image_url FROM market_prices WHERE item_name=? "
                   "AND image_url!=''")
            args = [item_name]
            if category and not cats:
                sql += " AND category=?"
                args.append(category)
            elif cats:
                sql += " AND category IN (?,?)"
                args.extend(cats)
            row = self.db.execute(sql + " LIMIT 1", args).fetchone()
            if not row:
                sql2 = ("SELECT image_url FROM market_prices "
                        "WHERE py_lower(item_name)=py_lower(?) AND image_url!=''")
                args2 = [item_name]
                if category and not cats:
                    sql2 += " AND category=?"
                    args2.append(category)
                elif cats:
                    sql2 += " AND category IN (?,?)"
                    args2.extend(cats)
                row = self.db.execute(sql2 + " ORDER BY id DESC LIMIT 1",
                                      args2).fetchone()
            return row["image_url"] if row else ""
        except sqlite3.Error:
            return ""

    def market_counts(self, server_id):
        return self.db.execute(
            "SELECT category, COUNT(*) n, MAX(updated_at) ts FROM market_prices "
            "WHERE server_id=? GROUP BY category", (server_id,)).fetchall()

    @staticmethod
    def _market_purchases_conn(conn):
        grouped = {}
        for row in conn.execute(
                "SELECT item, amount, ts FROM ops WHERE kind='out' "
                f"AND COALESCE(item,'')!='' AND category IN {MARKET_OP_SQL} "
                "ORDER BY ts, id"):
            key = market_item_key(row["item"])
            amount = int(row["amount"] or 0)
            if not key or amount <= 0:
                continue
            g = grouped.setdefault(key, {"total": 0, "count": 0, "last": 0, "last_ts": ""})
            g["total"] += amount
            g["count"] += 1
            g["last"] = amount
            g["last_ts"] = row["ts"]
        return {key: {"avg": g["total"] / g["count"], "count": g["count"],
                      "last": g["last"], "last_ts": g["last_ts"]}
                for key, g in grouped.items()}

    def market_page(self, server_id, query="", filter_key="all", sort="avg_price",
                    desc=True, limit=MARKET_MAX_ROWS,
                    clothes_gender="all", clothes_type="all",
                    clothes_gov=False):
        """Таблица цен + покупки + карта фото одним фоновым чтением (своё соединение)."""
        conn = self._connect_external()
        try:
            if filter_key == "clothes":
                return self._market_clothes_page(
                    conn, server_id, query, sort, desc, limit,
                    clothes_gender, clothes_type, clothes_gov)
            if filter_key == "vehicles":
                return self._market_vehicles_page(
                    conn, server_id, query, sort, desc, limit)
            cats = MARKET_FILTER_CATEGORIES.get(filter_key)
            where, args = "server_id=?", [server_id]
            if cats:
                where += " AND category IN (%s)" % ",".join("?" * len(cats))
                args.extend(cats)
            if query:
                where += " AND py_lower(item_name) LIKE ?"
                args.append(f"%{query.lower()}%")
            col = sort if sort in MARKET_SORT_COLUMNS else "avg_price"
            order = ("py_lower(item_name)" if col == "item_name"
                     else "py_lower(category)" if col == "category" else col)
            direction = "DESC" if desc else "ASC"
            total = conn.execute(
                f"SELECT COUNT(*) n FROM market_prices WHERE {where}",
                args).fetchone()["n"]
            rows = conn.execute(
                f"SELECT * FROM market_prices WHERE {where} "
                f"ORDER BY {order} {direction}, py_lower(item_name) ASC LIMIT ?",
                args + [int(limit)]).fetchall()
            updated = conn.execute(
                f"SELECT MAX(updated_at) v FROM market_prices WHERE {where}",
                args).fetchone()["v"]
            keys = sorted({
                wiki_image_key(r["item_name"]) for r in rows
                if r["item_name"] and wiki_image_key(r["item_name"])})
            wiki = {}
            for start in range(0, len(keys), 400):
                chunk = keys[start:start + 400]
                sql = ("SELECT name_key, url FROM wiki_images_map "
                       "WHERE name_key IN (%s)" % ",".join("?" * len(chunk)))
                wiki.update({r["name_key"]: r["url"]
                             for r in conn.execute(sql, chunk)})
            return {"rows": [dict(r) for r in rows], "total": total,
                    "updated": updated, "purchases": self._market_purchases_conn(conn),
                    "wiki": wiki, "limit": int(limit)}
        finally:
            conn.close()

    def _market_clothes_page(self, conn, server_id, query, sort, desc, limit,
                             gender="all", kind="all", gov_only=False):
        """Одежда: весь каталог Wiki (is_clothes=1) + цены сервера или Wiki."""
        catalog = []
        by_key, variants = {}, {}
        for r in conn.execute(
                "SELECT name_key, name, url, gender, "
                "COALESCE(NULLIF(sub_category,''), type) sub_category, "
                "wiki_price, wiki_currency, gov_allowed "
                "FROM wiki_images_map WHERE is_clothes=1"):
            name = (r["name"] or "").strip()
            if not name:
                continue
            entry = {
                "name_key": r["name_key"], "name": name,
                "url": r["url"] or "", "gender": r["gender"] or "",
                "sub_category": r["sub_category"] or "",
                "wiki_price": int(r["wiki_price"] or 0),
                "wiki_currency": r["wiki_currency"] or "",
                "gov_allowed": r["gov_allowed"] or "", "market": None}
            catalog.append(entry)
            by_key[r["name_key"]] = entry
            for variant in (clothes_match_key(name), clothes_base_key(name)):
                if variant:
                    variants.setdefault(variant, entry)
        used = set()
        unmatched = []
        for r in conn.execute(
                "SELECT * FROM market_prices WHERE server_id=? "
                "AND category IN (?,?)",
                (server_id, "items", CLOTHES_CATEGORY)):
            item = dict(r)
            name = item.get("item_name") or ""
            entry = by_key.get(wiki_image_key(name))
            if entry is None:
                for variant in (clothes_match_key(name),
                                clothes_base_key(name)):
                    entry = variants.get(variant)
                    if entry is not None:
                        break
            if entry is None:
                unmatched.append(item)
            elif id(entry) not in used:
                used.add(id(entry))
                entry["market"] = item
        rows = []
        needle = (query or "").strip().lower()
        for entry in catalog:
            name = entry["name"]
            market = entry["market"]
            market_priced = market is not None and any(
                int(market.get(col) or 0) > 0
                for col in ("min_price", "avg_price", "max_price"))
            if market is not None:
                item = dict(market)
                # Рыночная цена важнее; если продаж нет — цена из карточки Wiki.
                if not market_priced:
                    wp = entry["wiki_price"]
                    item["min_price"] = item["avg_price"] = item["max_price"] = wp
                if not item.get("image_url") and entry["url"]:
                    item["image_url"] = entry["url"]
            else:
                wp = entry["wiki_price"]
                item = {
                    "item_name": name, "category": CLOTHES_CATEGORY,
                    "server_id": server_id, "min_price": wp,
                    "avg_price": wp, "max_price": wp, "listings_count": 0,
                    "image_url": entry["url"], "item_id": "",
                    "sub_category": entry["sub_category"],
                    "gender": entry["gender"], "updated_at": ""}
            item["wiki_price"] = entry["wiki_price"]
            item["wiki_currency"] = entry["wiki_currency"]
            item["price_source"] = (
                "wiki" if entry["wiki_price"] and not market_priced
                else "market" if market is not None else "none")
            item["category"] = CLOTHES_CATEGORY
            got_gender = (item.get("gender") or entry["gender"]
                          or clothes_gender(name))
            got_kind = (item.get("sub_category") or entry["sub_category"]
                        or clothes_type_of(name) or "Одежда")
            item["gender"] = got_gender
            item["sub_category"] = got_kind
            item["gov_allowed"] = entry["gov_allowed"]
            if gender in ("male", "female") and got_gender != gender:
                continue
            if kind and kind != "all" and got_kind != kind:
                continue
            if gov_only and item["gov_allowed"] != "Разрешено":
                continue
            if needle and needle not in name.lower():
                continue
            rows.append(item)
        # Рыночные строки категории «Одежда» без пары в каталоге не теряем.
        for market in unmatched:
            if market.get("category") != CLOTHES_CATEGORY:
                continue
            name = market.get("item_name") or ""
            got_gender = market.get("gender") or clothes_gender(name)
            got_kind = (market.get("sub_category") or clothes_type_of(name)
                        or "Одежда")
            market["gender"] = got_gender
            market["sub_category"] = got_kind
            market["gov_allowed"] = market.get("gov_allowed") or ""
            market.setdefault("wiki_price", 0)
            market.setdefault("wiki_currency", "")
            market.setdefault("price_source", "market")
            if gender in ("male", "female") and got_gender != gender:
                continue
            if kind and kind != "all" and got_kind != kind:
                continue
            if gov_only and market["gov_allowed"] != "Разрешено":
                continue
            if needle and needle not in name.lower():
                continue
            rows.append(market)
        col = sort if sort in MARKET_SORT_COLUMNS else "avg_price"
        if col in ("item_name", "category"):
            key_func = lambda r: str(r.get(col) or "").lower()
        else:
            key_func = lambda r: r.get(col) or 0
        rows.sort(key=lambda r: str(r.get("item_name") or "").lower())
        rows.sort(key=key_func, reverse=bool(desc))
        updated = max((r.get("updated_at") or "" for r in rows), default="")
        total = len(rows)
        rows = rows[:int(limit)]
        wiki_urls = {}
        for item in rows:
            key = wiki_image_key(item.get("item_name") or "")
            url = item.get("image_url") or ""
            if key and url:
                wiki_urls[key] = url
        return {"rows": rows, "total": total, "updated": updated,
                "purchases": self._market_purchases_conn(conn),
                "wiki": wiki_urls, "limit": int(limit)}

    def _market_vehicles_page(self, conn, server_id, query, sort, desc, limit):
        """Транспорт: каталог Wiki (is_vehicle=1) + рыночные цены категории vehicles."""
        catalog = []
        by_key = {}
        for r in conn.execute(
                "SELECT name_key, name, url, sub_category, wiki_price, "
                "wiki_currency, vehicle_class, max_speed, trunk, fuel "
                "FROM wiki_images_map WHERE is_vehicle=1"):
            name = (r["name"] or "").strip()
            if not name:
                continue
            entry = {
                "name_key": r["name_key"], "name": name,
                "url": r["url"] or "", "sub_category": r["sub_category"] or "",
                "wiki_price": int(r["wiki_price"] or 0),
                "wiki_currency": r["wiki_currency"] or "",
                "vehicle_class": r["vehicle_class"] or "",
                "max_speed": r["max_speed"] or "",
                "trunk": r["trunk"] or "", "fuel": r["fuel"] or "",
                "market": None}
            catalog.append(entry)
            by_key[r["name_key"]] = entry
        catalog_lower = [(entry["name"].lower(), entry) for entry in catalog]
        used = set()
        unmatched = []
        for r in conn.execute(
                "SELECT * FROM market_prices WHERE server_id=? "
                "AND category='vehicles'", (server_id,)):
            item = dict(r)
            name = item.get("item_name") or ""
            entry = by_key.get(wiki_image_key(name))
            if entry is None:
                low = name.lower()
                for cat_name, cand in catalog_lower:
                    if low and (low in cat_name or cat_name in low):
                        entry = cand
                        break
            if entry is None:
                unmatched.append(item)
            elif id(entry) not in used:
                used.add(id(entry))
                entry["market"] = item
        rows = []
        needle = (query or "").strip().lower()
        for entry in catalog:
            name = entry["name"]
            market = entry["market"]
            market_priced = market is not None and any(
                int(market.get(col) or 0) > 0
                for col in ("min_price", "avg_price", "max_price"))
            if market is not None:
                item = dict(market)
                if not market_priced:
                    wp = entry["wiki_price"]
                    item["min_price"] = item["avg_price"] = item["max_price"] = wp
                if not item.get("image_url") and entry["url"]:
                    item["image_url"] = entry["url"]
            else:
                wp = entry["wiki_price"]
                item = {
                    "item_name": name, "category": "vehicles",
                    "server_id": server_id, "min_price": wp, "avg_price": wp,
                    "max_price": wp, "listings_count": 0,
                    "image_url": entry["url"], "item_id": "",
                    "sub_category": entry["sub_category"], "gender": "",
                    "updated_at": ""}
            item["category"] = "vehicles"
            item["wiki_price"] = entry["wiki_price"]
            item["wiki_currency"] = entry["wiki_currency"]
            item["price_source"] = (
                "wiki" if entry["wiki_price"] and not market_priced
                else "market" if market is not None else "none")
            item["sub_category"] = (item.get("sub_category")
                                    or entry["sub_category"])
            item["vehicle_class"] = entry["vehicle_class"]
            item["max_speed"] = entry["max_speed"]
            item["trunk"] = entry["trunk"]
            item["fuel"] = entry["fuel"]
            if needle and needle not in name.lower():
                continue
            rows.append(item)
        for market in unmatched:
            name = market.get("item_name") or ""
            market.setdefault("wiki_price", 0)
            market.setdefault("wiki_currency", "")
            market.setdefault("price_source", "market")
            if needle and needle not in name.lower():
                continue
            rows.append(market)
        col = sort if sort in MARKET_SORT_COLUMNS else "avg_price"
        if col in ("item_name", "category"):
            key_func = lambda r: str(r.get(col) or "").lower()
        else:
            key_func = lambda r: r.get(col) or 0
        rows.sort(key=lambda r: str(r.get("item_name") or "").lower())
        rows.sort(key=key_func, reverse=bool(desc))
        updated = max((r.get("updated_at") or "" for r in rows), default="")
        total = len(rows)
        rows = rows[:int(limit)]
        wiki_urls = {}
        for item in rows:
            key = wiki_image_key(item.get("item_name") or "")
            url = item.get("image_url") or ""
            if key and url:
                wiki_urls[key] = url
        return {"rows": rows, "total": total, "updated": updated,
                "purchases": self._market_purchases_conn(conn),
                "wiki": wiki_urls, "limit": int(limit)}

    def market_compare_bg(self, item_name, category=None):
        conn = self._connect_external()
        try:
            sql = "SELECT * FROM market_prices WHERE py_lower(item_name)=py_lower(?)"
            args = [item_name]
            if category:
                sql += " AND category=?"
                args.append(category)
            return [dict(r) for r in conn.execute(sql + " ORDER BY server_id", args)]
        finally:
            conn.close()

    def wiki_status_bg(self):
        conn = self._connect_external()
        try:
            row = conn.execute(
                "SELECT COUNT(*) n, MAX(updated_at) v FROM wiki_images_map").fetchone()
            return (row["n"] if row else 0), (row["v"] if row else None)
        finally:
            conn.close()

    def ops_page(self, since=None, search="", kind=None, account=None,
                 category=None, server="RU1"):
        """История с фильтрами и вердиктами «к средней» (своё соединение)."""
        conn = self._connect_external()
        try:
            sql, args = "SELECT * FROM ops WHERE 1=1", []
            if since:
                sql += " AND ts >= ?"
                args.append(since)
            if search:
                sql += " AND (COALESCE(item,'') LIKE ? OR COALESCE(category,'') LIKE ?)"
                args += [f"%{search}%"] * 2
            if kind in ("in", "out"):
                sql += " AND kind=?"
                args.append(kind)
            if account in ("cash", "bank"):
                sql += " AND account=?"
                args.append(account)
            if category:
                sql += " AND category=?"
                args.append(category)
            db_rows = conn.execute(sql + " ORDER BY id DESC", args).fetchall()
            prices = {}
            for row in conn.execute(
                    "SELECT item_name, avg_price FROM market_prices WHERE server_id=?",
                    (server,)):
                key = (row["item_name"] or "").strip().lower()
                if row["avg_price"] > prices.get(key, 0):
                    prices[key] = row["avg_price"]
            out, inc, exp = [], 0, 0
            for r in db_rows:
                if r["category"] != NEUTRAL_TRANSFER_CATEGORY:
                    if r["kind"] == "in":
                        inc += r["amount"]
                    else:
                        exp += r["amount"]
                comparison, good = "—", None
                if (r["kind"] == "out" and r["item"] and r["item"] != "Авто"
                        and r["category"] in MARKET_OP_CATEGORIES):
                    key = market_item_key(r["item"])
                    avg = prices.get(key, 0)
                    if not avg and key and key not in prices:
                        found = conn.execute(
                            "SELECT avg_price FROM market_prices WHERE server_id=? "
                            "AND py_lower(item_name)=? ORDER BY avg_price DESC LIMIT 1",
                            (server, key)).fetchone()
                        if not found:
                            found = conn.execute(
                                "SELECT avg_price FROM market_prices WHERE server_id=? "
                                "AND py_lower(item_name) LIKE ? "
                                "ORDER BY LENGTH(item_name) ASC LIMIT 1",
                                (server, f"%{key}%")).fetchone()
                        avg = int(found["avg_price"] or 0) if found else 0
                        prices[key] = avg     # кэшируем и промах: не ищем повторно
                    if avg:
                        qty_match = re.search(r"×\s*(\d{1,4})\s*$", r["item"] or "")
                        qty = max(1, int(qty_match.group(1))) if qty_match else 1
                        comparison, good = market_verdict(
                            r["amount"] / qty, avg)
                out.append({"row": dict(r), "comparison": comparison, "good": good})
            cats = [r["category"] for r in conn.execute(
                "SELECT DISTINCT category FROM ops WHERE COALESCE(category,'')!='' "
                "ORDER BY category")]
            return {"rows": out, "inc": inc, "exp": exp, "categories": cats}
        finally:
            conn.close()

    def stats_rate_data(self, since, start_day, end_day):
        """Доход за период и секунды онлайна за [start_day, end_day) — фоном."""
        conn = self._connect_external()
        try:
            inc = conn.execute(
                "SELECT COALESCE(SUM(amount),0) v FROM ops WHERE ts >= ? "
                "AND kind='in' AND COALESCE(category,'')!=?",
                (since, NEUTRAL_TRANSFER_CATEGORY)).fetchone()["v"]
            start = f"{start_day.isoformat()} 00:00:00"
            end = f"{end_day.isoformat()} 00:00:00"
            rows = conn.execute(
                "SELECT started_at, ended_at FROM online "
                "WHERE (ended_at IS NULL OR ended_at >= ?) AND started_at < ? "
                "UNION ALL SELECT started_at, ended_at FROM sessions "
                "WHERE (ended_at IS NULL OR ended_at >= ?) AND started_at < ? "
                "ORDER BY started_at", (start, end, start, end)).fetchall()
            secs, day = 0.0, start_day
            while day < end_day:
                secs += online_seconds(online_day_slices(rows, day))
                day += timedelta(days=1)
            return {"income": int(inc or 0), "seconds": float(secs)}
        finally:
            conn.close()

    # --- сессии ---
    def current_session(self):
        return self.db.execute(
            "SELECT * FROM sessions WHERE ended_at IS NULL ORDER BY id DESC LIMIT 1").fetchone()

    def start_session(self):
        if not self.current_session():
            self.db.execute("INSERT INTO sessions(started_at) VALUES (?)", (now(),))
            self.db.commit()

    def end_session(self):
        self.db.execute("UPDATE sessions SET ended_at=? WHERE ended_at IS NULL", (now(),))
        self.db.commit()

    # --- онлайн (время, когда запущена GTA) ---
    def current_online(self):
        return self.db.execute(
            "SELECT * FROM online WHERE ended_at IS NULL ORDER BY id DESC LIMIT 1").fetchone()

    def start_online(self):
        if not self.current_online():
            self.db.execute("INSERT INTO online(started_at) VALUES (?)", (now(),))
            self.db.commit()

    def end_online(self):
        self.db.execute("UPDATE online SET ended_at=? WHERE ended_at IS NULL", (now(),))
        self.db.commit()

    def discard_stale_open(self):
        """Незакрытые отрезки от упавшего запуска не должны съесть часы онлайна."""
        for table in ("online", "sessions"):
            self.db.execute(
                f"UPDATE {table} SET ended_at = started_at WHERE ended_at IS NULL")
        self.db.commit()

    def online_rows(self, start_day, end_day):
        start = f"{start_day.isoformat()} 00:00:00"
        end = f"{end_day.isoformat()} 00:00:00"
        # Старые сессии тоже считаются онлайном; пересечения склеиваются.
        return self.db.execute(
            "SELECT started_at, ended_at FROM online "
            "WHERE (ended_at IS NULL OR ended_at >= ?) AND started_at < ? "
            "UNION ALL "
            "SELECT started_at, ended_at FROM sessions "
            "WHERE (ended_at IS NULL OR ended_at >= ?) AND started_at < ? "
            "ORDER BY started_at", (start, end, start, end)).fetchall()

    def online_day(self, day):
        rows = self.online_rows(day, day + timedelta(days=1))
        spans = online_day_slices(rows, day)
        return spans, online_seconds(spans)

    def online_seconds_between(self, start_day, end_day):
        """Секунды онлайна за [start_day, end_day) — для $/час в статистике."""
        if end_day <= start_day:
            return 0.0
        rows = self.online_rows(start_day, end_day)
        total, day = 0.0, start_day
        while day < end_day:
            total += online_seconds(online_day_slices(rows, day))
            day += timedelta(days=1)
        return total

    # --- правила категорий ---
    def rules(self):
        return self.db.execute("SELECT * FROM rules ORDER BY pattern").fetchall()

    def add_rule(self, pattern, category):
        pattern = (pattern or "").strip()
        if pattern and category:
            self.db.execute("INSERT OR REPLACE INTO rules(pattern, category) VALUES(?,?)",
                            (pattern, category))
            self.db.commit()

    def delete_rule(self, pattern):
        self.db.execute("DELETE FROM rules WHERE pattern=?", (pattern,))
        self.db.commit()

    def rule_for(self, item):
        if not item:
            return None
        for r in self.db.execute(
                "SELECT pattern, category FROM rules ORDER BY LENGTH(pattern) DESC"):
            if r["pattern"] and r["pattern"].lower() in item.lower():
                return r["category"]
        return None

    # --- операции ---
    def add(self, kind, amount, account, category, item, source="manual",
            apply=True, ts=None):
        amount = abs(int(amount))
        category = self.rule_for(item) or category
        self.start_session()
        sid = self.current_session()["id"]
        self.db.execute(
            "INSERT INTO ops(ts, session_id, kind, amount, account, category, item, source) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (ts or now(), sid, kind, amount, account, category, item, source))
        if apply:
            self._apply(account, signed(kind, amount))
        self.db.commit()
        if source == "manual" and apply:
            self.last_manual = {"account": account, "delta": signed(kind, amount),
                                "ts": datetime.now()}
        return sid

    def update_op(self, op_id, kind, amount, account, category, item):
        row = self.db.execute("SELECT * FROM ops WHERE id=?", (op_id,)).fetchone()
        if not row:
            return None
        amount = abs(int(amount))
        category = self.rule_for(item) or category
        imported = row["source"] == "import"
        if not imported:
            self._apply(row["account"], -signed(row["kind"], row["amount"]))
        self.db.execute(
            "UPDATE ops SET kind=?, amount=?, account=?, category=?, item=? WHERE id=?",
            (kind, amount, account, category, item, op_id))
        if not imported:
            self._apply(account, signed(kind, amount))
        self.db.commit()
        if not imported and account == row["account"]:
            self.last_manual = {"account": account,
                                "delta": signed(kind, amount) - signed(row["kind"], row["amount"]),
                                "ts": datetime.now()}
        return True

    def last_op(self):
        return self.db.execute("SELECT * FROM ops ORDER BY id DESC LIMIT 1").fetchone()

    def delete_op(self, op_id):
        row = self.db.execute("SELECT * FROM ops WHERE id=?", (op_id,)).fetchone()
        if not row:
            return None
        if row["source"] != "import":
            self._apply(row["account"], -signed(row["kind"], row["amount"]))
        self.db.execute("DELETE FROM ops WHERE id=?", (op_id,))
        self.db.commit()
        return row

    def undo_last(self):
        row = self.last_op()
        return self.delete_op(row["id"]) if row else None

    def ops(self, since=None, search="", kind=None, account=None, category=None,
            limit=None):
        sql, args = "SELECT * FROM ops WHERE 1=1", []
        if since:
            sql += " AND ts >= ?"
            args.append(since)
        if search:
            sql += " AND (COALESCE(item,'') LIKE ? OR COALESCE(category,'') LIKE ?)"
            args += [f"%{search}%"] * 2
        if kind in ("in", "out"):
            sql += " AND kind=?"
            args.append(kind)
        if account in ("cash", "bank"):
            sql += " AND account=?"
            args.append(account)
        if category:
            sql += " AND category=?"
            args.append(category)
        sql += " ORDER BY id DESC"
        if limit is not None:
            sql += " LIMIT ?"
            args.append(int(limit))
        return self.db.execute(sql, args).fetchall()

    def categories(self):
        return [row["category"] for row in self.db.execute(
            "SELECT DISTINCT category FROM ops WHERE COALESCE(category,'')!='' "
            "ORDER BY category")]

    def _sum(self, where, args):
        where = f"({where}) AND COALESCE(category,'')!=?"
        args = tuple(args) + (NEUTRAL_TRANSFER_CATEGORY,)
        inc = self.db.execute(
            f"SELECT COALESCE(SUM(amount),0) v FROM ops WHERE {where} AND kind='in'",
            args).fetchone()["v"]
        exp = self.db.execute(
            f"SELECT COALESCE(SUM(amount),0) v FROM ops WHERE {where} AND kind='out'",
            args).fetchone()["v"]
        cnt = self.db.execute(
            f"SELECT COUNT(*) v FROM ops WHERE {where}", args).fetchone()["v"]
        return inc, exp, cnt

    def session_stats(self, sid):
        return self._sum("session_id=?", (sid,)) if sid else (0, 0, 0)

    def today_stats(self):
        return self._sum("ts >= ?", (today_start(),))

    def totals(self):
        return self._sum("1=1", ())

    def daily(self, days=14):
        start = (datetime.now() - timedelta(days=days - 1)).strftime("%Y-%m-%d 00:00:00")
        rows = self.db.execute(
            "SELECT substr(ts,1,10) d, kind, SUM(amount) t FROM ops "
            "WHERE ts >= ? AND COALESCE(category,'')!=? GROUP BY d, kind",
            (start, NEUTRAL_TRANSFER_CATEGORY)).fetchall()
        table = {}
        for r in rows:
            table.setdefault(r["d"], {"in": 0, "out": 0})[r["kind"]] = r["t"]
        out = []
        for i in range(days - 1, -1, -1):
            d = (datetime.now() - timedelta(days=i)).strftime("%Y-%m-%d")
            values = table.get(d, {"in": 0, "out": 0})
            out.append({"date": d, "in": values["in"], "out": values["out"]})
        return out

    def by_category(self, limit=8, since=None):
        where = ("WHERE ts >= ? AND COALESCE(category,'')!=?" if since
                 else "WHERE COALESCE(category,'')!=?")
        params = ((since, NEUTRAL_TRANSFER_CATEGORY) if since
                  else (NEUTRAL_TRANSFER_CATEGORY,))
        rows = self.db.execute(
            f"SELECT kind, COALESCE(category,'Другое') c, SUM(amount) t FROM ops "
            f"{where} GROUP BY kind, c ORDER BY t DESC", params).fetchall()
        inc = [(r["c"], r["t"]) for r in rows if r["kind"] == "in"][:limit]
        exp = [(r["c"], r["t"]) for r in rows if r["kind"] == "out"][:limit]
        return inc, exp


    # --- имущество (активы) ---
    def assets(self):
        return self.db.execute(
            "SELECT * FROM assets ORDER BY value DESC, id").fetchall()

    def assets_total(self):
        row = self.db.execute("SELECT COALESCE(SUM(value),0) v FROM assets").fetchone()
        return int(row["v"] or 0) if row else 0

    def add_asset(self, kind, name, value, note=""):
        name = str(name or "").strip()
        value = max(0, int(value or 0))
        if not name:
            return None
        cur = self.db.execute(
            "INSERT INTO assets(kind, name, value, note, updated_at) VALUES (?,?,?,?,?)",
            (str(kind or "other"), name, value, str(note or "").strip(), now()))
        self.db.commit()
        return cur.lastrowid

    def update_asset(self, asset_id, kind, name, value, note=""):
        name = str(name or "").strip()
        if not name:
            return False
        self.db.execute(
            "UPDATE assets SET kind=?, name=?, value=?, note=?, updated_at=? WHERE id=?",
            (str(kind or "other"), name, max(0, int(value or 0)),
             str(note or "").strip(), now(), int(asset_id)))
        self.db.commit()
        return True

    def delete_asset(self, asset_id):
        self.db.execute("DELETE FROM assets WHERE id=?", (int(asset_id),))
        self.db.commit()

    def add_transfer(self, amount, from_account, to_account,
                     item=NEUTRAL_TRANSFER_CATEGORY):
        """Нейтральный перевод между своими счетами: две записи, не влияющие на итоги."""
        amount = abs(int(amount))
        if amount <= 0 or from_account == to_account:
            return None
        self.start_session()
        sid = self.current_session()["id"]
        ts = now()
        for kind, account in (("out", from_account), ("in", to_account)):
            self.db.execute(
                "INSERT INTO ops(ts, session_id, kind, amount, account, category, "
                "item, source) VALUES (?,?,?,?,?,?,?,?)",
                (ts, sid, kind, amount, account, NEUTRAL_TRANSFER_CATEGORY,
                 item, "auto"))
        self._apply(from_account, -amount)
        self._apply(to_account, amount)
        self.db.commit()
        return sid


    def export_csv(self):
        path = BASE / f"kassa_{datetime.now():%Y%m%d_%H%M%S}.csv"
        rows = self.db.execute("""
            SELECT o.ts, s.started_at, o.kind, o.amount, o.account, o.category,
                   o.item, o.note, o.source
            FROM ops o LEFT JOIN sessions s ON s.id = o.session_id ORDER BY o.id""").fetchall()
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            wr = csv.writer(f, delimiter=";")
            wr.writerow(["Дата", "Сессия", "Тип", "Сумма", "Счёт",
                         "Категория", "Что/предмет", "Заметка", "Источник"])
            for r in rows:
                wr.writerow([r["ts"], r["started_at"] or "",
                             "доход" if r["kind"] == "in" else "расход", r["amount"],
                             "нал" if r["account"] == "cash" else "банк",
                             r["category"] or "", r["item"] or "", r["note"] or "",
                             {"auto": "авто", "import": "импорт",
                              "lot": "покупка"}.get(r["source"], "вручную")])
        return path


# ---------------------------------------------------------------- API маркетплейса

class MarketError(Exception):
    pass


def _market_image_value(value):
    """Достать URL картинки из строки/вложенного словаря ответа API."""
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return ""
        if text.startswith("//"):
            return "https:" + text
        if text.startswith(("http://", "https://")):
            return text
        if text.startswith("/"):
            return MARKET_API.rstrip("/") + text
        if re.search(r"\.(png|jpe?g|webp|gif|svg)(\?.*)?$", text, re.I):
            return MARKET_API.rstrip("/") + "/" + text.lstrip("/")
        return ""
    if isinstance(value, (list, tuple)):
        for item in value:
            found = _market_image_value(item)
            if found:
                return found
    if isinstance(value, dict):
        for key in ("url", "src", "path", "href", "image", "imageUrl",
                    "icon", "iconUrl", "photo", "preview"):
            for real_key, real_value in value.items():
                if str(real_key).lower() == key.lower():
                    found = _market_image_value(real_value)
                    if found:
                        return found
    return ""


def market_item_cdn_url(item_id):
    """Прямой шаблон CDN по системному id предмета: https://majestic-files.net{id}.png."""
    ident = str(item_id or "").strip()
    if not ident or ident.startswith(("http://", "https://", "//")):
        return ""
    if not ident.startswith("/"):
        ident = "/" + ident
    if not re.fullmatch(r"/[A-Za-z0-9_./-]{1,120}", ident):
        return ""
    if not ident.lower().endswith((".png", ".webp", ".jpg", ".jpeg")):
        ident += ".png"
    return MARKET_CDN + ident


def market_cdn_url(identifier, category="items"):
    """Официальный CDN по id из API: static/img/vehicles|inventory/items."""
    ident = str(identifier or "").strip().lower()
    if not re.fullmatch(r"[a-z0-9_-]{1,60}", ident):
        return ""
    if category == "vehicles":
        return f"{MARKET_CDN_STATIC}/vehicles/{ident}.png"
    if category in ("items", CLOTHES_CATEGORY):
        if ident.isdigit():
            return f"{MARKET_CDN_STATIC}/inventory/items/{ident}.webp"
        return f"{MARKET_CDN}/{ident}.png"
    if category in ("houses", "apartments", "warehouses", "offices"):
        return f"{MARKET_CDN}/{ident}.png"
    return f"{MARKET_CDN}/{ident}.png"


def _slug_from_url(url):
    tail = str(url or "").split("?", 1)[0].rstrip("/").rsplit("/", 1)[-1].lower()
    return tail.rsplit(".", 1)[0] if "." in tail else tail


def market_image_variants(url, category="items"):
    """URL с majestic-files.net -> варианты cdn.majestic-files.net (и запасные)."""
    url = str(url or "").strip()
    if not url:
        return []
    if url.startswith("//"):
        url = "https:" + url
    match = re.match(r"https?://([^/]+)(/.*)?$", url)
    if match and match.group(1).lower() in ("majestic-files.net",
                                            "www.majestic-files.net"):
        slug = _slug_from_url(url)
        if not re.fullmatch(r"[a-z0-9_-]{1,60}", slug or ""):
            return [url]
        if category == "vehicles":
            return [f"{MARKET_CDN_STATIC}/vehicles/{slug}.png", url]
        if slug.isdigit():
            return [f"{MARKET_CDN_STATIC}/inventory/items/{slug}.webp",
                    f"{MARKET_CDN_STATIC}/inventory/items/{slug}.png", url]
        return [f"{MARKET_CDN}/{slug}.png", url]
    return [url]


def market_image_candidates(urls, wiki_url="", category="items"):
    """Все варианты фото для позиции: API -> CDN-шаблон -> Wiki, без дублей."""
    result = []
    for raw in list(urls or []) + ([wiki_url] if wiki_url else []):
        for variant in market_image_variants(raw, category):
            if variant and variant not in result:
                result.append(variant)
    return result


def _market_identifier(raw, category="items"):
    """ID предмета/модели транспорта из ответа API для шаблона CDN."""
    if not isinstance(raw, dict):
        return ""
    lower_map = {str(key).lower(): value for key, value in raw.items()}
    keys = (("modelid", "model_id", "model", "vehicleid", "vehicle_id", "id")
            if category == "vehicles" else ("itemid", "item_id", "id"))
    for key in keys:
        if key not in lower_map:
            continue
        value = lower_map[key]
        if value is None or isinstance(value, (bool, dict, list, tuple)):
            continue
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        text = str(value).strip().lower()
        if re.fullmatch(r"[a-z0-9_-]{1,40}", text):
            return text
    return ""


def _market_explicit_image(raw, category="items"):
    if not isinstance(raw, dict):
        return ""
    preferred = (
        "imageurl", "image_url", "image", "imagepath", "image_path",
        "imgurl", "img_url", "img", "iconurl", "icon_url", "icon", "iconpath",
        "photourl", "photo_url", "photo", "pictureurl", "picture_url",
        "picture", "previewurl", "preview_url", "preview", "thumbnailurl",
        "thumbnail_url", "thumbnail", "avatarurl", "avatar_url", "avatar",
        "modelimage", "itemimage", "itemicon", "vehicleimage",
    )
    lower_map = {str(k).lower(): v for k, v in raw.items()}
    for key in preferred:
        if key in lower_map:
            found = _market_image_value(lower_map[key])
            if found:
                return found
    for key, value in lower_map.items():
        if any(word in key for word in
               ("image", "icon", "photo", "thumb", "avatar", "preview", "picture")):
            found = _market_image_value(value)
            if found:
                return found
    for value in raw.values():
        if isinstance(value, dict):
            found = _market_explicit_image(value, category)
            if found:
                return found
    return ""


def market_image_url(raw, category="items"):
    """Фото из ответа API: CDN-шаблон по id + поля image/icon/img/photo."""
    if not isinstance(raw, dict):
        return ""
    explicit = _market_explicit_image(raw, category)
    identifier = _market_identifier(raw, category)
    direct = market_item_cdn_url(identifier) if category == "items" else ""
    cdn = market_cdn_url(identifier, category)
    if category == "vehicles":
        return cdn or explicit
    return explicit or direct or cdn


_market_gate = threading.Lock()
_market_last = 0.0


def market_wait_seconds():
    """Сколько ещё ждать до следующего разрешённого запроса."""
    with _market_gate:
        return max(0.0, MARKET_INTERVAL - (time.monotonic() - _market_last))


def _market_gate_wait():
    """Пропускает запрос не чаще раза в 13.5 с; лимит общий для всех потоков."""
    global _market_last
    with _market_gate:
        wait = MARKET_INTERVAL - (time.monotonic() - _market_last)
        if wait > 0:
            time.sleep(wait)
        _market_last = time.monotonic()


def clean_api_key(value):
    """API-ключ без пробелов и случайных кавычек по краям."""
    text = str(value or "").strip()
    while len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        text = text[1:-1].strip()
    return text.strip('"').strip("'").strip()


def _cffi_session():
    """Сессия curl_cffi с TLS-отпечатком Chrome (обход 403 Cloudflare); None — нет пакета."""
    try:
        from curl_cffi import requests as cffi_requests
    except Exception:
        return None
    try:
        return cffi_requests.Session(impersonate="chrome")
    except Exception:
        return None


def _http_get(url, headers=None, timeout=20):
    """GET: сначала curl_cffi (TLS как Chrome), иначе обычный urllib."""
    import urllib.request
    session = _cffi_session()
    if session is not None:
        try:
            response = session.get(url, headers=headers or {}, timeout=timeout)
            try:
                response.raise_for_status()
                return response.content.decode("utf-8", errors="replace")
            finally:
                response.close()
        except Exception:
            pass
        finally:
            try:
                session.close()
            except Exception:
                pass
    request = urllib.request.Request(
        url, headers={"User-Agent": BROWSER_UA,
                      "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
                      "Accept-Language": "ru-RU,ru;q=0.9",
                      **(headers or {})})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read().decode("utf-8", errors="replace")


def _market_request(url, headers, timeout):
    """Запрос к API: urllib, при блокировке (403-HTML/429/503) — curl_cffi.

    -> (status, body_bytes). Исключения сети пробрасываются как есть.
    """
    import urllib.error
    import urllib.request
    request = urllib.request.Request(url, headers=headers)
    blocked = None
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return int(getattr(response, "status", 200)), response.read()
    except urllib.error.HTTPError as exc:
        body = _http_error_body(exc)
        # 403 от самого API (JSON) — это ответ, а не блокировка Cloudflare.
        if exc.code not in (403, 429, 503) or (
                exc.code == 403 and body.lstrip()[:1] not in (b"", b"<")):
            return int(exc.code), body
        blocked = (int(exc.code), body)
        pending = None
    except Exception as exc:
        pending = exc
    session = _cffi_session()
    if session is not None:
        try:
            response = session.get(url, headers=headers, timeout=timeout)
            try:
                return int(response.status_code), response.content
            finally:
                response.close()
        except Exception:
            pass
        finally:
            try:
                session.close()
            except Exception:
                pass
    if blocked is not None:
        return blocked
    raise pending


def _http_error_body(exc):
    try:
        body = exc.read() if hasattr(exc, "read") else b""
    except Exception:
        body = b""
    try:
        exc.close()
    except Exception:
        pass
    return body or b""


def _http_error_detail(raw_body, limit=80):
    """Короткая суть ответа сервера: errorDescription/message из JSON или текст."""
    if isinstance(raw_body, (bytes, bytearray)):
        text = raw_body.decode("utf-8", errors="replace")
    else:
        text = str(raw_body or "")
    detail = ""
    try:
        data = json.loads(text)
    except (ValueError, TypeError):
        data = None
    if isinstance(data, dict):
        for key in ("errorDescription", "message", "error", "detail"):
            value = data.get(key)
            if isinstance(value, str) and value.strip():
                detail = value.strip()
                break
    if not detail:
        stripped = text.strip()
        if stripped.startswith("<") or "<html" in stripped.lower():
            detail = ("блокировка Cloudflare" if "cloudflare" in stripped.lower()
                      else "страница блокировки (HTML)")
        else:
            detail = " ".join(stripped.split())
    return detail[:limit]


def market_fetch(api_key, server_id, category, note=None):
    """Одна категория одного сервера. 401/403 — сразу ошибка, 429 — пауза 60 с."""
    import urllib.error
    key = clean_api_key(api_key)
    stats_key = {k: stats for k, _label, stats in MARKET_CATEGORIES}[category]
    path = f"/v1/ext/marketplace/{category}/{server_id}"
    headers = {
        "X-API-KEY": key,
        "X-LANGUAGE": "ru",
        "Accept": "application/json",
        "Accept-Language": "ru-RU,ru;q=0.9",
        "Origin": "https://majestic-rp.ru",
        "Referer": "https://majestic-rp.ru",
        "User-Agent": BROWSER_UA,
    }
    attempt = 0
    while True:
        attempt += 1
        _market_gate_wait()
        try:
            code, raw_body = _market_request(MARKET_API + path, headers, 45)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            if attempt <= 2:
                if note:
                    note("Нет связи с API: повтор через 5 секунд…")
                time.sleep(5)
                continue
            raise MarketError(f"Нет связи с API: {exc}")
        if code == 401:
            raise MarketError(
                "API-ключ не принят (401 — неверный/просроченный ключ). "
                "Проверь ключ на вкладке цен.")
        if code == 403:
            detail = _http_error_detail(raw_body)
            if detail:
                raise MarketError(
                    f"API-ключ не принят (403: {detail}). "
                    "Проверь ключ на вкладке цен.")
            raise MarketError(
                "API-ключ не принят (403 — нет доступа / блокировка "
                "Cloudflare). Проверь ключ на вкладке цен.")
        if code == 429 and attempt <= 2:
            if note:
                note("Лимит API: пауза 60 секунд и повтор…")
            time.sleep(60)
            continue
        if code >= 500 and attempt <= 2:
            if note:
                note(f"Сервер API ответил {code}: повтор через 5 секунд…")
            time.sleep(5)
            continue
        if code != 200:
            raise MarketError(f"API ответил HTTP {code}.")
        try:
            payload = json.loads(raw_body.decode("utf-8"))
        except (ValueError, AttributeError):
            raise MarketError("API вернул некорректный ответ.")
        result = payload.get("result") or {}
        rows = []
        for raw in result.get(stats_key) or []:
            if not isinstance(raw, dict):
                continue
            name = str(raw.get("itemName") or raw.get("modelName") or "").strip()
            if not name:
                continue
            rows.append({
                "item_name": name,
                "min_price": int(raw.get("minPrice") or 0),
                "avg_price": int(raw.get("averagePrice") or 0),
                "max_price": int(raw.get("maxPrice") or 0),
                "listings_count": int(raw.get("soldCount") or 0),
                "image_url": market_image_url(raw, category),
                "item_id": _market_identifier(raw, category),
            })
        if not rows:
            raise MarketError("API вернул пустой список — попробуй позже.")
        return rows


# ---------------------------------------------------------------- Windows API

class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", wintypes.LONG),
        ("dwFlags", wintypes.DWORD), ("szExeFile", wintypes.WCHAR * 260),
    ]


K32 = ctypes.WinDLL("kernel32", use_last_error=True)
K32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
K32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
K32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
K32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
K32.OpenProcess.restype = wintypes.HANDLE
K32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
K32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
K32.QueryFullProcessImageNameW.restype = wintypes.BOOL
K32.CloseHandle.argtypes = [wintypes.HANDLE]
K32.CloseHandle.restype = wintypes.BOOL
USER32 = ctypes.WinDLL("user32", use_last_error=True)
GDI32 = ctypes.WinDLL("gdi32", use_last_error=True)


GAME_EXE_NAMES = ("gta5.exe", "altv.exe", "majestic.exe", "rage multiplayer.exe")
_GAME_RUNNING_CACHE = False
_GAME_RUNNING_TS = 0.0
_GAME_RUNNING_BUSY = False
_GAME_RUNNING_LOCK = threading.Lock()


def _game_running_probe():
    """Фоновый снимок списка процессов: gta5.exe/altv.exe запущен?"""
    global _GAME_RUNNING_CACHE, _GAME_RUNNING_BUSY
    found = False
    try:
        snap = K32.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
        if snap and snap != 2 ** 64 - 1:
            pe = PROCESSENTRY32W()
            pe.dwSize = ctypes.sizeof(pe)
            ok = K32.Process32FirstW(snap, ctypes.byref(pe))
            while ok:
                if pe.szExeFile.lower() in GAME_EXE_NAMES:
                    found = True
                    break
                ok = K32.Process32NextW(snap, ctypes.byref(pe))
            K32.CloseHandle(snap)
    except Exception:
        pass
    finally:
        with _GAME_RUNNING_LOCK:
            _GAME_RUNNING_CACHE = found
            _GAME_RUNNING_BUSY = False


def game_running():
    """Неблокирующий кэш (0 мс): фоновый поток обновляет его не чаще раз в 2 с."""
    global _GAME_RUNNING_TS, _GAME_RUNNING_BUSY
    spawn = False
    with _GAME_RUNNING_LOCK:
        now = time.monotonic()
        if not _GAME_RUNNING_BUSY and now - _GAME_RUNNING_TS > 2.0:
            _GAME_RUNNING_BUSY = True
            _GAME_RUNNING_TS = now
            spawn = True
    if spawn:
        try:
            threading.Thread(target=_game_running_probe, daemon=True,
                             name="game-running-probe").start()
        except Exception:
            with _GAME_RUNNING_LOCK:
                _GAME_RUNNING_BUSY = False
    return _GAME_RUNNING_CACHE


def process_exe_name(pid):
    """Имя exe по PID без перебора всех процессов (быстро и без нагрузки на UI)."""
    try:
        handle = K32.OpenProcess(0x1000, False, int(pid))  # QUERY_LIMITED_INFORMATION
        if not handle:
            return ""
        try:
            buf = ctypes.create_unicode_buffer(520)
            size = wintypes.DWORD(len(buf))
            if K32.QueryFullProcessImageNameW(handle, 0, buf,
                                              ctypes.byref(size)):
                return (buf.value or "").rsplit("\\", 1)[-1].lower()
            return ""
        finally:
            K32.CloseHandle(handle)
    except Exception:
        return ""


def game_foreground():
    """Активное окно принадлежит gta5.exe? Оверлей показывается только в игре."""
    try:
        USER32.GetForegroundWindow.restype = wintypes.HWND
        USER32.GetWindowThreadProcessId.argtypes = [wintypes.HWND,
                                                    ctypes.POINTER(wintypes.DWORD)]
        USER32.GetWindowThreadProcessId.restype = wintypes.DWORD
        hwnd = USER32.GetForegroundWindow()
        if not hwnd:
            return False
        pid = wintypes.DWORD(0)
        USER32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return process_exe_name(pid.value) in GAME_EXE_NAMES
    except Exception:
        return False


def idle_seconds():
    """Сколько секунд нет ввода с клавиатуры/мыши (для учёта активного онлайна)."""
    try:
        class _LastInput(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]
        info = _LastInput()
        info.cbSize = ctypes.sizeof(info)
        if not USER32.GetLastInputInfo(ctypes.byref(info)):
            return 0.0
        tick = ctypes.windll.kernel32.GetTickCount()
        return max(0.0, (int(tick) - int(info.dwTime)) / 1000.0)
    except Exception:
        return 0.0


def game_window_active():
    """На переднем плане окно игры (GTA5.exe/altv.exe) или Majestic/RAGE Multiplayer."""
    try:
        USER32.GetForegroundWindow.restype = wintypes.HWND
        USER32.GetWindowThreadProcessId.argtypes = [wintypes.HWND,
                                                    ctypes.POINTER(wintypes.DWORD)]
        USER32.GetWindowThreadProcessId.restype = wintypes.DWORD
        USER32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        USER32.GetWindowTextLengthW.restype = ctypes.c_int
        USER32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR,
                                          ctypes.c_int]
        USER32.GetWindowTextW.restype = ctypes.c_int
        hwnd = USER32.GetForegroundWindow()
        if not hwnd:
            return False
        length = USER32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(max(1, length + 1))
        USER32.GetWindowTextW(hwnd, buf, len(buf))
        title = (buf.value or "").lower()
        if "majestic" in title or "rage multiplayer" in title:
            return True
        pid = wintypes.DWORD(0)
        USER32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return process_exe_name(pid.value) in GAME_EXE_NAMES
    except Exception:
        return False


def work_area():
    rect = wintypes.RECT()
    USER32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0)  # SPI_GETWORKAREA
    if rect.right <= rect.left:
        return 0, 0, USER32.GetSystemMetrics(0), USER32.GetSystemMetrics(1)
    return rect.left, rect.top, rect.right, rect.bottom


def make_click_through(win):
    win.update_idletasks()
    hwnd = USER32.GetParent(win.winfo_id()) or win.winfo_id()
    GWL_EXSTYLE, WS_EX_LAYERED, WS_EX_TRANSPARENT, WS_EX_TOOLWINDOW = -20, 0x80000, 0x20, 0x80
    style = USER32.GetWindowLongW(hwnd, GWL_EXSTYLE)
    USER32.SetWindowLongW(hwnd, GWL_EXSTYLE,
                          style | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW)


def exclude_from_capture(win):
    """Оверлей не попадает в скриншоты и запись экрана."""
    try:
        win.update_idletasks()
        hwnd = USER32.GetParent(win.winfo_id()) or win.winfo_id()
        if not USER32.SetWindowDisplayAffinity(hwnd, 0x11):  # WDA_EXCLUDEFROMCAPTURE
            USER32.SetWindowDisplayAffinity(hwnd, 0x1)       # WDA_MONITOR
    except Exception:
        pass


def start_hotkeys(q, failed):
    def run():
        for hid, (mods, vk, _) in HOTKEYS.items():
            if not USER32.RegisterHotKey(None, hid, mods | MOD_NOREPEAT, vk):
                failed.append(hid)
        msg = wintypes.MSG()
        while USER32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_HOTKEY:
                q.put(int(msg.wParam))
        for hid in HOTKEYS:
            USER32.UnregisterHotKey(None, hid)

    threading.Thread(target=run, daemon=True).start()


# ---------------------------------------------------------------- система

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "MajesticHelper"


def autostart_command():
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    pyw = Path(sys.executable).with_name("pythonw.exe")
    exe = pyw if pyw.exists() else Path(sys.executable)
    return f'"{exe}" "{Path(__file__).resolve()}"'


def autostart_enabled():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, RUN_VALUE)
            return True
    except OSError:
        return False


def set_autostart(on):
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        if on:
            winreg.SetValueEx(key, RUN_VALUE, 0, winreg.REG_SZ, autostart_command())
        else:
            try:
                winreg.DeleteValue(key, RUN_VALUE)
            except OSError:
                pass


def launch_setting(kassa, key, default):
    """Параметр запуска: сначала из базы, затем из локального конфига."""
    value = kassa.get_setting(key, None)
    if value is None or value == "":
        try:
            value = config_get(key, default)
        except Exception:
            value = default
    return default if value in (None, "") else str(value)


def save_launch_setting(kassa, key, value):
    """Сохранить параметр запуска в базу и локальный конфиг."""
    value = str(value)
    kassa.set_setting(key, value)
    try:
        config_set(key, value)
    except Exception:
        pass
    return value


def guide_already_shown(kassa, key="first_run_guide_shown"):
    """Флаг показа стартового гайда в БД или конфиге (1/true/да)."""
    value = kassa.get_setting(key, None)
    if value is None or value == "":
        try:
            value = config_get(key, None)
        except Exception:
            value = None
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in ("1", "true", "yes", "да")


def backup_db(path=DB_PATH):
    path = Path(path)
    if not path.exists() or path.stat().st_size == 0:
        return None
    BACKUP_DIR.mkdir(exist_ok=True)
    target = BACKUP_DIR / f"{path.stem}_{datetime.now():%Y%m%d_%H%M%S}.db"
    src = sqlite3.connect(str(path), timeout=15.0)
    try:
        src.execute("PRAGMA busy_timeout=15000")
        src.execute("PRAGMA journal_mode=WAL")
        dst = sqlite3.connect(str(target), timeout=15.0)
        try:
            dst.execute("PRAGMA busy_timeout=15000")
            dst.execute("PRAGMA journal_mode=WAL")
            src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()
    for old in sorted(BACKUP_DIR.glob(f"{path.stem}_*.db"))[:-10]:
        old.unlink(missing_ok=True)
    return target


def single_instance():
    global MUTEX_HANDLE
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW.restype = wintypes.HANDLE
    ctypes.set_last_error(0)          # иначе можно поймать чужой ERROR_ALREADY_EXISTS
    MUTEX_HANDLE = k32.CreateMutexW(None, False, "MajesticHelper_SingleInstance")
    return ctypes.get_last_error() != 183  # ERROR_ALREADY_EXISTS


# ---------------------------------------------------------------- трей

TRAY_OPEN, TRAY_OVERLAY, TRAY_NEW_OP, TRAY_EXIT = 1, 2, 3, 4
TRAY_MSG = 0x8001  # WM_APP + 1


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.UINT), ("style", wintypes.UINT),
        ("lpfnWndProc", ctypes.c_void_p), ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE),
        ("hIcon", wintypes.HICON), ("hCursor", wintypes.HANDLE),
        ("hbrBackground", wintypes.HBRUSH), ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR), ("hIconSm", wintypes.HICON)]


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD), ("hWnd", wintypes.HWND),
        ("uID", wintypes.UINT), ("uFlags", wintypes.UINT),
        ("uCallbackMessage", wintypes.UINT), ("hIcon", wintypes.HICON),
        ("szTip", wintypes.WCHAR * 128), ("dwState", wintypes.DWORD),
        ("dwStateMask", wintypes.DWORD), ("szInfo", wintypes.WCHAR * 256),
        ("uVersion", wintypes.UINT), ("szInfoTitle", wintypes.WCHAR * 64),
        ("dwInfoFlags", wintypes.DWORD), ("guidItem", ctypes.c_byte * 16),
        ("hBalloonIcon", wintypes.HICON)]


class Tray:
    """Иконка у часов через Shell_NotifyIcon — без сторонних библиотек."""

    def __init__(self, on_action):
        self.on_action = on_action
        self.u = None
        self.shell = None
        self.hwnd = None
        self.nid = None
        self._proc = None
        self.error = None
        ready = threading.Event()
        threading.Thread(target=self._run, args=(ready,), daemon=True).start()
        ready.wait(2)

    def _run(self, ready):
        try:
            u = self.u = ctypes.WinDLL("user32", use_last_error=True)
            s = self.shell = ctypes.WinDLL("shell32", use_last_error=True)
            k = ctypes.WinDLL("kernel32", use_last_error=True)
            k.GetModuleHandleW.restype = wintypes.HMODULE
            k.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
            wndproc_t = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT,
                                           wintypes.WPARAM, wintypes.LPARAM)
            u.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT,
                                         wintypes.WPARAM, wintypes.LPARAM]
            u.DefWindowProcW.restype = ctypes.c_ssize_t
            u.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
            u.RegisterClassExW.restype = wintypes.ATOM
            u.CreateWindowExW.argtypes = [
                wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, ctypes.c_void_p]
            u.CreateWindowExW.restype = wintypes.HWND
            u.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND,
                                      wintypes.UINT, wintypes.UINT]
            u.GetMessageW.restype = ctypes.c_int
            u.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
            u.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
            u.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT,
                                       wintypes.WPARAM, wintypes.LPARAM]
            u.DestroyWindow.argtypes = [wintypes.HWND]
            s.Shell_NotifyIconW.argtypes = [wintypes.DWORD,
                                            ctypes.POINTER(NOTIFYICONDATAW)]
            s.Shell_NotifyIconW.restype = wintypes.BOOL
            u.CreatePopupMenu.restype = wintypes.HMENU
            u.AppendMenuW.argtypes = [wintypes.HMENU, wintypes.UINT,
                                      ctypes.c_size_t, wintypes.LPCWSTR]
            u.TrackPopupMenu.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_int,
                                         ctypes.c_int, ctypes.c_int, wintypes.HWND,
                                         ctypes.c_void_p]
            u.TrackPopupMenu.restype = ctypes.c_int
            u.SetForegroundWindow.argtypes = [wintypes.HWND]
            u.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
            u.LoadImageW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT,
                                     ctypes.c_int, ctypes.c_int, wintypes.UINT]
            u.LoadImageW.restype = wintypes.HANDLE
            u.LoadIconW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR]
            u.LoadIconW.restype = wintypes.HICON
            u.DestroyMenu.argtypes = [wintypes.HMENU]

            self._proc = wndproc_t(self._wndproc)
            wc = WNDCLASSEXW()
            wc.cbSize = ctypes.sizeof(wc)
            wc.lpfnWndProc = ctypes.cast(self._proc, ctypes.c_void_p).value
            wc.hInstance = k.GetModuleHandleW(None)
            wc.lpszClassName = "MajesticHelperTray"
            if not u.RegisterClassExW(ctypes.byref(wc)):
                err = ctypes.get_last_error()
                if err != 1410:                  # ERROR_CLASS_ALREADY_EXISTS
                    self.error = f"RegisterClassExW failed: {err}"
                    return
            self.hwnd = u.CreateWindowExW(0, "MajesticHelperTray", "Majestic Helper",
                                          0, 0, 0, 0, 0, None, None, wc.hInstance, None)
            if not self.hwnd:
                self.error = f"CreateWindowExW failed: {ctypes.get_last_error()}"
                return
            nid = NOTIFYICONDATAW()
            nid.cbSize = ctypes.sizeof(nid)
            nid.hWnd = self.hwnd
            nid.uID = 1
            nid.uFlags = 0x1 | 0x2 | 0x4          # MESSAGE | ICON | TIP
            nid.uCallbackMessage = TRAY_MSG
            nid.hIcon = self._icon()
            nid.szTip = "Majestic Helper — открыть окно"
            if not s.Shell_NotifyIconW(0, ctypes.byref(nid)):
                self.error = (f"Shell_NotifyIconW(NIM_ADD) failed: "
                              f"{ctypes.get_last_error()}")
                u.DestroyWindow(self.hwnd)
                self.hwnd = None
                return
            self.nid = nid
        except Exception as exc:
            import traceback
            self.error = traceback.format_exc()
            return
        finally:
            ready.set()
        msg = wintypes.MSG()
        while self.u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            self.u.TranslateMessage(ctypes.byref(msg))
            self.u.DispatchMessageW(ctypes.byref(msg))

    def _icon(self):
        try:
            ico = resource_path("icon.ico")
            if ico.is_file():
                icon = self.u.LoadImageW(None, str(ico), 1, 0, 0, 0x10)
                if icon:
                    return icon
        except Exception:
            pass
        try:
            img = _logo_image(256)
            if img is not None:
                path = Path(tempfile.gettempdir()) / "majestic_kassa_tray.ico"
                img.save(path, format="ICO",
                         sizes=[(16, 16), (20, 20), (24, 24), (32, 32),
                                (40, 40), (48, 48), (64, 64)])
                icon = self.u.LoadImageW(None, str(path), 1, 0, 0, 0x10)
                if icon:
                    return icon
        except Exception:
            pass
        return self.u.LoadIconW(None, ctypes.cast(ctypes.c_void_p(32512),
                                                 wintypes.LPCWSTR))

    def _wndproc(self, hwnd, msg, wparam, lparam):
        try:
            if msg == TRAY_MSG:
                if lparam == 0x0202:              # WM_LBUTTONUP — открыть окно
                    self.on_action(TRAY_OPEN)
                elif lparam == 0x0205:            # WM_RBUTTONUP — меню
                    self._menu(hwnd)
                return 0
            if msg == 0x0010:                     # WM_CLOSE
                if self.nid is not None:
                    self.shell.Shell_NotifyIconW(2, ctypes.byref(self.nid))  # NIM_DELETE
                self.u.DestroyWindow(hwnd)
                return 0
            if msg == 0x0002:                     # WM_DESTROY
                self.u.PostQuitMessage(0)
                return 0
        except Exception:
            pass
        return self.u.DefWindowProcW(hwnd, msg, wparam, lparam)

    def _menu(self, hwnd):
        u = self.u
        menu = u.CreatePopupMenu()
        u.AppendMenuW(menu, 0, TRAY_OPEN, "Открыть Majestic Helper")
        u.AppendMenuW(menu, 0, TRAY_OVERLAY, "Показать / скрыть оверлей")
        u.AppendMenuW(menu, 0, TRAY_NEW_OP, "Новая операция…")
        u.AppendMenuW(menu, 0x800, 0, None)       # MF_SEPARATOR
        u.AppendMenuW(menu, 0, TRAY_EXIT, "Выход")
        pt = wintypes.POINT()
        u.GetCursorPos(ctypes.byref(pt))
        u.SetForegroundWindow(hwnd)
        cmd = u.TrackPopupMenu(menu, 0x0100 | 0x0002 | 0x0080, pt.x, pt.y, 0, hwnd, None)
        u.PostMessageW(hwnd, 0, 0, 0)
        u.DestroyMenu(menu)
        if cmd:
            self.on_action(int(cmd))

    def notify(self, title, text):
        if not (self.u and self.hwnd and self.nid is not None):
            return
        try:
            info = NOTIFYICONDATAW()
            info.cbSize = ctypes.sizeof(info)
            info.hWnd = self.hwnd
            info.uID = 1
            info.uFlags = 0x10                    # NIF_INFO
            info.szInfoTitle = title[:63]
            info.szInfo = text[:255]
            info.dwInfoFlags = 0x1                # NIIF_INFO
            self.shell.Shell_NotifyIconW(1, ctypes.byref(info))  # NIM_MODIFY
        except Exception:
            pass

    def stop(self):
        hwnd = self.hwnd
        if hwnd and self.u:
            try:
                self.u.PostMessageW(hwnd, 0x0010, 0, 0)   # WM_CLOSE
            except Exception:
                pass


# ---------------------------------------------------------------- профили

def clean_profile_name(name):
    return re.sub(r'[\\/:*?"<>|]', "_", str(name or "")).strip()[:32]


def list_profiles():
    files = {}
    base = BASE / "kassa.db"
    if base.exists():
        files["Основной"] = base
    for p in BASE.glob("kassa_*.db"):
        name = p.stem[6:]
        if name and not p.name.endswith(("-wal", "-shm")):
            files[name] = p
    if not files:
        files["Основной"] = base
    return files


def read_last_profile():
    try:
        return LAST_PROFILE.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def write_last_profile(name):
    try:
        LAST_PROFILE.write_text(name, encoding="utf-8")
    except OSError:
        pass


def open_database():
    files = list_profiles()
    name = read_last_profile()
    if name not in files:
        name = "Основной" if "Основной" in files else next(iter(files))
    write_last_profile(name)
    return Kassa(files[name]), name


# ---------------------------------------------------------------- оформление

# Три пресета: «По умолчанию» (Majestic) активен при первом запуске.
THEME_PRESETS = {
    "majestic": {"label": "По умолчанию",
                 "hint": "Малиново-чёрная тема Majestic",
                 "bg": "#0A0A0E", "card": "#121218", "accent": "#E11D48",
                 "hover": "#BE123C", "text": "#F4F4F5", "line": "#261B24"},
    "dark": {"label": "Строгая графитовая", "hint": "Монохромный графит",
             "bg": "#0E0F12", "card": "#16181D", "accent": "#E4E4E7",
             "hover": "#D4D4D8", "text": "#F4F4F5", "line": "#262932"},
    "light": {"label": "Чистая светлая", "hint": "Мягкий светлый интерфейс",
              "bg": "#F4F5F7", "card": "#FFFFFF", "accent": "#334155",
              "hover": "#1E293B", "text": "#111827", "line": "#DCE0E8"},
}
THEME_ALIASES = {"blue": "dark", "obsidian": "majestic"}
DEFAULT_THEME_KEY = "majestic"
THEME_FIELDS = (("bg", "Основной фон"), ("card", "Фон карточек"),
                ("accent", "Акцентный цвет"), ("text", "Цвет текста"))


def _theme_hex(value, fallback=""):
    text = str(value or "").strip()
    if re.fullmatch(r"#[0-9a-fA-F]{6}", text):
        return text.upper()
    if re.fullmatch(r"[0-9a-fA-F]{6}", text):
        return "#" + text.upper()
    if re.fullmatch(r"#[0-9a-fA-F]{3}", text):
        return "#" + "".join(ch * 2 for ch in text[1:]).upper()
    return fallback


def _theme_rgb(color):
    text = _theme_hex(color, "#000000")[1:]
    return tuple(int(text[i:i + 2], 16) for i in (0, 2, 4))


def _theme_mix(c1, c2, t):
    a, b = _theme_rgb(c1), _theme_rgb(c2)
    return "#%02X%02X%02X" % tuple(
        int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def _theme_lum(color):
    r, g, b = _theme_rgb(color)
    return (0.299 * r + 0.587 * g + 0.114 * b) / 255.0


def normalize_theme(theme=None):
    """Принимает пресет, dict из конфига или None -> полный набор 4 цветов."""
    raw_preset = theme if isinstance(theme, str) else (
        theme.get("preset", "") if isinstance(theme, dict) else "")
    preset = THEME_ALIASES.get(raw_preset, raw_preset)
    base = dict(THEME_PRESETS.get(preset)
                or THEME_PRESETS[DEFAULT_THEME_KEY])
    base["preset"] = preset if preset in THEME_PRESETS else DEFAULT_THEME_KEY
    if isinstance(theme, dict) and (raw_preset in THEME_ALIASES
                                    or raw_preset in THEME_PRESETS):
        return base                 # известный пресет -> актуальные цвета палитры
    if isinstance(theme, dict):
        changed = False
        for key in ("bg", "card", "accent", "text", "line"):
            value = _theme_hex(theme.get(key))
            if value:
                if key != "line" and value != base.get(key):
                    changed = True
                base[key] = value
        if changed or (raw_preset not in THEME_PRESETS
                       and raw_preset not in THEME_ALIASES):
            base["preset"] = "custom"
            if "line" not in theme:
                base.pop("line", None)
    return base


def theme_palette(theme=None):
    """4 базовых цвета темы -> вся палитра приложения."""
    t = normalize_theme(theme if theme is not None else DEFAULT_THEME_KEY)
    bg, card, accent, text = t["bg"], t["card"], t["accent"], t["text"]
    light = _theme_lum(bg) > 0.5
    line = _theme_hex(t.get("line")) or _theme_mix(card, accent, 0.10)
    card2 = _theme_mix(card, text, 0.07)
    hover = _theme_mix(card2, text, 0.08)
    press = _theme_mix(card2, text, 0.15)
    accent_hover = _theme_hex(t.get("hover")) or _theme_mix(accent, bg, 0.16)
    accent_press = ("#9F1239" if t["preset"] == "majestic"
                    else _theme_mix(accent_hover, bg, 0.14))
    select = _theme_mix(accent, card, 0.70)
    return {
        "bg": bg, "card": card, "card2": card2, "line": line, "text": text,
        "muted": "#4B5563" if light else "#9CA3AF",
        "dim": "#4B5563" if light else "#9CA3AF",
        "accent": accent, "accent_hover": accent_hover,
        "accent_press": accent_press,
        "on_accent": "#09090B" if _theme_lum(accent) > 0.55 else "#FFFFFF",
        "hover": hover, "press": press,
        "head": _theme_mix(card, bg, 0.45),
        "row_alt": _theme_mix(card, text, 0.03),
        "ghost": _theme_mix(card, text, 0.03),
        "select": select,
        "on_select": "#09090B" if _theme_lum(select) > 0.55 else "#FFFFFF",
        "scroll": _theme_mix(card2, text, 0.12),
        "scroll_hover": _theme_mix(card2, text, 0.22),
        "danger_bg": _theme_mix(card, "#EF4444", 0.14 if light else 0.24),
        "danger_bg_hover": _theme_mix(card, "#EF4444", 0.22 if light else 0.34),
        "danger_fg": "#B91C1C" if light else "#FCA5A5",
        "green": "#059669" if light else "#10B981",
        "red": "#DC2626" if light else "#EF4444",
        "amber": "#D97706" if light else "#F59E0B",
        "preset": t["preset"],
    }


def render_theme_preset_card(preset_key, active=False, width=210, height=160):
    """Мини-превью интерфейса темы: 2x PIL-рендер со скруглением 14 px."""
    _load_pil()
    if Image is None or ImageDraw is None:
        return None
    full = normalize_theme(preset_key)
    meta = THEME_PRESETS.get(preset_key, {})
    pal = theme_palette(preset_key)
    bg, card, line = full["bg"], full["card"], pal["line"]
    accent, text, muted = full["accent"], full["text"], pal["muted"]
    on_accent = pal["on_accent"]
    s = 2
    W, H = width * s, height * s

    def box(x0, y0, x1, y1):
        return tuple(int(round(v * s)) for v in (x0, y0, x1, y1))

    img = Image.new("RGBA", (W, H), _rgb(bg) + (255,))
    d = ImageDraw.Draw(img)
    # Мини-шапка окна
    d.rounded_rectangle(box(9, 9, 201, 25), radius=5 * s,
                        fill=_rgb(_theme_mix(card, text, 0.04)) + (255,),
                        outline=_rgb(line) + (255,), width=s)
    d.ellipse(box(13, 14, 19, 20), fill=_rgb(accent) + (255,))
    d.rounded_rectangle(box(23, 15, 82, 19), radius=2 * s,
                        fill=_rgb(muted) + (170,))
    for cx in (174, 182, 190):
        d.ellipse(box(cx, 15, cx + 4, 19),
                  fill=_rgb(_theme_mix(card, text, 0.28)) + (255,))
    # Мини-сайбар
    d.rounded_rectangle(box(9, 30, 44, 95), radius=5 * s,
                        fill=_rgb(card) + (255,), outline=_rgb(line) + (255,),
                        width=s)
    d.rounded_rectangle(box(14, 37, 37, 43), radius=3 * s,
                        fill=_rgb(accent) + (255,))
    for yy, ww in ((51, 21), (59, 17), (68, 20), (76, 14)):
        d.rounded_rectangle(box(14, yy, 14 + ww, yy + 4), radius=2 * s,
                            fill=_rgb(muted) + (130,))
    # Мини-карточка контента с полоской акцента и текстом
    d.rounded_rectangle(box(51, 30, 201, 95), radius=5 * s,
                        fill=_rgb(card) + (255,), outline=_rgb(line) + (255,),
                        width=s)
    d.rounded_rectangle(box(56, 37, 59, 88), radius=2 * s,
                        fill=_rgb(accent) + (255,))
    d.rounded_rectangle(box(66, 39, 174, 46), radius=2 * s,
                        fill=_rgb(text) + (205,))
    d.rounded_rectangle(box(66, 53, 149, 58), radius=2 * s,
                        fill=_rgb(muted) + (150,))
    d.rounded_rectangle(box(66, 65, 169, 71), radius=2 * s,
                        fill=_rgb(muted) + (110,))
    d.rounded_rectangle(box(66, 80, 105, 90), radius=4 * s,
                        fill=_rgb(accent) + (255,))
    # Название и подпись пресета
    tf = _ui_pil_font(12 * s, True)
    hf = _ui_pil_font(9 * s)
    if tf is not None:
        d.text((12 * s, 113 * s), meta.get("label") or preset_key, font=tf,
               fill=_rgb(text) + (255,), anchor="lm")
    if hf is not None:
        d.text((12 * s, 132 * s), meta.get("hint") or "", font=hf,
               fill=_rgb(muted) + (255,), anchor="lm")
    # Бейдж «Активна» у выбранного пресета
    if active:
        bf = _ui_pil_font(8 * s, True)
        if bf is not None:
            label = "Активна"
            bb = d.textbbox((0, 0), label, font=bf)
            tw, th = bb[2] - bb[0], bb[3] - bb[1]
            pad_x, pad_y = 8 * s, 5 * s
            bx1, by0 = (width - 12) * s, 102 * s
            bx0 = bx1 - tw - 2 * pad_x
            by1 = by0 + th + 2 * pad_y
            d.rounded_rectangle((bx0, by0, bx1, by1),
                                radius=(by1 - by0) // 2,
                                fill=_rgb(accent) + (255,))
            d.text(((bx0 + bx1) // 2, (by0 + by1) // 2), label, font=bf,
                   fill=_rgb(on_accent) + (255,), anchor="mm")
    # Скруглённые углы radius=14 и чёткая рамка по контуру
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (0, 0, W - 1, H - 1), radius=14 * s, fill=255)
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    out.paste(img, (0, 0), mask)
    od = ImageDraw.Draw(out)
    od.rounded_rectangle((0, 0, W - 1, H - 1), radius=14 * s,
                         outline=_rgb(accent if active else line) + (255,),
                         width=(2 if active else 1) * s)
    return out.resize((width, height), _lanczos())


_PALETTE = theme_palette(DEFAULT_THEME_KEY)
C_BG = _PALETTE["bg"]
C_SIDE = _PALETTE["bg"]
C_CARD = _PALETTE["card"]
C_CARD2 = _PALETTE["card2"]
C_LINE = _PALETTE["line"]
C_TEXT = _PALETTE["text"]
C_MUTED = _PALETTE["muted"]
C_DIM = _PALETTE["dim"]
C_ACCENT = _PALETTE["accent"]
C_ACCENT_HOVER = _PALETTE["accent_hover"]
C_ACCENT_PRESS = _PALETTE["accent_press"]
C_ON_ACCENT = _PALETTE["on_accent"]
C_HOVER = _PALETTE["hover"]
C_PRESS = _PALETTE["press"]
C_HEAD = _PALETTE["head"]
C_ROW_ALT = _PALETTE["row_alt"]
C_GHOST = _PALETTE["ghost"]
C_SELECT = _PALETTE["select"]
C_ON_SELECT = _PALETTE["on_select"]
C_SCROLL = _PALETTE["scroll"]
C_SCROLL_HOVER = _PALETTE["scroll_hover"]
C_DANGER_BG = _PALETTE["danger_bg"]
C_DANGER_BG_HOVER = _PALETTE["danger_bg_hover"]
C_DANGER_FG = _PALETTE["danger_fg"]
C_GREEN = _PALETTE["green"]
C_RED = _PALETTE["red"]
C_AMBER = _PALETTE["amber"]
F = "Segoe UI Variable Text"
FONT_FILE = resource_path("fonts/Inter.ttf")
KEEP_OUT = "#010203"  # этот цвет окно оверлея делает прозрачным
CARD_RADIUS = 14


def apply_palette(theme=None):
    """Применить тему до создания окон (цвета читаются виджетами при сборке)."""
    global C_BG, C_SIDE, C_CARD, C_CARD2, C_LINE, C_TEXT, C_MUTED, C_DIM
    global C_ACCENT, C_ACCENT_HOVER, C_ACCENT_PRESS, C_ON_ACCENT
    global C_HOVER, C_PRESS, C_HEAD, C_ROW_ALT, C_GHOST, C_SELECT, C_ON_SELECT
    global C_SCROLL, C_SCROLL_HOVER, C_DANGER_BG, C_DANGER_BG_HOVER, C_DANGER_FG
    global C_GREEN, C_RED, C_AMBER, _PALETTE
    p = theme_palette(theme)
    _PALETTE = p
    C_BG, C_SIDE, C_CARD, C_CARD2 = p["bg"], p["bg"], p["card"], p["card2"]
    C_LINE, C_TEXT, C_MUTED, C_DIM = p["line"], p["text"], p["muted"], p["dim"]
    C_ACCENT, C_ACCENT_HOVER, C_ACCENT_PRESS = (
        p["accent"], p["accent_hover"], p["accent_press"])
    C_ON_ACCENT = p["on_accent"]
    C_HOVER, C_PRESS, C_HEAD = p["hover"], p["press"], p["head"]
    C_ROW_ALT, C_GHOST = p["row_alt"], p["ghost"]
    C_SELECT, C_ON_SELECT = p["select"], p["on_select"]
    C_SCROLL, C_SCROLL_HOVER = p["scroll"], p["scroll_hover"]
    C_DANGER_BG, C_DANGER_BG_HOVER = p["danger_bg"], p["danger_bg_hover"]
    C_DANGER_FG = p["danger_fg"]
    C_GREEN, C_RED, C_AMBER = p["green"], p["red"], p["amber"]
    if "BTN_KINDS" in globals():
        BTN_KINDS.update({
            "default": (C_CARD2, C_HOVER, C_PRESS, C_TEXT, False),
            "accent": (C_ACCENT, C_ACCENT_HOVER, C_ACCENT_PRESS,
                       C_ON_ACCENT, True),
            "ghost": (C_GHOST, C_HOVER, C_PRESS, C_MUTED, False),
            "danger": (C_DANGER_BG, C_DANGER_BG_HOVER,
                       _theme_mix(C_DANGER_BG_HOVER, "#000000", 0.12),
                       C_DANGER_FG, False),
            "danger_solid": ("#EF4444", "#DC2626", "#B91C1C", "#FFFFFF", True),
            "seg": (C_CARD2, C_HOVER, C_PRESS, C_MUTED, False),
            "seg_on": (C_ACCENT, C_ACCENT_HOVER, C_ACCENT_PRESS,
                       C_ON_ACCENT, False),
        })
    for cache in ("_TEXT_PHOTOS", "_NAV_PHOTOS", "_NAV_PHOTO_CACHE",
                  "_BTN_PHOTOS", "_LABEL_PHOTOS", "_PILL_PHOTOS"):
        if cache in globals():
            globals()[cache].clear()
    return p


def load_theme(kassa=None):
    """Тема из config.json; если там пусто — из настроек базы."""
    raw = None
    try:
        raw = config_get("ui_theme", None)
    except Exception:
        raw = None
    if not raw and kassa is not None:
        try:
            saved = kassa.get_setting("ui_theme")
            if saved:
                raw = json.loads(saved)
        except Exception:
            raw = None
    return normalize_theme(raw)


def save_theme(theme, kassa=None):
    full = normalize_theme(theme)
    data = {key: full[key] for key in ("preset", "bg", "card", "accent", "text")
            if key in full}
    try:
        config_set("ui_theme", data)
    except Exception:
        pass
    if kassa is not None:
        try:
            kassa.set_setting("ui_theme", json.dumps(data, ensure_ascii=False))
        except Exception:
            pass
    return data


def load_bundled_font():
    """Inter лежит рядом с программой; ставится только в это окно, не в систему."""
    if not FONT_FILE.exists():
        return False
    try:
        GDI32.AddFontResourceExW(str(FONT_FILE), 0x10, 0)  # FR_PRIVATE
        return True
    except Exception:
        return False


def _pick_font(root):
    """Inter из fonts/ или системы, иначе Segoe UI Variable Text / Segoe UI."""
    global F
    try:
        families = set(tkfont.families(root))
    except tk.TclError:
        return
    for name in ("Inter", "Segoe UI Variable Text", "Segoe UI", "Tahoma"):
        if name in families:
            F = name
            _FONTS.clear()
            _NAV_PHOTOS.clear()
            _NAV_PHOTO_CACHE.clear()
            _BTN_PHOTOS.clear()
            _TEXT_PHOTOS.clear()
            _LABEL_PHOTOS.clear()
            _PILL_PHOTOS.clear()
            return


def apply_theme(root):
    load_bundled_font()
    _pick_font(root)
    style = ttk.Style(root)
    style.theme_use("clam")
    root.configure(bg=C_BG)

    style.configure(".", background=C_BG, foreground=C_TEXT, font=(F, 13))
    style.configure("TFrame", background=C_BG)
    style.configure("TLabel", background=C_BG, foreground=C_TEXT, font=(F, 13))
    style.configure("Muted.TLabel", background=C_BG, foreground=C_MUTED, font=(F, 12))
    style.configure("Card.TFrame", background=C_CARD)
    style.configure("Card.TLabel", background=C_CARD, foreground=C_TEXT)
    style.configure("CardMuted.TLabel", background=C_CARD, foreground=C_MUTED,
                    font=(F, 12))
    style.configure("CardDim.TLabel", background=C_CARD, foreground=C_DIM, font=(F, 12))

    style.configure("TButton", background=C_CARD2, foreground=C_TEXT, borderwidth=0,
                    focusthickness=0, padding=(14, 9), font=(F, 13))
    style.map("TButton",
              background=[("active", C_HOVER), ("pressed", C_PRESS)])
    style.configure("Accent.TButton", background=C_ACCENT, foreground=C_ON_ACCENT,
                    font=(F, 13, "bold"))
    style.map("Accent.TButton",
              background=[("active", C_ACCENT_HOVER), ("pressed", C_ACCENT_PRESS)])
    style.configure("Ghost.TButton", background=C_CARD, foreground=C_MUTED,
                    padding=(10, 6), font=(F, 12))
    style.map("Ghost.TButton", background=[("active", C_CARD2)],
              foreground=[("active", C_TEXT)])
    style.configure("Danger.TButton", background=C_DANGER_BG,
                    foreground=C_DANGER_FG)
    style.map("Danger.TButton", background=[("active", C_DANGER_BG_HOVER)])

    style.configure("TEntry", fieldbackground=C_CARD2, foreground=C_TEXT,
                    insertcolor=C_TEXT, bordercolor=C_LINE, lightcolor=C_CARD2,
                    darkcolor=C_CARD2, padding=7, font=(F, 13))
    style.map("TEntry", fieldbackground=[("readonly", C_CARD2)],
              bordercolor=[("focus", C_ACCENT)],
              lightcolor=[("focus", C_ACCENT)],
              darkcolor=[("focus", C_ACCENT)])
    style.configure("TCombobox", fieldbackground=C_CARD2, background=C_CARD2,
                    foreground=C_TEXT, arrowcolor=C_MUTED, bordercolor=C_LINE,
                    lightcolor=C_CARD2, darkcolor=C_CARD2, padding=7,
                    insertcolor=C_TEXT, selectbackground=C_ACCENT,
                    selectforeground=C_ON_ACCENT, font=(F, 13))
    style.map("TCombobox", fieldbackground=[("readonly", C_CARD2)],
              foreground=[("readonly", C_TEXT)],
              selectbackground=[("readonly", C_CARD2)],
              selectforeground=[("readonly", C_TEXT)],
              bordercolor=[("focus", C_ACCENT)],
              lightcolor=[("focus", C_ACCENT)],
              darkcolor=[("focus", C_ACCENT)])
    root.option_add("*TCombobox*Listbox.background", C_CARD2)
    root.option_add("*TCombobox*Listbox.foreground", C_TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", C_ACCENT)
    root.option_add("*TCombobox*Listbox.selectForeground", C_ON_ACCENT)
    root.option_add("*TCombobox*Listbox.font", (F, 13))

    style.configure("TScale", background=C_BG, troughcolor=C_CARD2)
    style.configure("Card.Horizontal.TScale", background=C_CARD,
                    troughcolor=C_LINE, bordercolor=C_CARD,
                    lightcolor=C_ACCENT, darkcolor=C_ACCENT,
                    sliderlength=18, sliderrelief="flat", borderwidth=0)

    try:
        style.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
    except tk.TclError:
        pass
    style.configure("Treeview", background=C_CARD, fieldbackground=C_CARD,
                    foreground=C_TEXT, rowheight=32, borderwidth=0,
                    lightcolor=C_CARD, darkcolor=C_CARD, bordercolor=C_CARD,
                    relief="flat", font=(F, 12))
    style.map("Treeview", background=[("selected", C_SELECT)],
              foreground=[("selected", C_ON_SELECT)],
              lightcolor=[("selected", C_SELECT)],
              darkcolor=[("selected", C_SELECT)],
              bordercolor=[("selected", C_SELECT)])
    style.configure("Treeview.Heading", background=C_HEAD, foreground=C_MUTED,
                    relief="flat", borderwidth=0, font=(F, 10, "bold"), padding=9,
                    lightcolor=C_HEAD, darkcolor=C_HEAD,
                    bordercolor=C_HEAD)
    style.map("Treeview.Heading", background=[("active", C_CARD2)],
              lightcolor=[("active", C_CARD2)], darkcolor=[("active", C_CARD2)])
    # Просторнее заголовки в таблицах маркетплейса.
    style.configure("Market.Treeview", rowheight=32)
    style.configure("Market.Treeview.Heading", padding=(10, 9))
    # полоса прокрутки без стрелок — тонкая тёмная дорожка со скруглённым бегунком
    try:
        style.layout("Vertical.TScrollbar", [
            ("Vertical.Scrollbar.trough", {
                "sticky": "ns",
                "children": [("Vertical.Scrollbar.thumb",
                              {"expand": "1", "sticky": "nswe"})]})])
    except tk.TclError:
        pass
    style.configure("Vertical.TScrollbar", background=C_SCROLL, troughcolor=C_CARD,
                    bordercolor=C_CARD, lightcolor=C_SCROLL, darkcolor=C_SCROLL,
                    gripcount=0, arrowsize=10, borderwidth=0, relief="flat", width=10)
    style.map("Vertical.TScrollbar",
              background=[("active", C_SCROLL_HOVER),
                          ("pressed", _theme_mix(C_SCROLL_HOVER, C_TEXT, 0.18))])
    style.configure("Market.Horizontal.TProgressbar", troughcolor=C_CARD2,
                    background=C_ACCENT, bordercolor=C_CARD, lightcolor=C_ACCENT,
                    darkcolor=C_ACCENT, thickness=8)


def _parent_bg(widget):
    try:
        return widget.cget("bg")
    except tk.TclError:
        return C_BG


def _paint_card(outer):
    _load_pil()
    outer._art_job = None
    w, h = outer.winfo_width(), outer.winfo_height()
    if w < 8 or h < 8:
        return
    if (abs(w - outer._art_size[0]) <= 2 and abs(h - outer._art_size[1]) <= 2):
        return
    outer._art_size = (w, h)
    try:
        bg = outer.cget("bg")
        scale = 3
        W, H = w * scale, h * scale
        radius = getattr(outer, "_art_radius", CARD_RADIUS) * scale
        shape = Image.new("RGB", (W, H), _rgb(C_CARD))
        draw = ImageDraw.Draw(shape)
        draw.rounded_rectangle(
            (0, 0, W - 1, H - 1), radius=radius,
            outline=_rgb(getattr(outer, "_art_outline", C_LINE)),
            width=max(1, int(getattr(outer, "_art_width", 1))) * scale)
        mask = Image.new("L", (W, H), 0)
        ImageDraw.Draw(mask).rounded_rectangle(
            (0, 0, W - 1, H - 1), radius=radius, fill=255)
        small = shape.resize((w, h), Image.LANCZOS)
        mask = mask.resize((w, h), Image.LANCZOS).point(
            lambda p: 255 if p >= 128 else 0)
        out = Image.new("RGB", (w, h), _rgb(bg))
        out.paste(small, (0, 0), mask)
        photo = ImageTk.PhotoImage(out)
    except Exception:
        return
    outer._art.configure(image=photo)
    outer._art.image = photo          # ссылка, иначе картинку соберёт GC


def _queue_card(outer):
    if outer._art_job is None:
        outer._art_job = outer.after_idle(lambda: _paint_card(outer))


def card(parent, pad=18, radius=None, outline=None, outline_width=1):
    """Карточка со скруглёнными углами: фон рисуется картинкой, содержимое — фрейм."""
    _load_pil()
    art_ok = Image is not None and ImageTk is not None
    outer = tk.Frame(parent, bg=_parent_bg(parent) if art_ok else C_CARD)
    inner = tk.Frame(outer, bg=C_CARD)
    if art_ok:
        outer._art = tk.Label(outer, bd=0, bg=outer["bg"])
        outer._art.place(x=0, y=0, relwidth=1, relheight=1)
        outer._art.lower()
        outer._art_size = (0, 0)
        outer._art_job = None
        outer._art_radius = CARD_RADIUS if radius is None else int(radius)
        outer._art_outline = C_LINE if outline is None else outline
        outer._art_width = max(1, int(outline_width))
        outer.bind("<Configure>", lambda _e: _queue_card(outer))
        inner.pack(fill="both", expand=True, padx=pad, pady=pad)
        return outer, inner
    if outline is not None:
        outer.configure(highlightbackground=outline, highlightthickness=outline_width)
        pad = max(pad, int(outline_width))
    inner.pack(fill="both", expand=True, padx=pad, pady=pad)
    return outer, inner


def check_button(parent, text, variable, command, bg=None):
    """Переключатель-пилюля вместо системного флажка."""
    return Toggle(parent, text, variable, command, bg or C_CARD)


def round_rect(canvas, x1, y1, x2, y2, r, **kw):
    points = [x1 + r, y1, x1 + r, y1, x2 - r, y1, x2 - r, y1, x2, y1,
              x2, y1 + r, x2, y1 + r, x2, y2 - r, x2, y2 - r, x2, y2,
              x2 - r, y2, x2 - r, y2, x1 + r, y2, x1 + r, y2, x1, y2,
              x1, y2 - r, x1, y2 - r, x1, y1 + r, x1, y1 + r, x1, y1]
    return canvas.create_polygon(points, smooth=True, **kw)


# --- свои рисованные элементы: кнопки, переключатели, меню -----------------

_FONTS = {}


def _text_size(text, size=10, bold=False):
    key = (F, size, bold)
    font = _FONTS.get(key)
    if font is None:
        font = _FONTS[key] = tkfont.Font(family=F, size=size,
                                         weight="bold" if bold else "normal")
    return font.measure(text), font.metrics("linespace")


_TEXT_PHOTOS = {}
_NAV_PHOTOS = {}
_NAV_PHOTO_CACHE = {}
_BTN_PHOTOS = {}
_LABEL_PHOTOS = {}
_PILL_PHOTOS = {}


def _text_px(size):
    """Размер шрифта в пикселях: так же, как его считает Tk на этом DPI."""
    try:
        scaling = float(tk._default_root.tk.call("tk", "scaling"))
    except Exception:
        scaling = 1.333
    return max(8, int(round(size * scaling)))


_PIL_FONTS = {}


def _pil_font(px, bold=False):
    _load_pil()
    if ImageFont is None:
        return None
    key = (max(6, int(px)), bool(bold))
    hit = _PIL_FONTS.get(key)
    if hit is not None:
        return hit
    names = (("seguisb.ttf", "segoeuib.ttf", "arialbd.ttf") if bold
             else ("segoeui.ttf", "segoeuisl.ttf", "arial.ttf"))
    font = None
    for name in names:
        try:
            font = ImageFont.truetype(name, key[0])
            break
        except Exception:
            pass
    if font is None:
        try:
            font = ImageFont.load_default()
        except Exception:
            return None
    _PIL_FONTS[key] = font
    return font


_UI_PIL_FONTS = {}


def _ui_pil_font(px, bold=False):
    """Шрифт Inter / Segoe UI Variable для PIL-рендера (px — уже в масштабе)."""
    _load_pil()
    if ImageFont is None:
        return None
    px = max(6, int(round(px)))
    key = (px, bool(bold))
    hit = _UI_PIL_FONTS.get(key)
    if hit is not None:
        return hit
    font = None
    if FONT_FILE.exists():
        try:
            font = ImageFont.truetype(str(FONT_FILE), px)
            if bold:
                for name in ("Bold", "Semi Bold", "SemiBold"):
                    try:
                        font.set_variation_by_name(name)
                        break
                    except Exception:
                        continue
        except Exception:
            font = None
    if font is None:
        names = (("SegUIVar.ttf", "seguisb.ttf", "segoeuib.ttf", "arialbd.ttf")
                 if bold else
                 ("SegUIVar.ttf", "segoeui.ttf", "segoeuisl.ttf", "arial.ttf"))
        for name in names:
            try:
                font = ImageFont.truetype(name, px)
                break
            except Exception:
                pass
    if font is None:
        try:
            font = ImageFont.load_default()
        except Exception:
            return None
    _UI_PIL_FONTS[key] = font
    return font


def _text_photo(text, color, size=10, bold=False, bg=None):
    """Текст с гладким сглаживанием: Tk на Canvas рисует резче, чем нужно."""
    _load_pil()
    text = str(text)
    if not text or Image is None or ImageTk is None:
        return None
    key = (text, color, size, bold, bg)
    if key in _TEXT_PHOTOS:
        return _TEXT_PHOTOS[key]
    scale = 4
    font = _pil_font(_text_px(size) * scale, bold)
    if font is None:
        return None
    try:
        probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
        left, top, right, bottom = probe.textbbox((0, 0), text, font=font)
        pad = 2 * scale
        size_ = (max(1, right - left) + 2 * pad,
                 max(1, bottom - top) + 2 * pad)
        if bg is not None:
            img = Image.new("RGB", size_, _rgb(bg))
        else:
            img = Image.new("RGBA", size_, (0, 0, 0, 0))
        ImageDraw.Draw(img).text((pad - left, pad - top), text, font=font,
                                 fill=color)
        img = img.resize((max(1, img.width // scale), max(1, img.height // scale)),
                         Image.LANCZOS)
        photo = ImageTk.PhotoImage(img)
    except Exception:
        return None
    if len(_TEXT_PHOTOS) > 200:
        _TEXT_PHOTOS.clear()
    _TEXT_PHOTOS[key] = photo
    return photo


def _photo_width(text, size=9, bold=False):
    """Ширина гладкой текстовой картинки (или запасной measure)."""
    photo = _text_photo(text, C_TEXT, size, bold)
    if photo is not None:
        return photo.width()
    return _text_size(text, size, bold)[0]


def _canvas_text(canvas, x, y, text, fill, size=9, bold=False, anchor="center",
                 tags=None, bg=None):
    """Текст на Canvas через гладкую картинку (с запасным create_text)."""
    photo = _text_photo(text, fill, size, bold, bg=bg)
    if photo is not None:
        return canvas.create_image(x, y, anchor=anchor, image=photo,
                                   tags=tags or ())
    font = (F, size, "bold") if bold else (F, size)
    return canvas.create_text(x, y, text=text, fill=fill, anchor=anchor,
                              font=font, tags=tags or ())


def _rgb(color):
    color = str(color).strip().lstrip("#")
    if len(color) == 3:
        color = "".join(c * 2 for c in color)
    try:
        return tuple(int(color[i:i + 2], 16) for i in (0, 2, 4))
    except Exception:
        return (255, 255, 255)


def _mix(c1, c2, t):
    a, b = _rgb(c1), _rgb(c2)
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def _css(rgb):
    return "#%02x%02x%02x" % tuple(rgb)


def _label_photo(text, fg, bg, size, bold, wrap=0, justify="left"):
    """Надпись целиком (с переносами) в 4x и LANCZOS: гладкая, как на картинке."""
    _load_pil()
    text = str(text or "")
    if Image is None or ImageDraw is None or ImageTk is None:
        return None
    key = (text, fg, bg, int(size), bool(bold), int(wrap or 0), justify)
    hit = _LABEL_PHOTOS.get(key)
    if hit is not None:
        return hit
    px = _text_px(size)
    scale = 4
    font = _pil_font(px * scale, bold)
    if font is None:
        return None
    try:
        probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
        max_big = max(1, int(wrap) * scale) if wrap else 0
        lines = []
        for para in (text.split("\n") if text else [""]):
            if not max_big:
                lines.append(para)
                continue
            line = ""
            for word in para.split(" "):
                test = f"{line} {word}".strip()
                if probe.textlength(test, font=font) <= max_big:
                    line = test
                    continue
                if line:
                    lines.append(line)
                line = word
                while probe.textlength(line, font=font) > max_big and len(line) > 1:
                    cut = len(line) - 1
                    while cut > 1 and probe.textlength(line[:cut], font=font) > max_big:
                        cut -= 1
                    lines.append(line[:cut])
                    line = line[cut:]
            lines.append(line)
        asc, desc = font.getmetrics()
        line_h = asc + desc + int(px * scale * 0.28)
        widths = [probe.textlength(line, font=font) for line in lines]
        widest = max([1] + [int(math.ceil(width)) for width in widths])
        pad = scale
        out_w = max(1, int(math.ceil((widest + 2 * pad) / scale)))
        out_h = max(1, int(math.ceil((line_h * len(lines) + 2 * pad) / scale)))
        big = Image.new("RGBA", (widest + 2 * pad, line_h * len(lines) + 2 * pad), bg)
        draw = ImageDraw.Draw(big)
        for i, line in enumerate(lines):
            x = pad
            if justify == "center":
                x = pad + (widest - widths[i]) / 2
            elif justify == "right":
                x = pad + (widest - widths[i])
            draw.text((x, pad + i * line_h), line, font=font, fill=fg)
        photo = ImageTk.PhotoImage(big.resize((out_w, out_h), Image.LANCZOS))
    except Exception:
        return None
    if len(_LABEL_PHOTOS) > 200:
        _LABEL_PHOTOS.clear()
    _LABEL_PHOTOS[key] = photo
    return photo


class SLabel(tk.Canvas):
    """Надпись с плавным текстом: те же pack/grid/config, что у tk.Label."""

    def __init__(self, parent, text="", bg=None, fg=None, font=None, size=9,
                 bold=False, wraplength=0, justify="left", anchor="center",
                 width=None, cursor=None, **_kw):
        if bg is None:
            bg = _parent_bg(parent)
        if fg is None:
            fg = C_TEXT
        if font is not None:
            parts = font if isinstance(font, (tuple, list)) else (font,)
            for part in parts[1:]:
                if isinstance(part, (int, float)):
                    size = int(part)
                elif str(part).lower() in ("bold", "normal"):
                    bold = str(part).lower() == "bold"
        self._text = str(text or "")
        self._fg, self._bg = fg, bg
        self._size, self._bold = int(size), bool(bold)
        self._wrap = int(float(wraplength or 0))
        self._justify = justify or "left"
        self._anchor = anchor or "center"
        self._chars = int(width) if width not in (None, "") else None
        super().__init__(parent, width=1, height=1, bg=bg, highlightthickness=0,
                         bd=0, cursor=cursor or "")
        self._photo = self._img_id = None
        self._img_w = self._img_h = 0
        self._render()
        self.bind("<Configure>", lambda _e: self._place())

    def _render(self):
        photo = _label_photo(self._text, self._fg, self._bg, self._size,
                             self._bold, self._wrap, self._justify)
        if photo is None:
            self.delete("all")
            self._photo = self._img_id = None
            font = (F, self._size, "bold") if self._bold else (F, self._size)
            self.create_text(1, 1, anchor="nw", text=self._text, fill=self._fg, font=font)
            self._img_w, self._img_h = _text_size(self._text, self._size, self._bold)
        else:
            if self._img_id is None:
                self.delete("all")
                self._img_id = self.create_image(0, 0, anchor="nw", image=photo)
            else:
                self.itemconfigure(self._img_id, image=photo)
            self._photo = photo
            self._img_w, self._img_h = photo.width(), photo.height()
        min_w = int(self._chars * _text_px(self._size) * 0.62) + 2 if self._chars else 0
        tk.Canvas.configure(self, width=max(self._img_w, min_w), height=self._img_h)
        self._place()

    def _place(self):
        if self._img_id is None:
            return
        try:
            cw = self.winfo_width()
            if cw <= 1:
                cw = self._img_w
            if self._anchor in ("w", "nw", "sw", "n"):
                x = 0
            elif self._anchor in ("e", "ne", "se"):
                x = max(0, cw - self._img_w)
            else:
                x = max(0, (cw - self._img_w) // 2)
            self.coords(self._img_id, x, 0)
        except tk.TclError:
            pass

    def configure(self, cnf=None, **kw):
        if isinstance(cnf, dict):
            kw = {**cnf, **kw}
        changed = False
        text = kw.pop("text", None)
        if text is not None:
            self._text, changed = str(text), True
        fg = kw.pop("fg", None)
        if fg is None:
            fg = kw.pop("foreground", None)
        if fg is not None:
            self._fg, changed = fg, True
        bg = kw.pop("bg", None)
        if bg is None:
            bg = kw.pop("background", None)
        if bg is not None:
            self._bg, changed = bg, True
            tk.Canvas.configure(self, bg=bg)
        font = kw.pop("font", None)
        if font is not None:
            parts = font if isinstance(font, (tuple, list)) else (font,)
            for part in parts[1:]:
                if isinstance(part, (int, float)):
                    self._size = int(part)
                elif str(part).lower() in ("bold", "normal"):
                    self._bold = str(part).lower() == "bold"
            changed = True
        for name in ("size", "bold"):
            if name in kw:
                val = kw.pop(name)
                setattr(self, f"_{name}", int(val) if name == "size" else bool(val))
                changed = True
        if "wraplength" in kw:
            self._wrap, changed = int(float(kw.pop("wraplength") or 0)), True
        if "justify" in kw:
            self._justify, changed = kw.pop("justify") or "left", True
        if "anchor" in kw:
            self._anchor = kw.pop("anchor") or "center"
            self._place()
        if "width" in kw:
            val = kw.pop("width")
            self._chars, changed = (int(val) if val not in (None, "") else None), True
        if changed:
            self._render()
        if kw:
            return tk.Canvas.configure(self, **kw)
        return None

    def config(self, cnf=None, **kw):
        return self.configure(cnf, **kw)


def _game_pill_photo(on, phase, width, height=34):
    """Пилюля статуса целиком в 4x: скругление, точка и жирный текст."""
    _load_pil()
    if Image is None or ImageDraw is None or ImageTk is None or width < 8:
        return None
    key = (bool(on), int(phase) if not on else 0, int(width), int(height))
    hit = _PILL_PHOTOS.get(key)
    if hit is not None:
        return hit
    if on:
        fill = _rgb(_theme_mix(C_CARD, C_GREEN, 0.22))
        outline = _rgb(_theme_mix(C_CARD, C_GREEN, 0.45))
        dot = fg = _rgb(C_GREEN)
        text = "В сети"
    else:
        k = 0.5 - 0.5 * math.cos(2 * math.pi * phase / 12.0)
        fill = _rgb(_theme_mix(C_CARD, C_RED, 0.14 + 0.12 * k))
        outline = _rgb(_theme_mix(C_LINE, C_RED, 0.35 + 0.25 * k))
        dot = fg = _rgb(_theme_mix(C_RED, C_TEXT, 0.25 * k))
        text = "Не в сети"
    scale = 4
    try:
        w, h = int(width) * scale, int(height) * scale
        img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((scale, scale, w - 1 - scale, h - 1 - scale),
                            radius=16 * scale, fill=fill, outline=outline, width=scale)
        d.ellipse((14 * scale, 13 * scale, 22 * scale, 21 * scale), fill=dot)
        font = _pil_font(_text_px(9) * scale, True)
        if font is not None:
            d.text((30 * scale, 17 * scale), text, font=font, fill=fg, anchor="lm")
        photo = ImageTk.PhotoImage(img.resize((int(width), int(height)), Image.LANCZOS))
    except Exception:
        return None
    _PILL_PHOTOS[key] = photo
    return photo


def _nav_render(icon, label, w, h, state, fg, fill, accent=""):
    """Пункт меню целиком рисуется в 4x и уменьшается — без рваных линий."""
    _load_pil()
    if Image is None or ImageDraw is None or ImageTk is None or w < 8 or h < 8:
        return None
    acc_color = accent or C_ACCENT
    cache_key = (icon, label, w, h, state, fg, fill,
                 acc_color if state == "active" else "")
    if cache_key in _NAV_PHOTO_CACHE:
        return _NAV_PHOTO_CACHE[cache_key]
    scale = 4
    img = Image.new("RGBA", (w * scale, h * scale), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if state != "idle":
        d.rounded_rectangle((0, 0, w * scale - 1, h * scale - 1),
                            radius=12 * scale, fill=fill, outline=fill)
    if state == "active":
        # тонкий индикатор активной вкладки слева (3 px)
        d.rounded_rectangle((5 * scale, 9 * scale, 8 * scale, (h - 9) * scale),
                            radius=2 * scale, fill=acc_color)
    cx, cy = 24 * scale, h * scale / 2
    lw = max(1, int(round(1.6 * scale)))

    def pt(x, y):
        return (cx + x * scale, cy + y * scale)

    def line(points, width=lw):
        pts = [pt(x, y) for x, y in points]
        d.line(pts, fill=fg, width=width, joint="curve")
        r = width / 2
        for x, y in (pts[0], pts[-1]):
            d.ellipse((x - r, y - r, x + r, y + r), fill=fg)

    def oval(r, dx=0, dy=0, fill=False, width=lw):
        box = (cx + (dx - r) * scale, cy + (dy - r) * scale,
               cx + (dx + r) * scale, cy + (dy + r) * scale)
        if fill:
            d.ellipse(box, fill=fg)
        else:
            d.ellipse(box, outline=fg, width=width)

    def arc(r, start, end, dx=0, dy=0, width=lw):
        box = (cx + (dx - r) * scale, cy + (dy - r) * scale,
               cx + (dx + r) * scale, cy + (dy + r) * scale)
        d.arc(box, start, end, fill=fg, width=width)

    if icon == "home":
        line([(-8, -1), (0, -8), (8, -1)])
        line([(-6, -1), (-6, 7), (6, 7), (6, -1)])
        line([(-2.2, 7), (-2.2, 2), (2.2, 2), (2.2, 7)])
    elif icon == "history":
        arc(6, 270, 360)
        arc(6, 0, 180)
        arc(6.5, 225, 270)
        line([(-4.6, -4.6), (-6, -2.67)])
        line([(-6, -6), (-6, -2.67), (-2.67, -2.67)])
        line([(0, -3.4), (0, 0.2), (2.8, 1.6)], width=max(1, lw - 1))
    elif icon == "bar-chart":
        for dx, top in ((-5, 1), (0, -6), (5, -2)):
            line([(dx, 7), (dx, top)])
    elif icon == "activity":
        line([(-8, 0), (-4.6, 0), (-2.6, 5.8), (0.4, -5.8), (2.4, 0), (8, 0)])
    elif icon == "calculator":
        d.rounded_rectangle(
            (cx - 6.5 * scale, cy - 8 * scale,
             cx + 6.5 * scale, cy + 8 * scale),
            radius=2.2 * scale, outline=fg, width=lw)
        line([(-3.5, -4.5), (3.5, -4.5)])
        for bx in (-3, 0, 3):
            for by in (0, 4):
                oval(1.0, bx, by, fill=True)
    elif icon == "timer":
        oval(6, 0, 1)
        line([(0, -5), (0, -8)])
        line([(-2.5, -8), (2.5, -8)])
        line([(4.2, -3.2), (5.7, -4.7)], width=max(1, lw - 1))
        line([(0, 1), (0, -2.6)], width=max(1, lw - 1))
        line([(0, 1), (2.6, 2.6)], width=max(1, lw - 1))
    elif icon == "book-open":
        line([(-8, -5.5), (-1.2, -4), (-1.2, 6.5), (-8, 5), (-8, -5.5)])
        line([(8, -5.5), (1.2, -4), (1.2, 6.5), (8, 5), (8, -5.5)])
        line([(0, -3.2), (0, 5.2)], width=max(1, lw - 1))
    elif icon == "shopping-bag":
        d.rounded_rectangle(
            (cx - 6 * scale, cy - 3 * scale, cx + 6 * scale, cy + 8 * scale),
            radius=2 * scale, outline=fg, width=lw)
        arc(3.4, 180, 360, dy=-3.5)
    elif icon == "palette":
        oval(7.5)
        oval(2.0, 2.8, 2.8)
        for dx, dy in ((-3.2, -2.8), (-0.6, -4.4), (2.6, -3.6)):
            oval(1.1, dx, dy, fill=True)
    elif icon == "settings":
        oval(5.2)
        oval(1.9)
        for i in range(8):
            ang = math.pi * i / 4.0
            ca, sa = math.cos(ang), math.sin(ang)
            line([(ca * 5.2, sa * 5.2), (ca * 8.0, sa * 8.0)],
                 width=max(1, int(round(lw * 1.5))))
    elif icon == "help-circle":
        oval(7.5)
        font = _pil_font(int(round(9 * scale)), True)
        if font is not None:
            d.text((cx, cy + 0.2 * scale), "?", font=font, fill=fg, anchor="mm")
        else:
            line([(-1.5, -2), (0, -3.5), (1.8, -2), (0, 0.5)])
            oval(0.7, 0, 3.2, fill=True)
    elif icon == "briefcase":
        d.rounded_rectangle(
            (cx - 8 * scale, cy - 3 * scale, cx + 8 * scale, cy + 7 * scale),
            radius=2 * scale, outline=fg, width=lw)
        arc(3.2, 180, 360, dy=-3)
        line([(-8, 1.5), (8, 1.5)], width=max(1, lw - 1))
        oval(1.1, 0, 1.5, fill=True)
    elif icon == "person":
        oval(3.0, 0, -3.6)
        arc(6.4, 180, 360, dy=6.8)
    elif icon == "utensils":
        line([(-4, -7), (-4, 7)])
        line([(-6, -7), (-6, -2)])
        line([(-2, -7), (-2, -2)])
        line([(-6, -2), (-2, -2)])
        line([(4, -7), (4, 7)])
        line([(4, -7), (6.4, -4.5), (6.4, 1), (4, 1)])
    elif icon == "wrench":
        line([(-6, 6), (1.6, -1.6)])
        arc(3.0, 25, 310, dx=3.6, dy=-3.6)
    elif icon == "scales":
        line([(0, -7), (0, 6)])
        line([(-6, -4.5), (6, -4.5)])
        line([(-4.5, 6), (4.5, 6)])
        line([(-8.5, -1.5), (-5.5, -4.5), (-2.5, -1.5), (-8.5, -1.5)])
        line([(2.5, -1.5), (5.5, -4.5), (8.5, -1.5), (2.5, -1.5)])
    elif icon == "arrows":
        line([(-3.5, -7), (-3.5, 7)])
        line([(-6.3, -4), (-3.5, -7), (-0.7, -4)])
        line([(3.5, 7), (3.5, -7)])
        line([(0.7, 4), (3.5, 7), (6.3, 4)])
    elif icon == "mask":
        oval(7.0, 0, -1)
        oval(1.5, -3.1, -2.2, fill=True)
        oval(1.5, 3.1, -2.2, fill=True)
        line([(-4.5, 2.8), (4.5, 2.8)], width=max(1, lw - 1))
    elif icon == "target":
        oval(7.0)
        oval(3.2)
        oval(1.0, fill=True)
        for seg in ([(-8, 0), (-5.4, 0)], [(5.4, 0), (8, 0)],
                    [(0, -8), (0, -5.4)], [(0, 5.4), (0, 8)]):
            line(seg, width=max(1, lw - 1))
    elif icon == "zap":
        line([(2, -8), (-3.5, 0.5), (0.5, 0.5), (-2, 8),
              (4, -1.5), (0, -1.5), (2, -8)])
    elif icon == "snowflake":
        for ang in (0, 60, 120):
            rad = math.radians(ang)
            dx, dy = 8.0 * math.cos(rad), 8.0 * math.sin(rad)
            line([(-dx, -dy), (dx, dy)])
            for s in (-1, 1):
                ex, ey = s * dx * 0.68, s * dy * 0.68
                for off in (42, -42):
                    a = math.radians(ang + off)
                    bx, by = s * 3.0 * math.cos(a), s * 3.0 * math.sin(a)
                    line([(ex, ey), (ex + bx, ey + by)],
                         width=max(1, lw - 1))
        oval(1.5, fill=True)
    else:
        oval(7)
        oval(1.5, fill=True)
    label_font = _pil_font(_text_px(11) * scale, state == "active")
    if label_font is not None:
        d.text((46 * scale, h * scale / 2), label, font=label_font, fill=fg,
               anchor="lm")
    img = img.resize((w, h), Image.LANCZOS)
    photo = ImageTk.PhotoImage(img)
    if len(_NAV_PHOTO_CACHE) > 160:
        _NAV_PHOTO_CACHE.clear()
    _NAV_PHOTO_CACHE[cache_key] = photo
    return photo


def _btn_render(text, size, bold, w, h, fill, outline, fg, radius=None):
    """Кнопка-пилюля целиком в 4x с уменьшением: гладкие углы и текст."""
    _load_pil()
    if Image is None or ImageDraw is None or ImageTk is None or w < 4 or h < 4:
        return None
    key = (text, size, bold, w, h, fill, outline, fg, radius)
    if key in _BTN_PHOTOS:
        return _BTN_PHOTOS[key]
    scale = 4
    img = Image.new("RGBA", (w * scale, h * scale), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    base_radius = (min((h - 2) / 2, 14) if radius is None
                   else min(float(radius), h / 2))
    radius = base_radius * scale
    d.rounded_rectangle((scale, scale, w * scale - 1 - scale,
                         h * scale - 1 - scale), radius=radius, fill=fill,
                        outline=outline, width=scale)
    font = _pil_font(_text_px(size) * scale, bold)
    if font is not None:
        d.text((w * scale / 2, h * scale / 2), text, font=font, fill=fg,
               anchor="mm")
    img = img.resize((w, h), Image.LANCZOS)
    photo = ImageTk.PhotoImage(img)
    if len(_BTN_PHOTOS) > 200:
        _BTN_PHOTOS.clear()
    _BTN_PHOTOS[key] = photo
    return photo


BTN_KINDS = {
    "default": (C_CARD2, C_HOVER, C_PRESS, C_TEXT, False),
    "accent": (C_ACCENT, C_ACCENT_HOVER, C_ACCENT_PRESS, C_ON_ACCENT, True),
    "ghost": (C_GHOST, C_HOVER, C_PRESS, C_MUTED, False),
    "danger": (C_DANGER_BG, C_DANGER_BG_HOVER,
               _theme_mix(C_DANGER_BG_HOVER, "#000000", 0.12),
               C_DANGER_FG, False),
    "danger_solid": ("#EF4444", "#DC2626", "#B91C1C", "#FFFFFF", True),
    "seg": (C_CARD2, C_HOVER, C_PRESS, C_MUTED, False),
    "seg_on": (C_ACCENT, C_ACCENT_HOVER, C_ACCENT_PRESS, C_ON_ACCENT, False),
}


def _btn_kind(style):
    style = style or ""
    if style.startswith("Accent"):
        return "accent"
    if style.startswith("Ghost"):
        return "ghost"
    if style.startswith("Danger"):
        return "danger"
    return "default"


_ICON_SRC = None


def _app_icon_image(size=64):
    """Значок программы (icon.png) в нужном размере, с мягким уменьшением."""
    _load_pil()
    global _ICON_SRC
    if Image is None:
        return None
    if _ICON_SRC is None:
        try:
            _ICON_SRC = Image.open(resource_path("icon.png")).convert("RGBA")
        except Exception:
            return None
    return _ICON_SRC.resize((size, size), Image.LANCZOS)


def _logo_image(size=64):
    """Значок программы; запасной вариант — нарисованная буква M."""
    _load_pil()
    img = _app_icon_image(size)
    if img is not None:
        return img
    if Image is None or ImageDraw is None:
        return None
    scale = 4
    side = 64 * scale
    img = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle((0, 0, side - 1, side - 1),
                           radius=15 * scale, fill=C_ACCENT)
    points = [(16, 46), (16, 18), (32, 35), (48, 18), (48, 46)]
    draw.line([(x * scale, y * scale) for x, y in points], fill=C_ON_ACCENT,
              width=7 * scale, joint="curve")
    return img.resize((size, size), Image.LANCZOS)


def _set_app_id():
    """Своя группа на панели задач, чтобы Windows брала значок программы."""
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "Majestic.Helper")
    except Exception:
        pass


def set_app_icon(root):
    """Иконка окна, панели задач и Alt+Tab."""
    _load_pil()
    try:
        ico = resource_path("icon.ico")
        if ico.exists():
            root.iconbitmap(default=str(ico))
    except Exception:
        pass
    if Image is None or ImageTk is None:
        return
    try:
        photo = ImageTk.PhotoImage(_logo_image(64))
        root.iconphoto(True, photo)
        root._app_icon = photo
    except Exception:
        pass


class RButton(tk.Canvas):
    """Кнопка-пилюля: рисуется сама, умеет наведение, нажатие и disabled."""

    def __init__(self, parent, text="", command=None, style=None, kind=None,
                 small=False, bg=None, **kw):
        self._parent_bg = bg or _parent_bg(parent)
        self.text = str(text)
        self.command = command
        self.kind = kind or _btn_kind(style)
        self.small = small
        self._radius = kw.pop("radius", None)
        self.state = str(kw.get("state", "normal"))
        self._hover = self._pressed = self._focused = False
        super().__init__(parent, bg=self._parent_bg, highlightthickness=0, bd=0,
                         cursor="hand2", takefocus=1)
        self._apply_kind()
        self._resize()
        self.bind("<Enter>", lambda _e: self._set_hover(True))
        self.bind("<Leave>", lambda _e: self._set_hover(False))
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<Return>", lambda _e: self.invoke())
        self.bind("<space>", lambda _e: self.invoke())
        self.bind("<FocusIn>", lambda _e: self._set_focus(True))
        self.bind("<FocusOut>", lambda _e: self._set_focus(False))
        self.bind("<Configure>", lambda _e: self._draw())
        self._draw()

    def _apply_kind(self):
        spec = BTN_KINDS[self.kind]
        self._bold = spec[4]
        self._font = (F, 10 if self.small else 11) + (("bold",) if self._bold else ())
        self._padx = 9 if self.small else 16
        self._pady = 5 if self.small else 8

    def _resize(self):
        width, line = _text_size(self.text, 10 if self.small else 11, self._bold)
        tk.Canvas.configure(self, width=width + 2 * self._padx,
                            height=line + 2 * self._pady + 2)

    def set_kind(self, kind):
        if kind != self.kind:
            self.kind = kind
            self._apply_kind()
            self._resize()
            self._draw()

    def invoke(self):
        if self.state != "disabled" and callable(self.command):
            self.command()

    def _set_hover(self, on):
        self._hover = on
        self._draw()

    def _set_focus(self, on):
        self._focused = on
        self._draw()

    def _on_press(self, _event):
        if self.state == "disabled":
            return
        self._pressed = True
        self.focus_set()
        self._draw()

    def _on_release(self, event):
        was, self._pressed = self._pressed, False
        self._draw()
        if was and 0 <= event.x <= self.winfo_width() and 0 <= event.y <= self.winfo_height():
            self.invoke()

    def _draw(self):
        try:
            self.delete("all")
            w = self.winfo_width() if self.winfo_width() > 1 else int(float(self["width"]))
            h = self.winfo_height() if self.winfo_height() > 1 else int(float(self["height"]))
            fill, hover, press, fg, _bold = BTN_KINDS[self.kind]
            if self.state == "disabled":
                fill, fg, cursor = C_CARD2, C_DIM, "arrow"
            elif self._pressed:
                fill, cursor = press, "hand2"
            elif self._hover:
                fill, cursor = hover, "hand2"
            else:
                cursor = "hand2"
            tk.Canvas.configure(self, cursor=cursor)
            outline = C_ACCENT if self._focused and self.state != "disabled" else fill
            photo = _btn_render(self.text, 10 if self.small else 11, self._bold,
                                w, h, fill, outline, fg, radius=self._radius)
            if photo is not None:
                self._photo = photo
                self.create_image(0, 0, anchor="nw", image=photo)
                return
            radius = min((h - 2) / 2, 14)
            round_rect(self, 1, 1, w - 1, h - 1, radius, fill=fill,
                       outline=outline, width=1)
            photo = _text_photo(self.text, fg, 10 if self.small else 11, self._bold)
            if photo is not None:
                self.create_image(w / 2, h / 2, image=photo)
            else:
                self.create_text(w / 2, h / 2, text=self.text, fill=fg, font=self._font)
        except tk.TclError:
            pass

    def config(self, cnf=None, **kw):
        cnf = dict(cnf or {})
        for name in ("text", "state", "command"):
            if name in cnf:
                kw[name] = cnf.pop(name)
        resized = False
        if "text" in kw:
            self.text = str(kw.pop("text"))
            resized = True
        if "state" in kw:
            self.state = str(kw.pop("state"))
        if "command" in kw:
            self.command = kw.pop("command")
        if "kind" in kw:
            self.kind = kw.pop("kind")
            self._apply_kind()
            resized = True
        if resized:
            self._resize()
        self._draw()

    configure = config
    cget = lambda self, key: self.text if key == "text" else tk.Canvas.cget(self, key)


class Toggle(tk.Canvas):
    """Тумблер в стиле переключателей лаунчера: ползунок едет плавно."""

    SW, SH = 40, 24

    def __init__(self, parent, text, variable, command=None, bg=None):
        self.var, self.command, self.text = variable, command, text
        text_w, _line = _text_size(text, 10)
        super().__init__(parent, bg=bg or C_CARD, highlightthickness=0, bd=0,
                         cursor="hand2",
                         width=self.SW + 12 + text_w + 2, height=28, takefocus=1)
        self._pos = 1.0 if self.var.get() else 0.0
        self._hover = False
        self._job = None
        self.bind("<Button-1>", lambda _e: self.toggle())
        self.bind("<Return>", lambda _e: self.toggle())
        self.bind("<space>", lambda _e: self.toggle())
        self.bind("<Enter>", lambda _e: self._set_hover(True))
        self.bind("<Leave>", lambda _e: self._set_hover(False))
        self.var.trace_add("write", lambda *_: self._animate())
        self._draw()

    def toggle(self):
        self.var.set(not self.var.get())
        if callable(self.command):
            self.command()

    def _set_hover(self, on):
        self._hover = on
        self._draw()

    def _animate(self):
        target = 1.0 if self.var.get() else 0.0
        if self._job is not None:
            self.after_cancel(self._job)
            self._job = None

        def step():
            if not self.winfo_exists():
                return
            delta = target - self._pos
            if abs(delta) < 0.08:
                self._pos, self._job = target, None
            else:
                self._pos += delta * 0.35
                self._job = self.after(12, step)
            self._draw()

        step()

    def _draw(self):
        _load_pil()
        try:
            self.delete("all")
            h = 28
            x0, y0 = 1, (h - self.SH) / 2
            on = self._pos > 0.5
            track = C_ACCENT if on else (C_HOVER if self._hover else C_CARD2)
            knob = C_ON_ACCENT if on else C_DIM
            photo = None
            if Image is not None and ImageDraw is not None and ImageTk is not None:
                try:
                    scale = 4
                    w = self.SW + 4
                    img = Image.new("RGBA", (w * scale, h * scale), (0, 0, 0, 0))
                    d = ImageDraw.Draw(img)
                    d.rounded_rectangle(
                        (scale, y0 * scale, (x0 + self.SW) * scale,
                         (y0 + self.SH) * scale),
                        radius=self.SH / 2 * scale, fill=track, outline=track)
                    cx = x0 + self.SH / 2 + (self.SW - self.SH) * self._pos
                    r = self.SH / 2 - 4
                    d.ellipse(((cx - r) * scale, (h / 2 - r) * scale,
                               (cx + r) * scale, (h / 2 + r) * scale),
                              fill=knob)
                    photo = ImageTk.PhotoImage(img.resize((w, h), Image.LANCZOS))
                    self._track_photo = photo
                    self.create_image(0, 0, anchor="nw", image=photo)
                except Exception:
                    photo = None
            if photo is None:
                round_rect(self, x0, y0, x0 + self.SW, y0 + self.SH, self.SH / 2,
                           fill=track, outline=track)
                cx = x0 + self.SH / 2 + (self.SW - self.SH) * self._pos
                r = self.SH / 2 - 4
                self.create_oval(cx - r, h / 2 - r, cx + r, h / 2 + r,
                                 fill=knob, outline="")
            photo = _text_photo(self.text, C_TEXT, 10)
            if photo is not None:
                self.create_image(self.SW + 12, h / 2, anchor="w", image=photo)
            else:
                self.create_text(self.SW + 12, h / 2, text=self.text, anchor="w",
                                 fill=C_TEXT, font=(F, 12))
        except tk.TclError:
            pass


def _nav_icon(canvas, key, cx, cy, color):
    """Запасные векторные иконки на Canvas, если Pillow недоступен."""
    w = 1.6

    def line(points, width=w):
        flat = []
        for x, y in points:
            flat.extend((cx + x, cy + y))
        canvas.create_line(*flat, fill=color, width=width,
                           capstyle="round", joinstyle="round")

    def oval(r, dx=0, dy=0, fill=""):
        canvas.create_oval(cx + dx - r, cy + dy - r, cx + dx + r,
                           cy + dy + r, outline="" if fill else color,
                           fill=fill, width=w)

    if key == "home":
        line([(-8, -1), (0, -8), (8, -1)])
        line([(-6, -1), (-6, 7), (6, 7), (6, -1)])
        line([(-2.2, 7), (-2.2, 2), (2.2, 2), (2.2, 7)])
    elif key == "history":
        canvas.create_arc(cx - 6, cy - 6, cx + 6, cy + 6, start=270, extent=270,
                          style="arc", outline=color, width=w)
        line([(-6, -6), (-6, -2.7), (-2.7, -2.7)])
        line([(0, -3.4), (0, 0.2), (2.8, 1.6)], width=max(1, w - 0.4))
    elif key == "bar-chart":
        for dx, top in ((-5, 1), (0, -6), (5, -2)):
            line([(dx, 7), (dx, top)])
    elif key == "activity":
        line([(-8, 0), (-4.6, 0), (-2.6, 5.8), (0.4, -5.8), (2.4, 0), (8, 0)])
    elif key == "calculator":
        canvas.create_rectangle(cx - 6.5, cy - 8, cx + 6.5, cy + 8,
                                outline=color, width=w)
        line([(-3.5, -4.5), (3.5, -4.5)])
        for bx in (-3, 0, 3):
            for by in (0, 4):
                oval(1.0, bx, by, fill=color)
    elif key == "timer":
        oval(6, 0, 1)
        line([(0, -5), (0, -8)])
        line([(-2.5, -8), (2.5, -8)])
        line([(0, 1), (0, -2.6)], width=max(1, w - 0.4))
        line([(0, 1), (2.6, 2.6)], width=max(1, w - 0.4))
    elif key == "book-open":
        line([(-8, -5.5), (-1.2, -4), (-1.2, 6.5), (-8, 5), (-8, -5.5)])
        line([(8, -5.5), (1.2, -4), (1.2, 6.5), (8, 5), (8, -5.5)])
        line([(0, -3.2), (0, 5.2)], width=max(1, w - 0.4))
    elif key == "shopping-bag":
        canvas.create_rectangle(cx - 6, cy - 3, cx + 6, cy + 8,
                                outline=color, width=w)
        canvas.create_arc(cx - 3.4, cy - 6.8, cx + 3.4, cy - 0.2,
                          start=0, extent=180, style="arc", outline=color, width=w)
    elif key == "palette":
        oval(7.5)
        oval(2.0, 2.8, 2.8)
        for dx, dy in ((-3.2, -2.8), (-0.6, -4.4), (2.6, -3.6)):
            oval(1.1, dx, dy, fill=color)
    elif key == "settings":
        oval(5.2)
        oval(1.9)
        for dx, dy in ((0, -8), (0, 8), (-8, 0), (8, 0), (5.7, 5.7),
                       (-5.7, 5.7), (5.7, -5.7), (-5.7, -5.7)):
            line([(dx * 0.68, dy * 0.68), (dx, dy)], width=w)
    elif key == "briefcase":
        canvas.create_rectangle(cx - 8, cy - 3, cx + 8, cy + 7,
                                outline=color, width=w)
        canvas.create_arc(cx - 3.2, cy - 6.2, cx + 3.2, cy - 0.2,
                          start=0, extent=180, style="arc", outline=color, width=w)
        line([(-8, 1.5), (8, 1.5)], width=max(1, w - 0.4))
        oval(1.1, 0, 1.5, fill=color)
    elif key == "person":
        oval(3.0, 0, -3.6)
        canvas.create_arc(cx - 6.4, cy - 0.2, cx + 6.4, cy + 12.6,
                          start=0, extent=180, style="arc", outline=color, width=w)
    elif key == "utensils":
        line([(-4, -7), (-4, 7)])
        line([(-6, -7), (-6, -2)])
        line([(-2, -7), (-2, -2)])
        line([(-6, -2), (-2, -2)])
        line([(4, -7), (4, 7)])
        line([(4, -7), (6.4, -4.5), (6.4, 1), (4, 1)])
    elif key == "wrench":
        line([(-6, 6), (1.6, -1.6)])
        canvas.create_arc(cx + 0.6, cy - 6.6, cx + 6.6, cy - 0.6,
                          start=25, extent=285, style="arc", outline=color, width=w)
    elif key == "scales":
        line([(0, -7), (0, 6)])
        line([(-6, -4.5), (6, -4.5)])
        line([(-4.5, 6), (4.5, 6)])
        line([(-8.5, -1.5), (-5.5, -4.5), (-2.5, -1.5), (-8.5, -1.5)])
        line([(2.5, -1.5), (5.5, -4.5), (8.5, -1.5), (2.5, -1.5)])
    elif key == "arrows":
        line([(-3.5, -7), (-3.5, 7)])
        line([(-6.3, -4), (-3.5, -7), (-0.7, -4)])
        line([(3.5, 7), (3.5, -7)])
        line([(0.7, 4), (3.5, 7), (6.3, 4)])
    elif key == "mask":
        oval(7.0, 0, -1)
        oval(1.5, -3.1, -2.2, fill=color)
        oval(1.5, 3.1, -2.2, fill=color)
        line([(-4.5, 2.8), (4.5, 2.8)], width=max(1, w - 0.4))
    elif key == "target":
        oval(7.0)
        oval(3.2)
        oval(1.0, fill=color)
        for seg in ([(-8, 0), (-5.4, 0)], [(5.4, 0), (8, 0)],
                    [(0, -8), (0, -5.4)], [(0, 5.4), (0, 8)]):
            line(seg, width=max(1, w - 0.4))
    elif key == "zap":
        line([(2, -8), (-3.5, 0.5), (0.5, 0.5), (-2, 8),
              (4, -1.5), (0, -1.5), (2, -8)])
    elif key == "snowflake":
        for ang in (0, 60, 120):
            rad = math.radians(ang)
            dx, dy = 8.0 * math.cos(rad), 8.0 * math.sin(rad)
            line([(-dx, -dy), (dx, dy)])
            for s in (-1, 1):
                ex, ey = s * dx * 0.68, s * dy * 0.68
                for off in (42, -42):
                    a = math.radians(ang + off)
                    bx, by = s * 3.0 * math.cos(a), s * 3.0 * math.sin(a)
                    line([(ex, ey), (ex + bx, ey + by)],
                         width=max(1, w - 0.4))
        oval(1.5, 0, 0, fill=color)
    else:
        oval(7.5)
        _canvas_text(canvas, cx, cy, "?", color, 8, True)


class NavItem(tk.Canvas):
    """Пункт бокового меню: иконка + подпись, активный — мягкая плашка."""

    H = 34

    def __init__(self, parent, key, label, command, icon=None, accent=None):
        self.key, self.label, self.command = key, label, command
        self.icon = icon or key
        self.accent = accent
        self._bg = _parent_bg(parent)
        self._active = self._hover = False
        self._hover_t = 0.0
        self._hover_job = None
        super().__init__(parent, bg=self._bg, highlightthickness=0, bd=0,
                         height=self.H, cursor="hand2", takefocus=1)
        self.bind("<Button-1>", lambda _e: self.command())
        self.bind("<Return>", lambda _e: self.command())
        self.bind("<Enter>", lambda _e: self._set_hover(True))
        self.bind("<Leave>", lambda _e: self._set_hover(False))
        self.bind("<Configure>", lambda _e: self._draw())
        self.bind("<Destroy>", self._on_destroy, add="+")
        self._draw()

    def _on_destroy(self, _event):
        if self._hover_job is not None:
            try:
                self.after_cancel(self._hover_job)
            except Exception:
                pass
            self._hover_job = None

    def set_active(self, on):
        if on != self._active:
            self._active = on
            self._draw()

    def _set_hover(self, on):
        if on == self._hover:
            return
        self._hover = on
        if self._hover_job is not None:
            try:
                self.after_cancel(self._hover_job)
            except Exception:
                pass
            self._hover_job = None
        start = self._hover_t
        target = 1.0 if on else 0.0
        steps = 4

        def step(i):
            self._hover_job = None
            try:
                self._hover_t = start + (target - start) * (i / steps)
                self._draw()
                if i < steps:
                    self._hover_job = self.after(16, lambda: step(i + 1))
            except tk.TclError:
                pass

        self._hover_job = self.after(1, lambda: step(1))

    def _draw(self):
        try:
            self.delete("all")
            w = self.winfo_width() if self.winfo_width() > 1 else 200
            h = self.H
            acc = self.accent or C_ACCENT
            if self._active:
                state = "active"
                fill = _theme_mix(acc, C_CARD, 0.80)
                fg = C_TEXT
            elif self._hover_t > 0:
                state = "hover"
                fill = _theme_mix(self._bg, C_CARD2, self._hover_t)
                base_fg = self.accent or C_MUTED
                fg = _theme_mix(base_fg, C_TEXT, self._hover_t * 0.5)
            else:
                state, fill, fg = "idle", self._bg, self.accent or C_MUTED
            photo = _nav_render(self.icon, self.label, w, h, state, fg, fill,
                                accent=self.accent or "")
            if photo is not None:
                self._photo = photo
                self.create_image(0, 0, anchor="nw", image=photo)
                return
            # запасной вариант без Pillow: обычные линии Canvas
            font = (F, 12, "bold") if state == "active" else (F, 12)
            if state != "idle":
                round_rect(self, 0, 0, w - 1, h - 1, 12, fill=fill, outline=fill)
            if state == "active":
                round_rect(self, 5, 9, 8, h - 9, 2, fill=acc,
                           outline=acc)
            _nav_icon(self, self.icon, 24, h / 2, fg)
            self.create_text(46, h / 2, text=self.label, anchor="w", fill=fg,
                             font=font)
        except tk.TclError:
            pass


class NavGroupHeader(tk.Canvas):
    """Кликабельный заголовок аккордеона со стрелкой и плавным hover."""

    H = 26

    def __init__(self, parent, title, command):
        self.title = title
        self.command = command
        self._bg = _parent_bg(parent)
        self._open = False
        self._hover_t = 0.0
        self._hover_job = None
        super().__init__(parent, bg=self._bg, height=self.H,
                         highlightthickness=0, bd=0, cursor="hand2", takefocus=1)
        self.bind("<Button-1>", lambda _e: self.command())
        self.bind("<Return>", lambda _e: self.command())
        self.bind("<space>", lambda _e: self.command())
        self.bind("<Enter>", lambda _e: self._animate_hover(1.0))
        self.bind("<Leave>", lambda _e: self._animate_hover(0.0))
        self.bind("<Configure>", lambda _e: self._draw())
        self.bind("<Destroy>", self._on_destroy, add="+")
        self._draw()

    def _on_destroy(self, _event):
        if self._hover_job is not None:
            try:
                self.after_cancel(self._hover_job)
            except Exception:
                pass
            self._hover_job = None

    def set_open(self, on):
        on = bool(on)
        if on != self._open:
            self._open = on
            self._draw()

    def _animate_hover(self, target):
        if self._hover_job is not None:
            try:
                self.after_cancel(self._hover_job)
            except Exception:
                pass
            self._hover_job = None
        start = self._hover_t
        steps = 4

        def step(i):
            self._hover_job = None
            try:
                self._hover_t = start + (target - start) * (i / steps)
                self._draw()
                if i < steps:
                    self._hover_job = self.after(16, lambda: step(i + 1))
            except tk.TclError:
                pass

        self._hover_job = self.after(1, lambda: step(1))

    def _draw(self):
        try:
            self.delete("all")
            w = self.winfo_width() if self.winfo_width() > 1 else 200
            h = self.H
            t = self._hover_t
            if t > 0:
                fill = _theme_mix(self._bg, C_CARD2, t)
                round_rect(self, 4, 2, w - 5, h - 2, 8, fill=fill, outline=fill)
            fg = _theme_mix(C_DIM, C_TEXT, t)
            arrow = "▾" if self._open else "▸"
            self.create_text(17, h / 2, text=arrow, anchor="center",
                             fill=C_ACCENT if self._open else fg,
                             font=(F, 10))
            self.create_text(28, h / 2, text=self.title, anchor="w",
                             fill=fg, font=(F, 9, "bold"))
        except tk.TclError:
            pass


class NavAccordion(tk.Frame):
    """Сворачиваемая группа меню: плавное раскрытие/скрытие пунктов."""

    def __init__(self, parent, title, open_=False, on_toggle=None):
        super().__init__(parent, bg=_parent_bg(parent))
        self._open = bool(open_)
        self._full = 0
        self._height = 0.0
        self._anim_job = None
        self.on_toggle = on_toggle
        self.header = NavGroupHeader(self, title, self.toggle)
        self.header.pack(fill="x", pady=(2, 0))
        self.body = tk.Frame(self, bg=_parent_bg(parent), height=0)
        self.body.pack_propagate(False)

    @property
    def is_open(self):
        return self._open

    def finish(self):
        self._full = sum(c.winfo_reqheight() + 2
                         for c in self.body.winfo_children()) + 2
        self.header.set_open(self._open)
        if self._open:
            self._height = float(self._full)
            self.body.configure(height=self._full)
            self.body.pack(fill="x")
        else:
            self._height = 0.0
            self.body.configure(height=0)

    def toggle(self):
        self.set_open(not self._open)

    def set_open(self, open_, animate=True):
        open_ = bool(open_)
        if open_ == self._open:
            return
        self._open = open_
        self.header.set_open(open_)
        if self.on_toggle is not None:
            self.on_toggle()
        if not animate:
            if self._anim_job is not None:
                try:
                    self.after_cancel(self._anim_job)
                except Exception:
                    pass
                self._anim_job = None
            if open_:
                self._height = float(self._full)
                self.body.configure(height=self._full)
                if not self.body.winfo_manager():
                    self.body.pack(fill="x")
            else:
                self._height = 0.0
                self.body.configure(height=0)
                self.body.pack_forget()
            return
        self._animate(self._full if open_ else 0)

    def _animate(self, target):
        if self._anim_job is not None:
            try:
                self.after_cancel(self._anim_job)
            except Exception:
                pass
            self._anim_job = None
        start = float(self._height)
        if target > 0 and not self.body.winfo_manager():
            self.body.configure(height=0)
            self.body.pack(fill="x")
        steps = 7

        def step(i):
            self._anim_job = None
            try:
                t = i / steps
                ease = 1.0 - (1.0 - t) ** 3
                self._height = start + (target - start) * ease
                self.body.configure(height=max(0, int(round(self._height))))
                if i < steps:
                    self._anim_job = self.after(14, lambda: step(i + 1))
                elif target <= 0:
                    self._height = 0.0
                    self.body.pack_forget()
                    self.body.configure(height=0)
                else:
                    self._height = float(target)
            except tk.TclError:
                pass

        step(1)


class Segmented(tk.Frame):
    """Две-три кнопки-переключателя: выбранная подсвечена акцентом."""

    def __init__(self, parent, options, variable, command=None, bg=None):
        super().__init__(parent, bg=bg or C_CARD)
        self.var = variable
        self.command = command
        self.buttons = {}
        for value, label in options:
            button = RButton(self, text=label, kind="seg", small=True,
                             command=lambda v=value: self.select(v))
            button.pack(side="left", padx=(0, 6))
            self.buttons[value] = button
        self.var.trace_add("write", lambda *_: self._paint())
        self._paint()

    def select(self, value):
        self.var.set(value)
        if self.command:
            self.command()

    def _paint(self):
        for value, button in self.buttons.items():
            button.set_kind("seg_on" if self.var.get() == value else "seg")


class Select(tk.Canvas):
    """Выпадающий список в стиле приложения: скруглённое поле и своё меню."""

    def __init__(self, parent, variable, values=(), command=None, width=170,
                 height=34, bg=None):
        self.var = variable
        self.values = [str(v) for v in values]
        self.command = command
        self._width, self._height = width, height
        self._popup = None
        self._list = None
        self._hover = self._focused = False
        self._list_hover = None
        super().__init__(parent, width=width, height=height,
                         bg=bg or _parent_bg(parent), highlightthickness=0, bd=0,
                         cursor="hand2", takefocus=1)
        self.bind("<Button-1>", self._on_click)
        self.bind("<Return>", lambda _e: self.toggle())
        self.bind("<space>", lambda _e: self.toggle())
        self.bind("<Down>", lambda _e: self._step(1))
        self.bind("<Up>", lambda _e: self._step(-1))
        self.bind("<Escape>", lambda _e: self.close())
        self.bind("<Enter>", lambda _e: self._set_hover(True))
        self.bind("<Leave>", lambda _e: self._set_hover(False))
        self.bind("<FocusIn>", lambda _e: self._set_focus(True))
        self.bind("<FocusOut>", lambda _e: self._set_focus(False))
        self.bind("<Configure>", lambda _e: self._draw())
        self.var.trace_add("write", lambda *_: self._draw())
        self._draw()

    def _on_click(self, _event):
        self.focus_set()
        self.toggle()

    def _set_hover(self, on):
        self._hover = on
        self._draw()

    def _set_focus(self, on):
        self._focused = on
        self._draw()

    def set_values(self, values):
        self.values = [str(v) for v in values]
        self.close()
        self._draw()

    def _step(self, delta):
        if not self.values:
            return "break"
        current = self.var.get()
        index = self.values.index(current) if current in self.values else -1
        self._choose(self.values[(index + delta) % len(self.values)])
        return "break"

    def _draw(self):
        try:
            self.delete("all")
            w = self.winfo_width() if self.winfo_width() > 1 else self._width
            h = self.winfo_height() if self.winfo_height() > 1 else self._height
            fill = C_HOVER if self._hover else C_CARD2
            active = self._focused or self._popup is not None
            outline = C_ACCENT if active else C_LINE
            round_rect(self, 1, 1, w - 1, h - 1, min(11, h / 2 - 1),
                       fill=fill, outline=outline, width=1)
            text = self.var.get()
            avail = w - 42
            if _text_size(text, 10)[0] > avail:
                while len(text) > 1 and _text_size(text + "…", 10)[0] > avail:
                    text = text[:-1]
                text += "…"
            photo = _text_photo(text, C_TEXT, 10)
            if photo is not None:
                self.create_image(13, h / 2, anchor="w", image=photo)
            else:
                self.create_text(13, h / 2, anchor="w", text=text, fill=C_TEXT,
                                 font=(F, 12))
            cy = h / 2
            self.create_line(w - 19, cy - 2, w - 14, cy + 3, w - 9, cy - 2,
                             fill=C_MUTED, width=1.6, capstyle="round",
                             joinstyle="round")
        except tk.TclError:
            pass

    def toggle(self):
        if self._popup is not None:
            self.close()
        else:
            self.open()

    def open(self):
        if self._popup is not None or not self.values:
            return
        row_h = 32
        w = max(self.winfo_width(), 144)
        h = row_h * len(self.values) + 12
        top = self._popup = tk.Toplevel(self)
        top.overrideredirect(True)
        top.attributes("-topmost", True)
        top.configure(bg=C_LINE)
        c = self._list = tk.Canvas(top, width=w - 2, height=h - 2, bg=C_CARD2,
                                   highlightthickness=0, bd=0, cursor="hand2")
        c.pack(padx=1, pady=1)
        self._row_h = row_h
        self._list_hover = None
        c.bind("<Motion>", self._on_list_motion)
        c.bind("<Button-1>", self._on_list_click)
        top.bind("<Escape>", lambda _e: self.close(focus=True))
        top.bind("<Up>", lambda _e: self._step(-1))
        top.bind("<Down>", lambda _e: self._step(1))
        top.bind("<Return>", lambda _e: self._choose(self.var.get()))
        top.bind("<FocusOut>", self._on_popup_focus_out)
        x, y = self.winfo_rootx(), self.winfo_rooty() + self.winfo_height() + 4
        if y + h > self.winfo_screenheight() - 8:
            y = self.winfo_rooty() - h - 4
        top.geometry(f"{w}x{h}+{x}+{max(0, y)}")
        self._draw_list()
        self._draw()
        top.lift()
        top.after(20, self._focus_popup)

    def _focus_popup(self):
        if self._popup is not None:
            try:
                self._popup.focus_force()
            except tk.TclError:
                pass

    def _draw_list(self, width=None):
        c = self._list
        if c is None:
            return
        try:
            if not c.winfo_exists():
                return
            c.delete("all")
            w = width or c.winfo_width()
            if w <= 1:
                w = max(self.winfo_width(), 144) - 2
        except tk.TclError:
            return
        current = self.var.get()
        for i, value in enumerate(self.values):
            y0 = 5 + i * self._row_h
            selected, hovered = value == current, i == self._list_hover
            if selected or hovered:
                fill = C_SELECT if selected else C_CARD2
                round_rect(c, 4, y0, w - 4, y0 + self._row_h - 2, 9,
                           fill=fill, outline=fill)
            if selected:
                c.create_oval(13, y0 + 12, 19, y0 + 18, fill=C_ACCENT, outline="")
            text = value
            avail = w - (52 if selected else 34)
            if _text_size(text, 10)[0] > avail:
                while len(text) > 1 and _text_size(text + "…", 10)[0] > avail:
                    text = text[:-1]
                text += "…"
            color = C_ON_SELECT if selected else (C_TEXT if hovered else C_MUTED)
            photo = _text_photo(text, color, 10, selected)
            if photo is not None:
                c.create_image(28 if selected else 16, y0 + self._row_h / 2 - 1,
                               anchor="w", image=photo)
            else:
                c.create_text(28 if selected else 16, y0 + self._row_h / 2 - 1,
                              anchor="w", text=text, fill=color,
                              font=(F, 12, "bold") if selected else (F, 12))

    def _list_index(self, y):
        index = int((y - 5) // self._row_h)
        return index if 0 <= index < len(self.values) else None

    def _on_list_motion(self, event):
        index = self._list_index(event.y)
        if index != self._list_hover:
            self._list_hover = index
            self._draw_list(event.widget.winfo_width() if event.widget.winfo_width() > 1 else None)

    def _on_list_click(self, event):
        index = self._list_index(event.y)
        if index is None:
            self.close()
        else:
            self._choose(self.values[index])

    def _on_popup_focus_out(self, _event):
        self.after(70, self._check_popup_focus)

    def _check_popup_focus(self):
        if self._popup is None or not self.winfo_exists():
            return
        try:
            if not self._popup.winfo_exists():
                self._popup = self._list = None
                return
            focus = self.focus_get()
            if focus not in (self._popup, self._list, self):
                self.close()
        except (tk.TclError, KeyError):
            self.close()

    def _choose(self, value):
        self.var.set(value)
        self.close()
        if callable(self.command):
            self.command(value)

    def close(self, focus=False):
        popup, self._popup, self._list = self._popup, None, None
        if popup is not None:
            try:
                popup.destroy()
            except tk.TclError:
                pass
        if focus:
            try:
                self.focus_set()
            except tk.TclError:
                pass
        self._draw()


class ServerPicker(tk.Canvas):
    """Кнопка «Город ▾» и центрированная плитка 4×5 с эмблемами серверов."""

    COLUMNS = 4
    CELL_W, CELL_H, GAP = 138, 52, 8

    def __init__(self, parent, variable, command=None, width=170, height=34,
                 bg=None, emblem_cache=None):
        _load_pil()
        self.var = variable
        self.command = command
        self._width, self._height = width, height
        self.cache = emblem_cache
        self._popup = None
        self._canvas = None
        self._hover = self._focused = False
        self._tile_hover = None
        self._photos = {}
        self._pending = queue.SimpleQueue()
        self._preload_done = self.cache is None or Image is None
        super().__init__(parent, width=width, height=height,
                         bg=bg or _parent_bg(parent), highlightthickness=0, bd=0,
                         cursor="hand2", takefocus=1)
        self.bind("<Button-1>", self._on_click)
        self.bind("<Return>", lambda _e: self.toggle())
        self.bind("<space>", lambda _e: self.toggle())
        self.bind("<Escape>", lambda _e: self.close())
        self.bind("<Enter>", lambda _e: self._set_hover(True))
        self.bind("<Leave>", lambda _e: self._set_hover(False))
        self.bind("<FocusIn>", lambda _e: self._set_focus(True))
        self.bind("<FocusOut>", lambda _e: self._set_focus(False))
        self.bind("<Configure>", lambda _e: self._draw())
        self.var.trace_add("write", lambda *_: self._draw())
        if not self._preload_done:
            # Синхронизация эмблем — после показа окна, в фоновом потоке.
            self.after(300, self._start_emblem_preload)
        self._draw()

    @staticmethod
    def _code_for_city(city):
        return MARKET_SERVER_BY_CITY.get(str(city or "").strip(), "RU1")

    def _start_emblem_preload(self):
        if self._preload_done:
            return
        threading.Thread(target=self._preload_worker, daemon=True).start()
        self.after(80, self._poll_emblems)

    def _preload_worker(self):
        try:
            for code, city in MARKET_SERVERS:
                try:
                    image = self.cache.load(code, city, 40)
                except Exception:
                    image = None
                if image is not None:
                    self._pending.put((code, image))
        finally:
            self._pending.put((None, None))

    def _poll_emblems(self):
        _load_pil()
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        changed = False
        selected = self._code_for_city(self.var.get())
        while True:
            try:
                code, image = self._pending.get(block=False)
            except queue.Empty:
                break
            if code is None:
                self._preload_done = True
                continue
            if image is not None and ImageTk is not None:
                try:
                    self._photos[(code, 40)] = ImageTk.PhotoImage(
                        self._tint_emblem(image))
                    if code == selected or self._popup is not None:
                        changed = True
                except Exception:
                    pass
        if changed:
            self._draw()
            if self._popup is not None:
                self._draw_popup()
        if not self._preload_done:
            self.after(100, self._poll_emblems)

    @staticmethod
    def _tint_emblem(img):
        _load_pil()
        if img is None or Image is None:
            return img
        try:
            if img.mode != "RGBA":
                img = img.convert("RGBA")
            alpha = img.split()[-1]
            tint = Image.new("RGBA", img.size, _rgb(C_TEXT) + (255,))
            tint.putalpha(alpha)
            return tint
        except Exception:
            return img

    def _emblem_photo(self, code, city, size):
        _load_pil()
        key = (code, size)
        photo = self._photos.get(key)
        if photo is not None:
            return photo
        if self.cache is None or Image is None or ImageTk is None:
            return None
        raw = self.cache.peek(code, 40)
        if raw is not None:
            try:
                img = (raw.resize((size, size), Image.LANCZOS)
                       if raw.size != (size, size) else raw)
            except Exception:
                img = raw
            img = self._tint_emblem(img)
        else:
            img = self.cache.fallback(city, size)
        if img is None:
            return None
        try:
            photo = ImageTk.PhotoImage(img)
        except Exception:
            return None
        self._photos[key] = photo
        return photo

    def _on_click(self, _event):
        self.focus_set()
        self.toggle()

    def _set_hover(self, on):
        self._hover = on
        self._draw()

    def _set_focus(self, on):
        self._focused = on
        self._draw()

    def _draw(self):
        try:
            self.delete("all")
            w = self.winfo_width() if self.winfo_width() > 1 else self._width
            h = self.winfo_height() if self.winfo_height() > 1 else self._height
            fill = C_HOVER if self._hover else C_CARD2
            active = self._focused or self._popup is not None
            outline = C_ACCENT if active else C_LINE
            round_rect(self, 1, 1, w - 1, h - 1, min(11, h / 2 - 1),
                       fill=fill, outline=outline, width=1)
            city = self.var.get() or MARKET_SERVER_LABEL["RU1"]
            code = self._code_for_city(city)
            photo = self._emblem_photo(code, city, 24)
            x = 12
            if photo is not None:
                self.create_image(x + 12, h / 2, image=photo)
                x += 30
            avail = w - x - 24
            text = city
            if _text_size(text, 10)[0] > avail:
                while len(text) > 1 and _text_size(text + "…", 10)[0] > avail:
                    text = text[:-1]
                text += "…"
            p = _text_photo(text, C_TEXT, 10)
            if p is not None:
                self.create_image(x, h / 2, anchor="w", image=p)
            else:
                self.create_text(x, h / 2, anchor="w", text=text, fill=C_TEXT,
                                 font=(F, 12))
            self.create_text(w - 15, h / 2 - 1, text="▾", fill=C_MUTED,
                             font=(F, 11))
        except tk.TclError:
            pass

    @classmethod
    def _popup_size(cls):
        rows = (len(MARKET_SERVERS) + cls.COLUMNS - 1) // cls.COLUMNS
        return (cls.COLUMNS * cls.CELL_W + (cls.COLUMNS + 1) * cls.GAP,
                rows * cls.CELL_H + (rows + 1) * cls.GAP)

    def toggle(self):
        if self._popup is not None:
            self.close()
        else:
            self.open()

    def open(self):
        if self._popup is not None:
            return
        w, h = self._popup_size()
        root = self.winfo_toplevel()
        try:
            rx, ry = root.winfo_rootx(), root.winfo_rooty()
            rw, rh = root.winfo_width(), root.winfo_height()
        except tk.TclError:
            rx = ry = rw = rh = 0
        left, top, right, bottom = work_area()
        if rw <= 1 or rh <= 1:
            x = left + (right - left - w) // 2
            y = top + (bottom - top - h) // 2
        else:
            x = rx + (rw - w) // 2
            y = ry + (rh - h) // 2
        x = max(left + 8, min(x, right - w - 8))
        y = max(top + 8, min(y, bottom - h - 8))
        top_w = self._popup = tk.Toplevel(self)
        top_w.overrideredirect(True)
        top_w.attributes("-topmost", True)
        top_w.configure(bg=C_LINE)
        c = self._canvas = tk.Canvas(top_w, width=w - 2, height=h - 2,
                                     bg=C_CARD2, highlightthickness=0, bd=0,
                                     cursor="hand2")
        c.pack(padx=1, pady=1)
        self._tile_hover = None
        c.bind("<Motion>", self._on_motion)
        c.bind("<Button-1>", self._on_tile_click)
        c.bind("<Leave>", lambda _e: self._set_tile_hover(None))
        top_w.bind("<Escape>", lambda _e: self.close(focus=True))
        top_w.bind("<FocusOut>", self._on_popup_focus_out)
        top_w.geometry(f"{w}x{h}+{x}+{y}")
        self._draw_popup()
        self._draw()
        top_w.lift()
        # Внутри модального окна передаём grab всплывающей плитке, иначе
        # клики по серверам уходят в родительское окно.
        self._prev_grab = None
        try:
            current = top_w.grab_current()
        except tk.TclError:
            current = None
        if current is not None and current is not top_w:
            self._prev_grab = current
            try:
                top_w.grab_set()
            except tk.TclError:
                self._prev_grab = None
        top_w.after(20, self._focus_popup)

    def _focus_popup(self):
        if self._popup is not None:
            try:
                self._popup.focus_force()
            except tk.TclError:
                pass

    def _draw_popup(self):
        c = self._canvas
        if c is None:
            return
        try:
            if not c.winfo_exists():
                return
            c.delete("all")
        except tk.TclError:
            return
        current = self.var.get()
        for index, (code, city) in enumerate(MARKET_SERVERS):
            row, col = divmod(index, self.COLUMNS)
            x0 = self.GAP + col * (self.CELL_W + self.GAP)
            y0 = self.GAP + row * (self.CELL_H + self.GAP)
            x1, y1 = x0 + self.CELL_W, y0 + self.CELL_H
            selected = city == current
            hovered = index == self._tile_hover
            if selected:
                fill, outline = C_SELECT, C_ACCENT
            elif hovered:
                fill, outline = C_HOVER, C_LINE
            else:
                fill, outline = C_CARD, C_LINE
            round_rect(c, x0, y0, x1, y1, 10, fill=fill, outline=outline,
                       width=1)
            cy = (y0 + y1) / 2
            tx = x0 + 10
            photo = self._emblem_photo(code, city, 28)
            if photo is not None:
                c.create_image(x0 + 24, cy, image=photo)
                tx = x0 + 42
            color = C_ON_SELECT if selected else C_TEXT
            avail = x1 - tx - 8
            text = city
            if _text_size(text, 10, selected)[0] > avail:
                while len(text) > 1 and _text_size(
                        text + "…", 10, selected)[0] > avail:
                    text = text[:-1]
                text += "…"
            p = _text_photo(text, color, 10, selected)
            if p is not None:
                c.create_image(tx, cy, anchor="w", image=p)
            else:
                c.create_text(tx, cy, anchor="w", text=text, fill=color,
                              font=(F, 11, "bold") if selected else (F, 11))

    def _tile_index(self, x, y):
        col = int((x - self.GAP) // (self.CELL_W + self.GAP))
        row = int((y - self.GAP) // (self.CELL_H + self.GAP))
        if not 0 <= col < self.COLUMNS:
            return None
        index = row * self.COLUMNS + col
        return index if 0 <= index < len(MARKET_SERVERS) else None

    def _on_motion(self, event):
        index = self._tile_index(event.x, event.y)
        if index != self._tile_hover:
            self._tile_hover = index
            self._draw_popup()

    def _set_tile_hover(self, index):
        if index != self._tile_hover:
            self._tile_hover = index
            self._draw_popup()

    def _on_tile_click(self, event):
        index = self._tile_index(event.x, event.y)
        if index is None:
            self.close()
            return
        self._choose(MARKET_SERVERS[index][0])

    def _choose(self, code):
        city = MARKET_SERVER_LABEL.get(code, code)
        self.var.set(city)
        self.close()
        if callable(self.command):
            self.command(code)

    def _on_popup_focus_out(self, _event):
        self.after(70, self._check_popup_focus)

    def _check_popup_focus(self):
        if self._popup is None or not self.winfo_exists():
            return
        try:
            if not self._popup.winfo_exists():
                self._popup = self._canvas = None
                return
            focus = self.focus_get()
            if focus not in (self._popup, self._canvas, self):
                self.close()
        except (tk.TclError, KeyError):
            self.close()

    def close(self, focus=False):
        popup, self._popup, self._canvas = self._popup, None, None
        if popup is not None:
            try:
                popup.grab_release()
            except tk.TclError:
                pass
            try:
                popup.destroy()
            except tk.TclError:
                pass
        prev = getattr(self, "_prev_grab", None)
        self._prev_grab = None
        if prev is not None:
            try:
                if prev.winfo_exists():
                    prev.grab_set()
            except tk.TclError:
                pass
        if focus:
            try:
                self.focus_set()
            except tk.TclError:
                pass
        self._tile_hover = None
        self._draw()


class Slider(tk.Canvas):
    """Ползунок громкости/прозрачности: розовая дорожка и круглая ручка."""

    def __init__(self, parent, variable, from_=0, to=100, command=None,
                 on_release=None, width=220, bg=None):
        self.var = variable
        self.lo, self.hi = float(from_), float(to)
        self.command, self.on_release = command, on_release
        self._width = width
        self._drag = False
        super().__init__(parent, width=width, height=30, bg=bg or C_CARD,
                         highlightthickness=0, bd=0, cursor="hand2", takefocus=1)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_move)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<Left>", lambda _e: self._nudge(-5))
        self.bind("<Right>", lambda _e: self._nudge(5))
        self.bind("<Configure>", lambda _e: self._draw())
        self.var.trace_add("write", lambda *_: self._draw())
        self._draw()

    def _value(self):
        try:
            return max(self.lo, min(self.hi, float(self.var.get())))
        except (tk.TclError, ValueError):
            return self.lo

    def _draw(self):
        try:
            self.delete("all")
            w = self.winfo_width() if self.winfo_width() > 1 else self._width
            h = self.winfo_height() if self.winfo_height() > 1 else 30
            pad, cy = 11, h / 2
            frac = (self._value() - self.lo) / (self.hi - self.lo)
            x = pad + (w - 2 * pad) * frac
            round_rect(self, pad, cy - 4, w - pad, cy + 4, 4, fill=C_CARD2,
                       outline=C_CARD2)
            if x > pad + 1:
                round_rect(self, pad, cy - 4, max(pad + 9, x), cy + 4, 4,
                           fill=C_ACCENT, outline=C_ACCENT)
            r = 8
            self.create_oval(x - r, cy - r, x + r, cy + r,
                             fill=C_ON_ACCENT if _theme_lum(C_ACCENT) > 0.55
                             else "#FFFFFF", outline=C_ACCENT, width=2.4)
        except tk.TclError:
            pass

    def _set_from_x(self, x):
        w = self.winfo_width() if self.winfo_width() > 1 else self._width
        pad = 11
        frac = max(0.0, min(1.0, (x - pad) / max(1, w - 2 * pad)))
        value = int(round(self.lo + frac * (self.hi - self.lo)))
        if str(value) != str(self.var.get()):
            self.var.set(value)
        if callable(self.command):
            self.command(value)
        return value

    def _on_press(self, event):
        self.focus_set()
        self._drag = True
        self._set_from_x(event.x)

    def _on_move(self, event):
        if self._drag:
            self._set_from_x(event.x)

    def _on_release(self, event):
        if self._drag:
            self._drag = False
            value = self._set_from_x(event.x)
            if callable(self.on_release):
                self.on_release(value)

    def _nudge(self, delta):
        value = int(max(self.lo, min(self.hi, self._value() + delta)))
        self.var.set(value)
        if callable(self.command):
            self.command(value)
        if callable(self.on_release):
            self.on_release(value)
        return "break"


def plus_badge(parent, positive, bg=None):
    """Круглый значок «+» или «−» для карточек прихода и расхода."""
    c = tk.Canvas(parent, width=32, height=32, bg=bg or C_CARD,
                  highlightthickness=0, bd=0)
    tint = _theme_mix(C_CARD, C_GREEN if positive else C_RED, 0.20)
    fg = C_GREEN if positive else C_RED
    c.create_oval(1, 1, 31, 31, fill=tint, outline="")
    c.create_line(10, 16, 22, 16, fill=fg, width=2.4, capstyle="round")
    if positive:
        c.create_line(16, 10, 16, 22, fill=fg, width=2.4, capstyle="round")
    return c


class LogoMark(tk.Canvas):
    """Значок программы в боковой панели (icon.png), с запасной буквой M."""

    def __init__(self, parent, bg=None, size=46):
        _load_pil()
        super().__init__(parent, width=size, height=size, bg=bg or C_SIDE,
                         highlightthickness=0, bd=0)
        self._photo = None
        if ImageTk is not None:
            try:
                img = _logo_image(size)
                if img is not None:
                    self._photo = ImageTk.PhotoImage(img)
                    self.create_image(size / 2, size / 2, image=self._photo)
                    return
            except Exception:
                pass
        s = size
        round_rect(self, 0, 0, s - 1, s - 1, s // 4, fill=C_ACCENT, outline=C_ACCENT)
        m = s / 64.0
        self.create_line(13 * m, 46 * m, 13 * m, 18 * m, 32 * m, 35 * m,
                         51 * m, 18 * m, 51 * m, 46 * m, fill=C_ON_ACCENT,
                         width=max(3, int(7 * m)), capstyle="round", joinstyle="round")


class GamePill(tk.Canvas):
    """Сеть внизу боковой панели: «В сети» зелёный, «Не в сети» красный и пульсирует."""

    PHASES = 12

    def __init__(self, parent, bg=None, width=172):
        super().__init__(parent, width=width, height=34, bg=bg or C_SIDE,
                         highlightthickness=0, bd=0)
        self._pw = width
        self.on = False
        self._phase = 0
        self._job = None
        self._img_id = None
        self._photo = None
        self._draw()
        self.bind("<Destroy>", self._on_destroy)
        self._job = self.after(140, self._tick)

    def _on_destroy(self, _event=None):
        if self._job is not None:
            try:
                self.after_cancel(self._job)
            except Exception:
                pass
            self._job = None

    def set_state(self, on):
        on = bool(on)
        if on == self.on:
            return
        self.on = on
        if self._job is not None:
            try:
                self.after_cancel(self._job)
            except Exception:
                pass
            self._job = None
        self._phase = 0
        self._draw()
        if not self.on:
            self._job = self.after(140, self._tick)

    def _tick(self):
        self._job = None
        try:
            if not self.winfo_exists() or self.on:
                return
            if not _window_shown(self):
                # В трее/свёрнуто пульс не нужен: не жжём CPU в фоне.
                self._job = self.after(600, self._tick)
                return
        except tk.TclError:
            return
        self._phase = (self._phase + 1) % self.PHASES
        self._draw()
        self._job = self.after(140, self._tick)

    def _draw(self):
        try:
            w, h = self._pw, 34
            photo = _game_pill_photo(self.on, self._phase, w, h)
            if photo is not None:
                if self._img_id is None:
                    self.delete("all")
                    self._img_id = self.create_image(0, 0, anchor="nw", image=photo)
                else:
                    self.itemconfigure(self._img_id, image=photo)
                self._photo = photo
                return
            self.delete("all")
            self._img_id = None
            t = 0.0
            if not self.on:
                t = 0.5 - 0.5 * math.cos(2 * math.pi * self._phase / self.PHASES)
            fill = (_theme_mix(C_CARD, C_GREEN, 0.22) if self.on else
                    _theme_mix(C_CARD, C_RED, 0.14 + 0.12 * t))
            outline = (_theme_mix(C_CARD, C_GREEN, 0.45) if self.on else
                       _theme_mix(C_LINE, C_RED, 0.35 + 0.25 * t))
            dot = C_GREEN if self.on else _theme_mix(C_RED, C_TEXT, 0.25 * t)
            fg = C_GREEN if self.on else _theme_mix(C_RED, C_TEXT, 0.25 * t)
            round_rect(self, 1, 1, w - 1, h - 1, 16, fill=fill, outline=outline, width=1)
            self.create_oval(14, 13, 22, 21, fill=dot, outline="")
            _canvas_text(self, 30, 17, "В сети" if self.on else "Не в сети",
                         fg, 9, True, anchor="w")
        except tk.TclError:
            pass


def _hero_bg_image(w, h):
    """Фон главной карточки: тёмная заливка и мягкое розовое свечение слева."""
    _load_pil()
    if Image is None or ImageDraw is None or ImageTk is None:
        return None
    scale = 2
    W, H = w * scale, h * scale
    # свечение считаем на маленьком холсте (в 8 раз меньше) и растягиваем — так быстро
    step = 8
    qw, qh = max(2, W // step), max(2, H // step)
    glow = Image.new("RGB", (qw, qh), C_CARD)
    px = glow.load()
    accent = Image.new("RGB", (1, 1), C_ACCENT).getpixel((0, 0))
    base = Image.new("RGB", (1, 1), C_CARD).getpixel((0, 0))
    cx, cy = W * 0.10, H * 0.78
    radius = max(W * 0.42, H * 1.15)
    for yy in range(qh):
        dy = ((yy + 0.5) * step - cy) / radius
        for xx in range(qw):
            dx = ((xx + 0.5) * step - cx) / radius
            dist = math.hypot(dx, dy)
            if dist < 1.0:
                k = (1.0 - dist) ** 2 * 0.30
                px[xx, yy] = tuple(
                    int(base[i] + (accent[i] - base[i]) * k) for i in range(3))
    img = glow.resize((W, H), Image.BICUBIC)
    shape = Image.new("L", (W, H), 0)
    ImageDraw.Draw(shape).rounded_rectangle(
        (0, 0, W - 1, H - 1), radius=CARD_RADIUS * scale, fill=255)
    out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    out.paste(img, (0, 0), shape)
    ImageDraw.Draw(out).rounded_rectangle(
        (0, 0, W - 1, H - 1), radius=CARD_RADIUS * scale,
        outline=C_LINE, width=scale)
    return out.resize((w, h), Image.LANCZOS)


class Hero(tk.Canvas):
    """Карточка общего баланса: свечение, счётчики-пилюли и кнопка правки."""

    H = 174

    def __init__(self, parent, command):
        super().__init__(parent, bg=C_BG, height=self.H, highlightthickness=0, bd=0)
        self.command = command
        self.data = (0, 0, "")
        self._photo = None
        self._bg_size = (0, 0)
        self._bg_job = None
        self._img_id = self.create_image(0, 0, anchor="nw")
        self._btn = RButton(self, text="Поправить вручную", style="Ghost.TButton",
                            command=command, bg=C_CARD)
        self._btn_win = self.create_window(0, 0, anchor="ne", window=self._btn)
        self.bind("<Configure>", self._on_configure)
        self._draw()

    def _on_configure(self, _event=None):
        self._draw()
        if self._bg_job is None:
            self._bg_job = self.after(30, self._paint_bg)

    def _paint_bg(self):
        _load_pil()
        self._bg_job = None
        try:
            if not self.winfo_exists():
                return
            w, h = self.winfo_width(), self.winfo_height()
            if w < 8 or h < 8 or (w, h) == self._bg_size:
                return
            self._bg_size = (w, h)
            img = _hero_bg_image(w, h)
            if img is not None:
                self._photo = ImageTk.PhotoImage(img)
                self.itemconfigure(self._img_id, image=self._photo)
                self.configure(bg=C_BG)
            else:
                self.configure(bg=C_CARD)
                self.itemconfigure(self._img_id, image="")
        except Exception:
            pass

    def update_data(self, cash, bank, hint):
        self.data = (cash, bank, hint or "")
        self._draw()

    def _draw(self):
        try:
            self.delete("txt")
            w = self.winfo_width() if self.winfo_width() > 1 else 640
            h = self.H
            self.coords(self._btn_win, w - 22, 18)
            _canvas_text(self, 26, 19, "ВСЕГО ДЕНЕГ", C_DIM, 9, True,
                         anchor="nw", tags="txt")
            cash, bank, hint = self.data
            _canvas_text(self, 25, 36, f"{fmt(cash + bank)} $", C_TEXT, 32, True,
                         anchor="nw", tags="txt")
            x, cy = 26, 112
            for label, value, color in (("Наличные", cash, C_GREEN),
                                        ("Банк", bank, C_ACCENT)):
                amount = f"{fmt(value)} $"
                lw, _ = _text_size(label, 9)
                vw, _ = _text_size(amount, 9, True)
                pw = 22 + lw + 6 + vw + 12
                round_rect(self, x, cy - 13, x + pw, cy + 13, 13,
                           fill=C_CARD2, outline=C_LINE, tags="txt")
                self.create_oval(x + 10, cy - 3, x + 16, cy + 3, fill=color,
                                 outline="", tags="txt")
                _canvas_text(self, x + 22, cy, label, C_MUTED, 9,
                             anchor="w", tags="txt")
                _canvas_text(self, x + 22 + lw + 6, cy, amount, C_TEXT, 9, True,
                             anchor="w", tags="txt")
                x += pw + 8
            avail = w - 52
            if _text_size(hint, 9)[0] > avail:
                while len(hint) > 1 and _text_size(hint + "…", 9)[0] > avail:
                    hint = hint[:-1]
                hint += "…"
            _canvas_text(self, 26, 140, hint, C_DIM, 9, anchor="nw", tags="txt")
            self.tag_raise("txt", self._img_id)
            self.tag_raise(self._btn_win)
        except tk.TclError:
            pass


class CatBars(tk.Canvas):
    """Категории с полосками: сразу видно, на что уходит основная часть денег."""

    ROW = 34

    def __init__(self, parent, color, bg=None):
        super().__init__(parent, bg=bg or C_CARD, height=44,
                         highlightthickness=0, bd=0)
        self.color = color
        self.rows = []
        self.bind("<Configure>", lambda _e: self._draw())

    def set_rows(self, rows):
        self.rows = list(rows[:6])
        self.configure(height=max(44, len(self.rows) * self.ROW + 2))
        self._draw()

    def _draw(self):
        try:
            self.delete("all")
            w = self.winfo_width() if self.winfo_width() > 1 else 300
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        if not self.rows:
            _canvas_text(self, 0, 22, "Пока пусто", C_DIM, 10, anchor="w")
            return
        peak = max([amount for _name, amount in self.rows] + [1])
        for i, (name, total) in enumerate(self.rows):
            y = i * self.ROW
            name = str(name)
            avail = w - 110
            if _text_size(name, 10)[0] > avail:
                while len(name) > 1 and _text_size(name + "…", 10)[0] > avail:
                    name = name[:-1]
                name += "…"
            _canvas_text(self, 1, y + 10, name, C_TEXT, 10, anchor="w")
            _canvas_text(self, w - 1, y + 10, f"{fmt(total)} $", C_TEXT, 9, True,
                         anchor="e")
            yb = y + 25
            round_rect(self, 0, yb, w - 1, yb + 6, 3, fill=C_CARD2,
                       outline=C_CARD2)
            fw = max(8, (w - 1) * total / peak)
            round_rect(self, 0, yb, fw, yb + 6, 3, fill=self.color,
                       outline=self.color)


TITLEBAR_HEIGHT = 38
_BG_BRUSH = None


def _window_hwnd(win):
    win.update_idletasks()
    return USER32.GetParent(win.winfo_id()) or win.winfo_id()


def _window_shown(win):
    """Окно реально видно на экране (не свёрнуто и не спрятано в трей)."""
    try:
        root = win.winfo_toplevel()
        if root.state() in ("iconic", "withdrawn"):
            return False
        hwnd = USER32.GetParent(root.winfo_id()) or root.winfo_id()
        return bool(USER32.IsWindowVisible(hwnd))
    except Exception:
        return True


def dark_title_bar(win):
    """Тёмная тема DWM (Windows 10/11), чтобы при разворачивании не было белой вспышки."""
    try:
        hwnd = _window_hwnd(win)
        value = ctypes.c_int(1)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(value), 4)
        border = ctypes.c_uint(0xFFFFFFFE)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 34, ctypes.byref(border), 4)
    except Exception:
        pass


def apply_dark_window_style(win, appwindow=True):
    """Стили Win32: окно в панели задач, кнопка сворачивания и тёмная кисть класса."""
    global _BG_BRUSH
    try:
        hwnd = _window_hwnd(win)
        ex = USER32.GetWindowLongW(hwnd, -20)
        if appwindow:
            ex = (ex | 0x00040000 | 0x00020000) & ~0x00000080
        else:
            ex = (ex & ~0x00040000) | 0x00000080
        USER32.SetWindowLongW(hwnd, -20, ex)
        style = USER32.GetWindowLongW(hwnd, -16)
        USER32.SetWindowLongW(hwnd, -16, style | 0x00020000)
        if _BG_BRUSH is None:
            gdi = ctypes.windll.gdi32
            gdi.CreateSolidBrush.argtypes = [wintypes.COLORREF]
            gdi.CreateSolidBrush.restype = wintypes.HBRUSH
            r, g, b = _rgb(C_BG)
            _BG_BRUSH = gdi.CreateSolidBrush(r | (g << 8) | (b << 16))
        try:
            set_class = ctypes.windll.user32.SetClassLongPtrW
            set_class.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_void_p]
            set_class.restype = ctypes.c_void_p
            set_class(hwnd, -10, _BG_BRUSH)  # GCLP_HBRBACKGROUND
        except Exception:
            ctypes.windll.user32.SetClassLongW(hwnd, -10, _BG_BRUSH)
        dark_title_bar(win)
        USER32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0027)
    except Exception:
        pass


def native_window_drag(win):
    """Нативное перемещение окна ядром Windows — без self.geometry() в B1-Motion."""
    try:
        hwnd = _window_hwnd(win)
        ctypes.windll.user32.ReleaseCapture()
        ctypes.windll.user32.SendMessageW(hwnd, 0x00A1, 2, 0)  # WM_NCLBUTTONDOWN, HTCAPTION
    except Exception:
        pass


def _resized_geometry(x, y, w, h, dx, dy, direction, min_w, min_h, bounds=None):
    """Новые (x, y, w, h) при потягивании за край/угол окна."""
    right_edge, bottom_edge = x + w, y + h
    if "e" in direction:
        w = max(min_w, w + dx)
    if "w" in direction:
        w = max(min_w, w - dx)
        x = right_edge - w
    if "s" in direction:
        h = max(min_h, h + dy)
    if "n" in direction:
        h = max(min_h, h - dy)
        y = bottom_edge - h
    if bounds:
        left, top, right, bottom = bounds
        if "e" in direction:
            w = max(min_w, min(w, right - x))
        if "w" in direction:
            x = max(left, min(x, right_edge - min_w))
            w = right_edge - x
        if "s" in direction:
            h = max(min_h, min(h, bottom - y))
        if "n" in direction:
            y = max(top, min(y, bottom_edge - min_h))
            h = bottom_edge - y
    return x, y, w, h


_DRAG_WINDOWS = set()


def _window_drag_active():
    """Идёт ли сейчас перетаскивание какого-либо окна программы."""
    for win in list(_DRAG_WINDOWS):
        try:
            if win.winfo_exists():
                return True
        except Exception:
            pass
        _DRAG_WINDOWS.discard(win)
    return False


def window_drag_handlers(win, on_end=None):
    """Перетаскивание окна за шапку смещением координат мыши.

    Чистый Tk-обработчик вместо WM_NCLBUTTONDOWN: не отдаёт окно системе,
    не теряет grab/фокус и не даёт главному окну свернуться в трей.
    """
    def start(event):
        try:
            win._drag_offset = (event.x_root - win.winfo_x(),
                                event.y_root - win.winfo_y())
            _DRAG_WINDOWS.add(win)
            win.focus_force()
        except tk.TclError:
            win._drag_offset = None
            _DRAG_WINDOWS.discard(win)
        return "break"

    def move(event):
        offset = getattr(win, "_drag_offset", None)
        if not offset:
            return "break"
        try:
            x = int(event.x_root - offset[0])
            y = int(event.y_root - offset[1])
            win.geometry(f"+{x}+{y}")
        except tk.TclError:
            win._drag_offset = None
            _DRAG_WINDOWS.discard(win)
        return "break"

    def end(_event=None):
        win._drag_offset = None
        _DRAG_WINDOWS.discard(win)
        if callable(on_end):
            try:
                on_end()
            except Exception:
                pass
        return "break"

    return start, move, end


def native_show_window(win, command):
    """ShowWindow(hwnd, 6) — свернуть, ShowWindow(hwnd, 9) — восстановить."""
    try:
        hwnd = _window_hwnd(win)
        ctypes.windll.user32.ShowWindow(hwnd, int(command))
    except Exception:
        pass


def _focus_root_soon(root):
    def focus():
        try:
            if root.grab_current() is None:
                root.focus_force()
        except tk.TclError:
            pass
    try:
        root.after(20, focus)
    except tk.TclError:
        pass


def _bind_modal_outside(win, on_close):
    def outside(event):
        try:
            if not win.winfo_exists():
                return
            x0, y0 = win.winfo_rootx(), win.winfo_rooty()
            if not (x0 <= event.x_root < x0 + win.winfo_width()
                    and y0 <= event.y_root < y0 + win.winfo_height()):
                if callable(on_close):
                    on_close()
        except tk.TclError:
            pass
    win.bind("<ButtonPress-1>", outside, add="+")


def close_modal(win, root=None):
    """Закрыть модальное окно: снять grab, уничтожить и вернуть фокус главному."""
    try:
        win.grab_release()
    except Exception:
        pass
    try:
        current = win.grab_current()
        if current is not None:
            current.grab_release()
    except Exception:
        pass
    try:
        win.destroy()
    except Exception:
        pass
    if root is not None:
        _focus_root_soon(root)


def _icon_button(parent, text, command, bg=None, danger=False):
    """Компактная кнопка-иконка 30x30 в стиле приложения."""
    size = 30
    c = tk.Canvas(parent, width=size, height=size, bg=bg or C_BG,
                  highlightthickness=0, bd=0, cursor="hand2", takefocus=1)
    state = {"hover": False, "armed": False}

    def draw():
        try:
            c.delete("all")
            if danger and state["hover"]:
                fill, outline, fg = C_RED, C_RED, "#FFFFFF"
            elif state["hover"]:
                fill, outline, fg = C_CARD2, C_LINE, C_TEXT
            else:
                fill, outline, fg = C_CARD2, C_LINE, C_MUTED
            round_rect(c, 1, 1, size - 1, size - 1, 8, fill=fill,
                       outline=outline, width=1)
            c.create_text(size / 2, size / 2, text=text, fill=fg,
                          font=(F, 12))
        except tk.TclError:
            pass

    def release(event):
        was = state["armed"]
        state["armed"] = False
        if not was:
            return
        try:
            over = c.winfo_containing(event.x_root, event.y_root) is c
        except Exception:
            over = False
        if over and callable(command):
            command()

    c.bind("<Enter>", lambda _e: (state.update(hover=True), draw()))
    c.bind("<Leave>", lambda _e: (state.update(hover=False), draw()))
    c.bind("<ButtonPress-1>", lambda _e: state.update(armed=True))
    c.bind("<ButtonRelease-1>", release)
    c.bind("<Return>", lambda _e: command() if callable(command) else None)
    c.bind("<space>", lambda _e: command() if callable(command) else None)
    draw()
    return c


def _titlebar_btn(parent, text, command, danger=False, bg=None):
    base = bg or C_BG
    holder = tk.Frame(parent, bg=base, width=44, height=TITLEBAR_HEIGHT,
                      cursor="hand2")
    holder.pack_propagate(False)
    label = tk.Label(holder, text=text, bg=base, fg=C_MUTED,
                     font=(F, 11, "bold"), cursor="hand2")
    label.place(relx=0.5, rely=0.5, anchor="center")
    hover_bg = C_RED if danger else C_CARD2
    hover_fg = "#FFFFFF" if danger else C_TEXT
    state = {"armed": False}

    def paint(on):
        bg = hover_bg if on else base
        fg = hover_fg if on else C_MUTED
        try:
            holder.configure(bg=bg)
            label.configure(bg=bg, fg=fg)
        except tk.TclError:
            pass

    def press(_event):
        state["armed"] = True
        return "break"

    def release(event):
        was = state["armed"]
        state["armed"] = False
        if not was:
            return
        try:
            inside = holder.winfo_containing(event.x_root, event.y_root) in (
                holder, label)
        except Exception:
            inside = False
        if inside and callable(command):
            command()

    for widget in (holder, label):
        widget.bind("<Enter>", lambda _e: paint(True))
        widget.bind("<Leave>", lambda _e: paint(False))
        widget.bind("<ButtonPress-1>", press)
        widget.bind("<ButtonRelease-1>", release)
    return holder


def build_titlebar(win, title, on_close=None, on_minimize=None, on_maximize=None,
                   drag_handlers=None, on_drag_end=None, bg=None, separator=False):
    """Единая кастомная шапка 38 px: бейдж, название, кнопки, перетаскивание."""
    base = bg or C_BG
    bar = tk.Frame(win, bg=base, height=TITLEBAR_HEIGHT)
    bar.pack(side="top", fill="x")
    bar.pack_propagate(False)
    badge = LogoMark(bar, bg=base, size=20)
    badge.pack(side="left", padx=(12, 8), pady=9)
    label = tk.Label(bar, text=title, bg=base, fg=C_TEXT,
                     font=(F, 11, "bold"))
    label.pack(side="left")
    if on_close is not None:
        _titlebar_btn(bar, "✕", on_close, danger=True,
                      bg=base).pack(side="right", fill="y")
    if on_maximize is not None:
        _titlebar_btn(bar, "□", on_maximize, bg=base).pack(side="right", fill="y")
    if on_minimize is not None:
        _titlebar_btn(bar, "—", on_minimize, bg=base).pack(side="right", fill="y")
    if separator:
        tk.Frame(bar, bg=C_LINE, height=1).place(
            relx=0, rely=1.0, relwidth=1.0, anchor="sw")
    start, move, end = (drag_handlers if drag_handlers is not None
                        else window_drag_handlers(win, on_drag_end))
    for widget in (bar, badge, label):
        widget.bind("<ButtonPress-1>", start)
        widget.bind("<B1-Motion>", move)
        widget.bind("<ButtonRelease-1>", end)
        if on_maximize is not None and drag_handlers is None:
            widget.bind("<Double-1>", lambda _e, cb=on_maximize: cb())
    return bar


def make_modal_window(parent, title, on_close, topmost=False):
    """Модальное окно без системной рамки: мини-шапка с перетаскиванием и ✕."""
    win = tk.Toplevel(parent)
    win.overrideredirect(True)
    elevated = _theme_mix(C_BG, C_TEXT, 0.055)
    border = _theme_mix(_theme_mix(C_LINE, C_TEXT, 0.35), C_ACCENT, 0.25)
    win.configure(bg=elevated, highlightthickness=2,
                  highlightbackground=border, highlightcolor=border)
    if topmost:
        win.attributes("-topmost", True)
    win.protocol("WM_DELETE_WINDOW", on_close)
    win.bind("<Escape>", lambda _e: on_close())
    build_titlebar(win, title, on_close=on_close, bg=elevated, separator=True)
    body = tk.Frame(win, bg=elevated)
    body.pack(fill="both", expand=True)
    _bind_modal_outside(win, on_close)
    return win, body


OVERLAY_ELEMENTS = (
    ("header", "Заголовок / профиль"),
    ("cash", "Наличные"),
    ("bank", "Банк"),
    ("total", "Общий баланс"),
    ("session", "Сессия (профит)"),
    ("last_op", "Последняя операция"),
    ("online_today", "Онлайн за сегодня"),
    ("online_hour", "Онлайн за час"),
)
OVERLAY_FONTS = (
    ("inter", "Inter / Segoe UI (Современный)"),
    ("mono", "JetBrains Mono / Consolas (Моноширинный)"),
    ("impact", "Impact / Bahnschrift (Игровой жирный)"),
    ("montserrat", "Montserrat / Arial (Геометричный)"),
)
OVERLAY_FONT_LABELS = dict(OVERLAY_FONTS)
OVERLAY_FONT_KEYS = {label: key for key, label in OVERLAY_FONTS}
_OVERLAY_FONT_CACHE = {}


def overlay_default_config():
    keys = [key for key, _label in OVERLAY_ELEMENTS]
    return {
        "width": 384, "padding": 16, "radius": 16, "bg_opacity": 85,
        "theme_colors": True,
        "bg": "#121218", "border": "#3A3A46", "accent": C_ACCENT,
        "border_width": 1,
        "font": "inter", "title_size": 9, "digit_size": 15,
        "bold_digits": True, "align": "left", "layout": "vertical",
        "order": keys, "enabled": {key: True for key in keys},
    }


def normalize_overlay_config(raw):
    base = overlay_default_config()
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except Exception:
            raw = None
    if isinstance(raw, dict):
        def clamp_int(key, lo, hi):
            try:
                base[key] = max(lo, min(hi, int(float(raw.get(key, base[key])))))
            except (TypeError, ValueError):
                pass
        clamp_int("width", 200, 650)
        clamp_int("padding", 6, 32)
        clamp_int("radius", 0, 24)
        clamp_int("bg_opacity", 30, 100)
        clamp_int("border_width", 0, 3)
        clamp_int("title_size", 9, 18)
        clamp_int("digit_size", 11, 26)
        base["theme_colors"] = bool(raw.get("theme_colors", base["theme_colors"]))
        base["bold_digits"] = bool(raw.get("bold_digits", base["bold_digits"]))
        for key in ("bg", "border", "accent"):
            value = _theme_hex(raw.get(key))
            if value:
                base[key] = value
        font = str(raw.get("font") or base["font"])
        if font in OVERLAY_FONT_LABELS:
            base["font"] = font
        align = str(raw.get("align") or base["align"])
        if align in ("left", "center", "right"):
            base["align"] = align
        layout = str(raw.get("layout") or base["layout"])
        if layout in ("vertical", "inline"):
            base["layout"] = layout
        order = raw.get("order")
        if isinstance(order, (list, tuple)):
            keys = [key for key, _label in OVERLAY_ELEMENTS]
            clean = []
            for item in order:
                item = str(item)
                if item in keys and item not in clean:
                    clean.append(item)
            for item in keys:
                if item not in clean:
                    clean.append(item)
            base["order"] = clean
        enabled = raw.get("enabled")
        if isinstance(enabled, dict):
            for key, _label in OVERLAY_ELEMENTS:
                if key in enabled:
                    base["enabled"][key] = bool(enabled[key])
    return base


def overlay_config_load(kassa):
    try:
        return normalize_overlay_config(kassa.get_setting("overlay_style", ""))
    except Exception:
        return overlay_default_config()


def overlay_config_save(kassa, cfg):
    cfg = normalize_overlay_config(cfg)
    try:
        kassa.set_setting("overlay_style",
                          json.dumps(cfg, ensure_ascii=False))
    except Exception:
        pass
    return cfg


def _overlay_effective_colors(cfg, theme=None):
    if cfg.get("theme_colors", True):
        if theme is not None:
            p = theme_palette(theme)
            bg, text, muted, accent = (p["card"], p["text"], p["muted"],
                                       p["accent"])
            border = _theme_mix(bg, text, 0.22)
        else:
            bg = C_CARD
            border = _theme_mix(C_CARD, C_TEXT, 0.22)
            accent = C_ACCENT
            text = C_TEXT
            muted = C_MUTED
    else:
        bg = _theme_hex(cfg.get("bg"), "#121218")
        border = _theme_hex(cfg.get("border"), "#3A3A46")
        accent = _theme_hex(cfg.get("accent"), "#E11D48")
        light = _theme_lum(bg) > 0.55
        text = "#111827" if light else "#F4F4F5"
        muted = "#4B5563" if light else "#A1A1AA"
    return bg, border, accent, text, muted


def _overlay_pil_font(font_key, px, bold=False):
    _load_pil()
    if ImageFont is None:
        return None
    px = max(6, int(round(px)))
    cache_key = (str(font_key), px, bool(bold))
    hit = _OVERLAY_FONT_CACHE.get(cache_key)
    if hit is not None:
        return hit
    font = None
    if font_key == "inter":
        if FONT_FILE.exists():
            try:
                font = ImageFont.truetype(str(FONT_FILE), px)
                if bold:
                    for name in ("Bold", "Semi Bold", "SemiBold", "Semi-Bold"):
                        try:
                            font.set_variation_by_name(name)
                            break
                        except Exception:
                            continue
            except Exception:
                font = None
        fallback = (("seguisb.ttf", "segoeuib.ttf", "arialbd.ttf") if bold
                    else ("SegUIVar.ttf", "segoeui.ttf", "arial.ttf"))
    elif font_key == "mono":
        fallback = (("consolab.ttf", "consola.ttf") if bold
                    else ("consola.ttf", "consolab.ttf"))
    elif font_key == "impact":
        fallback = ("impact.ttf", "bahnschrift.ttf", "arialbd.ttf",
                    "segoeuib.ttf")
    else:  # montserrat
        fallback = (("montserrat-bold.ttf", "arialbd.ttf", "segoeuib.ttf")
                    if bold else
                    ("montserrat-regular.ttf", "arial.ttf", "segoeui.ttf"))
    if font is None:
        for name in fallback:
            try:
                font = ImageFont.truetype(name, px)
                break
            except Exception:
                continue
    if font is None:
        try:
            font = ImageFont.load_default()
        except Exception:
            return None
    if len(_OVERLAY_FONT_CACHE) > 300:
        _OVERLAY_FONT_CACHE.clear()
    _OVERLAY_FONT_CACHE[cache_key] = font
    return font


def _overlay_font_len(font, text):
    try:
        return float(font.getlength(text))
    except Exception:
        try:
            return float(font.getsize(text)[0])
        except Exception:
            return float(len(text) * 8)


def _overlay_fit_text(font, text, max_width):
    text = str(text or "")
    if _overlay_font_len(font, text) <= max_width:
        return text
    while len(text) > 1 and _overlay_font_len(font, text + "…") > max_width:
        text = text[:-1]
    return (text + "…") if text else ""


def _overlay_values(app, in_game=False, sample=False):
    if sample:
        return {
            "header": ("", "●  MAJESTIC HELPER"),
            "cash": ("Наличные", "1 234 560 $"),
            "bank": ("Банк", "4 567 890 $"),
            "total": ("Всего", "5 802 450 $"),
            "session": ("За сессию", "+12 500 $"),
            "last_op": ("Посл.", "−1 200 $ · Банк"),
            "online_today": ("Онлайн за сегодня", "2 ч 15 мин"),
            "online_hour": ("Онлайн за час", "43 / 60 мин"),
        }
    vals = {}
    try:
        k = app.kassa
        cash = int(k.balance("cash") or 0)
        bank = int(k.balance("bank") or 0)
        inc, exp, _cnt = k.today_stats()
        ses = k.current_session()
        profit = int(inc) - int(exp)
        if ses:
            try:
                s_inc, s_exp, _ = k.session_stats(ses["id"])
                profit = int(s_inc) - int(s_exp)
            except Exception:
                pass
        today_secs = float(getattr(app, "_active_today_secs", 0.0) or 0.0)
        hour_secs = float(getattr(app, "_active_hour_secs", 0.0) or 0.0)
        hour_min = min(60, int(round(hour_secs / 60.0)))
        row = k.last_op()
        if row:
            sign = "+" if row["kind"] == "in" else "−"
            acc = "Нал." if row["account"] == "cash" else "Банк"
            last = f"{sign}{fmt(row['amount'])} $ · {acc}"
        else:
            last = "—"
        vals = {
            "header": ("", "●  MAJESTIC HELPER"),
            "cash": ("Наличные", f"{fmt(cash)} $"),
            "bank": ("Банк", f"{fmt(bank)} $"),
            "total": ("Всего", f"{fmt(cash + bank)} $"),
            "session": ("За сессию", f"{fmt_signed(profit)} $"),
            "last_op": ("Посл.", last),
            "online_today": ("Онлайн за сегодня", fmt_duration(today_secs)),
            "online_hour": ("Онлайн за час", f"{hour_min} / 60 мин"),
        }
    except Exception:
        return _overlay_values(app, in_game=in_game, sample=True)
    return vals


_ALPHA_MASK_TABLE = [0] * 128 + [255] * 128


def render_overlay_pil(app, cfg, in_game=False, sample=False, theme=None,
                       vals=None):
    """Рисует мини-оверлей в 2x и уменьшает LANCZOS: RGBA + прозрачные углы."""
    _load_pil()
    if Image is None or ImageDraw is None or ImageFont is None:
        return None
    cfg = normalize_overlay_config(cfg)
    scale = 2
    W = int(cfg["width"])
    pad = int(cfg["padding"]) * scale
    bg, border, accent, text_color, muted = _overlay_effective_colors(
        cfg, theme=theme)
    label_font = _overlay_pil_font(cfg["font"], cfg["title_size"] * scale,
                                   False)
    value_font = _overlay_pil_font(cfg["font"], cfg["digit_size"] * scale,
                                   bool(cfg["bold_digits"]))
    header_font = _overlay_pil_font(cfg["font"], cfg["title_size"] * scale,
                                    True)
    if label_font is None or value_font is None or header_font is None:
        return None
    maxw = max(20 * scale, (W - 2 * int(cfg["padding"])) * scale)
    if vals is None:
        vals = _overlay_values(app, in_game=in_game, sample=sample)
    items = []
    for key in cfg["order"]:
        if not cfg["enabled"].get(key, True) or key not in vals:
            continue
        label, value = vals[key]
        if key == "header":
            txt = _overlay_fit_text(header_font, value, maxw)
            pieces = [(txt, header_font, text_color)]
        else:
            label_text = f"{label}: " if label else ""
            lw = _overlay_font_len(label_font, label_text)
            avail = max(12 * scale, maxw - lw)
            value_text = _overlay_fit_text(value_font, value, avail)
            pieces = [(label_text, label_font, muted),
                      (value_text, value_font, accent)]
        width = sum(_overlay_font_len(font, txt) for txt, font, _c in pieces)
        items.append({"pieces": pieces, "w": width})
    sep = 14 * scale
    gap_y = 4 * scale
    line_h = int((max(cfg["digit_size"], cfg["title_size"]) + 7) * scale)
    if cfg["layout"] == "inline":
        lines, cur, cur_w = [], [], 0.0
        for item in items:
            add = item["w"] + (sep if cur else 0.0)
            if cur and cur_w + add > maxw:
                lines.append(cur)
                cur, cur_w = [item], item["w"]
            else:
                cur.append(item)
                cur_w += add
        if cur:
            lines.append(cur)
    else:
        lines = [[item] for item in items]
    body_h = (len(lines) * line_h + max(0, len(lines) - 1) * gap_y
              if lines else 0)
    H_scaled = max(16 * scale, 2 * pad + body_h)
    H = int(math.ceil(H_scaled / scale))
    WS, HS = W * scale, H * scale
    img = Image.new("RGBA", (WS, HS), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    alpha = max(1, min(255, int(round(cfg["bg_opacity"] * 255 / 100))))
    r = min(int(cfg["radius"]) * scale, WS // 2, HS // 2)
    bw = int(cfg["border_width"]) * scale
    fill = tuple(_rgb(bg)) + (alpha,)
    outline = (tuple(_rgb(border)) + (255,)) if bw > 0 else None
    box = (0, 0, WS - 1, HS - 1)
    if r > 0:
        draw.rounded_rectangle(box, radius=r, fill=fill, outline=outline,
                               width=bw if bw > 0 else 0)
    else:
        draw.rectangle(box, fill=fill, outline=outline,
                       width=bw if bw > 0 else 0)
    for index, line in enumerate(lines):
        line_w = sum(it["w"] for it in line) + sep * (len(line) - 1)
        if cfg["align"] == "center":
            x = (W * scale - line_w) / 2.0
        elif cfg["align"] == "right":
            x = W * scale - pad - line_w
        else:
            x = float(pad)
        cy = pad + index * (line_h + gap_y) + line_h / 2.0
        for item_index, item in enumerate(line):
            for txt, font, color in item["pieces"]:
                if txt:
                    draw.text((x, cy), txt, font=font, fill=color,
                              anchor="lm")
                x += _overlay_font_len(font, txt)
            if item_index < len(line) - 1:
                x += sep
    mask = Image.new("L", (WS, HS), 0)
    md = ImageDraw.Draw(mask)
    if r > 0:
        md.rounded_rectangle(box, radius=r, fill=255)
    else:
        md.rectangle(box, fill=255)
    small = img.resize((W, H), _lanczos())
    mask = mask.resize((W, H), _lanczos()).point(_ALPHA_MASK_TABLE)
    base = Image.new("RGBA", (W, H), _rgb(KEEP_OUT) + (255,))
    comp = Image.alpha_composite(base, small).convert("RGB")
    out = Image.new("RGB", (W, H), _rgb(KEEP_OUT))
    out.paste(comp, (0, 0), mask)
    return out


class Overlay:
    """Прозрачное окно поверх игры. Только показывает, клики проходят сквозь."""

    W, H = 384, 176

    def __init__(self, app):
        self.app = app
        self.in_game = False
        self.pos = OVERLAY_DEFAULT_POS
        self.opacity = 0.85
        self.enabled = False
        self.only_game = True
        self.custom_xy = None
        self.drag_enabled = False
        self._drag = None
        self._xy = None
        self._photo = None
        self.cfg = overlay_default_config()
        w = self.win = tk.Toplevel(app.root)
        w.withdraw()
        w.title(APP)
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        w.configure(bg=KEEP_OUT)
        try:
            w.wm_attributes("-transparentcolor", KEEP_OUT)
        except tk.TclError:
            pass
        c = self.canvas = tk.Canvas(w, width=self.W, height=self.H, bg=KEEP_OUT,
                                    highlightthickness=0, bd=0, cursor="fleur")
        c.pack()
        self._img_id = c.create_image(0, 0, anchor="nw")
        # Перетаскивание мышью (когда оверлей не в режиме сквозных кликов).
        c.bind("<ButtonPress-1>", self._drag_start)
        c.bind("<B1-Motion>", self._drag_move)
        c.bind("<ButtonRelease-1>", self._drag_end)
        w.update_idletasks()
        # Клики по оверлею нужны для перетаскивания мышью.
        exclude_from_capture(w)
        self.apply_settings()
        w.after(100, self._watch_foreground)

    def _clamp_xy(self, x, y):
        left, top, right, bottom = work_area()
        x = max(left, min(int(x), max(left, right - self.W)))
        y = max(top, min(int(y), max(top, bottom - self.H)))
        return x, y

    def _place_xy(self, x, y):
        x, y = self._clamp_xy(x, y)
        self._xy = (x, y)
        self.win.geometry(f"{self.W}x{self.H}+{x}+{y}")
        return x, y

    def _place_preset(self, name):
        self.pos = name if name in POSITIONS else OVERLAY_DEFAULT_POS
        left, top, right, bottom = work_area()
        col, row = POSITIONS[self.pos]
        margin = 24
        x = (left + margin, (left + right - self.W) // 2,
             right - self.W - margin)[col]
        y = (top + margin, (top + bottom - self.H) // 2,
             bottom - self.H - margin)[row]
        self._place_xy(x, y)

    def apply_settings(self):
        k = self.app.kassa
        self.cfg = overlay_config_load(k)
        self._render_key = None
        self._apply_composed(self._compose())
        self.only_game = k.get_setting("overlay_only_game", "1") == "1"
        self.set_opacity(int(k.get_setting("overlay_opacity", "85")) / 100)
        self.custom_xy = None
        try:
            raw_x = k.get_setting("overlay_x", "")
            raw_y = k.get_setting("overlay_y", "")
            if str(raw_x or "") != "" and str(raw_y or "") != "":
                self.custom_xy = (int(float(raw_x)), int(float(raw_y)))
        except (TypeError, ValueError):
            self.custom_xy = None
        pos_name = normalize_overlay_position(
            k.get_setting("overlay_pos", OVERLAY_DEFAULT_POS))
        if self.custom_xy:
            self.pos = OVERLAY_CUSTOM_POS
            self.custom_xy = self._place_xy(*self.custom_xy)
        elif pos_name == OVERLAY_CUSTOM_POS:
            self.pos = OVERLAY_CUSTOM_POS
            self._place_preset(OVERLAY_DEFAULT_POS)
            self.pos = OVERLAY_CUSTOM_POS
        else:
            self._place_preset(pos_name)
        self.drag_enabled = k.get_setting("overlay_drag_enabled", "0") == "1"
        try:
            self.canvas.config(cursor="fleur" if self.drag_enabled else "")
        except tk.TclError:
            pass
        self.set_enabled(k.get_setting("overlay_on", "0") == "1")

    def set_drag_enabled(self, on):
        self.drag_enabled = bool(on)
        if not self.drag_enabled:
            self._drag = None
        try:
            self.canvas.config(cursor="fleur" if self.drag_enabled else "")
        except tk.TclError:
            pass
        if not self.drag_enabled:
            # Вернуть оверлей на сохранённые координаты и зафиксировать.
            k = self.app.kassa
            try:
                raw_x = k.get_setting("overlay_x", "")
                raw_y = k.get_setting("overlay_y", "")
                if str(raw_x or "") != "" and str(raw_y or "") != "":
                    self.custom_xy = self._place_xy(
                        int(float(raw_x)), int(float(raw_y)))
                    self.pos = OVERLAY_CUSTOM_POS
            except (TypeError, ValueError):
                pass

    def set_opacity(self, value):
        self.opacity = max(0.15, min(1.0, float(value)))
        self.win.attributes("-alpha", self.opacity)

    def set_position(self, name):
        name = normalize_overlay_position(name)
        if name == OVERLAY_CUSTOM_POS:
            self.pos = name
            if self.custom_xy:
                self._place_xy(*self.custom_xy)
            return
        self.custom_xy = None
        self._place_preset(name)

    def current_xy(self):
        try:
            return int(self.win.winfo_x()), int(self.win.winfo_y())
        except tk.TclError:
            if self.custom_xy:
                return self.custom_xy
            left, top, right, bottom = work_area()
            return left + 24, top + 24

    def set_custom_position(self, x, y, save=True):
        self.custom_xy = self._place_xy(x, y)
        self.pos = OVERLAY_CUSTOM_POS
        if save:
            k = self.app.kassa
            k.set_setting("overlay_x", str(self.custom_xy[0]))
            k.set_setting("overlay_y", str(self.custom_xy[1]))
            k.set_setting("overlay_pos", OVERLAY_CUSTOM_POS)
        self._sync_visibility()

    def reset_position(self):
        k = self.app.kassa
        k.set_setting("overlay_x", "")
        k.set_setting("overlay_y", "")
        k.set_setting("overlay_pos", OVERLAY_DEFAULT_POS)
        self.custom_xy = None
        self._place_preset(OVERLAY_DEFAULT_POS)
        self._sync_visibility()

    def _drag_start(self, event):
        if not self.drag_enabled:
            return
        self._drag = (event.x_root - self.win.winfo_x(),
                      event.y_root - self.win.winfo_y())
        _DRAG_WINDOWS.add(self.win)

    def _drag_move(self, event):
        if not self.drag_enabled or not self._drag:
            return
        self._place_xy(event.x_root - self._drag[0],
                       event.y_root - self._drag[1])

    def _drag_end(self, _event=None):
        _DRAG_WINDOWS.discard(self.win)
        if not self.drag_enabled or not self._drag:
            self._drag = None
            return
        self._drag = None
        x, y = self.current_xy()
        self.set_custom_position(x, y, save=True)

    def _allowed_now(self):
        if not self.enabled:
            return False
        if (self.only_game and not game_foreground()
                and getattr(self.app, "_overlay_pos_dialog", None) is None):
            return False
        return True

    def _sync_visibility(self):
        try:
            if self._allowed_now():
                if not self.win.winfo_viewable():
                    self.win.deiconify()
                    self.win.attributes("-topmost", True)
                    exclude_from_capture(self.win)
            elif self.win.winfo_viewable():
                self.win.withdraw()
        except tk.TclError:
            pass

    def _watch_foreground(self):
        try:
            if not self.win.winfo_exists():
                return
        except tk.TclError:
            return
        self._sync_visibility()
        try:
            self.win.after(100, self._watch_foreground)
        except tk.TclError:
            pass

    def set_enabled(self, on):
        self.enabled = bool(on)
        self._sync_visibility()
        if self.enabled:
            self._render_key = None
            self.refresh()

    def visible(self):
        return bool(self.win.winfo_viewable())

    def rect(self):
        """Прямоугольник оверлея на экране (x, y, w, h) или None, если скрыт."""
        if not self.visible():
            return None
        try:
            return (self.win.winfo_rootx(), self.win.winfo_rooty(), self.W, self.H)
        except tk.TclError:
            return None

    def _compose(self, vals=None):
        return render_overlay_pil(self.app, self.cfg, in_game=self.in_game,
                                  vals=vals)

    def _apply_composed(self, img):
        if img is None:
            return
        _load_pil()
        if ImageTk is None:
            return
        try:
            photo = ImageTk.PhotoImage(img)
            W, H = img.size
            old_xy = self._xy
            self.W, self.H = W, H
            self._photo = photo
            self.canvas.configure(width=W, height=H)
            self.canvas.itemconfigure(self._img_id, image=photo)
            if old_xy is not None:
                self._place_xy(*old_xy)
        except Exception:
            pass

    def reload_style(self):
        self.cfg = overlay_config_load(self.app.kassa)
        self._render_key = None
        self.refresh()

    def refresh(self):
        self._sync_visibility()
        try:
            visible = bool(self.win.winfo_viewable())
        except tk.TclError:
            return
        if not visible:
            self._render_key = None
            return
        vals = _overlay_values(self.app, in_game=self.in_game)
        key = (repr(self.cfg), self.in_game, tuple(sorted(vals.items())))
        if key == getattr(self, "_render_key", None):
            return      # цифры и стиль те же — не перерисовываем PIL каждый тик
        self._render_key = key
        self._apply_composed(self._compose(vals))

class OverlayPositionDialog:
    """Перетаскиваемый макет оверлея: «Сохранить позицию» / «Сбросить»."""

    BAR_H = 48

    def __init__(self, app, overlay):
        self.app = app
        self.overlay = overlay
        self.W, self.H = overlay.W, overlay.H
        self._drag = None
        self.x = self.y = 0
        w = self.win = tk.Toplevel(app.root)
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        w.configure(bg=KEEP_OUT)
        c = self.canvas = tk.Canvas(w, width=self.W, height=self.H,
                                    bg=KEEP_OUT, highlightthickness=0, bd=0)
        c.pack()
        _load_pil()
        img = render_overlay_pil(app, overlay.cfg, in_game=True, sample=True)
        if img is not None and ImageTk is not None:
            try:
                self.W, self.H = img.size
                c.configure(width=self.W, height=self.H)
                self._sample_photo = ImageTk.PhotoImage(img)
                c.create_image(0, 0, anchor="nw", image=self._sample_photo)
            except Exception:
                pass
        else:
            round_rect(c, 1, 1, self.W - 1, self.H - 1, 16, fill=C_CARD,
                       outline=C_LINE, width=1)
            _canvas_text(c, 24, 24, "●  MAJESTIC HELPER", C_GREEN, 10, True,
                         anchor="nw")
        self.coords_lbl = _canvas_text(c, self.W - 8, self.H - 6, "",
                                       C_DIM, 8, anchor="se")
        bar = tk.Frame(w, bg=C_CARD, height=self.BAR_H)
        bar.pack(fill="x")
        RButton(bar, text="Сохранить позицию", style="Accent.TButton",
                small=True, command=self.save).pack(side="left", padx=(10, 6),
                                                     pady=8)
        RButton(bar, text="Сбросить", style="Ghost.TButton", small=True,
                command=self.reset).pack(side="left", pady=8)
        RButton(bar, text="Отмена", style="Ghost.TButton", small=True,
                command=self.close).pack(side="right", padx=(6, 10), pady=8)
        c.bind("<ButtonPress-1>", self._start)
        c.bind("<B1-Motion>", self._move)
        c.bind("<ButtonRelease-1>", self._end)
        w.bind("<Escape>", lambda _e: self.close())
        w.update_idletasks()
        x, y = overlay.current_xy()
        self._move_to(x, y)
        self.canvas.focus_set()

    def _move_to(self, x, y):
        left, top, right, bottom = work_area()
        x = max(left, min(int(x), max(left, right - self.W)))
        y = max(top, min(int(y), max(top, bottom - self.H - self.BAR_H)))
        self.x, self.y = x, y
        self.win.geometry(f"{self.W}x{self.H + self.BAR_H}+{x}+{y}")
        self.canvas.delete(self.coords_lbl)
        self.coords_lbl = _canvas_text(self.canvas, self.W - 8, self.H - 6,
                                       f"{x}, {y}", C_DIM, 8, anchor="se")

    def _start(self, event):
        self._drag = (event.x_root - self.x, event.y_root - self.y)
        _DRAG_WINDOWS.add(self.win)

    def _move(self, event):
        if self._drag:
            self._move_to(event.x_root - self._drag[0],
                          event.y_root - self._drag[1])

    def _end(self, _event=None):
        self._drag = None
        _DRAG_WINDOWS.discard(self.win)

    def save(self):
        self.overlay.set_custom_position(self.x, self.y, save=True)
        self.app.main.sync_settings()
        self.app.toast(f"Позиция оверлея сохранена: {self.x}, {self.y}", C_GREEN)
        self.close()

    def reset(self):
        self.overlay.reset_position()
        # После сброса оверлей возвращается в «Сверху слева».
        left, top, _right, _bottom = work_area()
        self._move_to(left + 24, top + 24)
        self.app.main.sync_settings()

    def close(self):
        try:
            self.win.destroy()
        except tk.TclError:
            pass
        self.app._overlay_pos_dialog = None


# ---------------------------------------------------------------- ввод операции

class OpEntry(tk.Frame):
    """Форма операции: сумма, тип, счёт, категория, предмет."""

    def __init__(self, parent, app):
        super().__init__(parent, bg=C_CARD)
        self.app = app
        self.kind = tk.StringVar(value="in")
        self.acc = tk.StringVar(value="cash")
        self.cat = tk.StringVar()
        self.item = tk.StringVar()

        self.columnconfigure(1, weight=2)
        self.columnconfigure(3, weight=3)

        ttk.Label(self, text="Сумма", style="CardMuted.TLabel").grid(
            row=0, column=0, sticky="w", pady=(0, 6))
        self.amount = ttk.Entry(self, font=(F, 16, "bold"), width=14)
        self.amount.grid(row=0, column=1, sticky="we", pady=(0, 6), padx=(10, 24))
        kind = Segmented(self, (("in", "Доход"), ("out", "Расход")), self.kind,
                         self.sync_cats)
        kind.grid(row=0, column=2, columnspan=2, sticky="w", pady=(0, 6))

        ttk.Label(self, text="Категория", style="CardMuted.TLabel").grid(
            row=1, column=0, sticky="w", pady=6)
        self.combo = ttk.Combobox(self, textvariable=self.cat, width=18)
        self.combo.grid(row=1, column=1, sticky="we", pady=6, padx=(10, 24))
        ttk.Label(self, text="Что / предмет", style="CardMuted.TLabel").grid(
            row=1, column=2, sticky="w", pady=6)
        item = ttk.Entry(self, textvariable=self.item, width=20)
        item.grid(row=1, column=3, sticky="we", pady=6)

        ttk.Label(self, text="Счёт", style="CardMuted.TLabel").grid(
            row=2, column=0, sticky="w", pady=(6, 0))
        acc = Segmented(self, (("cash", "Наличные"), ("bank", "Банк")), self.acc)
        acc.grid(row=2, column=1, sticky="w", pady=(6, 0), padx=(10, 0))

        self.sync_cats()
        for widget in (self.amount, item, self.combo):
            widget.bind("<Return>", lambda e: self.save())
        self.amount.bind("<FocusIn>", lambda e: None)

    def sync_cats(self):
        cats = INCOME_CATS if self.kind.get() == "in" else EXPENSE_CATS
        self.combo["values"] = cats
        if self.cat.get() not in cats:
            self.cat.set(cats[0])

    def set_values(self, kind, amount, account, category, item):
        self.kind.set(kind)
        self.acc.set(account)
        self.sync_cats()
        self.cat.set(category or "Другое")
        self.amount.delete(0, "end")
        self.amount.insert(0, str(amount))
        self.item.set(item or "")

    def values(self):
        raw = "".join(c for c in self.amount.get() if c.isdigit())
        if not raw or int(raw) <= 0:
            messagebox.showerror(APP, "Впиши сумму — например 15000.", parent=self)
            return None
        return {"kind": self.kind.get(), "amount": int(raw), "account": self.acc.get(),
                "category": self.cat.get().strip() or "Другое",
                "item": self.item.get().strip()}

    def save(self):
        values = self.values()
        if not values:
            return False
        inline = str(self.winfo_toplevel()) == str(self.app.root)
        self.app.kassa.add(**values)
        self.amount.delete(0, "end")
        self.item.set("")
        self.amount.focus_set()
        self.app.after_change()
        if inline:
            sign = "+" if values["kind"] == "in" else "−"
            self.app.toast(f"Запись добавлена: {sign}{fmt(values['amount'])} $",
                           C_GREEN if values["kind"] == "in" else C_RED)
        return True


class OpForm:
    """Быстрая форма поверх игры (Ctrl+Alt+M)."""

    def __init__(self, app):
        self.app = app
        w, body = make_modal_window(app.root, "Новая операция", self.close,
                                    topmost=True)
        self.win = w
        w.resizable(False, False)
        outer, inner = card(body, 20)
        outer.pack(fill="both", expand=True)
        ttk.Label(inner, text="Новая операция", style="Card.TLabel",
                  font=(F, 15, "bold")).pack(anchor="w", pady=(0, 12))
        self.entry = OpEntry(inner, app)
        self.entry.pack(fill="x")
        ttk.Label(inner, text="Enter — сохранить   ·   Esc — отмена",
                  style="CardDim.TLabel").pack(anchor="w", pady=(12, 0))
        bf = tk.Frame(inner, bg=C_CARD)
        bf.pack(fill="x", pady=(10, 0))
        RButton(bf, text="Сохранить", style="Accent.TButton",
                   command=self.save).pack(side="right")
        RButton(bf, text="Отмена", command=self.close).pack(side="right", padx=(0, 8))
        w.bind("<Escape>", lambda e: self.close())
        self._center(w)
        apply_dark_window_style(w, appwindow=False)
        w.grab_set()
        w.focus_force()
        self.entry.amount.focus_set()

    @staticmethod
    def _center(w):
        w.update_idletasks()
        width, height = max(w.winfo_reqwidth(), 480), w.winfo_reqheight()
        x = (w.winfo_screenwidth() - width) // 2
        y = (w.winfo_screenheight() - height) // 2 - 40
        w.geometry(f"{width}x{height}+{x}+{max(0, y)}")

    def save(self):
        if self.entry.save():
            self.close()

    def close(self):
        close_modal(self.win, self.app.root)


class EditForm:
    """Правка существующей операции: старые значения, меняем и сохраняем."""

    def __init__(self, app, row):
        self.app = app
        self.row = row
        w, body = make_modal_window(app.root, "Изменить операцию", self.close,
                                    topmost=True)
        self.win = w
        w.resizable(False, False)
        outer, inner = card(body, 20)
        outer.pack(fill="both", expand=True)
        ttk.Label(inner, text="Изменить операцию", style="Card.TLabel",
                  font=(F, 15, "bold")).pack(anchor="w", pady=(0, 12))
        self.entry = OpEntry(inner, app)
        self.entry.pack(fill="x")
        self.entry.set_values(row["kind"], row["amount"], row["account"],
                              row["category"], row["item"])
        ttk.Label(inner, text="Баланс пересчитается сам.",
                  style="CardDim.TLabel").pack(anchor="w", pady=(6, 0))
        bf = tk.Frame(inner, bg=C_CARD)
        bf.pack(fill="x", pady=(10, 0))
        RButton(bf, text="Сохранить", style="Accent.TButton",
                   command=self.save).pack(side="right")
        RButton(bf, text="Отмена", command=self.close).pack(side="right", padx=(0, 8))
        w.bind("<Escape>", lambda e: self.close())
        OpForm._center(w)
        apply_dark_window_style(w, appwindow=False)
        w.grab_set()
        w.focus_force()
        self.entry.amount.focus_set()

    def save(self):
        values = self.entry.values()
        if not values:
            return
        self.app.kassa.update_op(self.row["id"], **values)
        self.close()
        self.app.after_change()

    def close(self):
        close_modal(self.win, self.app.root)




# ---------------------------------------------------------------- прокрутка

def _wheel_steps(delta):
    try:
        delta = int(delta)
    except (TypeError, ValueError):
        return 0
    if not delta:
        return 0
    steps = int(delta / 120)
    return steps if steps else (1 if delta > 0 else -1)


def _scroll_wheel_dispatch(event):
    """Колесо мыши прокручивает ScrollFrame под курсором, где бы он ни был."""
    try:
        root = event.widget.winfo_toplevel()
        px, py = root.winfo_pointerxy()
        widget = root.winfo_containing(px, py) or event.widget
    except Exception:
        widget = getattr(event, "widget", None)
    while widget is not None:
        if isinstance(widget, ScrollFrame):
            steps = _wheel_steps(getattr(event, "delta", 0))
            if steps:
                widget.scroll_units(-steps)
            return "break"
        widget = getattr(widget, "master", None)
    return None


class ScrollFrame(tk.Frame):
    def __init__(self, parent, bg=None, show_scroll=True):
        bg = bg or C_BG
        super().__init__(parent, bg=bg)
        self.canvas = tk.Canvas(self, highlightthickness=0, bg=bg)
        self.scroll = ttk.Scrollbar(self, orient="vertical",
                                    command=self.canvas.yview)
        self.inner = tk.Frame(self.canvas, bg=bg)
        self.window = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", lambda e: self.canvas.configure(
            scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfig(
            self.window, width=e.width))
        self.canvas.configure(yscrollcommand=self.scroll.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        if show_scroll:
            self.scroll.pack(side="right", fill="y")
        try:
            root = self.winfo_toplevel()
            if not getattr(root, "_scroll_wheel_bound", False):
                root.bind_all("<MouseWheel>", _scroll_wheel_dispatch, add="+")
                root._scroll_wheel_bound = True
        except tk.TclError:
            pass

    def scroll_units(self, units):
        try:
            first, last = self.canvas.yview()
            if first <= 0.0 and last >= 1.0:
                return
            self.canvas.yview_scroll(int(units), "units")
        except tk.TclError:
            pass


def _stack_on_narrow(container, groups, breakpoint):
    """Группы виджетов в один ряд на широком окне и столбиком на узком.

    groups: [(widget, opts_wide, opts_narrow), ...]; все виджеты уже упакованы
    в container по opts_wide.
    """
    state = {"narrow": None}

    def apply(narrow):
        for widget, _wide, _narrow in groups:
            widget.pack_forget()
        for widget, wide, narrow_opts in groups:
            widget.pack(**(narrow_opts if narrow else wide))

    def on_configure(event):
        narrow = event.width < breakpoint
        if narrow == state["narrow"]:
            return
        state["narrow"] = narrow
        apply(narrow)

    container.bind("<Configure>", on_configure, add="+")


# ---------------------------------------------------------------- главное окно

NAV_GROUPS = (
    ("fin", "ФИНАНСЫ", True, (
        ("home", "Обзор", "home"),
        ("logs", "Операции", "history"),
        ("stats", "Аналитика", "bar-chart"),
        ("online", "Мониторинг", "activity"),
        ("assets", "Имущество", "briefcase"),
    )),
    ("inst", "ИНСТРУМЕНТЫ", True, (
        ("calc", "Калькулятор", "calculator"),
        ("tools", "Таймеры", "timer"),
    )),
    ("kb", "БАЗА ЗНАНИЙ", True, (
        ("guide:jobs", "Таблица работ", "person"),
        ("guide:recipes", "Таблица готовки", "utensils"),
        ("guide:crafts", "Таблица крафтов", "wrench"),
        ("guide:laws", "Законы и RP", "scales"),
        ("fletcher:minmax", "MIN & MAX цен", "arrows"),
        ("fletcher:robbery", "Таблица ограблений", "mask"),
        ("fletcher:weapons", "Таблица оружия", "target"),
        ("fletcher:skills", "Таблица навыков", "zap"),
    )),
    ("trade", "ТОРГОВЛЯ", False, (
        ("market", "Маркетплейс", "shopping-bag"),
    )),
    ("sys", "СИСТЕМА", False, (
        ("theme", "Тема", "palette"),
        ("settings", "Настройки", "settings"),
        ("help", "Справка", "help-circle"),
    )),
)
NAV = tuple((key, label)
            for _gid, _title, _default, items in NAV_GROUPS
            for key, label, _icon in items)


def _bp_available():
    """Сезонный калькулятор зимнего пропуска необязателен: скрыт без модуля/seed."""
    try:
        import bp_helper
        return bp_helper.is_available()
    except Exception:
        return False


ASSET_KINDS = (("vehicle", "Транспорт"), ("realty", "Недвижимость"),
               ("business", "Бизнес"), ("other", "Другое"))
ASSET_KIND_LABEL = dict(ASSET_KINDS)
PAGE_TITLES = {"market": "Анализ цен маркетплейса",
               "fletcher": "Справочник рынка",
               "guide:laws": "Таблица законов и RP",
               "fletcher:minmax": "Таблица MIN & MAX цен",
               "bp": "Калькулятор Зимнего пропуска"}
PAGE_HINTS = {
    "home": "Баланс, итоги дня и быстрая запись операции",
    "logs": "Все доходы и расходы — можно искать и править",
    "stats": "Куда уходят и откуда приходят деньги",
    "online": "Сколько времени ты в игре — по дням и часам",
    "assets": "Транспорт, недвижимость и бизнесы — в общем капитале",
    "calc": "Флип по ценам рынка, окупаемость бизнеса и себестоимость крафта",
    "bp": "Опыт и распыление наград Зимнего пропуска 2027",
    "tools": "Ежедневный чек-лист, таймеры кулдаунов и регулярные платежи",
    "guide": "Работы, рецепты крафта, законы и шаблоны RP-отыгровок",
    "fletcher": "Цены рынка MIN/MAX, ограбление домов, оружие и навыки персонажа",
    "market": "Средние цены маркетплейса по всем серверам Majestic RP",
    "theme": "Тема оформления: пресеты, RGB-цвета и предпросмотр",
    "settings": "Оверлей, лимит расходов и параметры запуска",
    "help": "Как всё устроено — простыми словами",
}
PAGE_HELP = {
    "home": ("Обзор", (
        "Обзор наличных, банковского счёта и итога за день.",
        "Отслеживание финансовой цели и прогресса к ней.",
        "Быстрая запись доходов и расходов с главной.",
        "Запись операций поверх игры по Ctrl + Alt + M.",
    )),
    "logs": ("Операции", (
        "Полный журнал всех доходов, расходов и переводов через банкомат.",
        "Фильтры и поиск по предмету или категории.",
        "Редактирование операций и сравнение цены покупки с рынком.",
        "Выгрузка отчёта в CSV или Excel.",
    )),
    "stats": ("Аналитика", (
        "Наглядная динамика доходов, расходов и чистого профита.",
        "Разбивка по дням и категориям.",
        "Помогает оценить самые выгодные занятия.",
    )),
    "online": ("Мониторинг", (
        "Счётчик чистого активного времени в игре — без учёта АФК.",
        "Статистика за сегодня, за последний час и за месяц.",
        "Расчёт среднего заработка в час.",
    )),
    "market": ("Маркетплейс", (
        "Живые цены и сравнение всех 19 серверов по API-ключу из ЛК majestic-rp.ru.",
        "Каталог одежды и предметов с актуальными ценами ($/MC).",
        "Допуск в гос. структуры с Wiki.",
    )),
    "assets": ("Имущество", (
        "Транспорт, недвижимость, бизнесы и другое — что у тебя есть.",
        "Стоимость активов входит в общий капитал на главной.",
        "Стоимость можно обновлять вручную в любой момент.",
    )),
    "calc": ("Калькулятор", (
        "Расчёт чистой прибыли с перепродажи (флипа) на маркетплейсе.",
        "Цены покупки и продажи подставляются с рынка твоего сервера.",
        "Калькулятор окупаемости бизнеса и себестоимости крафта.",
    )),
    "bp": ("Зимний пропуск", (
        "Калькулятор опыта Зимнего пропуска 2027 по данным fletcher-wiki.ru.",
        "Учитывает сервер, PayDay, задания, пряник и еженедельные задания.",
        "Таблица распыления наград с выбором предметов и автораспылением.",
        "Показывает итоговый уровень, остаток опыта и стоимость докупки.",
    )),
    "fletcher": ("Fletcher Wiki", (
        "Мин/макс цены скупщиков и продавцов, добыча с ограбления домов.",
        "Справочники оружия и навыков персонажа.",
        "Цены можно править под выбранный сервер и профиль.",
        "Кнопка «Сбросить по умолчанию» возвращает значения сайта.",
    )),
    "tools": ("Таймеры", (
        "Ежедневный чек-лист активностей с автосбросом в 00:00.",
        "Таймеры кулдаунов для работ, угона, контрактов и аренды.",
        "Регулярные платежи: подписки, аренда, налоги и зарплата в один клик.",
        "Звуковой сигнал по окончании таймера.",
    )),
    "guide": ("База знаний", (
        "Таблица работ: ранги, бонусы и заработок с Majestic Premium или квестом ×2.",
        "Готовка: состав блюд, себестоимость партии и профит по ценам рынка.",
        "Крафты и постройки: смета ресурсов, выгода и запись в кассу.",
        "Законы и штрафы, шаблоны RP-отыгровок с копированием в буфер.",
    )),
    "theme": ("Тема", (
        "Выбор готовой темы оформления.",
        "Настройка собственного цвета через цветовой круг с пипеткой.",
        "Визуальный конструктор игрового мини-оверлея.",
    )),
    "settings": ("Настройки", (
        "Управление профилями персонажей.",
        "Резервное копирование базы данных.",
        "Настройка горячих клавиш.",
        "Полный сброс данных.",
    )),
}

_INFO_ICON_CACHE = {}


def _info_icon_photo(hover=False):
    """Круглая иконка (i) 24x24: 2x PIL-рендер с LANCZOS и подсветкой."""
    _load_pil()
    if Image is None or ImageDraw is None or ImageTk is None:
        return None
    key = (bool(hover), C_CARD, C_LINE, C_MUTED, C_ACCENT, C_ON_ACCENT)
    hit = _INFO_ICON_CACHE.get(key)
    if hit is not None:
        return hit
    s = 2
    size = 24 * s
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if hover:
        fill, outline, fg = C_ACCENT, C_ACCENT, C_ON_ACCENT
    else:
        fill, outline, fg = C_CARD, C_LINE, C_MUTED
    d.ellipse((2 * s, 2 * s, size - 2 * s - 1, size - 2 * s - 1),
              fill=_rgb(fill) + (255,), outline=_rgb(outline) + (255,),
              width=s)
    font = _ui_pil_font(15 * s, True)
    if font is not None:
        bb = d.textbbox((0, 0), "i", font=font)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        d.text(((size - tw) / 2 - bb[0], (size - th) / 2 - bb[1]), "i",
               font=font, fill=_rgb(fg) + (255,))
    try:
        photo = ImageTk.PhotoImage(img.resize((24, 24), _lanczos()))
    except Exception:
        return None
    if len(_INFO_ICON_CACHE) > 32:
        _INFO_ICON_CACHE.clear()
    _INFO_ICON_CACHE[key] = photo
    return photo


class InfoIcon(tk.Canvas):
    """Значок справки (i) 24x24: подсветка при наведении, клик — подсказка."""

    def __init__(self, parent, command, bg=None):
        self.command = command
        self._bg = bg or _parent_bg(parent)
        self._hover = False
        self._normal = _info_icon_photo(False)
        self._hover_photo = _info_icon_photo(True)
        super().__init__(parent, width=24, height=24, bg=self._bg,
                         highlightthickness=0, bd=0, cursor="hand2",
                         takefocus=1)
        self.bind("<Enter>", lambda _e: self._set_hover(True))
        self.bind("<Leave>", lambda _e: self._set_hover(False))
        self.bind("<Button-1>", self._click)
        self.bind("<Return>", self._click)
        self.bind("<space>", self._click)
        self._draw()

    def _set_hover(self, on):
        if on != self._hover:
            self._hover = on
            self._draw()

    def _click(self, _event=None):
        if callable(self.command):
            self.command()
        return "break"

    def _draw(self):
        try:
            self.delete("all")
            photo = self._hover_photo if self._hover else self._normal
            if photo is not None:
                self._photo = photo
                self.create_image(12, 12, image=photo)
                return
            fill = C_ACCENT if self._hover else C_CARD
            outline = C_ACCENT if self._hover else C_LINE
            fg = C_ON_ACCENT if self._hover else C_MUTED
            self.create_oval(2, 2, 21, 21, fill=fill, outline=outline)
            self.create_text(12, 11, text="i", fill=fg,
                             font=(F, 11, "bold"))
        except tk.TclError:
            pass


class WelcomeGuide:
    """Приветственный гайд первого запуска: карточка с рамкой, 4 шага, скролл."""

    W, H = 780, 680

    def __init__(self, main):
        self.main = main
        self.app = main.app
        self._closed = False
        root = self.app.root
        w = tk.Toplevel(root)
        w.overrideredirect(True)
        w.configure(bg=KEEP_OUT)
        try:
            w.wm_attributes("-transparentcolor", KEEP_OUT)
        except tk.TclError:
            pass
        w.protocol("WM_DELETE_WINDOW", self.close)
        w.bind("<Escape>", lambda _e: self.close())
        _bind_modal_outside(w, self.close)
        self.win = w
        # Строим всё содержимое скрытым: без чёрного пустого прямоугольника.
        w.withdraw()
        try:
            w.attributes("-alpha", 0.0)
        except tk.TclError:
            pass
        w.resizable(False, False)

        holder = tk.Frame(w, bg=KEEP_OUT)
        holder.pack(fill="both", expand=True)
        guide_card, body = card(holder, pad=0, radius=16, outline=C_ACCENT,
                                outline_width=2)
        guide_card.pack(fill="both", expand=True)

        # Контрастная шапка: перетаскивание окна и кнопка закрытия.
        head = tk.Frame(body, bg=C_HEAD, height=50)
        head.pack(side="top", fill="x")
        head.pack_propagate(False)
        badge = LogoMark(head, bg=C_HEAD, size=22)
        badge.pack(side="left", padx=(16, 10), pady=14)
        title_lbl = tk.Label(head, text="Добро пожаловать в Majestic Helper 5.0",
                             bg=C_HEAD, fg=C_TEXT, font=(F, 12, "bold"))
        title_lbl.pack(side="left")
        _icon_button(head, "✕", self.close, bg=C_HEAD, danger=True).pack(
            side="right", padx=(0, 10), pady=10)
        g_start, g_move, g_end = window_drag_handlers(w)
        for widget in (head, badge, title_lbl):
            widget.bind("<ButtonPress-1>", g_start)
            widget.bind("<B1-Motion>", g_move)
            widget.bind("<ButtonRelease-1>", g_end)

        footer = tk.Frame(body, bg=C_CARD)
        footer.pack(side="bottom", fill="x", padx=22, pady=(10, 16))
        RButton(footer, text="Всё понятно, начать работу!",
                style="Accent.TButton", radius=16, command=self.close).pack(
            side="right")
        RButton(footer, text="Пропустить обучение",
                style="Ghost.TButton", radius=16,
                command=self.close).pack(side="left")

        scroll = ScrollFrame(body, bg=C_CARD)
        scroll.pack(fill="both", expand=True, padx=(22, 12), pady=(10, 0))
        box = tk.Frame(scroll.inner, bg=C_CARD)
        box.pack(fill="both", expand=True, pady=(0, 12))

        def heading(parent, text):
            SLabel(parent, text=text, bg=C_CARD, fg=C_ACCENT,
                   font=(F, 11, "bold")).pack(anchor="w", pady=(0, 6))

        def para(parent, text, fg=C_MUTED, bold=False):
            tk.Label(parent, text=text, bg=C_CARD, fg=fg,
                     font=(F, 11, "bold" if bold else "normal"),
                     justify="left", anchor="w", wraplength=660).pack(
                anchor="w", fill="x", pady=(0, 6))

        # Шаг 1. Сервер
        c1, b1 = card(box, 16, radius=16)
        c1.pack(fill="x", pady=(0, 10))
        heading(b1, "ШАГ 1. ВЫБОР ВАШЕГО СЕРВЕРА")
        para(b1, "От выбранного города зависят цены маркетплейса: программа "
                 "показывает статистику продаж именно по вашему серверу и "
                 "сравнивает её с другими серверами. Выберите город — "
                 "программа сразу запомнит его для всех разделов.")
        saved = config_get("default_server_id", "RU1")
        if saved not in MARKET_SERVER_LABEL:
            saved = "RU1"
        self.server_var = tk.StringVar(value=MARKET_SERVER_LABEL[saved])
        srow = tk.Frame(b1, bg=C_CARD)
        srow.pack(anchor="w", pady=(4, 0))
        ServerPicker(srow, self.server_var, command=self._on_server,
                     width=190, height=36, bg=C_CARD,
                     emblem_cache=getattr(main, "market_server_emblems",
                                          None)).pack(side="left")
        tk.Label(srow, text="нажмите, чтобы выбрать город", bg=C_CARD,
                 fg=C_DIM, font=(F, 10)).pack(side="left", padx=(10, 0))

        # Шаг 2. Ручной учёт и профили
        c2, b2 = card(box, 16, radius=16)
        c2.pack(fill="x", pady=(0, 10))
        heading(b2, "ШАГ 2. РУЧНОЙ УЧЁТ ФИНАНСОВ И ПРОФИЛИ")
        para(b2, "Деньги записываешь ты сам: форма на главной или "
                 "Ctrl + Alt + M прямо в игре. Укажи сумму, доход или "
                 "расход, счёт (наличные / банк) и что это было — "
                 "программа сама пересчитает баланс и соберёт статистику.")
        para(b2, "Всё хранится в локальной базе на твоём компьютере. "
                 "Можно вести несколько профилей — например, отдельно "
                 "для разных персонажей: профили переключаются в шапке "
                 "окна, у каждого своя история и свой баланс.")

        # Шаг 3. Живые цены маркетплейса и каталог Wiki
        c3, b3 = card(box, 16, radius=16)
        c3.pack(fill="x", pady=(0, 10))
        heading(b3, "ШАГ 3. ЖИВЫЕ ЦЕНЫ МАРКЕТПЛЕЙСА И КАТАЛОГ WIKI")
        para(b3, "Личный кабинет majestic-rp.ru → раздел API → скопировать "
                 "ключ → вставить в поле ниже и нажать «Сохранить ключ». "
                 "Без ключа учёт денег и история работают как обычно.")
        para(b3, "Каталог одежды и предметов с Wiki уже лежит в стартовом "
                 "снимке и обновляется кнопкой «Обновить фото-каталог» на "
                 "вкладке «Цены маркетплейса» — API-ключ для этого не нужен.")
        krow = tk.Frame(b3, bg=C_CARD)
        krow.pack(anchor="w", pady=(4, 4))
        self.key_var = tk.StringVar(
            value=config_get("majestic_api_key", "") or "")
        self.key_entry = ttk.Entry(krow, textvariable=self.key_var, width=38,
                                   show="•")
        self.key_entry.pack(side="left")
        self.key_entry.bind("<Return>", self._save_key)
        RButton(krow, text="Сохранить ключ", small=True,
                command=self._save_key).pack(side="left", padx=(8, 0))
        has_key = bool((config_get("majestic_api_key", "") or "").strip())
        self.key_status = tk.Label(
            b3, text="Ключ сохранён" if has_key else "Ключ не задан",
            bg=C_CARD, fg=C_GREEN if has_key else C_DIM,
            font=(F, 10), anchor="w")
        self.key_status.pack(anchor="w")

        # Шаг 4. Горячие клавиши и оформление
        c4, b4 = card(box, 16, radius=16)
        c4.pack(fill="x", pady=(0, 4))
        heading(b4, "ШАГ 4. БЫСТРЫЙ ДОСТУП И ОФОРМЛЕНИЕ")
        para(b4, "Окно программы можно вызвать из игры горячей клавишей "
                 "Ctrl + Alt + N, а операцию записать прямо в игре через "
                 "Ctrl + Alt + M.")
        tk.Label(b4, text="ГОРЯЧИЕ КЛАВИШИ", bg=C_CARD, fg=C_DIM,
                 font=(F, 10, "bold")).pack(anchor="w", pady=(8, 2))
        for hotkey, action in (
                ("Ctrl + Alt + N", "открыть окно программы"),
                ("Ctrl + Alt + M", "быстро записать операцию"),
                ("Ctrl + Alt + H", "скрыть или показать оверлей в игре")):
            line = tk.Frame(b4, bg=C_CARD)
            line.pack(fill="x", pady=1)
            tk.Label(line, text=hotkey, bg=C_CARD, fg=C_TEXT,
                     font=(F, 11, "bold")).pack(side="left")
            tk.Label(line, text=" — " + action, bg=C_CARD, fg=C_MUTED,
                     font=(F, 11)).pack(side="left")
        para(b4, "Тема оформления: во вкладке «Оформление» выбери готовый "
                 "пресет (Majestic, графитовый или светлый) или настрой свои "
                 "цвета. Мини-оверлей поверх игры по умолчанию выключен — "
                 "его можно включить во вкладке «Настройки».", fg=C_MUTED)
        plate = tk.Frame(b4, bg=C_CARD2, highlightbackground=C_LINE,
                         highlightthickness=1)
        plate.pack(fill="x", pady=(8, 0))
        tk.Label(plate, text="Безопасно для аккаунта: программа не читает "
                             "память игры, не ставит драйверы и не "
                             "вмешивается в GTA5.exe",
                 bg=C_CARD2, fg=C_GREEN, font=(F, 11, "bold"),
                 justify="left", anchor="w", wraplength=640).pack(
            anchor="w", padx=12, pady=10)

        # Сначала полностью строим и измеряем окно, затем центрируем
        # относительно главного окна и только после этого показываем.
        w.update_idletasks()
        left, top, right, bottom = work_area()
        gw, gh = min(self.W, right - left), min(self.H, bottom - top)
        try:
            root.update_idletasks()
            rw, rh = root.winfo_width(), root.winfo_height()
            if rw > 1 and rh > 1 and root.state() != "withdrawn":
                rx, ry = root.winfo_rootx(), root.winfo_rooty()
                gx = rx + (rw - gw) // 2
                gy = ry + (rh - gh) // 2
            else:
                gx = left + (right - left - gw) // 2
                gy = top + (bottom - top - gh) // 2
        except tk.TclError:
            gx = left + (right - left - gw) // 2
            gy = top + (bottom - top - gh) // 2
        gx = max(left, min(gx, right - gw))
        gy = max(top, min(gy, bottom - gh))
        w.geometry(f"{gw}x{gh}+{gx}+{gy}")
        try:
            w.attributes("-alpha", 0.0)
        except tk.TclError:
            pass
        w.deiconify()
        w.lift()
        w.grab_set()
        w.focus_force()
        w.after(20, lambda: self._fade_step(1))

    def _fade_step(self, step):
        if self._closed:
            return
        try:
            if not self.win.winfo_exists():
                return
            self.win.attributes("-alpha", min(1.0, step / 5.0))
            if step < 5:
                self.win.after(20, lambda: self._fade_step(step + 1))
        except tk.TclError:
            pass

    def _on_server(self, code):
        if code not in MARKET_SERVER_LABEL:
            code = "RU1"
        config_set("default_server_id", code)
        main = self.main
        try:
            if hasattr(main, "market_server_var"):
                main.market_server_var.set(MARKET_SERVER_LABEL[code])
            if getattr(main, "current_page", "") == "market":
                main._market_load()
            if hasattr(main, "_update_side_card"):
                main._update_side_card()
        except Exception:
            pass

    def _save_key(self, _event=None):
        key = clean_api_key(self.key_var.get())
        self.key_var.set(key)
        main = self.main
        try:
            if hasattr(main, "market_key_var"):
                main.market_key_var.set(key)
                main._market_save_key(silent=True)
            else:
                config_set("majestic_api_key", key)
        except Exception:
            config_set("majestic_api_key", key)
        has_key = bool(key)
        self.key_status.config(
            text="Ключ сохранён — живые цены доступны." if has_key
            else "Ключ не задан (это необязательно).",
            fg=C_GREEN if has_key else C_DIM)
        return "break"

    def close(self):
        if self._closed:
            return
        self._closed = True
        main = self.main
        try:
            save_launch_setting(main.app.kassa, "first_run_guide_shown", "1")
        except Exception:
            pass
        if getattr(main, "welcome_guide", None) is self:
            main.welcome_guide = None
        close_modal(self.win, main.app.root)


class MainWindow:
    def __init__(self, app):
        self.app = app
        k = app.kassa
        root = app.root
        root.title(f"{APP} {VERSION}")
        root.withdraw()
        root.overrideredirect(True)          # своя шапка вместо системной рамки
        fixed = self._centered(self.NORMAL_W, self.NORMAL_H)
        root.geometry(fixed)
        try:
            fw, fh = (int(v) for v in fixed.split("+", 1)[0].split("x"))
            root.minsize(fw, fh)
            root.maxsize(fw, fh)
        except (ValueError, tk.TclError):
            pass
        apply_theme(root)
        root.update_idletasks()
        root.bind_all("<Control-KeyPress>", self._on_ctrl_key, add="+")
        root.bind_class("TEntry", "<Button-1>",
                        lambda e: (e.widget.winfo_toplevel().focus_force(),
                                   e.widget.focus_set()), add="+")

        self._lite = k.get_setting("lite_mode", "0") == "1"
        self.is_maximized = False
        self._normal_geometry = None
        self._drag_origin = None
        self._drag_moved = False
        self.pages = {}
        self._built_tabs = set()
        self._tab_builders = {
            "home": self._build_home, "logs": self._build_logs,
            "stats": self._build_stats, "online": self._build_online,
            "assets": self._build_assets,
            "calc": self._build_calc, "tools": self._build_tools,
            "guide": self._build_guide, "fletcher": self._build_fletcher,
            "bp": self._build_bp,
            "market": self._build_market, "theme": self._build_theme,
            "settings": self._build_settings, "help": self._build_help,
        }
        self.nav_buttons = {}
        self.current_page = "home"
        self.ui_q = queue.SimpleQueue()
        self._ui_job = None
        self._page_job = None
        self._logs_dirty = True
        self._stats_dirty = True
        self._online_dirty = True
        self._market_view_ready = False
        self.welcome_guide = None
        self._welcome_job = None

        build_titlebar(root, f"{APP} {VERSION}",
                       on_close=lambda: self.app.hide_to_tray(),
                       on_minimize=self._minimize_window,
                       drag_handlers=(self._drag_start, self._drag_move,
                                      self._drag_end),
                       on_drag_end=self._on_titlebar_drag_end)
        apply_dark_window_style(root)

        shell = tk.Frame(root, bg=C_BG)
        shell.pack(fill="both", expand=True)

        # --- боковая панель ---
        side = tk.Frame(shell, bg=C_SIDE, width=228)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        tk.Frame(shell, bg=C_LINE, width=1).pack(side="left", fill="y")

        brand = tk.Frame(side, bg=C_SIDE)
        brand.pack(fill="x", padx=18, pady=(20, 12))
        LogoMark(brand).pack(side="left")
        btext = tk.Frame(brand, bg=C_SIDE)
        btext.pack(side="left", padx=(11, 0))
        tk.Label(btext, text="Majestic", bg=C_SIDE, fg=C_TEXT,
                 font=(F, 17, "bold")).pack(anchor="w")
        tk.Label(btext, text="HELPER", bg=C_SIDE, fg=C_ACCENT,
                 font=(F, 13, "bold")).pack(anchor="w")

        # Карточка текущего профиля и сервера: две колонки 50/50
        self.profile_var = tk.StringVar(value=app.profile_name)
        side_card, sci = card(side, pad=8, radius=12)
        self.side_card = side_card
        side_card.pack(fill="x", padx=8, pady=(0, 8))
        sci.grid_columnconfigure(0, weight=1, uniform="side")
        sci.grid_columnconfigure(1, weight=1, uniform="side")
        tk.Label(sci, text="ПРОФИЛЬ", bg=C_CARD, fg=C_DIM,
                 font=(F, 8, "bold")).grid(row=0, column=0, sticky="w",
                                           padx=(0, 3))
        tk.Label(sci, text="СЕРВЕР", bg=C_CARD, fg=C_DIM,
                 font=(F, 8, "bold")).grid(row=0, column=1, sticky="w",
                                           padx=(3, 0))
        self.side_profile_sel = Select(
            sci, self.profile_var, list(list_profiles()),
            command=self._on_profile, width=90, height=30, bg=C_CARD)
        self.side_profile_sel.grid(row=1, column=0, sticky="ew",
                                   padx=(0, 3), pady=(2, 0))
        server = config_get("default_server_id", "RU1")
        self.side_server_var = tk.StringVar(
            value=MARKET_SERVER_LABEL.get(server, server))
        self.side_server_sel = Select(
            sci, self.side_server_var,
            [city for _code, city in MARKET_SERVERS],
            command=self._on_side_server, width=90, height=30, bg=C_CARD)
        self.side_server_sel.grid(row=1, column=1, sticky="ew",
                                  padx=(3, 0), pady=(2, 0))

        self._side_line = tk.Frame(side, bg=C_LINE, height=1)
        self._side_line.pack(fill="x", padx=18)

        bottom = tk.Frame(side, bg=C_SIDE)
        bottom.pack(side="bottom", fill="x", padx=20, pady=(8, 14))
        self.game_pill = GamePill(bottom, bg=C_SIDE)
        self.game_pill.pack(anchor="w")
        tk.Label(bottom, text=MARKET_CREDIT, bg=C_SIDE, fg=C_DIM,
                 font=(F, 10), justify="left", wraplength=186).pack(
            anchor="w", pady=(8, 0))
        tk.Label(bottom, text=f"Majestic Helper  ·  v{VERSION}", bg=C_SIDE,
                 fg=C_DIM, font=(F, 10)).pack(anchor="w", pady=(4, 0))

        raw_open = None
        try:
            raw_open = launch_setting(self.app.kassa, "nav_open_groups", None)
        except Exception:
            raw_open = None
        if raw_open is None:
            open_groups = {gid for gid, _t, default, _items in NAV_GROUPS
                           if default}
        else:
            open_groups = {part.strip() for part in str(raw_open).split(",")
                           if part.strip() and part.strip() != "-"}
        try:
            kb_seen = launch_setting(self.app.kassa, "nav_kb_seen", "0") == "1"
        except Exception:
            kb_seen = True
        if not kb_seen:
            open_groups.add("kb")
            try:
                save_launch_setting(self.app.kassa, "nav_kb_seen", "1")
            except Exception:
                pass
        self.nav_groups = {}
        self._nav_group_objs = {}
        # Меню прокручивается колесом мыши; полоса прокрутки намеренно скрыта.
        self.nav_scroll = ScrollFrame(side, bg=C_SIDE, show_scroll=False)
        self.nav_scroll.pack(side="top", fill="both", expand=True)
        nav_host = self.nav_scroll.inner

        # Сезонный пункт «Зимний пропуск»: отдельно, над группами меню.
        self._bp_nav_btn = None
        if _bp_available():
            bp_accent = "#0B7FB5" if _theme_lum(C_BG) > 0.5 else "#5AC8FA"
            bp_btn = NavItem(nav_host, "bp", "Зимний пропуск",
                             command=lambda: self.show_page("bp"),
                             icon="snowflake", accent=bp_accent)
            bp_btn.pack(fill="x", padx=10, pady=(6, 4))
            self.nav_buttons["bp"] = bp_btn
            self._bp_nav_btn = bp_btn

        for gid, title, _default, items in NAV_GROUPS:
            group = NavAccordion(
                nav_host, title, open_=(gid in open_groups),
                on_toggle=self._nav_group_toggled)
            self._nav_group_objs[gid] = group
            for key, label, icon in items:
                btn = NavItem(group.body, key, label,
                              command=lambda name=key: self.show_page(name),
                              icon=icon)
                btn.pack(fill="x", padx=10, pady=1)
                self.nav_buttons[key] = btn
                self.nav_groups[key] = group
            group.finish()
            group.pack(fill="x", pady=(0, 2))

        # --- содержимое ---
        content = tk.Frame(shell, bg=C_BG)
        content.pack(side="left", fill="both", expand=True)

        header = tk.Frame(content, bg=C_BG)
        header.pack(fill="x", padx=24, pady=(15, 5))
        header.columnconfigure(0, weight=1)
        self.page_header = header
        titles = tk.Frame(header, bg=C_BG)
        titles.grid(row=0, column=0, sticky="w")
        self._page_titles = titles
        title_row = tk.Frame(titles, bg=C_BG)
        title_row.pack(anchor="w")
        self.page_title = tk.Label(title_row, text="Обзор", bg=C_BG, fg=C_TEXT,
                                   font=(F, 18, "bold"))
        self.page_title.pack(side="left")
        self.info_icon = InfoIcon(title_row, command=self._show_page_help,
                                  bg=C_BG)
        self.info_icon.pack(side="left", padx=(10, 0), pady=(3, 0))
        self.page_hint = tk.Label(titles, text=PAGE_HINTS["home"], bg=C_BG,
                                  fg=C_DIM, font=(F, 11))
        self.page_hint.pack(anchor="w", pady=(1, 0))

        right = tk.Frame(header, bg=C_BG)
        right.grid(row=0, column=1, sticky="e")
        self._header_right = right
        tk.Label(right, text="Профиль", bg=C_BG, fg=C_DIM,
                 font=(F, 11)).pack(side="left", padx=(0, 8))
        self.profile_cb = Select(right, self.profile_var, list(list_profiles()),
                                 command=self._on_profile, width=160, height=34,
                                 bg=C_BG)
        self.profile_cb.pack(side="left")
        new_btn = RButton(right, text="+ новый", style="Ghost.TButton",
                          command=self._new_profile)
        new_btn.pack(side="left", padx=(8, 0))
        rename_btn = _icon_button(right, "✎", self._rename_profile, bg=C_BG)
        rename_btn.pack(side="left", padx=(8, 0))
        delete_btn = _icon_button(right, "🗑", self._delete_profile, bg=C_BG,
                                  danger=True)
        delete_btn.pack(side="left", padx=(4, 0))
        self._header_profile_btns = ((new_btn, 8), (rename_btn, 8),
                                     (delete_btn, 4))

        # На узком окне блок профиля переносится под заголовок, а не наезжает на него.
        self._header_compact = False

        def fit_header(_event=None):
            compact = header.winfo_width() < 760
            if compact == self._header_compact:
                return
            self._header_compact = compact
            if compact:
                self._header_right.grid_configure(row=1, column=0, sticky="w",
                                                  pady=(8, 0))
            else:
                self._header_right.grid_configure(row=0, column=1, sticky="e",
                                                  pady=0)

        header.bind("<Configure>", fit_header)

        self.pages_host = tk.Frame(content, bg=C_BG)
        self.pages_host.pack(fill="both", expand=True)

        # Lazy Tabs: на старте строим только «Главную», остальные — при первом
        # переключении на вкладку (окно появляется мгновенно, без фриза).
        self._ensure_tab("home")
        root.update_idletasks()
        self.sync_settings()
        self.poll_ui_queue()
        self.show_page("home")
        self._apply_lite_mode()
        root.update_idletasks()

    def _init_resize_grips(self):
        """Невидимые зоны по краям и углам окна без системной рамки."""
        root = self.app.root
        self._resize_grips = []
        specs = (
            ("n", "size_ns", dict(relx=0, rely=0, relwidth=1, height=4)),
            ("s", "size_ns", dict(relx=0, rely=1.0, y=-4, relwidth=1, height=4)),
            ("w", "size_we", dict(relx=0, rely=0, relheight=1, width=4)),
            ("e", "size_we", dict(relx=1.0, x=-4, rely=0, relheight=1, width=4)),
            ("nw", "size_nw_se", dict(x=0, y=0, width=8, height=8)),
            ("ne", "size_ne_sw", dict(relx=1.0, x=-8, y=0, width=8, height=8)),
            ("sw", "size_nw_se", dict(x=0, rely=1.0, y=-8, width=8, height=8)),
            ("se", "size_ne_sw", dict(relx=1.0, x=-8, rely=1.0, y=-8,
                                      width=8, height=8)),
        )
        for direction, cursor, place_opts in specs:
            grip = tk.Frame(root, bg=C_BG, cursor=cursor)
            grip.bind("<ButtonPress-1>",
                      lambda e, d=direction: self._resize_start(e, d))
            self._resize_grips.append((grip, place_opts))
        self._place_resize_grips(True)

    def _place_resize_grips(self, show):
        for grip, opts in getattr(self, "_resize_grips", ()):
            try:
                if show:
                    grip.place(**opts)
                    grip.lift()
                else:
                    grip.place_forget()
            except tk.TclError:
                pass

    def _resize_start(self, event, direction):
        """Во время потягивания двигаем только пунктирную рамку (DrawFocusRect),
        а размер окна применяем после отпускания кнопки — без перестройки Tk
        в процессе движения и без артефактов.
        """
        if self.is_maximized:
            return "break"
        root = self.app.root
        try:
            user32 = ctypes.windll.user32
            sx, sy = event.x_root, event.y_root
            x, y = root.winfo_x(), root.winfo_y()
            w, h = root.winfo_width(), root.winfo_height()
            point = wintypes.POINT()
            hwnd = _window_hwnd(root)
            wr, cr = wintypes.RECT(), wintypes.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(wr))
            user32.GetClientRect(hwnd, ctypes.byref(cr))
            extra_w = (wr.right - wr.left) - cr.right
            extra_h = (wr.bottom - wr.top) - cr.bottom
            left, top, right, bottom = work_area()
            # w/h — клиентская область Tk, поэтому рамку вычитаем из границ.
            bounds = (left, top, right - extra_w, bottom - extra_h)
            user32.GetDC.restype = ctypes.c_void_p
            user32.GetDC.argtypes = [ctypes.c_void_p]
            user32.ReleaseDC.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
            user32.DrawFocusRect.argtypes = [ctypes.c_void_p,
                                             ctypes.POINTER(wintypes.RECT)]
            dc = user32.GetDC(None)
            last_rect = None
            last_geom = None

            def outline(nx, ny, nw, nh):
                nonlocal last_rect
                if last_rect is not None:
                    user32.DrawFocusRect(dc, ctypes.byref(last_rect))
                last_rect = wintypes.RECT(
                    nx, ny, nx + nw + extra_w, ny + nh + extra_h)
                user32.DrawFocusRect(dc, ctypes.byref(last_rect))

            def step():
                nonlocal last_geom
                user32.GetCursorPos(ctypes.byref(point))
                geom = _resized_geometry(
                    x, y, w, h, point.x - sx, point.y - sy, direction,
                    900, 620, bounds)
                if geom != last_geom:
                    last_geom = geom
                    outline(*geom)

            def finish():
                if last_rect is not None:
                    user32.DrawFocusRect(dc, ctypes.byref(last_rect))
                user32.ReleaseDC(None, dc)
                if last_geom is not None:
                    nx, ny, nw, nh = last_geom
                    root.geometry(f"{nw}x{nh}+{nx}+{ny}")
                    root.update_idletasks()
                    self._normal_geometry = root.wm_geometry()

            def tick():
                try:
                    if user32.GetAsyncKeyState(0x01) & 0x8000:
                        step()
                        root.after(15, tick)
                    else:
                        step()
                        finish()
                except Exception:
                    finish()

            tick()
        except Exception:
            pass
        return "break"

    def _ensure_tab(self, key):
        """Ленивая сборка вкладки: не более одного раза на вкладку."""
        if key in self._built_tabs:
            return key in self.pages
        builder = self._tab_builders.get(key)
        if builder is None:
            return False
        builder()
        self._built_tabs.add(key)
        if key == "settings":
            self.sync_settings()
        return True

    NORMAL_W = 1280
    NORMAL_H = 820

    def open_startup(self):
        """Режим «Развёрнуто» при запуске: 1280x820 строго по центру экрана."""
        root = self.app.root
        self.is_maximized = False
        self._normal_geometry = self._centered(self.NORMAL_W, self.NORMAL_H)
        try:
            root.geometry(self._normal_geometry)
        except tk.TclError:
            pass

    def maybe_show_welcome_guide(self):
        """Первый запуск: показать гайд через 1.2 с после показа окна."""
        if guide_already_shown(self.app.kassa):
            return
        if self.welcome_guide is not None or self._welcome_job is not None:
            return
        self._welcome_job = self.app.root.after(1200,
                                                self._open_welcome_guide)

    def _open_welcome_guide(self):
        self._welcome_job = None
        try:
            if self.app.root.state() == "withdrawn":
                return
        except tk.TclError:
            return
        if guide_already_shown(self.app.kassa):
            return
        self._show_welcome_guide()

    def _show_welcome_guide(self):
        if self.welcome_guide is not None:
            try:
                self.welcome_guide.win.lift()
                self.welcome_guide.win.focus_force()
                return
            except tk.TclError:
                self.welcome_guide = None
        self.welcome_guide = WelcomeGuide(self)

    def _minimize_window(self):
        native_show_window(self.app.root, 6)      # SW_MINIMIZE

    def _toggle_max(self):
        self.set_maximized(not self.is_maximized)

    def set_maximized(self, on):
        return  # размер окна статичный

    # --- перетаскивание за шапку ---
    def _on_titlebar_drag_end(self):
        if not self.is_maximized:
            return
        try:
            left, top, right, bottom = work_area()
            root = self.app.root
            if (root.winfo_width() < right - left
                    or root.winfo_height() < bottom - top):
                self.is_maximized = False
                self._place_resize_grips(True)
        except tk.TclError:
            pass

    def _drag_start(self, event):
        root = self.app.root
        try:
            _DRAG_WINDOWS.add(root)
            was_maximized = self.is_maximized
            if self.is_maximized:
                self.is_maximized = False
                left, top, right, bottom = work_area()
                w = min(self.NORMAL_W, right - left)
                h = min(self.NORMAL_H, bottom - top)
                ratio = ((event.x_root - root.winfo_x())
                         / max(root.winfo_width(), 1))
                new_x = int(event.x_root - max(0.0, min(1.0, ratio)) * w)
                new_x = max(left, min(new_x, right - w))
                new_y = max(top, min(event.y_root - TITLEBAR_HEIGHT // 2,
                                     bottom - h))
                geom = f"{w}x{h}+{new_x}+{new_y}"
                root.geometry(geom)
                self._normal_geometry = geom
                self._place_resize_grips(True)
                self._drag_origin = (event.x_root - new_x, event.y_root - new_y)
            else:
                self._drag_origin = (event.x_root - root.winfo_x(),
                                     event.y_root - root.winfo_y())
            self._drag_moved = False
            start_pos = (root.winfo_x(), root.winfo_y())
            # Системное перемещение: Tk-geometry в B1-Motion оставляет шлейф
            # из старых кадров окна на рабочем столе.
            native_window_drag(root)
            try:
                root.update_idletasks()
            except tk.TclError:
                pass
            self._drag_moved = bool(was_maximized or (
                root.winfo_x(), root.winfo_y()) != start_pos)
            self._drag_end()
        except tk.TclError:
            _DRAG_WINDOWS.discard(root)
            self._drag_origin = None

    def _drag_move(self, event):
        origin = self._drag_origin
        if not origin:
            return
        start_x, start_y = origin
        new_x = event.x_root - start_x
        new_y = event.y_root - start_y
        self._drag_moved = True
        try:
            self.app.root.geometry(f"+{new_x}+{new_y}")
        except tk.TclError:
            pass

    def _drag_end(self, _event=None):
        _DRAG_WINDOWS.discard(self.app.root)
        self._drag_origin = None
        if self._drag_moved:
            try:
                self._normal_geometry = self.app.root.wm_geometry()
            except tk.TclError:
                pass
        self._drag_moved = False
        self._on_titlebar_drag_end()

    def poll_ui_queue(self):
        """Единый приёмник фоновых результатов (БД/сеть) в GUI-потоке."""
        self._ui_job = None
        processed = 0
        try:
            if not self.app.root.winfo_exists():
                return
            while True:
                try:
                    msg = self.ui_q.get(block=False)
                except queue.Empty:
                    break
                processed += 1
                try:
                    self._handle_ui_message(msg)
                except Exception:
                    pass
            if processed:
                delay = 40
            elif _window_shown(self.app.root):
                delay = 180
            else:
                delay = 600
            self._ui_job = self.app.root.after(delay, self.poll_ui_queue)
        except tk.TclError:
            pass

    def _handle_ui_message(self, msg):
        kind = msg[0]
        if kind == "history":
            self._handle_history(msg[1], msg[2])
        elif kind == "stats_rate":
            self._handle_stats_rate(msg[1], msg[2])
        elif kind == "market_page":
            self._handle_market_page(msg[1], msg[2])
        elif kind == "market_compare":
            self._handle_market_compare(msg[1], msg[2])
        elif kind == "wiki":
            self._handle_wiki(msg[1], msg[2], msg[3])

    @staticmethod
    def _centered(w, h):
        left, top, right, bottom = work_area()
        w = min(w, right - left)
        h = min(h, bottom - top)
        return f"{w}x{h}+{left + (right - left - w) // 2}+{top + (bottom - top - h) // 2}"

    @staticmethod
    def _saved_geometry(text):
        """Размер/место окна из прошлого запуска. None, если сохранять нечего."""
        match = re.fullmatch(r"(\d{3,4})x(\d{3,4})([+-]\d+)([+-]\d+)", text or "")
        if not match:
            return None
        w, h, x, y = (int(value) for value in match.groups())
        left, top, right, bottom = work_area()
        sw, sh = max(1, right - left), max(1, bottom - top)
        w, h = min(w, sw), min(h, sh)
        if not (left - w + 150 <= x <= right - 150
                and top <= y <= bottom - 120):
            return None       # окно оказалось за пределами экрана — центрируем
        x = max(left, min(x, right - w))
        y = max(top, min(y, bottom - h))
        return f"{w}x{h}+{x}+{y}"

    LITE_PAGES = ("home", "logs", "settings")

    def _apply_lite_mode(self):
        lite = bool(getattr(self, "_lite", False))
        bp_btn = getattr(self, "_bp_nav_btn", None)
        if bp_btn is not None:
            if lite:
                bp_btn.pack_forget()
            elif not bp_btn.winfo_manager():
                first = next(iter(self._nav_group_objs.values()), None)
                if first is not None and first.winfo_manager():
                    bp_btn.pack(fill="x", padx=10, pady=(6, 4), before=first)
                else:
                    bp_btn.pack(fill="x", padx=10, pady=(6, 4))
        for gid, _title, _default, items in NAV_GROUPS:
            group = self._nav_group_objs.get(gid)
            if group is None:
                continue
            for key, _label, _icon in items:
                btn = self.nav_buttons.get(key)
                if btn is not None:
                    btn.pack_forget()
            visible = 0
            for key, _label, _icon in items:
                btn = self.nav_buttons.get(key)
                if btn is None:
                    continue
                if not lite or key in self.LITE_PAGES:
                    btn.pack(fill="x", padx=10, pady=1)
                    visible += 1
            group._full = sum(c.winfo_reqheight() + 2
                              for c in group.body.winfo_children()
                              if c.winfo_manager()) + 2
            group.pack_forget()
            if visible:
                if lite and not group.is_open:
                    group.set_open(True, animate=False)
                group.pack(fill="x", pady=(0, 2))
                group.body.configure(height=group._full if group.is_open else 0)
        side_card = getattr(self, "side_card", None)
        if side_card is not None:
            if lite:
                side_card.pack_forget()
            elif not side_card.winfo_manager():
                side_card.pack(fill="x", padx=8, pady=(0, 8),
                               before=self._side_line)
        for btn, padx in getattr(self, "_header_profile_btns", ()):
            if lite:
                btn.pack_forget()
            elif not btn.winfo_manager():
                btn.pack(side="left", padx=(padx, 0))
        if "logs" in getattr(self, "_built_tabs", set()):
            for btn, _lite_ok, _padx in self._logs_action_btns:
                btn.pack_forget()
            for btn, lite_ok, padx in self._logs_action_btns:
                if not lite or lite_ok:
                    btn.pack(side="right", padx=padx)
        if "settings" in getattr(self, "_built_tabs", set()):
            if lite:
                for card_w in (getattr(self, "overlay_card", None),
                               getattr(self, "rules_card", None),
                               getattr(self, "reset_card", None)):
                    if card_w is not None:
                        card_w.pack_forget()
            else:
                overlay = getattr(self, "overlay_card", None)
                if overlay is not None and not overlay.winfo_manager():
                    overlay.pack(fill="x", pady=(0, 14),
                                 before=self._limit_card)
                rules = getattr(self, "rules_card", None)
                if rules is not None and not rules.winfo_manager():
                    rules.pack(fill="x", pady=(0, 14),
                               before=self._system_card)
                reset = getattr(self, "reset_card", None)
                if reset is not None and not reset.winfo_manager():
                    reset.pack(fill="x", pady=(0, 14))
        layout = getattr(self, "_layout_home", None)
        if callable(layout):
            self._home_lite = None
            layout()
        if lite and self.current_page not in self.LITE_PAGES:
            self.show_page("home")

    def show_page(self, key):
        if getattr(self, "_lite", False) and key not in self.LITE_PAGES:
            key = "home"
        root = self.app.root
        try:
            current = root.grab_current()
            if current is not None:
                current.grab_release()
        except tk.TclError:
            pass
        if getattr(self, "_page_job", None) is not None:
            try:
                root.after_cancel(self._page_job)
            except Exception:
                pass
            self._page_job = None
        base = key.split(":", 1)[0]
        page_key = base if base in self._tab_builders else key
        if page_key not in self._tab_builders:
            return
        if page_key not in self._built_tabs:
            self._ensure_tab(page_key)
        if page_key not in self.pages:
            return
        for page in self.pages.values():
            page.pack_forget()
        self.pages[page_key].pack(fill="both", expand=True)
        for name, btn in self.nav_buttons.items():
            btn.set_active(name == key)
        group = getattr(self, "nav_groups", {}).get(key)
        if group is not None and not group.is_open:
            group.set_open(True, animate=False)
        self.page_title.config(text=PAGE_TITLES.get(key, dict(NAV).get(key, key)))
        self.page_hint.config(text=PAGE_HINTS.get(key) or PAGE_HINTS.get(page_key, ""))
        help_key = key if key in PAGE_HELP else page_key
        if help_key in PAGE_HELP:
            if not self.info_icon.winfo_manager():
                self.info_icon.pack(side="left", padx=(10, 0), pady=(3, 0))
        elif self.info_icon.winfo_manager():
            self.info_icon.pack_forget()
        self.current_page = key
        if base != key:
            callback = getattr(self, base + "_select", None)
            if callable(callback):
                try:
                    callback(key.split(":", 1)[1])
                except Exception:
                    pass
        self._page_job = root.after(10, lambda k=key: self._render_page(k))

    def _render_page(self, key):
        self._page_job = None
        if key != self.current_page:
            return
        self._refresh_common()
        self._refresh_current_page()
        if key == "market":
            self._market_maybe_start_wiki()

    def _on_ctrl_key(self, event):
        """Ctrl+C/V/X/A на любой раскладке по физическому keycode (RU/EN)."""
        return clipboard_action_for_event(event)

    # --- профили ---
    def _on_profile(self, _value=None):
        if self.profile_var.get() != self.app.profile_name:
            self.app.switch_profile(self.profile_var.get())

    def _on_side_server(self, _value=None):
        city = self.side_server_var.get()
        code = MARKET_SERVER_BY_CITY.get(city, "RU1")
        if code == config_get("default_server_id", "RU1"):
            return
        config_set("default_server_id", code)
        if hasattr(self, "market_server_var"):
            try:
                self.market_server_var.set(MARKET_SERVER_LABEL[code])
            except Exception:
                pass
        if getattr(self, "current_page", "") == "market":
            try:
                self._market_load()
            except Exception:
                pass
        self._update_side_card()
        self._refresh_fletcher()

    def _refresh_fletcher(self):
        """Перерисовать вкладку Fletcher Wiki под текущий сервер/профиль."""
        if "fletcher" in getattr(self, "_built_tabs", set()):
            callback = getattr(self, "fletcher_refresh", None)
            if callable(callback):
                try:
                    callback()
                except Exception:
                    pass
        if "bp" in getattr(self, "_built_tabs", set()):
            callback = getattr(self, "bp_refresh", None)
            if callable(callback):
                try:
                    callback()
                except Exception:
                    pass

    def _nav_group_toggled(self):
        opened = [gid for gid, grp in getattr(self, "_nav_group_objs", {}).items()
                  if grp.is_open]
        try:
            save_launch_setting(self.app.kassa, "nav_open_groups",
                                ",".join(opened) or "-")
        except Exception:
            pass

    def _refresh_profiles(self, selected=None):
        files = list(list_profiles())
        self.profile_cb.set_values(files)
        if hasattr(self, "side_profile_sel"):
            self.side_profile_sel.set_values(files)
        target = selected if selected in files else self.app.profile_name
        if target in files:
            self.profile_var.set(target)

    def _profile_notice(self, title, text):
        root = self.app.root
        d, body = make_modal_window(root, title, lambda: close_modal(d, root),
                                    topmost=True)
        d.resizable(False, False)
        outer, frm = card(body, 20)
        outer.pack(fill="both", expand=True)
        tk.Label(frm, text=title, bg=C_CARD, fg=C_TEXT,
                 font=(F, 15, "bold")).pack(anchor="w")
        tk.Label(frm, text=text, bg=C_CARD, fg=C_MUTED, font=(F, 12),
                 justify="left", wraplength=420).pack(anchor="w", pady=(8, 14))
        RButton(frm, text="Понятно", style="Accent.TButton",
                command=lambda: close_modal(d, root)).pack(anchor="e")
        OpForm._center(d)
        apply_dark_window_style(d, appwindow=False)
        d.bind("<Return>", lambda _e: close_modal(d, root))
        d.grab_set()
        d.focus_force()

    def _show_page_help(self, key=None):
        key = key or self.current_page
        info = PAGE_HELP.get(key) or PAGE_HELP.get(key.split(":", 1)[0])
        if not info:
            return
        heading, points = info
        root = self.app.root
        d, body = make_modal_window(root, "Справка",
                                    lambda: close_modal(d, root), topmost=True)
        d.resizable(False, False)
        outer, frm = card(body, 20)
        outer.pack(fill="both", expand=True)
        tk.Frame(frm, bg=C_CARD, width=420, height=1).pack()
        tk.Label(frm, text=heading, bg=C_CARD, fg=C_TEXT,
                 font=(F, 15, "bold")).pack(anchor="w")
        for point in points:
            tk.Label(frm, text=f"•  {point}", bg=C_CARD, fg=C_MUTED,
                     font=(F, 12), justify="left", anchor="w",
                     wraplength=420).pack(anchor="w", fill="x", pady=(5, 0))
        RButton(frm, text="Понятно", style="Accent.TButton",
                command=lambda: close_modal(d, root)).pack(anchor="e",
                                                           pady=(16, 0))

        def outside(event):
            try:
                x0, y0 = d.winfo_rootx(), d.winfo_rooty()
                if not (x0 <= event.x_root < x0 + d.winfo_width()
                        and y0 <= event.y_root < y0 + d.winfo_height()):
                    close_modal(d, root)
            except tk.TclError:
                pass

        d.bind("<ButtonPress-1>", outside, add="+")
        d.bind("<Return>", lambda _e: close_modal(d, root))
        d.update_idletasks()
        width, height = 460, d.winfo_reqheight()
        left, top, right, bottom = work_area()
        x = left + max(0, (right - left - width) // 2)
        y = top + max(0, (bottom - top - height) // 2)
        d.geometry(f"{width}x{height}+{x}+{y}")
        apply_dark_window_style(d, appwindow=False)
        d.grab_set()
        d.focus_force()

    def _profile_dialog(self, title, heading, hint, initial, ok_text, on_submit):
        root = self.app.root
        d, body = make_modal_window(root, title, lambda: close_modal(d, root),
                                    topmost=True)
        d.resizable(False, False)
        outer, frm = card(body, 20)
        outer.pack(fill="both", expand=True)
        tk.Label(frm, text=heading, bg=C_CARD, fg=C_TEXT,
                 font=(F, 15, "bold")).pack(anchor="w")
        tk.Label(frm, text=hint, bg=C_CARD, fg=C_MUTED, font=(F, 12),
                 justify="left", wraplength=420).pack(anchor="w", pady=(6, 10))
        var = tk.StringVar(value=initial)
        entry = ttk.Entry(frm, textvariable=var, width=42)
        entry.pack(fill="x")
        err = tk.Label(frm, text="", bg=C_CARD, fg=C_RED, font=(F, 11),
                       justify="left", wraplength=420, anchor="w")
        err.pack(anchor="w", pady=(5, 0))

        def submit(_event=None):
            message = on_submit(var.get())
            if message:
                err.config(text=message)
                entry.focus_set()
                return "break"
            close_modal(d, root)
            return "break"

        bf = tk.Frame(frm, bg=C_CARD)
        bf.pack(fill="x", pady=(12, 0))
        RButton(bf, text=ok_text, style="Accent.TButton",
                command=submit).pack(side="right")
        RButton(bf, text="Отмена", command=lambda: close_modal(d, root)).pack(
            side="right", padx=(0, 8))
        entry.bind("<Return>", submit)
        d.bind("<Return>", submit)
        OpForm._center(d)
        apply_dark_window_style(d, appwindow=False)
        d.grab_set()
        d.focus_force()
        entry.focus_set()
        try:
            entry.selection_range(0, "end")
        except tk.TclError:
            pass

    def _confirm_dialog(self, title, heading, text, ok_text, on_ok):
        root = self.app.root
        d, body = make_modal_window(root, title, lambda: close_modal(d, root),
                                    topmost=True)
        d.resizable(False, False)
        outer, frm = card(body, 20)
        outer.pack(fill="both", expand=True)
        tk.Label(frm, text=heading, bg=C_CARD, fg=C_TEXT,
                 font=(F, 15, "bold")).pack(anchor="w")
        tk.Label(frm, text=text, bg=C_CARD, fg=C_MUTED, font=(F, 12),
                 justify="left", wraplength=440).pack(anchor="w", pady=(8, 14))

        def confirm(_event=None):
            close_modal(d, root)
            on_ok()
            return "break"

        bf = tk.Frame(frm, bg=C_CARD)
        bf.pack(fill="x")
        RButton(bf, text=ok_text, kind="danger_solid",
                command=confirm).pack(side="right")
        RButton(bf, text="Отмена", command=lambda: close_modal(d, root)).pack(
            side="right", padx=(0, 8))
        d.bind("<Return>", confirm)
        OpForm._center(d)
        apply_dark_window_style(d, appwindow=False)
        d.grab_set()
        d.focus_force()

    def _new_profile(self):
        def submit(raw):
            name = clean_profile_name(raw)
            if not name:
                return "Введи название профиля (например, имя персонажа или сервер)."
            if name in list_profiles():
                return "Профиль с таким названием уже есть."
            self.app.new_profile(name)
            self._refresh_profiles(name)
            return None
        self._profile_dialog("Новый профиль", "Новый профиль",
                             "Название (персонаж или сервер):", "",
                             "Создать", submit)

    def _rename_profile(self):
        old = self.profile_var.get() or self.app.profile_name
        if old not in list_profiles():
            self._refresh_profiles()
            return

        def submit(raw):
            new = clean_profile_name(raw)
            if not new:
                return "Введи новое название профиля."
            if new == old:
                return "Это то же самое название."
            if new in list_profiles():
                return "Профиль с таким названием уже есть."
            if not self.app.rename_profile(old, new):
                return "Не удалось переименовать профиль. Попробуй ещё раз."
            self._refresh_profiles(new)
            return None

        self._profile_dialog("Переименовать профиль", "Переименовать профиль",
                             f"Новое название для профиля «{old}»:", old,
                             "Сохранить", submit)

    def _delete_profile(self):
        name = self.profile_var.get() or self.app.profile_name
        if len(list_profiles()) <= 1:
            self._profile_notice(
                "Удалить нельзя",
                f"Профиль «{name}» — последний. Последний профиль удалить "
                "нельзя: иначе программе некуда будет сохранять историю.")
            return

        def remove():
            if not self.app.delete_profile(name):
                self._profile_notice("Не удалось",
                                     "Не удалось удалить профиль.")
                return
            self._refresh_profiles(self.app.profile_name)

        self._confirm_dialog(
            "Удалить профиль", "Удалить профиль?",
            f"Профиль «{name}» и вся его история операций будут удалены "
            "без возможности восстановления.",
            "Удалить", remove)

    # --- главная ---
    def _build_home(self):
        page = tk.Frame(self.pages_host, bg=C_BG)
        self.pages["home"] = page
        scroll = ScrollFrame(page)
        scroll.pack(fill="both", expand=True, padx=(24, 10), pady=(6, 0))
        self.home_scroll = scroll
        body = tk.Frame(scroll.inner, bg=C_BG)
        body.pack(fill="both", expand=True, padx=(0, 14), pady=(0, 24))
        for col in range(4):
            body.columnconfigure(col, weight=1, uniform="home")
        kpi_cards = []

        def kpi(col, title, fg=C_DIM):
            outer, inner = card(body, 16)
            kpi_cards.append(outer)
            tk.Label(inner, text=title, bg=C_CARD, fg=fg,
                     font=(F, 10, "bold")).pack(anchor="w")
            value = tk.Label(inner, text="—", bg=C_CARD, fg=C_TEXT,
                             font=(F, 19, "bold"), anchor="w")
            value.pack(anchor="w", pady=(6, 0))
            sub = tk.Label(inner, text="", bg=C_CARD, fg=C_DIM,
                           font=(F, 10), anchor="w")
            sub.pack(anchor="w", pady=(2, 0))
            return value, sub

        self.kpi_cash, self.kpi_cash_sub = kpi(0, "НАЛИЧНЫЕ")
        self.kpi_bank, self.kpi_bank_sub = kpi(1, "БАНК")
        self.kpi_total, self.kpi_total_sub = kpi(2, "ОБЩИЙ КАПИТАЛ", C_ACCENT)
        self.kpi_today, self.kpi_today_sub = kpi(3, "ИТОГ ЗА ДЕНЬ", C_ACCENT)

        actions = tk.Frame(body, bg=C_BG)
        RButton(actions, text="+ Доход", style="Accent.TButton",
                command=lambda: self._quick_op("in")).pack(side="left")
        RButton(actions, text="− Расход", style="Danger.TButton",
                command=lambda: self._quick_op("out")).pack(side="left", padx=(8, 0))
        RButton(actions, text="↔ Перевод / Банкомат", style="Ghost.TButton",
                command=self._open_transfer).pack(side="left", padx=(8, 0))
        RButton(actions, text="Поправить баланс", style="Ghost.TButton",
                command=self._edit_balances).pack(side="right")
        self.home_hint = tk.Label(actions, text="Ctrl+Alt+M — быстрая запись в игре",
                                  bg=C_BG, fg=C_DIM, font=(F, 10))
        self.home_hint.pack(side="right", padx=(0, 12))

        # --- финансовая цель: копим балансом на товар/авто или свою сумму ---
        goal, gi = card(body, 18)
        self.goal_card = goal
        ghead = tk.Frame(gi, bg=C_CARD)
        ghead.pack(fill="x")
        tk.Label(ghead, text="ФИНАНСОВАЯ ЦЕЛЬ", bg=C_CARD, fg=C_ACCENT,
                 font=(F, 11, "bold")).pack(side="left")
        RButton(ghead, text="Изменить цель", style="Ghost.TButton", small=True,
                command=self._edit_goal).pack(side="right")
        self.goal_title = tk.Label(gi, text="Цель не выбрана", bg=C_CARD,
                                   fg=C_TEXT, font=(F, 15, "bold"),
                                   anchor="w", justify="left", wraplength=330)
        self.goal_title.pack(anchor="w", fill="x", pady=(6, 2))
        self.goal_bar = tk.Canvas(gi, height=16, bg=C_CARD, highlightthickness=0)
        self.goal_bar.pack(fill="x", pady=(4, 5))
        self.goal_bar.bind("<Configure>", lambda _e: self._draw_goal_bar())
        self.goal_detail = tk.Label(gi, text="", bg=C_CARD, fg=C_MUTED,
                                    font=(F, 11), anchor="w", justify="left",
                                    wraplength=330)
        self.goal_detail.pack(anchor="w", fill="x")
        self._goal_pct = 0.0
        self._goal_reached = False

        # --- онлайновая сводка рядом с целью ---
        online_card, oi = card(body, 18)
        self.online_card = online_card
        tk.Label(oi, text="ОНЛАЙН", bg=C_CARD, fg=C_ACCENT,
                 font=(F, 11, "bold")).pack(anchor="w")
        self.home_online_today = tk.Label(oi, text="Сегодня: —", bg=C_CARD,
                                          fg=C_TEXT, font=(F, 14, "bold"),
                                          anchor="w")
        self.home_online_today.pack(anchor="w", pady=(10, 0))
        self.home_online_hour = tk.Label(oi, text="За час: —", bg=C_CARD,
                                         fg=C_MUTED, font=(F, 11), anchor="w")
        self.home_online_hour.pack(anchor="w", pady=(8, 0))
        self.home_online_month = tk.Label(oi, text="За месяц: —", bg=C_CARD,
                                          fg=C_MUTED, font=(F, 11), anchor="w")
        self.home_online_month.pack(anchor="w", pady=(4, 0))

        # --- последние 8 операций ---
        recent, ri = card(body, 18)
        self.recent_card = recent
        tk.Label(ri, text="ПОСЛЕДНИЕ ОПЕРАЦИИ", bg=C_CARD, fg=C_ACCENT,
                 font=(F, 11, "bold")).pack(anchor="w")
        self.recent_box = tk.Frame(ri, bg=C_CARD)
        self.recent_box.pack(fill="both", expand=True, pady=(8, 0))

        # подсказка для первого запуска — прячется, когда появились данные
        guide, gi = card(body, 18)
        self.guide_card = guide
        tk.Label(gi, text="С ЧЕГО НАЧАТЬ", bg=C_CARD, fg=C_ACCENT,
                 font=(F, 11, "bold")).pack(anchor="w", pady=(0, 8))
        steps = (("1", "Деньги пришли или ушли — запиши сумму: кнопка на этой "
                       "странице или Ctrl+Alt+M прямо в игре."),
                 ("2", "Укажи, что это было: товар, количество, категорию. "
                       "Пустые поля заполнять не обязательно."),
                 ("3", "История, лимиты и средний доход в час считаются по твоим "
                       "записям и времени в игре."))
        for number, text in steps:
            line = tk.Frame(gi, bg=C_CARD)
            line.pack(fill="x", pady=3)
            tk.Label(line, text=number, bg=C_ACCENT, fg=C_ON_ACCENT,
                     font=(F, 11, "bold"), width=2).pack(side="left", anchor="n")
            tk.Label(line, text=text, bg=C_CARD, fg=C_TEXT, font=(F, 12),
                     justify="left", anchor="w", wraplength=560).pack(
                side="left", padx=(10, 0), fill="x")
        gb = tk.Frame(gi, bg=C_CARD)
        gb.pack(anchor="w", pady=(10, 0))
        RButton(gb, text="Как это работает", style="Ghost.TButton",
                   command=lambda: self.show_page("help")).pack(side="left")
        RButton(gb, text="Записать вручную", style="Ghost.TButton",
                   command=self._focus_entry).pack(side="left", padx=(8, 0))

        manual, mi = card(body, 18)
        tk.Label(mi, text="ЗАПИСАТЬ ОПЕРАЦИЮ ВРУЧНУЮ", bg=C_CARD, fg=C_DIM,
                 font=(F, 11, "bold")).pack(anchor="w")
        tk.Label(mi, text="Сумма — это сколько пришло или ушло. Остальное можно "
                          "не заполнять.", bg=C_CARD, fg=C_DIM, font=(F, 11),
                 justify="left", anchor="w").pack(anchor="w", pady=(2, 0))
        self.entry = OpEntry(mi, self.app)
        self.entry.pack(fill="x", pady=(10, 10))
        mb = tk.Frame(mi, bg=C_CARD)
        mb.pack(fill="x")
        RButton(mb, text="Записать операцию", style="Accent.TButton",
                   command=self.entry.save).pack(side="left")
        tk.Label(mb, text="Подсказка: нажми Ctrl+Alt+M, чтобы быстро "
                          "вызвать окно записи поверх игры",
                 bg=C_CARD, fg=C_DIM, font=(F, 11)).pack(side="left", padx=(14, 0))

        # Адаптивная сетка: на узком окне 4 KPI складываются 2×2, цель и
        # «онлайн + последние операции» встают в два ряда вместо четырёх колонок.
        self._home_compact = None
        self._home_lite = None

        def layout_home(_event=None):
            width = body.winfo_width()
            if width <= 1:
                return
            compact = width < 900
            lite = bool(getattr(self, "_lite", False))
            goal_w = width if compact else (width - 12) // 2
            wrap = max(220, goal_w - 40)
            for lbl in (self.goal_title, self.goal_detail):
                if int(lbl.cget("wraplength") or 0) != wrap:
                    lbl.configure(wraplength=wrap)
            show_hint = width >= 840
            if show_hint and not self.home_hint.winfo_manager():
                self.home_hint.pack(side="right", padx=(0, 12))
            elif not show_hint and self.home_hint.winfo_manager():
                self.home_hint.pack_forget()
            if compact == self._home_compact and lite == self._home_lite:
                return
            self._home_compact = compact
            self._home_lite = lite
            for i, outer in enumerate(kpi_cards):
                if compact:
                    row, col = divmod(i, 2)
                    outer.grid_configure(
                        row=row, column=col * 2, columnspan=2, sticky="nsew",
                        padx=(0, 6) if col == 0 else (6, 0), pady=(0, 6))
                else:
                    outer.grid_configure(
                        row=0, column=i, columnspan=1, sticky="nsew",
                        padx=(0 if i == 0 else 6, 0 if i == 3 else 6), pady=0)
            if lite:
                for hidden in (goal, online_card, recent, guide):
                    hidden.grid_remove()
                actions.grid(row=1, column=0, columnspan=4, sticky="ew",
                             pady=(12, 14))
                manual.grid(row=2, column=0, columnspan=4, sticky="nsew")
            elif compact:
                actions.grid(row=2, column=0, columnspan=4, sticky="ew",
                             pady=(6, 14))
                goal.grid(row=3, column=0, columnspan=4, sticky="nsew",
                          padx=0, pady=(0, 14))
                online_card.grid(row=4, column=0, columnspan=2, sticky="nsew",
                                 padx=(0, 6), pady=(0, 14))
                recent.grid(row=4, column=2, columnspan=2, sticky="nsew",
                            padx=(6, 0), pady=(0, 14))
                guide.grid(row=5, column=0, columnspan=4, sticky="nsew",
                           pady=(0, 14))
                manual.grid(row=6, column=0, columnspan=4, sticky="nsew")
            else:
                actions.grid(row=1, column=0, columnspan=4, sticky="ew",
                             pady=(12, 14))
                goal.grid(row=2, column=0, columnspan=2, sticky="nsew",
                          padx=(0, 6), pady=(0, 14))
                online_card.grid(row=2, column=2, sticky="nsew", padx=6,
                                 pady=(0, 14))
                recent.grid(row=2, column=3, sticky="nsew", padx=(6, 0),
                            pady=(0, 14))
                guide.grid(row=3, column=0, columnspan=4, sticky="nsew",
                           pady=(0, 14))
                manual.grid(row=4, column=0, columnspan=4, sticky="nsew")

        self._layout_home = layout_home
        body.bind("<Configure>", layout_home, add="+")

    def _focus_entry(self):
        self.home_scroll.canvas.yview_moveto(1.0)
        self.app.root.update_idletasks()
        self.entry.amount.focus_set()

    def _quick_op(self, kind):
        self.entry.kind.set(kind)
        self.entry.sync_cats()
        self._focus_entry()

    def _open_transfer(self):
        root = self.app.root
        d, dbody = make_modal_window(root, "Перевод / Банкомат",
                                     lambda: close_modal(d, root), topmost=True)
        d.resizable(False, False)
        outer, frm = card(dbody, 20)
        outer.pack(fill="both", expand=True)
        ttk.Label(frm, text="Перевод между своими счетами",
                  style="Card.TLabel", font=(F, 15, "bold")).pack(anchor="w")
        ttk.Label(frm, text="Наличные ↔ Банк (банкомат). Перевод нейтрален: "
                            "доходы и расходы не меняются.",
                  style="CardDim.TLabel").pack(anchor="w", pady=(2, 12))
        ttk.Label(frm, text="Сумма, $", style="CardMuted.TLabel").pack(anchor="w")
        amount_var = tk.StringVar()
        ttk.Entry(frm, textvariable=amount_var, width=20).pack(
            anchor="w", pady=(4, 10))
        ttk.Label(frm, text="Откуда", style="CardMuted.TLabel").pack(anchor="w")
        from_var = tk.StringVar(value="cash")
        Segmented(frm, (("cash", "Наличные"), ("bank", "Банк")), from_var,
                  bg=C_CARD).pack(anchor="w", pady=(4, 10))
        ttk.Label(frm, text="Куда", style="CardMuted.TLabel").pack(anchor="w")
        to_var = tk.StringVar(value="bank")
        Segmented(frm, (("cash", "Наличные"), ("bank", "Банк")), to_var,
                  bg=C_CARD).pack(anchor="w", pady=(4, 0))

        def save():
            raw = "".join(c for c in amount_var.get() if c.isdigit())
            amount = int(raw or 0)
            if amount <= 0:
                messagebox.showerror(APP, "Впиши сумму перевода.", parent=d)
                return
            if from_var.get() == to_var.get():
                messagebox.showerror(APP, "Выбери разные счета для перевода.",
                                     parent=d)
                return
            self.app.kassa.add_transfer(amount, from_var.get(), to_var.get())
            self.app.after_change()
            close_modal(d, root)
            self.app.toast(f"Перевод {fmt(amount)} $ выполнен", C_GREEN)

        bf = tk.Frame(frm, bg=C_CARD)
        bf.pack(fill="x", pady=(16, 0))
        RButton(bf, text="Перевести", style="Accent.TButton",
                command=save).pack(side="right")
        RButton(bf, text="Отмена",
                command=lambda: close_modal(d, root)).pack(side="right", padx=(0, 8))
        OpForm._center(d)
        apply_dark_window_style(d, appwindow=False)
        d.bind("<Return>", lambda _e: save())
        d.grab_set()
        d.focus_force()

    def _update_side_card(self):
        if not hasattr(self, "side_server_var"):
            return
        if hasattr(self, "profile_var"):
            try:
                self.profile_var.set(self.app.profile_name or "Профиль")
            except Exception:
                pass
        server = config_get("default_server_id", "RU1")
        try:
            self.side_server_var.set(MARKET_SERVER_LABEL.get(server, server))
        except Exception:
            pass

    def _update_online_summary(self):
        if not hasattr(self, "home_online_today"):
            return
        k, app = self.app.kassa, self.app
        today = date.today()
        try:
            _, secs = k.online_day(today)
            month_secs = k.online_seconds_between(
                today.replace(day=1), today + timedelta(days=1))
        except Exception:
            secs = month_secs = 0.0
        active_hour = float(getattr(app, "_active_hour_secs", 0.0) or 0.0)
        hour_min = min(60, int(round(active_hour / 60.0)))
        self.home_online_today.config(text=f"Сегодня: {fmt_duration(secs)}")
        self.home_online_hour.config(text=f"За час: {hour_min} / 60 мин")
        self.home_online_month.config(text=f"За месяц: {fmt_duration(month_secs)}")

    def _edit_balances(self):
        root = self.app.root
        d, dbody = make_modal_window(root, "Балансы",
                                     lambda: close_modal(d, root), topmost=True)
        d.resizable(False, False)
        outer, frm = card(dbody, 20)
        outer.pack(fill="both", expand=True)
        ttk.Label(frm, text="Сколько денег сейчас", style="Card.TLabel",
                  font=(F, 15, "bold")).pack(anchor="w", pady=(0, 4))
        ttk.Label(frm, text="Введи суммы вручную — они будут использоваться как "
                           "текущий баланс.",
                  style="CardDim.TLabel").pack(anchor="w", pady=(0, 12))
        fields = {}
        for key, label in (("cash", "Наличные"), ("bank", "Банк")):
            line = tk.Frame(frm, bg=C_CARD)
            line.pack(fill="x", pady=4)
            ttk.Label(line, text=label, style="CardMuted.TLabel",
                      width=12).pack(side="left")
            var = tk.StringVar(value=str(self.app.kassa.balance(key)))
            ttk.Entry(line, textvariable=var, width=18).pack(side="left")
            fields[key] = var

        def save():
            for key, var in fields.items():
                raw = "".join(c for c in var.get() if c.isdigit())
                self.app.kassa.set_balance(key, int(raw or 0))
            self.app.after_change()
            close_modal(d, root)
            self.app.toast("Балансы обновлены", C_GREEN)

        bf = tk.Frame(frm, bg=C_CARD)
        bf.pack(fill="x", pady=(14, 0))
        RButton(bf, text="Сохранить", style="Accent.TButton",
                   command=save).pack(side="right")
        RButton(bf, text="Отмена",
                command=lambda: close_modal(d, root)).pack(side="right",
                                                           padx=(0, 8))
        OpForm._center(d)
        apply_dark_window_style(d, appwindow=False)
        d.grab_set()
        d.focus_force()

    def _draw_goal_bar(self):
        try:
            c = self.goal_bar
            if not c.winfo_exists():
                return
            c.delete("all")
            w, h = max(c.winfo_width(), 40), max(c.winfo_height(), 14)
            radius = (h - 6) / 2
            round_rect(c, 1, 3, w - 1, h - 3, radius, fill=C_CARD2,
                       outline=C_CARD2)
            pct = max(0.0, min(1.0, getattr(self, "_goal_pct", 0.0)))
            if pct > 0:
                fill_w = max((h - 6), (w - 2) * pct)
                round_rect(c, 1, 3, min(w - 1, 1 + fill_w), h - 3, radius,
                           fill=C_GREEN if getattr(self, "_goal_reached", False)
                           else C_ACCENT, outline="")
        except tk.TclError:
            pass

    def _update_goal(self):
        if not hasattr(self, "goal_title"):
            return
        k = self.app.kassa
        title = (k.get_setting("goal_title", "") or "").strip()
        try:
            amount = max(0, int(float(str(k.get_setting("goal_amount", "0") or "0")
                                     .replace(",", "."))))
        except (TypeError, ValueError):
            amount = 0
        total = k.balance("cash") + k.balance("bank")
        if not title or amount <= 0:
            self.goal_title.config(text="Цель не выбрана")
            self.goal_detail.config(
                text="Нажми «Изменить цель»: можно выбрать товар или авто из "
                     "маркетплейса — цель посчитается от его средней цены.")
            self._goal_pct, self._goal_reached = 0.0, False
        else:
            pct = total / amount
            reached = total >= amount
            self._goal_pct = max(0.0, min(1.0, pct))
            self._goal_reached = reached
            self.goal_title.config(text=title)
            if reached:
                detail = (f"Накоплено {fmt(total)} $ из {fmt(amount)} $ — "
                          "цель достигнута!")
            else:
                detail = (f"Накоплено {fmt(total)} $ из {fmt(amount)} $ · "
                          f"{pct * 100:.0f}% · осталось {fmt(amount - total)} $")
            self.goal_detail.config(text=detail)
        self._draw_goal_bar()

    def _update_last_op(self):
        if getattr(self, "_lite", False):
            return
        box = getattr(self, "recent_box", None)
        if box is None:
            return
        try:
            if not box.winfo_exists():
                return
        except tk.TclError:
            return
        try:
            rows = self.app.kassa.ops(limit=8)
        except Exception:
            rows = []
        sig = (id(self.app.kassa), tuple(
            (r["id"], r["kind"], r["amount"], r["category"], r["item"],
             r["ts"]) for r in rows))
        if sig == getattr(self, "_last_op_sig", None) and box.winfo_children():
            return
        self._last_op_sig = sig
        for child in box.winfo_children():
            child.destroy()
        if not rows:
            tk.Label(box, text="Пока нет операций.\nЗапиши первую в форме ниже.",
                     bg=C_CARD, fg=C_MUTED, font=(F, 11), justify="left",
                     anchor="w", wraplength=200).pack(anchor="w", pady=(4, 0))
            return
        for row in rows:
            line = tk.Frame(box, bg=C_CARD)
            line.pack(fill="x", pady=2)
            kind = row["kind"]
            sign = "+" if kind == "in" else "−"
            color = C_GREEN if kind == "in" else C_RED
            tk.Label(line, text=f"{sign}{fmt(row['amount'])} $", bg=C_CARD,
                     fg=color, font=(F, 11, "bold")).pack(side="left")
            cat = row["category"] or ""
            item = row["item"] or ""
            label = cat or item or ("Доход" if kind == "in" else "Расход")
            if item and cat and wiki_image_key(item) != wiki_image_key(cat):
                label = f"{cat} · {item}"
            raw_ts = row["ts"] or ""
            when = f"{raw_ts[8:10]}.{raw_ts[5:7]}" if len(raw_ts) >= 10 else ""
            if when:
                tk.Label(line, text=when, bg=C_CARD, fg=C_DIM,
                         font=(F, 9)).pack(side="right", padx=(6, 0))
            tk.Label(line, text=label, bg=C_CARD, fg=C_MUTED, font=(F, 10),
                     anchor="e").pack(side="right")

    def _edit_goal(self):
        k = self.app.kassa
        root = self.app.root
        d, dbody = make_modal_window(root, "Финансовая цель",
                                     lambda: close_modal(d, root))
        d.resizable(False, False)
        outer, frm = card(dbody, 20)
        outer.pack(fill="both", expand=True)
        ttk.Label(frm, text="Финансовая цель", style="Card.TLabel",
                  font=(F, 15, "bold")).pack(anchor="w")
        ttk.Label(frm, text="Накопления считаются от общего баланса: "
                            "наличные + банк.", style="CardDim.TLabel").pack(
            anchor="w", pady=(2, 12))
        title_var = tk.StringVar(value=k.get_setting("goal_title", "") or "")
        amount_var = tk.StringVar(value=str(k.get_setting("goal_amount", "") or ""))
        line = tk.Frame(frm, bg=C_CARD)
        line.pack(fill="x", pady=4)
        ttk.Label(line, text="Название", style="CardMuted.TLabel",
                  width=18).pack(side="left")
        ttk.Entry(line, textvariable=title_var, width=36).pack(side="left")
        line = tk.Frame(frm, bg=C_CARD)
        line.pack(fill="x", pady=4)
        ttk.Label(line, text="Сумма цели, $", style="CardMuted.TLabel",
                  width=18).pack(side="left")
        ttk.Entry(line, textvariable=amount_var, width=18).pack(side="left")

        server = config_get("default_server_id", "RU1")
        if server not in MARKET_SERVER_LABEL:
            server = "RU1"
        try:
            market_rows = k.db.execute(
                "SELECT item_name, category, avg_price FROM market_prices "
                "WHERE server_id=? AND avg_price>0 ORDER BY avg_price DESC LIMIT 500",
                (server,)).fetchall()
        except sqlite3.Error:
            market_rows = []
        options = ["— выбрать товар из маркетплейса —"]
        lookup = {}
        for row in market_rows:
            label = (f"{row['item_name']} · "
                     f"{MARKET_CATEGORY_LABEL.get(row['category'], row['category'])}"
                     f" · {fmt(row['avg_price'])} $")
            if label not in lookup:
                options.append(label)
                lookup[label] = (row["item_name"], int(row["avg_price"]))
        ttk.Label(frm, text=f"Привязать к товару/авто с "
                            f"{MARKET_SERVER_LABEL.get(server, server)}",
                  style="CardMuted.TLabel").pack(anchor="w", pady=(12, 3))
        pick_var = tk.StringVar(value=options[0])
        pick = ttk.Combobox(frm, textvariable=pick_var, values=options,
                            state="readonly", width=60)
        pick.pack(anchor="w", fill="x")
        if len(options) == 1:
            pick.configure(state="disabled")

        def on_pick(_event=None):
            chosen = lookup.get(pick_var.get())
            if chosen:
                title_var.set(chosen[0])
                amount_var.set(str(chosen[1]))

        pick.bind("<<ComboboxSelected>>", on_pick)

        def save():
            title = title_var.get().strip()
            digits = "".join(ch for ch in amount_var.get() if ch.isdigit())
            amount = int(digits) if digits else 0
            if not title or amount <= 0:
                messagebox.showinfo(APP, "Укажи название цели и сумму больше нуля.",
                                    parent=d)
                return
            k.set_setting("goal_title", title)
            k.set_setting("goal_amount", str(amount))
            close_modal(d, root)
            self._update_goal()
            self.app.toast("Финансовая цель сохранена", C_GREEN)

        def clear():
            k.set_setting("goal_title", "")
            k.set_setting("goal_amount", "0")
            close_modal(d, root)
            self._update_goal()

        bf = tk.Frame(frm, bg=C_CARD)
        bf.pack(fill="x", pady=(16, 0))
        RButton(bf, text="Сохранить", style="Accent.TButton",
                command=save).pack(side="right")
        RButton(bf, text="Отмена",
                command=lambda: close_modal(d, root)).pack(side="right",
                                                           padx=(0, 8))
        if (k.get_setting("goal_title", "") or "").strip():
            RButton(bf, text="Убрать цель", style="Ghost.TButton",
                    command=clear).pack(side="left")
        OpForm._center(d)
        apply_dark_window_style(d, appwindow=False)
        try:
            d.transient(self.app.root)
        except tk.TclError:
            pass
        d.bind("<Return>", lambda _e: save())
        d.bind("<Escape>", lambda _e: close_modal(d, root))
        d.grab_set()
        d.focus_force()

    # --- имущество (активы) ---
    def _build_assets(self):
        page = tk.Frame(self.pages_host, bg=C_BG)
        self.pages["assets"] = page
        scroll = ScrollFrame(page)
        scroll.pack(fill="both", expand=True, padx=(24, 10), pady=(6, 0))
        body = tk.Frame(scroll.inner, bg=C_BG)
        body.pack(fill="both", expand=True, padx=(0, 14), pady=(12, 24))
        body.columnconfigure(0, weight=1)

        head, hi = card(body, 18)
        head.pack(fill="x", pady=(0, 14))
        tk.Label(hi, text="ИМУЩЕСТВО", bg=C_CARD, fg=C_ACCENT,
                 font=(F, 11, "bold")).pack(anchor="w")
        tk.Label(hi, text="Транспорт, недвижимость, бизнесы и всё, что можно "
                          "продать. Сумма активов прибавляется к общему "
                          "капиталу на главной.",
                 bg=C_CARD, fg=C_DIM, font=(F, 10), anchor="w",
                 justify="left").pack(anchor="w", pady=(2, 8))
        self.assets_total_lbl = tk.Label(hi, text="0 $", bg=C_CARD, fg=C_TEXT,
                                         font=(F, 22, "bold"), anchor="w")
        self.assets_total_lbl.pack(anchor="w")
        tk.Label(hi, text="Стоимость всего имущества", bg=C_CARD, fg=C_DIM,
                 font=(F, 10), anchor="w").pack(anchor="w", pady=(2, 10))
        RButton(hi, text="+ Добавить имущество", style="Accent.TButton",
                command=lambda: self._asset_dialog()).pack(anchor="w")

        list_card, li = card(body, 18)
        list_card.pack(fill="both", expand=True)
        tk.Label(li, text="СПИСОК ИМУЩЕСТВА", bg=C_CARD, fg=C_ACCENT,
                 font=(F, 11, "bold")).pack(anchor="w")
        self.assets_box = tk.Frame(li, bg=C_CARD)
        self.assets_box.pack(fill="both", expand=True, pady=(8, 0))
        self._refresh_assets()

    def _refresh_assets(self):
        box = getattr(self, "assets_box", None)
        if box is None:
            return
        try:
            if not box.winfo_exists():
                return
        except tk.TclError:
            return
        k = self.app.kassa
        rows = k.assets()
        self.assets_total_lbl.config(text=f"{fmt(k.assets_total())} $")
        for child in box.winfo_children():
            child.destroy()
        if not rows:
            tk.Label(box, text="Пока ничего не добавлено.\nДобавь машину, дом "
                               "или бизнес — и общий капитал станет честнее.",
                     bg=C_CARD, fg=C_MUTED, font=(F, 11), justify="left",
                     anchor="w").pack(anchor="w", pady=(4, 0))
            return
        for a in rows:
            line = tk.Frame(box, bg=C_CARD)
            line.pack(fill="x", pady=3)
            tk.Label(line, text=ASSET_KIND_LABEL.get(a["kind"], "Другое"),
                     bg=C_CARD2, fg=C_ACCENT, font=(F, 9, "bold"),
                     padx=8, pady=2).pack(side="left")
            info = tk.Frame(line, bg=C_CARD)
            info.pack(side="left", fill="x", expand=True, padx=(10, 0))
            tk.Label(info, text=a["name"], bg=C_CARD, fg=C_TEXT,
                     font=(F, 12, "bold"), anchor="w").pack(anchor="w")
            note = (a["note"] or "").strip()
            if note:
                tk.Label(info, text=note, bg=C_CARD, fg=C_DIM, font=(F, 10),
                         anchor="w").pack(anchor="w")
            RButton(line, text="✕", style="Ghost.TButton", small=True,
                    command=lambda i=a["id"]: self._delete_asset(i)).pack(
                side="right")
            RButton(line, text="Изменить", style="Ghost.TButton", small=True,
                    command=lambda row=a: self._asset_dialog(row)).pack(
                side="right", padx=(0, 6))
            tk.Label(line, text=f"{fmt(a['value'])} $", bg=C_CARD, fg=C_TEXT,
                     font=(F, 13, "bold")).pack(side="right", padx=(0, 12))

    def _delete_asset(self, asset_id):
        if not messagebox.askyesno(APP, "Удалить это имущество из списка?",
                                   parent=self.app.root):
            return
        self.app.kassa.delete_asset(asset_id)
        self.app.after_change()
        self.app.toast("Имущество удалено", C_AMBER)

    def _asset_dialog(self, asset=None):
        k = self.app.kassa
        root = self.app.root
        editing = asset is not None
        d, dbody = make_modal_window(root, "Имущество",
                                     lambda: close_modal(d, root))
        d.resizable(False, False)
        outer, frm = card(dbody, 20)
        outer.pack(fill="both", expand=True)
        ttk.Label(frm, text="Изменить имущество" if editing else "Добавить имущество",
                  style="Card.TLabel", font=(F, 15, "bold")).pack(anchor="w")
        ttk.Label(frm, text="Стоимость прибавляется к общему капиталу на главной.",
                  style="CardDim.TLabel").pack(anchor="w", pady=(2, 12))
        kind_var = tk.StringVar(value=asset["kind"] if editing else "vehicle")
        if kind_var.get() not in ASSET_KIND_LABEL:
            kind_var.set("other")
        ttk.Label(frm, text="Тип", style="CardMuted.TLabel").pack(anchor="w")
        Segmented(frm, ASSET_KINDS, kind_var, bg=C_CARD).pack(anchor="w",
                                                              pady=(4, 10))
        name_var = tk.StringVar(value=asset["name"] if editing else "")
        value_var = tk.StringVar(
            value=str(asset["value"]) if editing else "")
        note_var = tk.StringVar(value=(asset["note"] or "") if editing else "")
        for caption, var, width in (("Название", name_var, 34),
                                    ("Стоимость, $", value_var, 16),
                                    ("Заметка", note_var, 34)):
            line = tk.Frame(frm, bg=C_CARD)
            line.pack(fill="x", pady=4)
            ttk.Label(line, text=caption, style="CardMuted.TLabel",
                      width=16).pack(side="left")
            ttk.Entry(line, textvariable=var, width=width).pack(side="left")

        def save():
            name = name_var.get().strip()
            digits = "".join(ch for ch in value_var.get() if ch.isdigit())
            value = int(digits) if digits else 0
            if not name or value <= 0:
                messagebox.showinfo(APP,
                                    "Укажи название и стоимость больше нуля.",
                                    parent=d)
                return
            if editing:
                k.update_asset(asset["id"], kind_var.get(), name, value,
                               note_var.get())
            else:
                k.add_asset(kind_var.get(), name, value, note_var.get())
            close_modal(d, root)
            self.app.after_change()
            self.app.toast("Имущество сохранено", C_GREEN)

        bf = tk.Frame(frm, bg=C_CARD)
        bf.pack(fill="x", pady=(16, 0))
        RButton(bf, text="Сохранить", style="Accent.TButton",
                command=save).pack(side="right")
        RButton(bf, text="Отмена",
                command=lambda: close_modal(d, root)).pack(side="right",
                                                           padx=(0, 8))
        OpForm._center(d)
        apply_dark_window_style(d, appwindow=False)
        try:
            d.transient(self.app.root)
        except tk.TclError:
            pass
        d.bind("<Return>", lambda _e: save())
        d.bind("<Escape>", lambda _e: close_modal(d, root))
        d.grab_set()
        d.focus_force()

    def notify_recurring(self):
        """Напоминание о регулярных платежах: один тост в день на каждый срок."""
        k = self.app.kassa
        try:
            items = json.loads(k.get_setting("helper_recurring", "[]") or "[]")
        except (ValueError, TypeError):
            items = []
        if not isinstance(items, list):
            return
        today = date.today().isoformat()
        try:
            seen = json.loads(
                k.get_setting("helper_recurring_seen", "{}") or "{}")
        except (ValueError, TypeError):
            seen = {}
        if not isinstance(seen, dict) or seen.get("date") != today:
            seen = {"date": today, "ids": []}
        due = [it for it in items if isinstance(it, dict)
               and it.get("next_date") and str(it["next_date"]) <= today]
        fresh = [it for it in due if str(it.get("id")) not in seen["ids"]]
        if fresh:
            first = fresh[0]
            amount = fmt(int(first.get("amount") or 0))
            word = "пришло" if first.get("kind") == "in" else "пора оплатить"
            more = f" и ещё {len(fresh) - 1}" if len(fresh) > 1 else ""
            self.app.toast(
                f"Регулярный платёж: {word} «{first.get('name', '')}» {amount} ${more}",
                C_AMBER)
            seen["ids"] = list(seen.get("ids") or []) + [
                str(it.get("id")) for it in fresh]
            k.set_setting("helper_recurring_seen",
                          json.dumps(seen, ensure_ascii=False))
        cb = getattr(self, "helper_refresh_recurring", None)
        if callable(cb):
            try:
                cb()
            except Exception:
                pass

    # --- калькулятор и таймеры (helper_tools) ---
    def _build_calc(self):
        page = tk.Frame(self.pages_host, bg=C_BG)
        self.pages["calc"] = page
        import helper_tools
        helper_tools.build_calculator(self, page, sys.modules[__name__])

    def _build_tools(self):
        page = tk.Frame(self.pages_host, bg=C_BG)
        self.pages["tools"] = page
        import helper_tools
        helper_tools.build_timers(self, page, sys.modules[__name__])

    def _build_guide(self):
        page = tk.Frame(self.pages_host, bg=C_BG)
        self.pages["guide"] = page
        import wiki_helper
        wiki_helper.build_guide(self, page, sys.modules[__name__])

    def _build_fletcher(self):
        page = tk.Frame(self.pages_host, bg=C_BG)
        self.pages["fletcher"] = page
        import fletcher_helper
        fletcher_helper.build_fletcher(self, page, sys.modules[__name__])

    def _build_bp(self):
        page = tk.Frame(self.pages_host, bg=C_BG)
        self.pages["bp"] = page
        import bp_helper
        bp_helper.build_bp(self, page, sys.modules[__name__])

    # --- история ---
    def _build_logs(self):
        page = tk.Frame(self.pages_host, bg=C_BG)
        self.pages["logs"] = page
        body = tk.Frame(page, bg=C_BG)
        body.pack(fill="both", expand=True, padx=24, pady=(6, 18))

        bar = tk.Frame(body, bg=C_BG)
        bar.pack(fill="x", pady=(0, 10))
        bar_left = tk.Frame(bar, bg=C_BG)
        bar_left.pack(side="left")
        self.range_var = tk.StringVar(value=RANGES[0])
        Segmented(bar_left, [(r, r) for r in RANGES], self.range_var,
                  command=self.refresh, bg=C_BG).pack(side="left")
        bar_right = tk.Frame(bar, bg=C_BG)
        bar_right.pack(side="left", padx=(20, 0))
        ttk.Label(bar_right, text="Поиск", style="Muted.TLabel").pack(side="left")
        self.search_var = tk.StringVar()
        search = ttk.Entry(bar_right, textvariable=self.search_var, width=24)
        search.pack(side="left", padx=(8, 0))
        search.bind("<Return>", lambda e: self.refresh())
        ttk.Label(bar_right, text="по предмету или категории",
                  style="Muted.TLabel").pack(side="left", padx=(8, 0))
        _stack_on_narrow(bar, [
            (bar_left, dict(side="left"), dict(side="top", anchor="w")),
            (bar_right, dict(side="left", padx=(20, 0)),
             dict(side="top", anchor="w", pady=(8, 0))),
        ], 740)

        filters = tk.Frame(body, bg=C_BG)
        filters.pack(fill="x", pady=(0, 10))
        fk = tk.Frame(filters, bg=C_BG)
        fk.pack(side="left")
        history_all_cats = "Все категории"
        self.history_kind_var = tk.StringVar(value="all")
        Segmented(fk, [("all", "Все"), ("in", "Доходы"), ("out", "Расходы")],
                  self.history_kind_var, command=self._load_logs, bg=C_BG).pack(
            side="left")
        fa = tk.Frame(filters, bg=C_BG)
        fa.pack(side="left", padx=(14, 0))
        ttk.Label(fa, text="Счёт", style="Muted.TLabel").pack(side="left")
        self.history_account_var = tk.StringVar(value="all")
        Segmented(fa, [("all", "Все"), ("cash", "Наличные"),
                       ("bank", "Банк")], self.history_account_var,
                  command=self._load_logs, bg=C_BG).pack(side="left", padx=(6, 0))
        fc = tk.Frame(filters, bg=C_BG)
        fc.pack(side="left", padx=(14, 0))
        ttk.Label(fc, text="Категория", style="Muted.TLabel").pack(side="left")
        self.history_cat_var = tk.StringVar(value=history_all_cats)
        self.history_all_cats = history_all_cats
        self.history_cat_cb = Select(fc, self.history_cat_var,
                                     [history_all_cats], command=self._load_logs,
                                     width=168, height=30, bg=C_BG)
        self.history_cat_cb.pack(side="left", padx=(6, 0))
        _stack_on_narrow(filters, [
            (fk, dict(side="left"), dict(side="top", anchor="w")),
            (fa, dict(side="left", padx=(14, 0)),
             dict(side="top", anchor="w", pady=(6, 0))),
            (fc, dict(side="left", padx=(14, 0)),
             dict(side="top", anchor="w", pady=(6, 0))),
        ], 740)
        self._history_job = None
        self._history_token = 0
        self._history_rows = []

        actions = tk.Frame(body, bg=C_BG)
        actions.pack(fill="x", pady=(0, 10))
        # Компактные кнопки в один ряд: все 8 подписей помещаются целиком.
        self._logs_action_btns = []

        def log_btn(text, style, command, lite_ok=True, padx=(0, 6)):
            btn = RButton(actions, text=text, style=style, small=True,
                          command=command)
            btn.pack(side="right", padx=padx)
            self._logs_action_btns.append((btn, lite_ok, padx))
            return btn

        log_btn("+ Добавить", "Accent.TButton", self.app.open_op, padx=0)
        log_btn("Удалить", "Danger.TButton", self._delete_selected)
        self.select_all_btn = log_btn("Выбрать все", "Ghost.TButton",
                                      self._toggle_select_all, lite_ok=False)
        log_btn("Изменить", "TButton", self._edit_selected)
        log_btn("Экспорт в Excel", "Ghost.TButton", self._export,
                lite_ok=False)
        log_btn("Экспорт CSV", "Ghost.TButton", self._export_history_csv,
                lite_ok=False)

        table_card, ti = card(body, 2)
        table_card.pack(fill="both", expand=True)
        cols = ("time", "kind", "amount", "account", "category", "item",
                "market", "source")
        self.tree = ttk.Treeview(ti, columns=cols, show="headings",
                                 selectmode="extended")
        for col, head, width, anchor in (
                ("time", "Когда", 125, "w"), ("kind", "Тип", 65, "w"),
                ("amount", "Сумма", 105, "e"), ("account", "Счёт", 60, "w"),
                ("category", "Категория", 110, "w"),
                ("item", "Что / предмет", 185, "w"),
                ("market", "К средней", 135, "w"), ("source", "", 55, "w")):
            self.tree.heading(col, text=head)
            self.tree.column(col, width=width, anchor=anchor)
        scroll = ttk.Scrollbar(ti, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="left", fill="y")
        self.tree.tag_configure("in", foreground=C_GREEN)
        self.tree.tag_configure("out", foreground=C_RED)
        self.tree.tag_configure("good", foreground=C_GREEN)
        self.tree.tag_configure("bad", foreground=C_RED)
        self.tree.tag_configure("hover", background=C_HOVER)
        self.tree.bind("<Double-1>", lambda e: self._edit_selected())
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._update_select_btn())
        self.tree.bind("<Motion>", self._logs_tree_hover)
        self.tree.bind("<Leave>", self._logs_tree_leave)
        self._logs_hover_iid = None

        self.logs_empty = tk.Label(ti, text="", bg=C_CARD, fg=C_MUTED,
                                   font=(F, 13), justify="center", cursor="hand2")
        self.logs_empty.place(relx=0.5, rely=0.45, anchor="center")
        self.logs_empty.bind("<Button-1>", lambda e: self.app.open_op())

        footer = tk.Frame(body, bg=C_BG)
        footer.pack(fill="x", pady=(8, 0))
        self.logs_footer = tk.Label(footer, text="", anchor="w", bg=C_BG,
                                    fg=C_MUTED, font=(F, 11))
        self.logs_footer.pack(side="left")
        self.logs_sum_out = tk.Label(footer, text="", bg=C_BG, fg=C_RED,
                                     font=(F, 11, "bold"))
        self.logs_sum_out.pack(side="right")
        self.logs_sum_in = tk.Label(footer, text="", bg=C_BG, fg=C_GREEN,
                                    font=(F, 11, "bold"))
        self.logs_sum_in.pack(side="right", padx=(0, 16))

    def _since(self):
        r = self.range_var.get()
        if r == "Сегодня":
            return today_start()
        if r == "7 дней":
            return (datetime.now() - timedelta(days=6)).strftime("%Y-%m-%d 00:00:00")
        return None

    def _history_cancel_render(self):
        if getattr(self, "_history_job", None) is not None:
            try:
                self.app.root.after_cancel(self._history_job)
            except Exception:
                pass
            self._history_job = None

    def _load_logs(self):
        """История: SQLite-чтение в фоне, вставка в таблицу кусками по 90 строк."""
        if "logs" not in getattr(self, "_built_tabs", set()):
            return
        if not hasattr(self, "tree") or not self.tree.winfo_exists():
            return
        self._logs_dirty = False
        self._history_cancel_render()
        self._history_token = getattr(self, "_history_token", 0) + 1
        token = self._history_token
        query = self.search_var.get().strip()
        kind = self.history_kind_var.get()
        if kind not in ("in", "out"):
            kind = None
        account = self.history_account_var.get()
        if account not in ("cash", "bank"):
            account = None
        category = self.history_cat_var.get()
        if category == getattr(self, "history_all_cats", "Все категории"):
            category = None
        since = self._since()
        server = config_get("default_server_id", "RU1")
        if server not in MARKET_SERVER_LABEL:
            server = "RU1"
        self.tree.heading("market",
                          text=f"К средней {MARKET_SERVER_LABEL.get(server, server)}")
        self.logs_footer.config(text="Загрузка истории…")
        threading.Thread(
            target=self._history_worker,
            args=(token, since, query, kind, account, category, server),
            daemon=True).start()

    def _history_worker(self, token, since, query, kind, account, category, server):
        try:
            data = self.app.kassa.ops_page(since, query, kind, account, category,
                                           server)
            data["query"] = query
            data["filtered"] = bool(kind or account or category)
            self.ui_q.put(("history", token, data))
        except Exception as exc:
            self.ui_q.put(("history", token, {"error": str(exc), "rows": []}))

    def _history_show_empty(self, query, filtered):
        if query:
            text = "Ничего не найдено.\nПопробуй другое слово или период."
        elif filtered:
            text = "По фильтрам ничего нет.\nПопробуй изменить условия."
        else:
            text = ("Пока нет операций.\n\nНажми «+ Добавить» сверху или "
                    "запиши операцию на главной.")
        self.logs_empty.config(text=text)
        self.logs_empty.place(relx=0.5, rely=0.45, anchor="center")

    def _handle_history(self, token, data):
        if token != getattr(self, "_history_token", None):
            return
        if not hasattr(self, "tree") or not self.tree.winfo_exists():
            return
        self._history_cancel_render()
        self.tree.delete(*self.tree.get_children())
        self._logs_hover_iid = None
        if data.get("error"):
            self.logs_footer.config(text=f"Не удалось прочитать историю: {data['error']}")
            return
        rows = data.get("rows") or []
        self._history_rows = rows
        self._history_rendered = 0
        self._history_inc = int(data.get("inc") or 0)
        self._history_exp = int(data.get("exp") or 0)
        categories = data.get("categories") or []
        all_label = getattr(self, "history_all_cats", "Все категории")
        values = [all_label] + categories
        current = self.history_cat_var.get()
        if current not in values:
            self.history_cat_var.set(all_label)
        if hasattr(self, "history_cat_cb"):
            self.history_cat_cb.set_values(values)
        if not rows:
            self._history_show_empty(data.get("query", ""), data.get("filtered"))
            self.logs_sum_in.config(text="Пришло  +0 $")
            self.logs_sum_out.config(text="Ушло  −0 $")
            self.logs_footer.config(
                text="Операций: 0   ·   Ctrl+клик — выбрать несколько   ·   "
                     "двойной клик — изменить")
            self._update_select_btn()
            return
        self.logs_empty.place_forget()
        self._history_job = self.app.root.after(10, self._history_render_chunk)

    def _history_render_chunk(self):
        self._history_job = None
        if not hasattr(self, "tree") or not self.tree.winfo_exists():
            return
        token = getattr(self, "_history_token", 0)
        rows = getattr(self, "_history_rows", [])
        start = getattr(self, "_history_rendered", 0)
        end = min(len(rows), start + HISTORY_CHUNK)
        tree = self.tree
        for index in range(start, end):
            item = rows[index]
            r = item["row"]
            kind = r["kind"]
            if item.get("good") is True:
                tags = ("good",)
            elif item.get("good") is False:
                tags = ("bad",)
            else:
                tags = (kind,)
            tree.insert("", "end", iid=str(r["id"]), tags=tags, values=(
                (r["ts"] or "")[:16], "Доход" if kind == "in" else "Расход",
                ("+" if kind == "in" else "−") + fmt(r["amount"]),
                "Нал" if r["account"] == "cash" else "Банк",
                r["category"] or "", r["item"] or "",
                item.get("comparison", "—"),
                {"auto": "авто", "import": "импорт"}.get(r["source"], "")))
        self._history_rendered = end
        if token != getattr(self, "_history_token", None):
            return
        if end < len(rows):
            self._history_job = self.app.root.after(20, self._history_render_chunk)
            return
        gc.collect()
        self.logs_footer.config(
            text=f"Операций: {len(rows)}   ·   Ctrl+клик — выбрать несколько   ·   "
                 "двойной клик — изменить")
        self._update_select_btn()
        self.logs_sum_in.config(text=f"Пришло  +{fmt(getattr(self, '_history_inc', 0))} $")
        self.logs_sum_out.config(
            text=f"Ушло  {fmt_signed_money(-getattr(self, '_history_exp', 0))}")

    def _logs_tree_hover(self, event):
        try:
            iid = self.tree.identify_row(event.y)
        except tk.TclError:
            return
        old = getattr(self, "_logs_hover_iid", None)
        if iid == old:
            return
        if old:
            try:
                tags = tuple(t for t in self.tree.item(old, "tags") if t != "hover")
                self.tree.item(old, tags=tags)
            except tk.TclError:
                pass
        self._logs_hover_iid = iid
        if iid:
            try:
                tags = tuple(self.tree.item(iid, "tags"))
                if "hover" not in tags:
                    self.tree.item(iid, tags=tags + ("hover",))
            except tk.TclError:
                pass

    def _logs_tree_leave(self, _event=None):
        old = getattr(self, "_logs_hover_iid", None)
        if not old:
            return
        self._logs_hover_iid = None
        try:
            tags = tuple(t for t in self.tree.item(old, "tags") if t != "hover")
            self.tree.item(old, tags=tags)
        except tk.TclError:
            pass

    def _update_select_btn(self):
        try:
            children = self.tree.get_children()
            selected = self.tree.selection()
            self.select_all_btn.config(
                text="Снять выбор"
                if children and len(selected) == len(children) else "Выбрать все")
        except (tk.TclError, AttributeError):
            pass

    def _toggle_select_all(self):
        children = self.tree.get_children()
        if not children:
            return
        if len(self.tree.selection()) == len(children):
            self.tree.selection_set(())
        else:
            self.tree.selection_set(children)
        self._update_select_btn()

    def _selected_id(self):
        selection = self.tree.selection()
        if len(selection) != 1:
            messagebox.showinfo(APP, "Выбери одну операцию в списке.",
                                parent=self.pages["logs"])
            return None
        return int(selection[0])

    def _edit_selected(self):
        op_id = self._selected_id()
        if op_id is None:
            return
        row = self.app.kassa.db.execute("SELECT * FROM ops WHERE id=?",
                                        (op_id,)).fetchone()
        if row:
            EditForm(self.app, row)

    def _delete_selected(self):
        ids = [int(i) for i in self.tree.selection()]
        if not ids:
            messagebox.showinfo(APP, "Выбери операции в списке.",
                                parent=self.pages["logs"])
            return
        sources = [self.app.kassa.db.execute(
            "SELECT source FROM ops WHERE id=?", (i,)).fetchone() for i in ids]
        imported_only = all(r and r["source"] == "import" for r in sources)
        note = ("Баланс не изменится — это импортированные покупки."
                if imported_only else "Деньги вернутся на счета.")
        if not messagebox.askyesno(
                APP, f"Удалить выбранные операции: {len(ids)}?\n" + note,
                parent=self.pages["logs"]):
            return
        for op_id in ids:
            self.app.kassa.delete_op(op_id)
        self.app.after_change()

    def _export(self):
        path = self.app.kassa.export_csv()
        self.app.toast(f"Таблица сохранена: {path.name}", C_GREEN)

    def _export_history_csv(self):
        """Сохранить текущую отфильтрованную историю в UTF-8 CSV (;)."""
        rows = getattr(self, "_history_rows", [])
        if not rows:
            messagebox.showinfo(APP, "В истории нет операций для экспорта.",
                                parent=self.pages["logs"])
            return
        path = asksaveasfilename(
            parent=self.pages["logs"], title="Экспорт истории в CSV",
            defaultextension=".csv",
            initialfile=f"history_{datetime.now():%Y%m%d_%H%M%S}.csv",
            filetypes=[("CSV (разделитель ;)", "*.csv"), ("Все файлы", "*.*")])
        if not path:
            return
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as f:
                wr = csv.writer(f, delimiter=";")
                wr.writerow(["Дата", "Тип", "Сумма", "Счёт", "Категория",
                             "Что / предмет", "К средней", "Источник"])
                for item in rows:
                    r = item["row"]
                    wr.writerow([
                        (r.get("ts") or "")[:19],
                        "Доход" if r.get("kind") == "in" else "Расход",
                        r.get("amount", 0),
                        "Наличные" if r.get("account") == "cash" else "Банк",
                        r.get("category") or "", r.get("item") or "",
                        item.get("comparison") or "—",
                        {"auto": "авто", "import": "импорт",
                         "lot": "покупка"}.get(r.get("source"), "вручную")])
        except OSError as exc:
            messagebox.showerror(APP, f"Не удалось сохранить CSV: {exc}",
                                 parent=self.pages["logs"])
            return
        self.app.toast(f"История сохранена: {Path(path).name}", C_GREEN)

    # --- статистика ---
    def _build_stats(self):
        page = tk.Frame(self.pages_host, bg=C_BG)
        self.pages["stats"] = page
        body = tk.Frame(page, bg=C_BG)
        body.pack(fill="both", expand=True, padx=24, pady=(6, 18))

        bar = tk.Frame(body, bg=C_BG)
        bar.pack(fill="x", pady=(0, 10))
        bar_left = tk.Frame(bar, bg=C_BG)
        bar_left.pack(side="left")
        self.stats_period_var = tk.StringVar(value="week")
        Segmented(bar_left, STAT_PERIODS, self.stats_period_var,
                  command=self.refresh, bg=C_BG).pack(side="left")
        tk.Label(bar_left, text="Доходы и расходы за период", bg=C_BG, fg=C_DIM,
                 font=(F, 11)).pack(side="left", padx=(12, 0))
        self.stats_rate_lbl = tk.Label(bar, text="", bg=C_BG, fg=C_GREEN,
                                       font=(F, 12, "bold"))
        self.stats_rate_lbl.pack(side="right")
        _stack_on_narrow(bar, [
            (bar_left, dict(side="left"), dict(side="top", anchor="w")),
            (self.stats_rate_lbl, dict(side="right"),
             dict(side="top", anchor="w", pady=(6, 0))),
        ], 760)

        chart_card, ci = card(body)
        chart_card.pack(fill="both", expand=True, pady=(0, 14))
        head = tk.Frame(ci, bg=C_CARD)
        head.pack(fill="x", pady=(0, 6))
        self.chart_title = tk.Label(head, text="ДОХОД И РАСХОД · 7 ДНЕЙ",
                                    bg=C_CARD, fg=C_DIM, font=(F, 11, "bold"))
        self.chart_title.pack(side="left")
        self.chart_totals = tk.Label(head, text="", bg=C_CARD, fg=C_MUTED,
                                     font=(F, 11))
        self.chart_totals.pack(side="right")
        self.chart = tk.Canvas(ci, bg=C_CARD, height=222, highlightthickness=0)
        self.chart.pack(fill="both", expand=True)
        self.chart.bind("<Configure>", lambda e: self._draw_chart())
        self.chart.bind("<Motion>", self._chart_hover)
        self.chart.bind("<Leave>", self._chart_leave)
        self._chart_meta = None

        row = tk.Frame(body, bg=C_BG)
        row.pack(fill="x")
        row.columnconfigure(0, weight=1)
        row.columnconfigure(1, weight=1)

        inc_card, ii = card(row)
        inc_card.grid(row=0, column=0, sticky="nsew", padx=(0, 7))
        tk.Label(ii, text="ОТКУДА ПРИХОДИТ", bg=C_CARD, fg=C_GREEN,
                 font=(F, 11, "bold")).pack(anchor="w", pady=(0, 8))
        self.cat_inc = CatBars(ii, C_GREEN)
        self.cat_inc.pack(fill="both", expand=True)

        exp_card, ei = card(row)
        exp_card.grid(row=0, column=1, sticky="nsew", padx=(7, 0))
        tk.Label(ei, text="КУДА УХОДИТ", bg=C_CARD, fg=C_RED,
                 font=(F, 11, "bold")).pack(anchor="w", pady=(0, 8))
        self.cat_exp = CatBars(ei, C_RED)
        self.cat_exp.pack(fill="both", expand=True)

    def _stats_range(self):
        """(с какого момента, сколько дней, подпись) для выбранного периода."""
        period = self.stats_period_var.get()
        today = datetime.now().date()
        if period == "day":
            return today_start(), 1, "СЕГОДНЯ"
        if period == "month":
            return (today.replace(day=1).isoformat() + " 00:00:00", today.day,
                    "ЭТОТ МЕСЯЦ")
        return ((today - timedelta(days=6)).isoformat() + " 00:00:00", 7,
                "7 ДНЕЙ")

    def _load_stats_rate(self):
        """Средний доход в час: доход за период / время в игре (онлайн-трекер)."""
        if "stats" not in getattr(self, "_built_tabs", set()):
            return
        if not hasattr(self, "stats_rate_lbl"):
            return
        self._stats_token = getattr(self, "_stats_token", 0) + 1
        token = self._stats_token
        since, _days, _title = self._stats_range()
        try:
            start_day = date.fromisoformat(since[:10])
        except ValueError:
            start_day = date.today()
        end_day = date.today() + timedelta(days=1)
        threading.Thread(target=self._stats_rate_worker,
                         args=(token, since, start_day, end_day),
                         daemon=True).start()

    def _stats_rate_worker(self, token, since, start_day, end_day):
        try:
            data = self.app.kassa.stats_rate_data(since, start_day, end_day)
            self.ui_q.put(("stats_rate", token, data))
        except Exception as exc:
            self.ui_q.put(("stats_rate", token, {"error": str(exc)}))

    def _handle_stats_rate(self, token, data):
        if token != getattr(self, "_stats_token", None):
            return
        if not hasattr(self, "stats_rate_lbl") or not self.stats_rate_lbl.winfo_exists():
            return
        if data.get("error"):
            self.stats_rate_lbl.config(text="")
            return
        income = int(data.get("income") or 0)
        seconds = float(data.get("seconds") or 0)
        if seconds >= 60:
            rate = income / (seconds / 3600.0)
            text = (f"Средний доход: {fmt_money(int(round(rate)))}/час  ·  "
                    f"онлайн {fmt_duration(seconds)}")
        else:
            text = "Средний доход: — $/час  ·  онлайна за период ещё нет"
        self.stats_rate_lbl.config(text=text)

    def _draw_chart(self):
        if "stats" not in getattr(self, "_built_tabs", set()):
            return
        if not self.chart.winfo_exists():
            return
        c = self.chart
        c.delete("all")
        width, height = max(c.winfo_width(), 300), max(c.winfo_height(), 150)
        since, days, title = self._stats_range()
        self.chart_title.config(text=f"ДОХОД И РАСХОД · {title}")
        data = self.app.kassa.daily(days)
        peak = max([max(d["in"], d["out"]) for d in data] + [1])
        has_data = any(d["in"] or d["out"] for d in data)
        pad_l, pad_r, pad_b, pad_t = 14, 14, 30, 34
        plot_h = height - pad_b - pad_t
        plot_w = width - pad_l - pad_r
        step = plot_w / max(len(data), 1)
        bar = min(step * 0.26, 22)
        gap = max(2.0, bar * 0.18)
        base_y = height - pad_b
        if has_data:
            total_in = sum(d["in"] for d in data)
            total_out = sum(d["out"] for d in data)
            self.chart_totals.config(
                text=f"Приход +{fmt(total_in)} $   ·   Расход "
                     f"{fmt_signed_money(-total_out)}   ·   Итог "
                     f"{fmt_signed_money(total_in - total_out)}")
        else:
            self.chart_totals.config(text="")
        self._chart_meta = {"data": data, "pad_l": pad_l, "step": step,
                            "plot_w": plot_w, "width": width, "height": height,
                            "base_y": base_y, "plot_h": plot_h, "pad_t": pad_t,
                            "pad_r": pad_r, "has_data": has_data}
        # 2x суперсэмплинг + LANCZOS: гладкие столбцы, даты и подписи.
        if self._draw_chart_pil(data, width, height, peak, has_data,
                                pad_l, pad_r, plot_h, step, bar, gap, base_y):
            return
        for frac in (0.25, 0.5, 0.75, 1.0):
            y = base_y - plot_h * frac
            c.create_line(pad_l, y, width - pad_r, y, fill=C_LINE)
        for i, day in enumerate(data):
            cx = pad_l + i * step + step / 2
            today = i == len(data) - 1
            for key, color, x0 in (("in", C_GREEN, cx - gap / 2 - bar),
                                   ("out", C_RED, cx + gap / 2)):
                bar_h = plot_h * day[key] / peak
                if bar_h >= 1:
                    round_rect(c, x0, base_y - bar_h, x0 + bar, base_y,
                               min(4, bar / 2, max(1.5, bar_h / 2)),
                               fill=color, outline=color)
            _canvas_text(c, cx, base_y + 13,
                         day["date"][8:10] + "." + day["date"][5:7],
                         C_TEXT if today else C_DIM, 7, today)
        if not has_data:
            _canvas_text(c, width / 2, height / 2 - 26,
                         "Здесь появятся графики, когда будут операции",
                         C_MUTED, 11)
            _canvas_text(c, width / 2, height / 2 - 2,
                         "Запиши первую на главной — и всё нарисуется само.",
                         C_DIM, 9)
        _canvas_text(c, pad_l, 14,
                     f"максимум {fmt(peak)}" if has_data else "максимум —",
                     C_DIM, 8, anchor="nw")
        leg_out = "● расход"
        leg_in = "● приход"
        out_w = _photo_width(leg_out, 8)
        _canvas_text(c, width - pad_r, 14, leg_out, C_RED, 8, anchor="ne")
        _canvas_text(c, width - pad_r - out_w - 12, 14, leg_in, C_GREEN, 8,
                     anchor="ne")

    def _draw_chart_pil(self, data, width, height, peak, has_data,
                        pad_l, pad_r, plot_h, step, bar, gap, base_y):
        """Диаграмма в 2x разрешении с уменьшением LANCZOS и шрифтом Inter."""
        _load_pil()
        if Image is None or ImageDraw is None or ImageTk is None:
            return False
        try:
            S = 2
            W, H = width * S, height * S
            img = Image.new("RGB", (W, H), _rgb(C_CARD))
            d = ImageDraw.Draw(img)

            def font(size, bold=False):
                return _ui_pil_font(_text_px(size) * S, bold)

            for frac in (0.25, 0.5, 0.75, 1.0):
                y = (base_y - plot_h * frac) * S
                d.line([(pad_l * S, y), ((width - pad_r) * S, y)],
                       fill=_rgb(C_LINE), width=S)
            for i, day in enumerate(data):
                cx = pad_l + i * step + step / 2
                today = i == len(data) - 1
                for key, color, x0 in (("in", C_GREEN, cx - gap / 2 - bar),
                                       ("out", C_RED, cx + gap / 2)):
                    bar_h = plot_h * day[key] / peak
                    if bar_h >= 1:
                        rad = min(4, bar / 2, max(1.5, bar_h / 2)) * S
                        d.rounded_rectangle(
                            (x0 * S, (base_y - bar_h) * S,
                             (x0 + bar) * S, base_y * S),
                            radius=rad, fill=_rgb(color), outline=_rgb(color))
                f = font(7, today)
                if f is not None:
                    d.text((cx * S, (base_y + 13) * S),
                           day["date"][8:10] + "." + day["date"][5:7],
                           font=f, fill=_rgb(C_TEXT if today else C_DIM),
                           anchor="mm")
            if not has_data:
                f1, f2 = font(11), font(9)
                if f1 is not None:
                    d.text((width * S / 2, (height / 2 - 26) * S),
                           "Здесь появятся графики, когда будут операции",
                           font=f1, fill=_rgb(C_MUTED), anchor="mm")
                if f2 is not None:
                    d.text((width * S / 2, (height / 2 - 2) * S),
                           "Запиши первую на главной — и всё нарисуется само.",
                           font=f2, fill=_rgb(C_DIM), anchor="mm")
            fmax = font(8)
            if fmax is not None:
                d.text((pad_l * S, 14 * S),
                       f"максимум {fmt(peak)}" if has_data else "максимум —",
                       font=fmax, fill=_rgb(C_DIM), anchor="la")
            fleg = font(8)
            if fleg is not None:
                leg_out, leg_in = "● расход", "● приход"
                out_w = d.textlength(leg_out, font=fleg)
                d.text(((width - pad_r) * S, 14 * S), leg_out, font=fleg,
                       fill=_rgb(C_RED), anchor="ra")
                d.text(((width - pad_r) * S - out_w - 12 * S, 14 * S),
                       leg_in, font=fleg, fill=_rgb(C_GREEN), anchor="ra")
            photo = ImageTk.PhotoImage(img.resize((width, height), _lanczos()))
            self._chart_photo = photo
            self.chart.create_image(0, 0, anchor="nw", image=photo,
                                    tags="chart")
            return True
        except Exception:
            return False

    def _chart_leave(self, _event=None):
        try:
            self.chart.delete("hover")
        except (tk.TclError, AttributeError):
            pass

    def _chart_hover(self, event):
        meta = self._chart_meta
        if not meta or not meta.get("has_data"):
            return
        c = self.chart
        try:
            if not c.winfo_exists():
                return
            c.delete("hover")
        except tk.TclError:
            return
        pad_l, step, plot_w = meta["pad_l"], meta["step"], meta["plot_w"]
        if not (pad_l <= event.x <= pad_l + plot_w):
            return
        if not (4 <= event.y <= meta["height"]):
            return
        data = meta["data"]
        index = max(0, min(len(data) - 1, int((event.x - pad_l) // step)))
        day = data[index]
        tip_w, tip_h = 192, 64
        tx = pad_l + index * step + step / 2 - tip_w / 2
        tx = max(pad_l, min(meta["width"] - meta["pad_r"] - tip_w, tx))
        ty = meta["pad_t"] - 4
        round_rect(c, tx, ty, tx + tip_w, ty + tip_h, 10, fill=C_CARD,
                   outline=C_LINE, tags="hover")
        title = ("Сегодня · " if index == len(data) - 1 else "") + \
            f"{day['date'][8:10]}.{day['date'][5:7]}.{day['date'][:4]}"
        _canvas_text(c, tx + 13, ty + 16, title, C_TEXT, 9, True,
                     anchor="w", tags="hover")
        _canvas_text(c, tx + 13, ty + 36, f"Приход  +{fmt(day['in'])} $",
                     C_GREEN, 8, True, anchor="w", tags="hover")
        _canvas_text(c, tx + 13, ty + 51,
                     f"Расход  {fmt_signed_money(-day['out'])}",
                     C_RED, 8, True, anchor="w", tags="hover")

    # --- онлайн ---
    def _build_online(self):
        page = tk.Frame(self.pages_host, bg=C_BG)
        self.pages["online"] = page
        outer = ScrollFrame(page)
        outer.pack(fill="both", expand=True, padx=(24, 10), pady=(6, 0))
        body = tk.Frame(outer.inner, bg=C_BG)
        body.pack(fill="both", expand=True, padx=(0, 14), pady=(0, 24))

        today = date.today()
        self.online_year, self.online_month = today.year, today.month
        self.online_day = today
        self._online_cal_rows = []
        self._online_cal_geom = None
        self.online_day_spans = []
        self._online_hover_hour = None
        self._online_hour_geom = None
        self._online_sig = None

        tc, ti = card(body, 20)
        tc.pack(fill="x", pady=(0, 14))
        tk.Label(ti, text="ОНЛАЙН СЕГОДНЯ", bg=C_CARD, fg=C_DIM,
                 font=(F, 11, "bold")).pack(anchor="w")
        line = tk.Frame(ti, bg=C_CARD)
        line.pack(fill="x", pady=(4, 0))
        self.online_today_val = tk.Label(line, text="0 мин", bg=C_CARD, fg=C_GREEN,
                                         font=(F, 26, "bold"))
        self.online_today_val.pack(side="left")
        self.online_live = tk.Label(line, text="", bg=C_CARD, fg=C_MUTED,
                                    font=(F, 11))
        self.online_live.pack(side="right")
        self.online_today_sub = tk.Label(ti, text="", bg=C_CARD, fg=C_MUTED,
                                         font=(F, 11), justify="left", anchor="w")
        self.online_today_sub.pack(anchor="w", pady=(2, 0))
        arow = tk.Frame(ti, bg=C_CARD)
        arow.pack(fill="x", pady=(8, 0))
        self.online_active_today_lbl = tk.Label(
            arow, text="Онлайн за сегодня: 0 мин", bg=C_CARD, fg=C_TEXT,
            font=(F, 12, "bold"))
        self.online_active_today_lbl.pack(side="left")
        self.online_active_hour_lbl = tk.Label(
            arow, text="Онлайн за час: 0 / 60 мин", bg=C_CARD, fg=C_TEXT,
            font=(F, 12, "bold"))
        self.online_active_hour_lbl.pack(side="right")

        yc, yi = card(body, 20)
        yc.pack(fill="x", pady=(0, 14))
        head = tk.Frame(yi, bg=C_CARD)
        head.pack(fill="x")
        tk.Label(head, text="ОНЛАЙН ЗА ГОД", bg=C_CARD, fg=C_DIM,
                 font=(F, 11, "bold")).pack(side="left")
        nav = tk.Frame(head, bg=C_CARD)
        nav.pack(side="right")
        RButton(nav, text="‹", style="Ghost.TButton", small=True,
                   command=lambda: self._online_shift_year(-1)).pack(side="left")
        self.online_year_lbl = tk.Label(nav, text=str(self.online_year),
                                        bg=C_CARD, fg=C_TEXT,
                                        font=(F, 13, "bold"), width=6)
        self.online_year_lbl.pack(side="left", padx=4)
        RButton(nav, text="›", style="Ghost.TButton", small=True,
                   command=lambda: self._online_shift_year(1)).pack(side="left")
        self.online_month_var = tk.StringVar(
            value=MONTHS_SHORT[self.online_month - 1])
        Segmented(yi, [(MONTHS_SHORT[i], MONTHS_SHORT[i]) for i in range(12)],
                  self.online_month_var, command=self._online_month_changed,
                  bg=C_CARD).pack(anchor="w", pady=(10, 4))
        cal_head = tk.Frame(yi, bg=C_CARD)
        cal_head.pack(fill="x", pady=(0, 2))
        tk.Label(cal_head, text="ВСЕГО ЗА МЕСЯЦ", bg=C_CARD, fg=C_DIM,
                 font=(F, 10, "bold")).pack(side="left")
        self.online_month_total = tk.Label(cal_head, text="0 мин", bg=C_CARD,
                                           fg=C_GREEN, font=(F, 12, "bold"))
        self.online_month_total.pack(side="right")
        self.online_cal = tk.Canvas(yi, bg=C_CARD, height=282,
                                    highlightthickness=0, cursor="hand2")
        self.online_cal.pack(fill="x")
        self.online_cal.bind("<Configure>",
                             lambda _e: self._draw_online_calendar())
        self.online_cal.bind("<Button-1>", self._online_cal_click)

        dc, di = card(body, 20)
        dc.pack(fill="x")
        dhead = tk.Frame(di, bg=C_CARD)
        dhead.pack(fill="x")
        self.online_detail_title = tk.Label(dhead, text="", bg=C_CARD, fg=C_TEXT,
                                            font=(F, 14, "bold"))
        self.online_detail_title.pack(side="left")
        self.online_detail_total = tk.Label(dhead, text="", bg=C_CARD, fg=C_GREEN,
                                            font=(F, 12, "bold"))
        self.online_detail_total.pack(side="right")
        self.online_timeline = tk.Canvas(di, bg=C_CARD, height=240,
                                         highlightthickness=0)
        self.online_timeline.pack(fill="x", pady=(10, 2))
        self.online_timeline.bind(
            "<Configure>", lambda _e: self._draw_online_timeline())
        self.online_timeline.bind("<Motion>", self._online_timeline_motion)
        self.online_timeline.bind("<Leave>", self._online_timeline_leave)

    def _online_shift_year(self, delta):
        year = max(2000, min(2100, self.online_year + delta))
        if year == self.online_year:
            return
        self.online_year = year
        last = calendar.monthrange(year, self.online_month)[1]
        self.online_day = date(year, self.online_month,
                               min(self.online_day.day, last))
        self._online_hover_hour = None
        self.online_year_lbl.config(text=str(year))
        self._draw_online_calendar()
        self._refresh_online_day()

    def _online_month_changed(self):
        try:
            month = MONTHS_SHORT.index(self.online_month_var.get()) + 1
        except ValueError:
            return
        self.online_month = month
        last = calendar.monthrange(self.online_year, month)[1]
        self.online_day = date(self.online_year, month,
                               min(self.online_day.day, last))
        self._online_hover_hour = None
        self._draw_online_calendar()
        self._refresh_online_day()

    def _online_cal_click(self, event):
        geom = self._online_cal_geom
        if not geom:
            return
        rows, cell_w, cell_h, top = geom
        col = int(event.x // cell_w)
        row = int((event.y - top) // cell_h)
        if not (0 <= col < 7 and 0 <= row < len(rows)):
            return
        daynum = rows[row][col]
        if not daynum:
            return
        self.online_day = date(self.online_year, self.online_month, daynum)
        self._online_hover_hour = None
        self._draw_online_calendar()
        self._refresh_online_day()

    def _draw_online_calendar(self):
        try:
            if not self.online_cal.winfo_exists():
                return
        except (tk.TclError, AttributeError):
            return
        c = self.online_cal
        c.delete("all")
        width = max(c.winfo_width(), 420)
        year, month = self.online_year, self.online_month
        rows = calendar.Calendar(firstweekday=0).monthdayscalendar(year, month)
        self._online_cal_rows = rows
        start = date(year, month, 1)
        end = date(year + (month == 12), month % 12 + 1, 1)
        k = self.app.kassa
        db_rows = k.online_rows(start, end)
        totals = {}
        for week in rows:
            for daynum in week:
                if daynum:
                    d = date(year, month, daynum)
                    totals[d] = online_seconds(online_day_slices(db_rows, d))
        try:
            month_secs = sum(totals.values())
            self.online_month_total.config(
                text=fmt_duration(month_secs) if month_secs > 0 else "0 мин")
        except (tk.TclError, AttributeError):
            pass
        cell_w = (width - 6) / 7
        cell_h = 40
        top = 24
        self._online_cal_geom = (rows, cell_w, cell_h, top)
        for i, name in enumerate(WEEKDAYS):
            _canvas_text(c, i * cell_w + cell_w / 2 + 3, 10, name, C_DIM, 8, True)
        today = date.today()
        for r, week in enumerate(rows):
            for ci, daynum in enumerate(week):
                if not daynum:
                    continue
                d = date(year, month, daynum)
                secs = totals.get(d, 0)
                selected = d == self.online_day
                x0 = ci * cell_w + 3
                y0 = top + r * cell_h
                fill = C_HOVER if selected else (
                    _theme_mix(C_CARD, C_GREEN, 0.20) if secs > 0 else C_CARD2)
                outline = (C_ACCENT if selected else
                           _theme_mix(C_CARD, C_GREEN, 0.45) if secs > 0
                           else C_LINE)
                round_rect(c, x0, y0 + 1, x0 + cell_w - 5, y0 + cell_h - 4, 8,
                           fill=fill, outline=outline)
                _canvas_text(c, x0 + 10, y0 + 13, str(daynum),
                             (C_ACCENT if d == today else
                              C_TEXT if secs > 0 else C_MUTED), 9, True,
                             anchor="w")
                if secs > 0:
                    _canvas_text(c, x0 + cell_w - 13, y0 + 13,
                                 fmt_duration_short(secs), C_GREEN, 8, anchor="e")

    def _online_hour_parts(self, hour):
        segs = online_hour_slices(self.online_day_spans, self.online_day, hour)
        return sum((b - a).total_seconds() for a, b in segs), segs

    def _draw_online_timeline(self):
        try:
            if not self.online_timeline.winfo_exists():
                return
        except (tk.TclError, AttributeError):
            return
        c = self.online_timeline
        c.delete("all")
        width = max(c.winfo_width(), 420)
        spans = self.online_day_spans
        pad_l, pad_r, top, base, bar_h = 38, 12, 36, 164, 108
        cw = (width - pad_l - pad_r) / 24
        gap = max(2.0, min(5.0, cw * 0.22))
        # ночные часы чуть темнее — сразу видно, где день, а где ночь
        for hour in (0, 1, 2, 3, 4, 5, 22, 23):
            x0 = pad_l + hour * cw
            round_rect(c, x0 + 1, top - 4, x0 + cw - 1, base + 2, 6,
                       fill=C_HEAD, outline=C_HEAD)
        for frac, label in ((1.0, "60"), (0.5, "30"), (0.0, "0")):
            y = base - bar_h * frac
            c.create_line(pad_l, y, width - pad_r, y, fill=C_LINE,
                          dash=(2, 5))
            _canvas_text(c, pad_l - 8, y, label, C_DIM, 7)
        for hour in range(24):
            x0 = pad_l + hour * cw + gap / 2
            x1 = pad_l + (hour + 1) * cw - gap / 2
            r = max(2.0, min(5.0, (x1 - x0) / 2))
            round_rect(c, x0, base - bar_h, x1, base, r, fill=C_CARD2,
                       outline=C_LINE)
            secs, _segs = self._online_hour_parts(hour)
            frac = min(1.0, secs / 3600)
            if frac > 0:
                h = max(4.0, bar_h * frac)
                round_rect(c, x0, base - h, x1, base, r,
                           fill=_theme_mix(C_CARD, C_GREEN, 0.22), outline="")
                full = secs >= 3590
                round_rect(c, x0 + 1, base - h + 1, x1 - 1, base - 1,
                           max(1.5, r - 1),
                           fill=C_GREEN if full
                           else _theme_mix(C_GREEN, C_CARD, 0.35),
                           outline="")
                if h >= 12:
                    c.create_line(x0 + 3, base - h + 4, x1 - 3, base - h + 4,
                                  fill=_theme_mix(C_GREEN, "#FFFFFF", 0.45),
                                  width=1)
            label_every = 1 if cw >= 27 else 2
            if hour % label_every == 0:
                _canvas_text(c, pad_l + (hour + 0.5) * cw, base + 13,
                             f"{hour:02d}", C_MUTED if secs > 0 else C_DIM, 7)
        c.create_line(pad_l, base + 1, width - pad_r, base + 1, fill=C_CARD2)

        if spans:
            _canvas_text(c, pad_l, base + 34, f"СЕССИИ · {len(spans)}", C_DIM, 8,
                         bold=True, anchor="w")
            y = base + 44
            x = pad_l
            max_x = width - pad_r
            chip_h, row_h = 24, 30
            for a, b in spans:
                text = f"{a:%H:%M}–{b:%H:%M}  ·  {fmt_duration((b - a).total_seconds())}"
                tw, _th = _text_size(text, 9)
                bw = tw + 24
                if x + bw > max_x and x > pad_l:
                    x = pad_l
                    y += row_h
                round_rect(c, x, y, x + bw, y + chip_h, 9,
                           fill=_theme_mix(C_CARD, C_GREEN, 0.18),
                           outline=_theme_mix(C_CARD, C_GREEN, 0.40))
                _canvas_text(c, x + bw / 2, y + chip_h / 2, text,
                             _theme_mix(C_GREEN, C_TEXT, 0.35), 9)
                x += bw + 7
            content_h = y + chip_h + 8
        else:
            _canvas_text(c, width / 2, base + 52, "В этот день ты не заходил в игру",
                         C_DIM, 10)
            content_h = base + 78
        height = max(196, int(content_h))
        if int(float(c["height"])) != height:
            c.configure(height=height)
        self._online_hour_geom = (pad_l, cw, top, base, bar_h, width)
        if self._online_hover_hour is not None:
            self._paint_online_hover(self._online_hover_hour)

    def _paint_online_hover(self, hour):
        geom = self._online_hour_geom
        try:
            if not geom or not self.online_timeline.winfo_exists():
                return
        except (tk.TclError, AttributeError):
            return
        c = self.online_timeline
        c.delete("hover")
        pad_l, cw, top, base, bar_h, width = geom
        x0 = pad_l + hour * cw
        x1 = x0 + cw
        self._online_hover_hour = hour
        round_rect(c, x0 + 1, top - 5, x1 - 1, base + 3, 6, fill="",
                   outline=C_ACCENT, width=1, tags="hover")
        secs, segs = self._online_hour_parts(hour)
        if segs:
            first, last = segs[0][0], segs[-1][1]
            text = f"{first:%H:%M}–{last:%H:%M}  ·  {fmt_duration(secs)}"
        else:
            text = f"{hour:02d}:00–{hour + 1:02d}:00  ·  не в игре"
        photo = _text_photo(text, C_TEXT, 9, True)
        if photo is None:
            return
        tw, th = photo.width(), photo.height()
        tx = max(pad_l, min(x0 + cw / 2 - tw / 2, width - 12 - tw))
        ty = 2
        round_rect(c, tx - 8, ty - 2, tx + tw + 8, ty + th + 2, 8,
                   fill=C_CARD, outline=C_ACCENT, tags="hover")
        c.create_image(tx, ty, anchor="nw", image=photo, tags="hover")

    def _online_timeline_motion(self, event):
        geom = self._online_hour_geom
        if not geom:
            return
        pad_l, cw = geom[0], geom[1]
        hour = int((event.x - pad_l) // cw) if event.x >= pad_l else -1
        if not 0 <= hour < 24:
            hour = None
        if hour == self._online_hover_hour:
            return
        if hour is None:
            self._online_hover_hour = None
            self.online_timeline.delete("hover")
        else:
            self._paint_online_hover(hour)

    def _online_timeline_leave(self, _event):
        self._online_hover_hour = None
        try:
            self.online_timeline.delete("hover")
        except (tk.TclError, AttributeError):
            pass

    def _refresh_online_day(self):
        if not hasattr(self, "online_detail_title"):
            return
        day = self.online_day
        spans, secs = self.app.kassa.online_day(day)
        self.online_day_spans = spans
        title = f"{day:%d.%m.%Y} · {WEEKDAYS[day.weekday()]}"
        if day == date.today():
            title += " · сегодня"
        self.online_detail_title.config(text=title)
        total = f"Онлайн: {fmt_duration(secs)}" if secs else "Онлайна нет"
        if len(spans) > 1:
            total += f"  ·  сессий: {len(spans)}"
        self.online_detail_total.config(text=total, fg=C_GREEN if secs else C_DIM)
        self._draw_online_timeline()

    def _refresh_online(self):
        if "online" not in getattr(self, "_built_tabs", set()):
            return
        self._online_dirty = False
        if not hasattr(self, "online_today_val"):
            return
        today = date.today()
        spans, secs = self.app.kassa.online_day(today)
        self.online_today_val.config(text=fmt_duration(secs))
        active_today = float(getattr(self.app, "_active_today_secs", 0.0) or 0.0)
        active_hour = float(getattr(self.app, "_active_hour_secs", 0.0) or 0.0)
        hour_min = min(60, int(round(active_hour / 60.0)))
        if hasattr(self, "online_active_today_lbl"):
            self.online_active_today_lbl.config(
                text=f"Онлайн за сегодня: {fmt_duration(active_today)}")
        if hasattr(self, "online_active_hour_lbl"):
            self.online_active_hour_lbl.config(
                text=f"Онлайн за час: {hour_min} / 60 мин")
        live = self.app.in_game
        self.online_live.config(
            text="● сейчас в игре" if live else "не в игре",
            fg=C_GREEN if live else C_DIM)
        if spans:
            first, last = spans[0][0], spans[-1][1]
            if live:
                sub = (f"с {first:%H:%M} · идёт сейчас · в 00:00 счётчик "
                       "начнётся заново")
            else:
                sub = (f"с {first:%H:%M} до {last:%H:%M} · в 00:00 счётчик "
                       "начнётся заново")
        else:
            sub = "Сегодня ещё не был в игре. В 00:00 счётчик начнётся заново."
        self.online_today_sub.config(text=sub)
        if self.online_day == today:
            day_spans = spans
        else:
            day_spans, _ = self.app.kassa.online_day(self.online_day)

        def buckets(items):
            return tuple((a.strftime("%H:%M"), b.strftime("%H:%M"))
                         for a, b in items)

        sig = (today, self.online_day, self.online_year, self.online_month,
               buckets(spans), buckets(day_spans))
        if sig == self._online_sig:
            return
        self._online_sig = sig
        self._draw_online_calendar()
        self._refresh_online_day()

    # --- анализ цен маркетплейса ---
    def _build_market(self):
        _load_image_cache()
        page = tk.Frame(self.pages_host, bg=C_BG)
        self.pages["market"] = page

        self.market_busy = False
        self.market_abort = False
        self.market_q = queue.SimpleQueue()
        self.market_total = 0
        self.market_done = 0
        self.market_note = ""
        self.market_tick_job = None
        self.market_search_job = None
        self.market_render_job = None
        self.market_img_job = None
        self.market_progress_job = None
        self.market_progress_value = 0.0
        self.market_progress_target = 0.0
        self.market_token = 0
        self.market_compare_token = 0
        self.market_rows = []
        self.market_rendered = 0
        self.market_page_meta = {}
        self.market_purchases = {}
        self.market_wiki = {}
        self.market_compare_data = None
        self.market_preview = None
        self.market_selected_key = None
        self.market_detail = None
        self.market_detail_row = None
        self.market_detail_photo = None
        self.market_detail_goal_btn = None
        self.market_detail_compare_tree = None
        self.market_detail_summary = None
        self.market_detail_best_range = None
        self.market_detail_hide_var = None
        self.market_sort_col = "avg_price"
        self.market_sort_desc = True
        self.market_key_editing = False
        self.market_token_seq = 0
        self.market_img_q = queue.SimpleQueue()
        self.market_img_pending = 0
        self.market_images = None
        self._wiki_running = False
        self._wiki_retry_at = 0.0
        self._wiki_token = 0
        if ImageCache is not None:
            try:
                self.market_images = ImageCache(BASE / "cache" / "images")
            except Exception:
                self.market_images = None
        self.market_server_emblems = None
        if ServerEmblemCache is not None:
            try:
                self.market_server_emblems = ServerEmblemCache(
                    BASE / "cache" / "servers",
                    seed_path=resource_path(SERVERS_SEED_NAME))
            except Exception:
                self.market_server_emblems = None

        # Вкладка целиком прокручивается колесом, таблица — внутри себя.
        outer = ScrollFrame(page)
        outer.pack(fill="both", expand=True, padx=(24, 10), pady=(6, 0))
        body = tk.Frame(outer.inner, bg=C_BG)
        body.pack(fill="both", expand=True, padx=(0, 14), pady=(0, 20))
        self.market_scroll = outer
        self._parent_canvas = outer.canvas

        top, ti = card(body)
        top.pack(fill="x", pady=(0, 10))
        saved_key = (config_get("majestic_api_key", "") or "").strip()
        self.market_api_collapsed = bool(saved_key)

        # Свёрнутый вид карточки API — одна компактная строка.
        self.market_api_compact = tk.Frame(ti, bg=C_CARD)
        self.market_api_compact_lbl = tk.Label(
            self.market_api_compact, text="API-ключ: сохранён", bg=C_CARD,
            fg=C_GREEN, font=(F, 11, "bold"))
        self.market_api_compact_lbl.pack(side="left")
        RButton(self.market_api_compact, text="Настройки API ▼",
                style="Ghost.TButton", small=True,
                command=lambda: self._market_toggle_api(False)).pack(side="right")

        # Развёрнутый вид: описание API и настройка ключа.
        self.market_api_full = tk.Frame(ti, bg=C_CARD)
        head = tk.Frame(self.market_api_full, bg=C_CARD)
        head.pack(fill="x")
        tk.Label(head, text="АНАЛИЗ ЦЕН МАРКЕТПЛЕЙСА", bg=C_CARD, fg=C_TEXT,
                 font=(F, 13, "bold")).pack(side="left")
        RButton(head, text="Свернуть ▲", style="Ghost.TButton", small=True,
                command=lambda: self._market_toggle_api(True)).pack(side="right")
        SLabel(self.market_api_full,
               text="Средние, минимальные и максимальные цены за 30 дней "
                    "с официального API majestic-rp.ru. Запросы идут не чаще "
                    "раза в 13.5 секунды, цены кэшируются в базе на 10 минут, "
                    "фото — локально в cache/images.",
               bg=C_CARD, fg=C_MUTED, font=(F, 11), justify="left",
               wraplength=900).pack(anchor="w", pady=(3, 9))

        # API-ключ: после сохранения — компактная строка «сохранён» + «Изменить».
        self.market_key_holder = tk.Frame(self.market_api_full, bg=C_CARD)
        self.market_key_holder.pack(fill="x")
        self.market_key_view = tk.Frame(self.market_key_holder, bg=C_CARD)
        self.market_key_view_lbl = tk.Label(
            self.market_key_view, text="API-ключ: сохранён", bg=C_CARD,
            fg=C_GREEN, font=(F, 11, "bold"))
        self.market_key_view_lbl.pack(side="left")
        RButton(self.market_key_view, text="Изменить", style="Ghost.TButton",
                small=True, command=self._market_edit_key).pack(
            side="left", padx=(10, 0))

        self.market_key_var = tk.StringVar(value=config_get("majestic_api_key", ""))
        self.market_key_edit = tk.Frame(self.market_key_holder, bg=C_CARD)
        SLabel(self.market_key_edit, text="API-ключ", bg=C_CARD, fg=C_MUTED,
               font=(F, 11)).pack(side="left")
        self.market_key_entry = ttk.Entry(self.market_key_edit,
                                          textvariable=self.market_key_var,
                                          width=26, show="•")
        self.market_key_entry.pack(side="left", padx=(8, 0))
        self.market_key_entry.bind("<Return>", lambda _e: self._market_save_key())
        RButton(self.market_key_edit, text="Сохранить", small=True,
                command=self._market_save_key).pack(side="left", padx=(6, 0))
        RButton(self.market_key_edit, text="Отмена", style="Ghost.TButton",
                small=True, command=self._market_cancel_key_edit).pack(
            side="left", padx=(6, 0))
        self.market_key_state = SLabel(self.market_key_edit, text="", bg=C_CARD,
                                       fg=C_DIM, font=(F, 10))
        self.market_key_state.pack(side="left", padx=(10, 0))
        self._market_update_key_state()
        self._market_toggle_api(self.market_api_collapsed)

        list_card, lc = card(body, 12)
        list_card.pack(fill="both", expand=True)
        # Верхняя панель управления сервером и поиском всегда на виду.
        toolbar = tk.Frame(lc, bg=C_CARD)
        toolbar.pack(fill="x", pady=(0, 8))
        tb_left = tk.Frame(toolbar, bg=C_CARD)
        tb_left.pack(side="left")
        SLabel(tb_left, text="Сервер", bg=C_CARD, fg=C_MUTED,
               font=(F, 11)).pack(side="left")
        saved = config_get("default_server_id", "RU1")
        if saved not in MARKET_SERVER_LABEL:
            saved = "RU1"
        self.market_server_var = tk.StringVar(value=MARKET_SERVER_LABEL[saved])
        ServerPicker(tb_left, self.market_server_var,
                     command=self._market_server_changed, width=176, height=34,
                     bg=C_CARD,
                     emblem_cache=self.market_server_emblems).pack(
            side="left", padx=(4, 0))
        self.market_refresh_btn = RButton(
            tb_left, text="Обновить сервер", small=True,
            command=self._market_refresh_current)
        self.market_refresh_btn.pack(side="left", padx=(8, 0))
        tb_right = tk.Frame(toolbar, bg=C_CARD)
        tb_right.pack(side="left", padx=(5, 0))
        self.market_all_btn = RButton(
            tb_right, text="Обновить все сервера", style="Ghost.TButton",
            small=True, command=self._market_collect_all)
        self.market_all_btn.pack(side="left")
        self.market_wiki_btn = RButton(
            tb_right, text="Обновить фото-каталог", style="Ghost.TButton",
            small=True, command=self._market_wiki_refresh)
        self.market_wiki_btn.pack(side="left", padx=(5, 0))
        # Компактный статус Photo: N; фиксированная ширина не даёт длинным строкам раздвигать ряд.
        self.market_wiki_lbl = tk.Label(tb_right, text="", bg=C_CARD,
                                        fg=C_DIM, font=(F, 10), width=14,
                                        anchor="e")
        self.market_wiki_lbl.pack(side="left", padx=(8, 0))
        _stack_on_narrow(toolbar, [
            (tb_left, dict(side="left"), dict(side="top", anchor="w")),
            (tb_right, dict(side="left", padx=(5, 0)),
             dict(side="top", anchor="w", pady=(6, 0))),
        ], 880)

        self.market_progress = ttk.Progressbar(
            lc, style="Market.Horizontal.TProgressbar", mode="determinate",
            maximum=1, value=0)
        self.market_progress.pack(fill="x", pady=(2, 4))
        status_row = tk.Frame(lc, bg=C_CARD)
        status_row.pack(fill="x", pady=(0, 6))
        status_row.columnconfigure(0, weight=1)
        self.market_status = SLabel(
            status_row, text="Готово: выбери сервер и нажми «Обновить сервер».",
            bg=C_CARD, fg=C_MUTED, font=(F, 11), justify="left", wraplength=700,
            anchor="w")
        self.market_status.grid(row=0, column=0, sticky="we")
        self.market_table_note = SLabel(status_row, text="", bg=C_CARD, fg=C_DIM,
                                        font=(F, 10), anchor="e")
        self.market_table_note.grid(row=0, column=1, sticky="e", padx=(10, 0))

        self.market_filter_var = tk.StringVar(value="all")
        chips = tk.Frame(lc, bg=C_CARD)
        chips.pack(fill="x", pady=(0, 8))
        chips_left = tk.Frame(chips, bg=C_CARD)
        chips_left.pack(side="left")
        Segmented(chips_left, [(key, label) for key, label, _cats in MARKET_FILTERS],
                  self.market_filter_var, command=self._market_filter_changed,
                  bg=C_CARD).pack(side="left")
        search_box = tk.Frame(chips, bg=C_CARD)
        search_box.pack(side="right")
        SLabel(search_box, text="Поиск", bg=C_CARD, fg=C_MUTED,
               font=(F, 10)).pack(side="left", padx=(0, 6))
        self.market_search_var = tk.StringVar()
        self.market_search_entry = ttk.Entry(search_box,
                                             textvariable=self.market_search_var,
                                             width=18)
        self.market_search_entry.pack(side="left")
        self.market_search_entry.bind("<KeyRelease>", self._market_search_schedule)
        self.market_search_entry.bind("<Return>", self._market_search)
        RButton(search_box, text="✕", style="Ghost.TButton", small=True,
                command=self._market_reset_search).pack(side="left", padx=(4, 0))
        _stack_on_narrow(chips, [
            (chips_left, dict(side="left"), dict(side="top", anchor="w")),
            (search_box, dict(side="right"),
             dict(side="top", anchor="w", pady=(6, 0))),
        ], 880)

        # Подфильтры «Одежды»: плавно раскрываются под чипсами и сбрасываются
        # при уходе на другой раздел.
        self.market_clothes_gender_var = tk.StringVar(value="all")
        self.market_clothes_type_var = tk.StringVar(value="all")
        self.market_clothes_gov_var = tk.BooleanVar(value=False)
        self._market_clothes_job = None
        self._market_clothes_visible = False
        self.market_clothes_wrap = tk.Frame(lc, bg=C_CARD, height=0)
        self.market_clothes_wrap.pack_propagate(False)
        self.market_clothes_panel = tk.Frame(self.market_clothes_wrap, bg=C_CARD)
        self.market_clothes_panel.pack(fill="x")
        grow = tk.Frame(self.market_clothes_panel, bg=C_CARD)
        grow.pack(fill="x", pady=(0, 6))
        SLabel(grow, text="Пол", bg=C_CARD, fg=C_DIM,
               font=(F, 10, "bold")).pack(side="left", padx=(0, 8))
        Segmented(grow, [("all", "Все"), ("male", "Мужская"),
                         ("female", "Женская")],
                  self.market_clothes_gender_var,
                  command=self._market_clothes_changed,
                  bg=C_CARD).pack(side="left")
        Toggle(grow, "Только разрешённые в гос. структурах",
               self.market_clothes_gov_var,
               command=self._market_clothes_changed,
               bg=C_CARD).pack(side="left", padx=(14, 0))
        trow1 = tk.Frame(self.market_clothes_panel, bg=C_CARD)
        trow1.pack(fill="x", pady=(0, 6))
        SLabel(trow1, text="Теги", bg=C_CARD, fg=C_DIM,
               font=(F, 10, "bold")).pack(side="left", padx=(0, 8))
        type_opts = [("all", "Все")] + [(t, t) for t in CLOTHES_TYPES]
        Segmented(trow1, type_opts[:6], self.market_clothes_type_var,
                  command=self._market_clothes_changed,
                  bg=C_CARD).pack(side="left")
        trow2 = tk.Frame(self.market_clothes_panel, bg=C_CARD)
        trow2.pack(fill="x")
        Segmented(trow2, type_opts[6:], self.market_clothes_type_var,
                  command=self._market_clothes_changed,
                  bg=C_CARD).pack(side="left", padx=(46, 0))

        self.market_table_box = tk.Frame(lc, bg=C_CARD)
        self.market_table_box.pack(fill="both", expand=True)
        cols = ("name", "category", "min_price", "avg_price", "max_price",
                "listings_count", "updated_at")
        self.market_tree = ttk.Treeview(self.market_table_box, columns=cols,
                                        show="headings", selectmode="browse",
                                        height=18, style="Market.Treeview")
        for col, title, width, anchor, minwidth, stretch in (
                ("name", "Название", 180, "w", 136, True),
                ("category", "Категория", 114, "w", 106, False),
                ("min_price", "Мин", 98, "e", 90, False),
                ("avg_price", "Средняя", 106, "e", 98, False),
                ("max_price", "Макс", 118, "e", 110, False),
                ("listings_count", "Продаж", 84, "e", 76, False),
                ("updated_at", "Обновлено", 124, "center", 112, False)):
            self.market_tree.heading(
                col, text=title, anchor=anchor,
                command=lambda c=col: self._market_sort_by(c))
            self.market_tree.column(col, width=width, minwidth=minwidth,
                                    anchor=anchor, stretch=stretch)
        self.market_tree_scroll = ttk.Scrollbar(self.market_table_box,
                                                orient="vertical",
                                                command=self.market_tree.yview)
        self.market_tree.configure(yscrollcommand=self.market_tree_scroll.set)
        self.market_tree.pack(side="left", fill="both", expand=True)
        self.market_tree_scroll.pack(side="right", fill="y")
        self.market_tree.bind("<<TreeviewSelect>>", self._market_on_select)
        self.market_tree.bind(
            "<MouseWheel>",
            lambda e: self._market_tree_wheel(self.market_tree, e))
        self.market_tree.tag_configure("even", background=C_ROW_ALT)
        self.market_tree.tag_configure("odd", background=C_CARD)
        self.market_tree.tag_configure("hover", background=C_HOVER)
        self.market_empty = tk.Label(
            self.market_table_box, text="", bg=C_CARD, fg=C_MUTED,
            font=(F, 12), justify="center")
        self._market_update_headings()

        self.market_tree.bind("<Double-1>", self._market_tree_double_click)
        self.market_tree.bind("<Return>", self._market_tree_enter)
        self.market_tree.bind("<KP_Enter>", self._market_tree_enter)
        self.market_tree.bind("<Motion>", self._market_tree_hover)
        self.market_tree.bind("<Leave>", self._market_tree_leave)
        self._market_hover_iid = None

        # Нижняя подпись внутри прокручиваемой области — не обрезается.
        footer = tk.Frame(body, bg=C_BG)
        footer.pack(fill="x", pady=(8, 0))
        tk.Label(footer, text=MARKET_CREDIT, bg=C_BG, fg=C_DIM,
                 font=(F, 10)).pack(anchor="w")

        self.market_img_job = self.app.root.after(50, self._market_poll_images)

    def _market_toggle_api(self, collapse):
        self.market_api_collapsed = bool(collapse)
        if self.market_api_collapsed:
            self.market_api_full.pack_forget()
            self.market_api_compact.pack(fill="x")
        else:
            self.market_api_compact.pack_forget()
            self.market_api_full.pack(fill="x")

    def _market_update_key_state(self):
        key = (self.market_key_var.get() or "").strip()
        saved = (config_get("majestic_api_key", "") or "").strip()
        has_key = bool(saved or key)
        if hasattr(self, "market_api_compact_lbl"):
            self.market_api_compact_lbl.config(
                text="API-ключ: сохранён" if saved else "API-ключ не задан",
                fg=C_GREEN if saved else C_AMBER)
        if has_key and not self.market_key_editing:
            self.market_key_edit.pack_forget()
            self.market_key_view.pack(fill="x")
        else:
            self.market_key_view.pack_forget()
            self.market_key_edit.pack(fill="x")
            self.market_key_state.config(
                text="ключ сохранён в config.json" if has_key else "ключ не задан",
                fg=C_GREEN if has_key else C_AMBER)

    def _market_edit_key(self):
        self.market_key_editing = True
        self.market_key_var.set(config_get("majestic_api_key", "") or "")
        self._market_update_key_state()
        try:
            self.market_key_entry.focus_set()
            self.market_key_entry.selection_range(0, "end")
        except tk.TclError:
            pass

    def _market_cancel_key_edit(self):
        self.market_key_editing = False
        self.market_key_var.set(config_get("majestic_api_key", "") or "")
        self._market_update_key_state()

    def _market_save_key(self, silent=False):
        key = clean_api_key(self.market_key_var.get())
        config_set("majestic_api_key", key)
        self.market_key_editing = False
        self._market_update_key_state()
        if key:
            self._market_toggle_api(True)
        if not silent:
            self.app.toast("API-ключ сохранён в config.json." if key
                           else "Пустой ключ сохранён в config.json.")
        return key

    def _market_server(self):
        value = (self.market_server_var.get() or "").strip()
        if value in MARKET_SERVER_LABEL:
            return value
        return MARKET_SERVER_BY_CITY.get(value, "RU1")

    def _market_server_changed(self, _value=None):
        config_set("default_server_id", self._market_server())
        self._update_side_card()
        self._market_load()

    def _market_filter_changed(self):
        is_clothes = self.market_filter_var.get() == "clothes"
        self._market_clothes_toggle(is_clothes)
        if not is_clothes:
            self.market_clothes_gender_var.set("all")
            self.market_clothes_type_var.set("all")
            self.market_clothes_gov_var.set(False)
        self._market_load()

    def _market_clothes_changed(self):
        if self.market_filter_var.get() == "clothes":
            self._market_load()

    def _market_clothes_toggle(self, show):
        wrap = getattr(self, "market_clothes_wrap", None)
        if wrap is None:
            return
        job = getattr(self, "_market_clothes_job", None)
        if job is not None:
            try:
                self.app.root.after_cancel(job)
            except Exception:
                pass
            self._market_clothes_job = None
        if show:
            if self._market_clothes_visible:
                return
            self._market_clothes_visible = True
            self.market_clothes_panel.update_idletasks()
            target = max(1, self.market_clothes_panel.winfo_reqheight())
            wrap.configure(height=0)
            wrap.pack(fill="x", before=self.market_table_box, pady=(0, 8))
            ticks = [0]

            def grow():
                ticks[0] += 1
                wrap.configure(height=int(target * min(1.0, ticks[0] / 8.0)))
                if ticks[0] < 8:
                    self._market_clothes_job = self.app.root.after(14, grow)
                else:
                    self._market_clothes_job = None

            self._market_clothes_job = self.app.root.after(14, grow)
        else:
            if not self._market_clothes_visible:
                return
            self._market_clothes_visible = False
            start = wrap.winfo_height()
            if start <= 1:
                wrap.pack_forget()
                wrap.configure(height=0)
                return
            ticks = [0]

            def shrink():
                ticks[0] += 1
                wrap.configure(
                    height=int(start * (1.0 - min(1.0, ticks[0] / 6.0))))
                if ticks[0] < 6:
                    self._market_clothes_job = self.app.root.after(12, shrink)
                else:
                    wrap.pack_forget()
                    wrap.configure(height=0)
                    self._market_clothes_job = None

            self._market_clothes_job = self.app.root.after(12, shrink)

    def _market_need_key(self):
        if self.market_key_editing:
            key = self._market_save_key(silent=True)
        else:
            key = (config_get("majestic_api_key", "") or "").strip()
        if not key:
            self.market_key_editing = True
            self._market_update_key_state()
            self.market_status.config(
                text="Сначала вставь API-ключ в поле выше и нажми «Сохранить».",
                fg=C_AMBER)
            try:
                self.market_key_entry.focus_set()
            except tk.TclError:
                pass
        return key

    def _market_refresh_current(self):
        if self.market_busy:
            return
        server = self._market_server()
        try:
            if (not getattr(self, "_wiki_running", False)
                    and self.app.kassa.wiki_images_count() == 0):
                # Пустой фото-каталог: «Обновить сервер» сам запускает сбор.
                self._market_start_wiki()
        except Exception:
            pass
        if not self._market_need_key():
            return
        k = self.app.kassa
        if k.market_is_fresh(server):
            self._market_load()
            self.market_status.config(
                text=f"{MARKET_SERVER_LABEL[server]}: кэш моложе "
                     f"{MARKET_CACHE_MINUTES} минут — взял из базы, без запросов к API.",
                fg=C_GREEN)
            return
        self._market_start([server])

    def _market_collect_all(self):
        if self.market_busy:
            return
        if not self._market_need_key():
            return
        self._market_start([code for code, _city in MARKET_SERVERS])

    def _market_start(self, servers):
        key = self._market_save_key(silent=True)
        if not key:
            return
        self.market_busy = True
        self.market_abort = False
        self.market_total = len(servers) * len(MARKET_CATEGORIES)
        self.market_done = 0
        self.market_note = "Готовлю запросы…"
        self._market_progress_reset()
        self.market_refresh_btn.config(state="disabled")
        self.market_all_btn.config(state="disabled")
        self._market_render_status()
        threading.Thread(target=self._market_worker, args=(key, tuple(servers)),
                         daemon=True).start()
        self.app.root.after(150, self._market_poll)
        if self.market_tick_job is not None:
            try:
                self.app.root.after_cancel(self.market_tick_job)
            except Exception:
                pass
        self.market_tick_job = self.app.root.after(1000, self._market_tick)

    def _market_worker(self, key, servers):
        k = self.app.kassa
        key = clean_api_key(key)
        conn = k._connect_external()
        try:
            # Одно фоновое соединение с WAL на всю серию запросов.
            conn.execute("PRAGMA journal_mode=WAL")
            for code in servers:
                if getattr(self, "market_abort", False):
                    return
                for category, label, _stats in MARKET_CATEGORIES:
                    if getattr(self, "market_abort", False):
                        return
                    self.market_q.put(("note", f"{MARKET_SERVER_LABEL.get(code, code)}"
                                               f" · {label}: запрос…"))
                    rows = market_fetch(
                        key, code, category,
                        note=lambda text, c=code, l=label: self.market_q.put(
                            ("note", f"{c} · {l}: {text}")))
                    if getattr(self, "market_abort", False):
                        return
                    k._market_save_conn(conn, code, category, rows)
                    self.market_q.put(("saved", code, category))
            self.market_q.put(("done",))
        except MarketError as exc:
            self.market_q.put(("error", str(exc)))
        except Exception as exc:
            self.market_q.put(("error", f"Сбой сбора цен: {exc}"))
        finally:
            conn.close()

    @staticmethod
    def _market_filter_has(filter_key, category):
        cats = MARKET_FILTER_CATEGORIES.get(filter_key)
        return cats is None or category in cats

    def _market_poll(self):
        try:
            while True:
                msg = self.market_q.get(block=False)
                if msg[0] == "note":
                    self.market_note = msg[1]
                    self._market_render_status()
                elif msg[0] == "saved":
                    self.market_done += 1
                    # Таблица не перерисовывается до окончания серии запросов.
                    self._market_progress_to(self.market_done)
                    self._market_render_status()
                elif msg[0] == "error":
                    self._market_finish(msg[1], error=True)
                    return
                elif msg[0] == "done":
                    self._market_finish(
                        f"Готово: цены сохранены в базе ({self.market_done} "
                        f"запросов).", error=False)
                    return
        except queue.Empty:
            pass
        if self.market_busy:
            self.app.root.after(150, self._market_poll)

    def _market_progress_cancel(self):
        job = getattr(self, "market_progress_job", None)
        if job is not None:
            try:
                self.app.root.after_cancel(job)
            except Exception:
                pass
            self.market_progress_job = None

    def _market_progress_paint(self, value):
        try:
            if hasattr(self.market_progress, "set"):
                self.market_progress.set(value)
            else:
                self.market_progress.config(value=value)
        except Exception:
            pass

    def _market_progress_reset(self):
        self._market_progress_cancel()
        self.market_progress_value = 0.0
        self.market_progress_target = 0.0
        self._market_progress_paint(0.0)

    def _market_progress_to(self, done):
        total = max(1, int(getattr(self, "market_total", 0) or 0))
        self.market_progress_target = max(0.0, min(1.0, done / total))
        if self.market_progress_job is None:
            self._market_progress_step()

    def _market_progress_step(self):
        """Плавно догоняет целевое значение шагами after(25)."""
        self.market_progress_job = None
        current = self.market_progress_value
        target = self.market_progress_target
        diff = target - current
        if abs(diff) <= 0.002:
            self.market_progress_value = target
            self._market_progress_paint(target)
            return
        current += diff * 0.16
        if abs(target - current) < 0.001:
            current = target
        self.market_progress_value = current
        self._market_progress_paint(current)
        if current != target:
            self.market_progress_job = self.app.root.after(
                25, self._market_progress_step)

    def _market_finish(self, text, error=False):
        self.market_busy = False
        self.market_refresh_btn.config(state="normal")
        self.market_all_btn.config(state="normal")
        self.market_status.config(text=text, fg=C_RED if error else C_GREEN)
        self._market_load()
        self.app.toast(text, C_RED if error else C_GREEN)

    def _market_render_status(self):
        if not self.market_busy:
            return
        wait = market_wait_seconds()
        timer = (f" · до следующего запроса {wait:.0f} с" if wait > 0.5
                 else " · запрос отправляется")
        self.market_status.config(
            text=f"{self.market_note}   [{self.market_done}/{self.market_total}]{timer}",
            fg=C_MUTED)

    def _market_tick(self):
        self.market_tick_job = None
        if not self.market_busy:
            return
        self._market_render_status()
        self.market_tick_job = self.app.root.after(1000, self._market_tick)

    # --- таблица цен: сортировка, фоновая загрузка и вставка кусками ---
    def _market_update_headings(self):
        titles = (("name", "Название", "item_name"),
                  ("category", "Категория", "category"),
                  ("min_price", "Мин", "min_price"),
                  ("avg_price", "Средняя", "avg_price"),
                  ("max_price", "Макс", "max_price"),
                  ("listings_count", "Продаж", "listings_count"),
                  ("updated_at", "Обновлено", "updated_at"))
        for col, title, db_col in titles:
            if db_col == self.market_sort_col:
                title += " ▼" if self.market_sort_desc else " ▲"
            try:
                self.market_tree.heading(col, text=title)
            except tk.TclError:
                pass

    def _market_sort_by(self, col):
        mapping = {"name": "item_name", "category": "category",
                   "min_price": "min_price", "avg_price": "avg_price",
                   "max_price": "max_price", "listings_count": "listings_count",
                   "updated_at": "updated_at"}
        db_col = mapping.get(col)
        if not db_col:
            return
        if self.market_sort_col == db_col:
            self.market_sort_desc = not self.market_sort_desc
        else:
            self.market_sort_col = db_col
            self.market_sort_desc = db_col not in ("item_name", "category")
        self._market_update_headings()
        self._market_load()

    def _market_cancel_render(self):
        job = getattr(self, "market_render_job", None)
        if job is not None:
            try:
                self.app.root.after_cancel(job)
            except Exception:
                pass
            self.market_render_job = None

    def _market_load(self):
        if "market" not in getattr(self, "_built_tabs", set()):
            return
        if not hasattr(self, "market_tree") or not self.market_tree.winfo_exists():
            return
        self._market_view_ready = True
        self._market_cancel_render()
        self.market_token += 1
        token = self.market_token
        server = self._market_server()
        filter_key = self.market_filter_var.get()
        if filter_key not in MARKET_FILTER_CATEGORIES:
            filter_key = "all"
        query = self.market_search_var.get().strip()
        clothes_gender = (self.market_clothes_gender_var.get()
                          if filter_key == "clothes" else "all")
        clothes_type = (self.market_clothes_type_var.get()
                        if filter_key == "clothes" else "all")
        clothes_gov = (bool(self.market_clothes_gov_var.get())
                       if filter_key == "clothes" else False)
        self.market_table_note.config(text="Загрузка списка...")
        threading.Thread(
            target=self._market_load_worker,
            args=(token, server, query, filter_key,
                  self.market_sort_col, self.market_sort_desc,
                  clothes_gender, clothes_type, clothes_gov),
            daemon=True).start()

    def _market_load_worker(self, token, server, query, filter_key, sort, desc,
                            clothes_gender="all", clothes_type="all",
                            clothes_gov=False):
        try:
            data = self.app.kassa.market_page(
                server, query, filter_key, sort, desc, MARKET_MAX_ROWS,
                clothes_gender, clothes_type, clothes_gov)
            self.ui_q.put(("market_page", token, data))
        except Exception as exc:
            self.ui_q.put(("market_page", token, {"error": str(exc)}))

    def _handle_market_page(self, token, data):
        if token != getattr(self, "market_token", None):
            return
        if not hasattr(self, "market_tree") or not self.market_tree.winfo_exists():
            return
        self._market_cancel_render()
        if data.get("error"):
            self.market_table_note.config(
                text=f"Не удалось загрузить таблицу: {data['error']}")
            return
        server = self._market_server()
        filter_key = self.market_filter_var.get()
        if filter_key not in MARKET_FILTER_CATEGORIES:
            filter_key = "all"
        query = self.market_search_var.get().strip()
        rows = data.get("rows") or []
        self.market_rows = rows
        self.market_rendered = 0
        self.market_preview = None
        self.market_purchases = data.get("purchases") or {}
        self.market_wiki = data.get("wiki") or {}
        total = int(data.get("total") or len(rows))
        limit = int(data.get("limit") or MARKET_MAX_ROWS)
        self.market_page_meta = {"server": server, "filter": filter_key,
                                 "total": total, "limit": limit, "query": query}
        updated = data.get("updated") or ""
        label = MARKET_FILTER_LABELS.get(filter_key, "Все")
        note = f"{MARKET_SERVER_LABEL.get(server, server)} · {label}: {fmt(total)} поз."
        if updated and len(updated) >= 16:
            note += f" · обновлено {updated[8:10]}.{updated[5:7]} {updated[11:16]}"
        if total > len(rows):
            note += f" · первые {fmt(len(rows))}"
        self.market_table_note.config(text=note)

        self.market_tree.delete(*self.market_tree.get_children())
        self._market_hover_iid = None
        if not rows:
            self.market_empty.config(
                text=("Ничего не найдено по запросу.\n"
                      "Попробуй изменить запрос или фильтр." if query else
                      f"Цены на «{label}» для {MARKET_SERVER_LABEL.get(server, server)} "
                      f"ещё не собраны.\n"
                      "Вставь API-ключ и нажми «Обновить сервер» "
                      "или «Обновить все сервера»."))
            self.market_empty.place(relx=0.5, rely=0.45, anchor="center")
            self._market_clear_selection()
            return
        self.market_empty.place_forget()
        if self.market_selected_key not in {
                (r.get("item_name"), r.get("category")) for r in rows}:
            self.market_selected_key = None
        # Таблица уже пустая; строки вставляем порциями через after(20),
        # чтобы открытие каталога не подвешивало окно.
        self.market_render_job = self.app.root.after(20, self._market_render_chunk)

    def _market_render_chunk(self):
        self.market_render_job = None
        if not hasattr(self, "market_tree") or not self.market_tree.winfo_exists():
            return
        rows = self.market_rows
        start = self.market_rendered
        if start >= len(rows):
            return
        end = min(len(rows), start + MARKET_CHUNK)
        tree = self.market_tree
        for index in range(start, end):
            row = rows[index]
            ts = row.get("updated_at") or ""
            updated = (f"{ts[8:10]}.{ts[5:7]} {ts[11:16]}"
                       if len(ts) >= 16 else (ts or "—"))
            if _wiki_only_price(row):
                price_text = fmt_wiki_price(row.get("wiki_price"),
                                            row.get("wiki_currency"))
                min_text = avg_text = max_text = price_text
                avg_text = f"{price_text} · Wiki"
            else:
                min_text = fmt_money(row.get("min_price") or 0)
                avg_text = fmt_money(row.get("avg_price") or 0)
                max_text = fmt_money(row.get("max_price") or 0)
            tree.insert("", "end", iid=str(index), values=(
                row.get("item_name") or "",
                MARKET_CATEGORY_LABEL.get(row.get("category"),
                                          row.get("category") or ""),
                min_text, avg_text, max_text,
                fmt(row.get("listings_count") or 0),
                updated), tags=("even" if index % 2 == 0 else "odd",))
        self.market_rendered = end
        if start == 0:
            self._market_select_initial()
        if end < len(rows):
            self.market_render_job = self.app.root.after(
                20, self._market_render_chunk)
        else:
            gc.collect()

    def _market_select_initial(self):
        if not self.market_rows:
            return
        target = "0"
        key = self.market_selected_key
        if key:
            for index, row in enumerate(self.market_rows):
                if (row.get("item_name"), row.get("category")) == key:
                    target = str(index)
                    break
        try:
            self.market_tree.selection_set(target)
            self.market_tree.focus(target)
            self.market_tree.see(target)
        except tk.TclError:
            return
        self._market_on_select()

    def _market_search_schedule(self, _event=None):
        if self.market_search_job is not None:
            try:
                self.app.root.after_cancel(self.market_search_job)
            except Exception:
                pass
        self.market_search_job = self.app.root.after(300, self._market_search_run)

    def _market_search_run(self):
        self.market_search_job = None
        self._market_load()

    def _market_search(self, _event=None):
        if self.market_search_job is not None:
            try:
                self.app.root.after_cancel(self.market_search_job)
            except Exception:
                pass
            self.market_search_job = None
        self._market_load()
        return "break"

    def _market_reset_search(self):
        if self.market_search_job is not None:
            try:
                self.app.root.after_cancel(self.market_search_job)
            except Exception:
                pass
            self.market_search_job = None
        self.market_search_var.set("")
        self._market_load()

    # --- выбранная позиция: превью и сравнение по серверам ---
    def _market_image_for(self, row):
        """Кандидаты фото: прямой CDN по id -> Wiki по названию -> API -> запасные."""
        category = row.get("category") or "items"
        name = row.get("item_name") or ""
        raw_urls = []
        item_cdn = market_item_cdn_url(row.get("item_id") or "")
        if item_cdn:
            raw_urls.append(item_cdn)
        wiki_url = (self.market_wiki or {}).get(wiki_image_key(name), "")
        if not wiki_url:
            try:
                wiki_url = self.app.kassa.wiki_image_url(name) or ""
            except Exception:
                wiki_url = ""
        if wiki_url and wiki_url not in raw_urls:
            raw_urls.append(wiki_url)
        direct = (row.get("image_url") or "").strip()
        if direct and direct not in raw_urls:
            raw_urls.append(direct)
        if not direct or direct.lower().startswith("http://majestic-files.net"):
            other = self.app.kassa.market_image_any(name, category)
            if other and other not in raw_urls:
                raw_urls.append(other)
        slug = re.sub(r"\s+", "_", (name or "").strip().lower())
        cdn_url = market_cdn_url(slug, category) if slug else ""
        if cdn_url and cdn_url not in raw_urls:
            raw_urls.append(cdn_url)
        result = market_image_candidates(raw_urls, "", category)
        if item_cdn:
            result = [item_cdn] + [url for url in result if url != item_cdn]
        if (wiki_url and category in ("items", CLOTHES_CATEGORY)
                and wiki_url in result
                and (self.market_filter_var.get() == "clothes"
                     or bool(clothes_type_of(name)))):
            result.remove(wiki_url)
            result.insert(0, wiki_url)
        return result

    def _market_tree_wheel(self, tree, event):
        """Колесо над таблицей: листаем её, а на краю — плавно всю страницу."""
        steps = _wheel_steps(getattr(event, "delta", 0))
        if not steps:
            return None
        try:
            first, last = tree.yview()
        except tk.TclError:
            return None
        if (steps > 0 and first > 0.0) or (steps < 0 and last < 1.0):
            try:
                tree.yview_scroll(-steps * 3, "units")
            except tk.TclError:
                pass
            return "break"
        canvas = getattr(self, "_parent_canvas", None)
        if canvas is not None:
            try:
                top, bottom = canvas.yview()
                if not (top <= 0.0 and bottom >= 1.0):
                    canvas.yview_scroll(-steps * 3, "units")
            except tk.TclError:
                pass
            return "break"
        return None

    def _market_goal_bound(self, name):
        title = (self.app.kassa.get_setting("goal_title", "") or "").strip()
        return bool(title) and title.lower() == (name or "").strip().lower()

    def _market_on_select(self, _event=None):
        try:
            selection = self.market_tree.selection()
        except tk.TclError:
            return
        if not selection:
            return
        try:
            index = int(selection[0])
        except (TypeError, ValueError):
            return
        if not (0 <= index < len(self.market_rows)):
            return
        self._market_select_row(self.market_rows[index])

    def _market_select_row(self, row):
        self.market_selected_key = (row.get("item_name"), row.get("category"))
        self.market_preview = dict(row)

    def _market_tree_double_click(self, event):
        try:
            iid = self.market_tree.identify_row(event.y)
        except tk.TclError:
            return
        if not iid:
            return
        try:
            index = int(iid)
        except (TypeError, ValueError):
            return
        if not (0 <= index < len(self.market_rows)):
            return
        try:
            self.market_tree.selection_set(iid)
            self.market_tree.focus(iid)
        except tk.TclError:
            pass
        self._market_on_select()
        self._market_open_detail(self.market_rows[index])

    def _market_tree_enter(self, _event=None):
        try:
            selection = self.market_tree.selection()
        except tk.TclError:
            return "break"
        if selection:
            try:
                index = int(selection[0])
            except (TypeError, ValueError):
                index = -1
            if 0 <= index < len(self.market_rows):
                self._market_open_detail(self.market_rows[index])
        return "break"

    def _market_restore_row_tag(self, iid):
        if not iid:
            return
        try:
            index = int(iid)
        except (TypeError, ValueError):
            return
        try:
            self.market_tree.item(
                iid, tags=("even" if index % 2 == 0 else "odd",))
        except tk.TclError:
            pass

    def _market_tree_hover(self, event):
        try:
            iid = self.market_tree.identify_row(event.y)
        except tk.TclError:
            return
        old = getattr(self, "_market_hover_iid", None)
        if iid == old:
            return
        self._market_restore_row_tag(old)
        self._market_hover_iid = iid
        if iid:
            try:
                self.market_tree.item(iid, tags=("hover",))
            except tk.TclError:
                pass

    def _market_tree_leave(self, _event=None):
        old = getattr(self, "_market_hover_iid", None)
        self._market_hover_iid = None
        self._market_restore_row_tag(old)

    def _market_showcase_bg(self, width=264, height=296):
        """Фон витрины товара: 2x PIL-рендер, скругление 14 px, HUD-рамка и свечение."""
        _load_pil()
        if Image is None or ImageDraw is None or ImageTk is None:
            return None
        try:
            from PIL import ImageChops, ImageFilter
        except Exception:
            return None
        s = 2
        W, H = width * s, height * s
        radius = 14 * s
        card = _rgb(C_CARD2) + (255,)
        accent = _rgb(C_ACCENT)
        border = _rgb(C_LINE)
        img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(img).rounded_rectangle(
            (0, 0, W - 1, H - 1), radius=radius, fill=card)
        mask = Image.new("L", (W, H), 0)
        ImageDraw.Draw(mask).rounded_rectangle(
            (0, 0, W - 1, H - 1), radius=radius, fill=255)
        # Мягкое радиальное свечение акцента в центре витрины.
        glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        gx, gy = W // 2, int(H * 0.43)
        gr = int(min(W, H) * 0.42)
        ImageDraw.Draw(glow).ellipse(
            (gx - gr, gy - gr, gx + gr, gy + gr), fill=accent + (58,))
        glow = glow.filter(ImageFilter.GaussianBlur(radius=20 * s))
        clipped = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        clipped.paste(glow, (0, 0), mask)
        img = Image.alpha_composite(img, clipped)
        # Лёгкая тень-подиум под предметом.
        shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        sx, sy = W // 2, int(H * 0.82)
        sw, sh = int(W * 0.30), int(H * 0.022)
        ImageDraw.Draw(shadow).ellipse(
            (sx - sw, sy - sh, sx + sw, sy + sh), fill=(0, 0, 0, 78))
        shadow = shadow.filter(ImageFilter.GaussianBlur(radius=10))
        sclip = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        sclip.paste(shadow, (0, 0), mask)
        img = Image.alpha_composite(img, sclip)
        # Градиентная рамка 1.5 px: полупрозрачный акцент -> цвет границы.
        grad = Image.new("RGBA", (2, 1))
        grad.putpixel((0, 0), accent + (165,))
        grad.putpixel((1, 0), border + (235,))
        grad = grad.resize((W, H), _lanczos())
        bw = max(1, int(round(1.5 * s)))
        outer = Image.new("L", (W, H), 0)
        inner = Image.new("L", (W, H), 0)
        ImageDraw.Draw(outer).rounded_rectangle(
            (0, 0, W - 1, H - 1), radius=radius, fill=255)
        ImageDraw.Draw(inner).rounded_rectangle(
            (bw, bw, W - 1 - bw, H - 1 - bw),
            radius=max(0, radius - bw), fill=255)
        img.paste(grad, (0, 0), ImageChops.subtract(outer, inner))
        # Акцентные HUD-уголки 16x2.5 px.
        d = ImageDraw.Draw(img)
        inset = 6 * s
        arm = 16 * s
        thick = max(2, int(round(2.5 * s)))
        ac = accent + (255,)
        for dx, dy in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
            x = inset if dx > 0 else W - 1 - inset
            y = inset if dy > 0 else H - 1 - inset
            d.line((x, y, x + dx * arm, y), fill=ac, width=thick)
            d.line((x, y, x, y + dy * arm), fill=ac, width=thick)
        out = img.resize((width, height), _lanczos())
        return ImageTk.PhotoImage(out)

    def _market_open_detail(self, row):
        """Модальное окно позиции в стиле Majestic Wiki: фото, сводка, 19 серверов."""
        self._market_close_detail()
        name = row.get("item_name") or ""
        category = row.get("category") or "items"
        category_label = MARKET_CATEGORY_LABEL.get(category, category)
        sub_type = (row.get("sub_category") or "").strip()
        gender = (row.get("gender") or "").strip()
        if category == CLOTHES_CATEGORY:
            sub_type = sub_type or clothes_type_of(name)
            gender = gender or clothes_gender(name)
        category_type = (f"{category_label} · {sub_type}" if sub_type
                         else category_label)
        gender_label = {"male": "Мужской", "female": "Женский"}.get(gender, "")
        subtype_badge = " • ".join(p for p in (sub_type, gender_label) if p)

        win, body = make_modal_window(self.app.root,
                                      f"{APP} {VERSION} · {name}",
                                      self._market_close_detail)
        self.market_detail = win
        self.market_detail_row = dict(row)
        # Акцентная рамка 2 px по периметру, чтобы окно не сливалось с таблицей.
        win.configure(highlightthickness=2, highlightbackground=C_ACCENT,
                      highlightcolor=C_ACCENT)
        win.minsize(900, 700)
        win.geometry(self._market_detail_geometry(win, 940, 840))
        win.bind("<Escape>", lambda _e: self._market_close_detail())
        dark_title_bar(win)

        wrap = tk.Frame(body, bg=C_BG)
        wrap.pack(fill="both", expand=True, padx=18, pady=(8, 10))
        footer = tk.Frame(wrap, bg=C_BG)
        footer.pack(side="bottom", fill="x", pady=(6, 0))
        tk.Frame(footer, bg=C_LINE, height=1).pack(fill="x", pady=(0, 5))
        tk.Label(footer, text=MARKET_CREDIT, bg=C_BG, fg=C_DIM,
                 font=(F, 10)).pack(anchor="w")

        top_row = tk.Frame(wrap, bg=C_BG)
        top_row.pack(fill="x", pady=(0, 10))

        # Левая колонка: бейджи и матовая подложка 264x296 с отступом 16 px.
        left = tk.Frame(top_row, bg=C_BG)
        left.pack(side="left", anchor="n")
        badges_row = tk.Frame(left, bg=C_BG)
        badges_row.pack(fill="x", anchor="w", pady=(0, 8))
        tk.Label(badges_row, text=category_label, bg=C_ACCENT, fg=C_ON_ACCENT,
                 font=(F, 9, "bold"), padx=10, pady=3).pack(side="left")
        if subtype_badge:
            tk.Label(badges_row, text=subtype_badge, bg=C_CARD2,
                     fg=C_TEXT, font=(F, 9, "bold"), padx=10,
                     pady=3).pack(side="left", padx=(6, 0))
        photo_underlay = C_CARD2
        photo_box = tk.Canvas(left, width=264, height=296, bg=C_BG,
                              highlightthickness=0, bd=0)
        photo_box.pack(anchor="w")
        showcase_bg = self._market_showcase_bg(264, 296)
        if showcase_bg is not None:
            photo_box._market_bg = showcase_bg
            photo_box.create_image(0, 0, anchor="nw", image=showcase_bg)
        else:
            photo_box.create_rectangle(1, 1, 262, 294, fill=photo_underlay,
                                       outline=C_LINE, width=1)
        photo = tk.Label(photo_box, bg=photo_underlay, fg=C_DIM, text="",
                         font=(F, 11), justify="center")
        photo_box.create_window(132, 132, window=photo, width=232, height=232)
        photo._market_loading = "Загрузка\nфото…"
        photo._market_contain = True
        self.market_detail_photo = photo
        self.market_detail_photo_caption = tk.Label(
            photo_box, text=category_type, bg=photo_underlay, fg=C_MUTED,
            font=(F, 9, "bold"), justify="center", wraplength=230)
        photo_box.create_window(132, 269, window=self.market_detail_photo_caption,
                                width=232, height=24)

        # Правая колонка: заголовок, таблица характеристик и кнопка цели.
        info = tk.Frame(top_row, bg=C_BG)
        info.pack(side="left", fill="both", expand=True, padx=(18, 0))
        tk.Label(info, text=name, bg=C_BG, fg=C_TEXT, font=(F, 19, "bold"),
                 anchor="w", justify="left", wraplength=580).pack(
            fill="x", anchor="w", pady=(0, 6))

        specs = tk.Frame(info, bg=C_BG)
        specs.pack(fill="x")
        specs.columnconfigure(1, weight=1)

        def spec_row(index, title, value, value_fg=None):
            tk.Label(specs, text=title, bg=C_BG, fg=C_MUTED, font=(F, 11),
                     anchor="w").grid(row=index * 2, column=0, sticky="w",
                                      pady=5)
            lbl = tk.Label(specs, text=value, bg=C_BG,
                           fg=value_fg or C_TEXT, font=(F, 11, "bold"),
                           anchor="e", justify="right", wraplength=380)
            lbl.grid(row=index * 2, column=1, sticky="e", pady=5)
            tk.Frame(specs, bg=C_LINE, height=1).grid(
                row=index * 2 + 1, column=0, columnspan=2, sticky="ew")
            return lbl

        if _wiki_only_price(row):
            wiki_text = fmt_wiki_price(row.get("wiki_price"),
                                       row.get("wiki_currency"))
            min_text = avg_text = max_text = wiki_text
        else:
            min_text = fmt_money(row.get("min_price") or 0)
            avg_text = fmt_money(row.get("avg_price") or 0)
            max_text = fmt_money(row.get("max_price") or 0)
        spec_row(0, "Категория и тип", category_type)
        spec_row(1, "Минимальная цена", min_text)
        spec_row(2, "Средняя цена (30 дн.)", avg_text, C_ACCENT)
        spec_row(3, "Максимальная цена", max_text)
        spec_row(4, "Продаж за 30 дней", fmt(row.get("listings_count") or 0))
        best_index = 5
        if category == CLOTHES_CATEGORY:
            wiki_price = int(row.get("wiki_price") or 0)
            if not wiki_price:
                try:
                    found = self.app.kassa.db.execute(
                        "SELECT wiki_price, wiki_currency FROM wiki_images_map "
                        "WHERE name_key=?", (wiki_image_key(name),)).fetchone()
                    if found:
                        wiki_price = int(found["wiki_price"] or 0)
                        row = dict(row, wiki_currency=found["wiki_currency"] or "")
                except Exception:
                    wiki_price = 0
            spec_row(best_index, "Цена Wiki",
                     fmt_wiki_price(wiki_price, row.get("wiki_currency")),
                     C_ACCENT if wiki_price else None)
            best_index += 1
            gov_allowed = str(row.get("gov_allowed") or "").strip()
            if not gov_allowed:
                try:
                    gov_allowed = self.app.kassa.wiki_gov_allowed(name) or ""
                except Exception:
                    gov_allowed = ""
            if gov_allowed == "Разрешено":
                gov_text, gov_fg = "Разрешено", C_GREEN
            elif gov_allowed == "Запрещено":
                gov_text, gov_fg = "Запрещено", C_RED
            else:
                gov_text, gov_fg = "Не указано", C_MUTED
            spec_row(best_index, "Гос. структуры", gov_text, gov_fg)
            if hasattr(self, "market_detail_photo_caption"):
                try:
                    self.market_detail_photo_caption.configure(
                        text=f"Гос. структуры: {gov_text}", fg=gov_fg)
                except tk.TclError:
                    pass
            best_index += 1
        elif category == "vehicles":
            wiki_price = int(row.get("wiki_price") or 0)
            wiki_currency = row.get("wiki_currency") or ""
            v_class = str(row.get("vehicle_class") or "").strip()
            v_speed = str(row.get("max_speed") or "").strip()
            v_trunk = str(row.get("trunk") or "").strip()
            v_fuel = str(row.get("fuel") or "").strip()
            if not wiki_price:
                try:
                    found = self.app.kassa.db.execute(
                        "SELECT wiki_price, wiki_currency, vehicle_class, "
                        "max_speed, trunk, fuel FROM wiki_images_map "
                        "WHERE name_key=?", (wiki_image_key(name),)).fetchone()
                    if found:
                        wiki_price = int(found["wiki_price"] or 0)
                        wiki_currency = found["wiki_currency"] or ""
                        v_class = v_class or str(found["vehicle_class"] or "")
                        v_speed = v_speed or str(found["max_speed"] or "")
                        v_trunk = v_trunk or str(found["trunk"] or "")
                        v_fuel = v_fuel or str(found["fuel"] or "")
                except Exception:
                    pass
            if v_class or sub_type:
                spec_row(best_index, "Класс", v_class or sub_type)
                best_index += 1
            if v_speed and v_speed not in ("0", "None"):
                spec_row(best_index, "Макс. скорость", f"{v_speed} км/ч")
                best_index += 1
            if v_trunk and v_trunk not in ("0", "None"):
                spec_row(best_index, "Багажник", f"{v_trunk} кг")
                best_index += 1
            if v_fuel:
                spec_row(best_index, "Тип топлива", v_fuel)
                best_index += 1
            spec_row(best_index, "Гос. цена (Wiki)",
                     fmt_wiki_price(wiki_price, wiki_currency),
                     C_ACCENT if wiki_price else None)
            best_index += 1
        self.market_detail_best_range = spec_row(
            best_index, "Лучшая разница по серверам", "Сравниваю…")

        stats = (self.market_purchases or {}).get(market_item_key(name))
        own_text, own_fg = "Твоих покупок в истории пока нет.", C_DIM
        if stats and stats.get("count"):
            own_avg = int(round(float(stats.get("avg", 0) or 0)))
            market_avg = int(row.get("avg_price") or 0)
            verdict, good = market_verdict(own_avg, market_avg)
            own_fg = C_GREEN if good is True else C_RED if good is False else C_MUTED
            own_text = (f"Твои покупки: {stats['count']} шт. · средняя "
                        f"{fmt_money(own_avg)} ({verdict})")
            if own_avg > 0 and market_avg > 0:
                own_text += f" · разница {fmt_signed_money(own_avg - market_avg)}"
        tk.Label(info, text=own_text, bg=C_BG, fg=own_fg, font=(F, 10),
                 anchor="w", justify="left", wraplength=580).pack(
            fill="x", anchor="w", pady=(6, 8))

        goal_bound = self._market_goal_bound(name)
        self.market_detail_goal_btn = RButton(
            info, text="Цель уже выбрана" if goal_bound
            else "Сделать финансовой целью", style="Accent.TButton",
            state="disabled" if goal_bound else "normal",
            command=self._market_goal_from_detail)
        self.market_detail_goal_btn.pack(anchor="w")

        # Нижняя часть: просторная таблица сравнения по 19 серверам.
        cmp_card, ci = card(wrap, 12)
        cmp_card.pack(fill="both", expand=True)
        cmp_head = tk.Frame(ci, bg=C_CARD)
        cmp_head.pack(fill="x")
        tk.Label(cmp_head, text="СРАВНЕНИЕ ПО 19 СЕРВЕРАМ", bg=C_CARD,
                 fg=C_ACCENT, font=(F, 11, "bold")).pack(side="left")
        self.market_detail_hide_var = tk.BooleanVar(value=False)
        Toggle(cmp_head, "Скрыть серверы без продаж",
               self.market_detail_hide_var,
               command=self._market_compare_render, bg=C_CARD).pack(side="right")
        tk.Label(ci, text="Серверы изолированы: цены на других серверах — "
                          "только для справки, перенести товар между ними "
                          "нельзя.",
                 bg=C_CARD, fg=C_DIM, font=(F, 9), anchor="w",
                 justify="left", wraplength=820).pack(fill="x", pady=(4, 0))
        self.market_detail_summary = tk.Label(
            ci, text=f"Сравниваю «{name}» по серверам…", bg=C_CARD, fg=C_MUTED,
            font=(F, 10), anchor="w", justify="left", wraplength=820)
        self.market_detail_summary.pack(fill="x", pady=(2, 6))

        cmp_box = tk.Frame(ci, bg=C_CARD)
        cmp_box.pack(fill="both", expand=True)
        ccols = ("server", "avg", "min", "max", "count", "pct", "sum")
        # 8 строк * 32 px = 256 px видимой высоты + прокрутка ко всем 19 серверам.
        tree = ttk.Treeview(cmp_box, columns=ccols, show="headings",
                            selectmode="none", height=8, style="Market.Treeview")
        for col, title, width, anchor, minwidth, stretch in (
                ("server", "Сервер", 92, "w", 84, False),
                ("avg", "Средняя", 150, "e", 130, True),
                ("min", "Мин", 112, "e", 104, False),
                ("max", "Макс", 112, "e", 104, False),
                ("count", "Продаж", 84, "e", 78, False),
                ("pct", "Разница %", 102, "e", 96, False),
                ("sum", "Разница $", 150, "e", 136, False)):
            tree.heading(col, text=title, anchor=anchor)
            tree.column(col, width=width, minwidth=minwidth, anchor=anchor,
                        stretch=stretch)
        tree.tag_configure("cheapest",
                           background=_theme_mix(C_CARD, C_GREEN, 0.20),
                           foreground=_theme_mix(C_GREEN, C_TEXT, 0.45))
        tree.tag_configure("priciest",
                           background=_theme_mix(C_CARD, C_RED, 0.20),
                           foreground=_theme_mix(C_RED, C_TEXT, 0.45))
        tree.tag_configure("na", foreground=C_DIM)
        tree.bind("<MouseWheel>", lambda e: self._market_detail_tree_wheel(tree, e))
        cmp_scroll = ttk.Scrollbar(cmp_box, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=cmp_scroll.set)
        tree.pack(side="left", fill="both", expand=True)
        cmp_scroll.pack(side="right", fill="y")
        # Колесо мыши работает в любой точке карточки (в т.ч. над шапкой таблицы).
        win.bind("<MouseWheel>", lambda e: self._market_detail_tree_wheel(tree, e))
        self.market_detail_compare_tree = tree

        self._market_request_thumb(photo, self._market_image_for(row), category,
                                   232, box=(232, 232))
        self._market_start_compare(row)
        try:
            win.update_idletasks()
            apply_dark_window_style(win, appwindow=False)
            win.lift()
            win.focus_force()
            win.grab_set()
        except tk.TclError:
            pass

    @staticmethod
    def _market_detail_geometry(win, width, height):
        sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
        width = min(int(width), max(320, sw - 40))
        height = min(int(height), max(320, sh - 80))
        x = max(0, (sw - width) // 2)
        y = max(0, (sh - height) // 2)
        return f"{width}x{height}+{x}+{y}"

    def _market_detail_tree_wheel(self, tree, event):
        steps = _wheel_steps(getattr(event, "delta", 0))
        if not steps:
            return None
        try:
            tree.yview_scroll(-steps * 3, "units")
        except tk.TclError:
            pass
        return "break"

    def _market_close_detail(self):
        win = getattr(self, "market_detail", None)
        self.market_detail = None
        self.market_detail_row = None
        self.market_compare_token += 1
        self.market_compare_data = None
        self.market_detail_photo = None
        self.market_detail_photo_caption = None
        self.market_detail_goal_btn = None
        self.market_detail_compare_tree = None
        self.market_detail_summary = None
        self.market_detail_best_range = None
        self.market_detail_hide_var = None
        if win is not None:
            try:
                win.grab_release()
            except Exception:
                pass
            try:
                win.destroy()
            except Exception:
                pass
            try:
                self.app.root.focus_force()
            except tk.TclError:
                pass

            def _focus_search():
                try:
                    entry = getattr(self, "market_search_entry", None)
                    if entry is not None and entry.winfo_exists():
                        entry.focus_set()
                except tk.TclError:
                    pass

            try:
                self.app.root.after(40, _focus_search)
            except tk.TclError:
                pass
            _focus_root_soon(self.app.root)

    def _market_goal_from_detail(self):
        row = getattr(self, "market_detail_row", None)
        if not row:
            return
        name = row.get("item_name") or ""
        avg = int(round(float(row.get("avg_price") or 0)))
        if not name or avg <= 0:
            self.app.toast("У этой позиции нет средней цены для цели.", C_AMBER)
            return
        k = self.app.kassa
        k.set_setting("goal_title", name)
        k.set_setting("goal_amount", str(avg))
        self._update_goal()
        btn = getattr(self, "market_detail_goal_btn", None)
        if btn is not None:
            try:
                btn.config(text="Цель уже выбрана", state="disabled")
            except tk.TclError:
                pass
        self.app.toast(f"Цель: {name} — {fmt_money(avg)}", C_GREEN)

    def _market_clear_selection(self):
        self.market_preview = None
        self.market_selected_key = None

    def _market_start_compare(self, row):
        self.market_compare_token += 1
        token = self.market_compare_token
        item_name = row.get("item_name") or ""
        category = row.get("category")
        server = self._market_server()
        self.market_compare_data = None
        tree = getattr(self, "market_detail_compare_tree", None)
        if tree is not None:
            try:
                tree.delete(*tree.get_children())
            except tk.TclError:
                pass
        summary = getattr(self, "market_detail_summary", None)
        if summary is not None:
            try:
                summary.config(text=f"Сравниваю «{item_name}» по серверам…")
            except tk.TclError:
                pass
        range_lbl = getattr(self, "market_detail_best_range", None)
        if range_lbl is not None:
            try:
                range_lbl.config(text="Сравниваю…")
            except tk.TclError:
                pass
        threading.Thread(target=self._market_compare_worker,
                         args=(token, item_name, category, server),
                         daemon=True).start()

    def _market_compare_worker(self, token, item_name, category, server):
        try:
            rows = self.app.kassa.market_compare_bg(item_name, category)
            self.ui_q.put(("market_compare", token, {
                "rows": rows, "item_name": item_name, "server": server}))
        except Exception as exc:
            self.ui_q.put(("market_compare", token, {
                "error": str(exc), "item_name": item_name, "server": server}))

    def _handle_market_compare(self, token, data):
        if token != getattr(self, "market_compare_token", None):
            return
        win = getattr(self, "market_detail", None)
        tree = getattr(self, "market_detail_compare_tree", None)
        if win is None or tree is None:
            return
        try:
            if not win.winfo_exists() or not tree.winfo_exists():
                return
        except tk.TclError:
            return
        if data.get("error"):
            self.market_compare_data = None
            summary = getattr(self, "market_detail_summary", None)
            if summary is not None:
                try:
                    summary.config(text=f"Не удалось сравнить: {data['error']}")
                except tk.TclError:
                    pass
            range_lbl = getattr(self, "market_detail_best_range", None)
            if range_lbl is not None:
                try:
                    range_lbl.config(text="—")
                except tk.TclError:
                    pass
            return
        self.market_compare_data = data
        self._market_compare_render()

    def _market_compare_render(self):
        data = getattr(self, "market_compare_data", None)
        if not data:
            return
        tree = getattr(self, "market_detail_compare_tree", None)
        if tree is None:
            return
        try:
            if not tree.winfo_exists():
                return
        except tk.TclError:
            return
        try:
            tree.delete(*tree.get_children())
        except tk.TclError:
            return
        server = data.get("server") or self._market_server()
        item_name = data.get("item_name") or ""
        rows_map = {}
        for row in data.get("rows") or []:
            code = row.get("server_id")
            if code:
                rows_map[code] = row
        base = int((rows_map.get(server) or {}).get("avg_price") or 0)
        hide_var = getattr(self, "market_detail_hide_var", None)
        hide_empty = bool(hide_var.get()) if hide_var is not None else False
        prices = [int(r.get("avg_price") or 0) for r in rows_map.values()
                  if int(r.get("avg_price") or 0) > 0]
        cheapest = min(prices) if prices else 0
        priciest = max(prices) if prices else 0
        shown = 0
        ordered = sorted(MARKET_SERVERS, key=lambda s: 0 if s[0] == server else 1)
        for code, city in ordered:
            row = rows_map.get(code)
            if row is None and hide_empty:
                continue
            marker = "★ " if code == server else ""
            if row is None:
                tree.insert("", "end", values=(
                    marker + city, "—", "—", "—", "—", "—", "—"), tags=("na",))
                shown += 1
                continue
            avg = int(row.get("avg_price") or 0)
            if base and avg:
                if avg == base:
                    pct_text, sum_text = "0.0%", "0 $"
                else:
                    pct_text = f"{(avg - base) / base * 100:+.1f}%"
                    sum_text = fmt_signed_money(avg - base)
            else:
                pct_text = sum_text = "—"
            tags = ()
            if prices:
                if avg == cheapest:
                    tags = ("cheapest",)
                elif avg == priciest:
                    tags = ("priciest",)
            tree.insert("", "end", values=(
                marker + city, fmt_money(avg),
                fmt_money(row.get("min_price") or 0),
                fmt_money(row.get("max_price") or 0),
                fmt(row.get("listings_count") or 0),
                pct_text, sum_text), tags=tags)
            shown += 1
        if not rows_map:
            text = (f"«{item_name}» пока есть только на "
                    f"{MARKET_SERVER_LABEL.get(server, server)} — другие серверы "
                    "ещё не собраны. Нажми «Обновить все сервера» на вкладке.")
        elif not shown:
            text = f"«{item_name}»: других серверов с продажами пока нет."
        else:
            cheap_codes = [MARKET_SERVER_LABEL.get(code, code)
                           for code, _c in MARKET_SERVERS
                           if code in rows_map
                           and int(rows_map[code].get("avg_price") or 0) == cheapest
                           and cheapest > 0]
            pricey_codes = [MARKET_SERVER_LABEL.get(code, code)
                            for code, _c in MARKET_SERVERS
                            if code in rows_map
                            and int(rows_map[code].get("avg_price") or 0) == priciest
                            and priciest > 0]
            parts = []
            if cheap_codes:
                parts.append(f"дешевле всего: {', '.join(cheap_codes[:3])} — "
                             f"{fmt_money(cheapest)}")
            if pricey_codes:
                parts.append(f"дороже всего: {', '.join(pricey_codes[:3])} — "
                             f"{fmt_money(priciest)}")
            text = (f"«{item_name}» · серверов с ценами: {len(rows_map)}"
                    + (" · " + " · ".join(parts) if parts else ""))
        summary = getattr(self, "market_detail_summary", None)
        if summary is not None:
            try:
                summary.config(text=text)
            except tk.TclError:
                pass
        range_lbl = getattr(self, "market_detail_best_range", None)
        if range_lbl is not None:
            priced = [(code, int(rows_map[code].get("avg_price") or 0))
                      for code, _city in MARKET_SERVERS
                      if code in rows_map
                      and int(rows_map[code].get("avg_price") or 0) > 0]
            if priced:
                min_avg = min(value for _code, value in priced)
                max_avg = max(value for _code, value in priced)
                min_city = MARKET_SERVER_LABEL.get(
                    next(code for code, value in priced if value == min_avg), "")
                max_city = MARKET_SERVER_LABEL.get(
                    next(code for code, value in priced if value == max_avg), "")
                diff_pct = ((max_avg - min_avg) / min_avg * 100
                            if min_avg > 0 else 0.0)
                if min_avg == max_avg:
                    range_text = f"{min_city} — {fmt_money(min_avg)} (0.0%)"
                else:
                    range_text = (
                        f"{min_city} {fmt_money(min_avg)} → "
                        f"{max_city} {fmt_money(max_avg)} · {diff_pct:.1f} %")
            else:
                range_text = "—"
            try:
                range_lbl.config(text=range_text)
            except tk.TclError:
                pass

    # --- миниатюры из локального кеша ---
    @staticmethod
    def _thumb_urls(urls):
        if isinstance(urls, (list, tuple)):
            items = urls
        else:
            items = [urls]
        result = []
        for url in items:
            text = str(url or "").strip()
            if text and text not in result:
                result.append(text)
        return result

    def _market_request_thumb(self, label, urls, category, size=64, box=None):
        self.market_token_seq += 1
        token = f"m{self.market_token_seq}"
        label._market_token = token
        try:
            label._market_box = tuple(int(v) for v in (box or (size, size)))
        except Exception:
            label._market_box = (int(size), int(size))
        urls = self._thumb_urls(urls)
        note = getattr(label, "_market_note", None)
        loading = getattr(label, "_market_loading", "")
        try:
            label.configure(image="", text="")
        except tk.TclError:
            return
        if note is not None:
            try:
                note.configure(text="")
            except tk.TclError:
                pass
        if not urls:
            urls = [""]   # кеш отдаст стилизованную заглушку категории
        if loading:
            try:
                label.configure(text=loading)
            except tk.TclError:
                return
            if note is not None:
                try:
                    note.configure(text="Загрузка фото…")
                except tk.TclError:
                    pass
        if self.market_images is None:
            try:
                label.configure(text="Фото\nнедоступно")
            except tk.TclError:
                pass
            if note is not None:
                try:
                    note.configure(text="Кеш фото не подключён")
                except tk.TclError:
                    pass
            return
        q = self.market_img_q

        def done(image, found=False, target=label, expected=token, queue_obj=q):
            try:
                queue_obj.put((target, expected, image, bool(found)))
            except Exception:
                pass

        try:
            self.market_img_pending = getattr(
                self, "market_img_pending", 0) + 1
            self.market_images.load_async(urls, size, category or "items",
                                          None, done)
            if getattr(self, "market_img_job", None) is None:
                self.market_img_job = self.app.root.after(
                    40, self._market_poll_images)
        except Exception:
            self.market_img_pending = max(
                0, getattr(self, "market_img_pending", 0) - 1)

    @staticmethod
    def _market_photo_for_label(image, box, found, contain=False):
        """Вписать кешированную миниатюру в рамку: contain без обрезки или crop-fill."""
        _load_pil()
        if image is None or not box or Image is None:
            return image
        try:
            bw, bh = int(box[0]), int(box[1])
            if not contain and not found and (
                    image.width, image.height) == (bw, bh):
                return image
            img = image.convert("RGBA")
            sw, sh = img.size
            if contain or not found:
                canvas = Image.new("RGBA", (bw, bh), _rgb(C_CARD2) + (255,))
                thumb = img.copy()
                thumb.thumbnail((bw, bh), _lanczos())
                canvas.alpha_composite(
                    thumb, ((bw - thumb.width) // 2,
                            (bh - thumb.height) // 2))
                return canvas
            if (sw, sh) == (bw, bh):
                return img
            if found and sw > 0 and sh > 0:
                target = bw / float(bh)
                current = sw / float(sh)
                if current < target:
                    new_h = max(1, int(round(sw / target)))
                    top = max(0, (sh - new_h) // 2)
                    img = img.crop((0, top, sw, top + new_h))
                elif current > target:
                    new_w = max(1, int(round(sh * target)))
                    left = max(0, (sw - new_w) // 2)
                    img = img.crop((left, 0, left + new_w, sh))
                return img.resize((bw, bh), Image.LANCZOS)
            canvas = Image.new("RGBA", (bw, bh), C_CARD2)
            thumb = img.copy()
            thumb.thumbnail((bw, bh), Image.LANCZOS)
            canvas.alpha_composite(
                thumb, ((bw - thumb.width) // 2, (bh - thumb.height) // 2))
            return canvas
        except Exception:
            return image

    def _market_poll_images(self):
        _load_pil()
        self.market_img_job = None
        if not hasattr(self, "market_img_q"):
            return
        processed = 0
        while processed < 24:
            try:
                label, token, image, found = self.market_img_q.get(block=False)
            except queue.Empty:
                break
            processed += 1
            self.market_img_pending = max(
                0, getattr(self, "market_img_pending", 0) - 1)
            if label is None:
                continue
            try:
                if not label.winfo_exists():
                    continue
                if getattr(label, "_market_token", None) != token:
                    continue
                note = getattr(label, "_market_note", None)
                if image is None or ImageTk is None:
                    label.configure(image="", text="Фото\nнедоступно")
                    if note is not None:
                        note.configure(text="Не удалось показать фото")
                    continue
                box = getattr(label, "_market_box", None)
                fitted = self._market_photo_for_label(
                    image, box, bool(found),
                    contain=bool(getattr(label, "_market_contain", False)))
                photo = ImageTk.PhotoImage(fitted if fitted is not None else image)
                label.configure(image=photo, text="")
                label.image = photo
                if note is not None:
                    note.configure(text="" if found else
                                   "Фото не найдено — показана заглушка")
            except Exception:
                pass
        try:
            if self.app.root.winfo_exists() and (
                    processed >= 24
                    or getattr(self, "market_img_pending", 0) > 0):
                self.market_img_job = self.app.root.after(
                    50, self._market_poll_images)
        except tk.TclError:
            pass

    # --- фото-каталог Wiki в фоне ---
    def _market_maybe_start_wiki(self):
        _load_image_cache()
        if not hasattr(self, "market_wiki_lbl"):
            return
        k = self.app.kassa
        try:
            count = k.wiki_images_count()
        except Exception:
            count = 0
        if count == 0:
            # Пустая база: мгновенно поднимаем стартовый каталог из seed.
            try:
                if k.wiki_images_load_seed():
                    count = k.wiki_images_count()
                    if self.current_page == "market" and self._market_view_ready:
                        self._market_load()
            except Exception:
                pass
        try:
            updated = k.wiki_images_updated()
        except Exception:
            updated = None
        self._market_update_wiki_label(count, updated)
        fresh = False
        if count and updated:
            try:
                fresh = (datetime.now() - datetime.strptime(updated, TS) <
                         timedelta(hours=IMAGE_WIKI_REFRESH_HOURS))
            except ValueError:
                fresh = False
        if (fresh or getattr(self, "_wiki_running", False)
                or sync_catalog_images is None):
            return
        if time.monotonic() < getattr(self, "_wiki_retry_at", 0.0):
            return
        self._market_start_wiki()

    def _market_start_wiki(self):
        _load_image_cache()
        if getattr(self, "_wiki_running", False) or sync_catalog_images is None:
            return
        self._wiki_running = True
        self._wiki_retry_at = time.monotonic() + 600.0
        self._wiki_token = getattr(self, "_wiki_token", 0) + 1
        token = self._wiki_token
        if hasattr(self, "market_wiki_btn"):
            self.market_wiki_btn.config(state="disabled")
        self.ui_q.put(("wiki", token, "status", "Фото: обновляю…"))
        threading.Thread(target=self._market_wiki_worker, args=(token,),
                         daemon=True).start()

    def _market_wiki_refresh(self):
        """Ручное обновление фото-каталога и категории «Одежда» в фоне."""
        _load_image_cache()
        if getattr(self, "_wiki_running", False):
            return
        if sync_catalog_images is None:
            self.market_wiki_lbl.config(text="Фото: нет", fg=C_DIM)
            return
        try:
            # Ручное обновление каталога требует повторной разметки при старте.
            self.app.kassa.set_setting("catalog_migrated_v", "")
        except Exception:
            pass
        self._market_start_wiki()

    def _market_wiki_worker(self, token):
        _load_image_cache()
        try:
            def status(text):
                self.ui_q.put(("wiki", token, "status", text))

            mapping = sync_catalog_images(max_pages=20, status=status)
            saved = 0
            if mapping:
                saved = self.app.kassa.wiki_images_save_bg(mapping)
                try:
                    save_clothes_seed(mapping)
                except Exception:
                    pass
            # Явно переносим совпавшую одежду items -> «Одежда» в market_prices.
            self.app.kassa.market_tag_clothes_bg()
            count, updated = self.app.kassa.wiki_status_bg()
            self.ui_q.put(("wiki", token, "done", (saved, count, updated)))
        except Exception as exc:
            self.ui_q.put(("wiki", token, "error", str(exc)))

    def _market_update_wiki_label(self, count, updated):
        if not hasattr(self, "market_wiki_lbl"):
            return
        if count:
            self.market_wiki_lbl.config(text=f"Фото: {fmt(count)}", fg=C_DIM)
        else:
            self.market_wiki_lbl.config(text="Фото: нет", fg=C_DIM)

    def _handle_wiki(self, token, kind, payload):
        if token != getattr(self, "_wiki_token", None):
            return
        if not hasattr(self, "market_wiki_lbl") or not self.market_wiki_lbl.winfo_exists():
            return
        if kind == "status":
            text = str(payload or "")
            for prefix in ("Фото-каталог Wiki: ", "Фото-каталог: ", "Фото: "):
                if text.startswith(prefix):
                    text = text[len(prefix):]
                    break
            text = f"Фото: {text}"
            if len(text) > 14:
                text = text[:13] + "…"
            self.market_wiki_lbl.config(text=text, fg=C_MUTED)
        elif kind == "done":
            self._wiki_running = False
            if hasattr(self, "market_wiki_btn"):
                self.market_wiki_btn.config(state="normal")
            saved, count, updated = payload
            self._market_update_wiki_label(count, updated)
            if self.current_page == "market":
                self._market_load()
        elif kind == "error":
            self._wiki_running = False
            self._wiki_retry_at = time.monotonic() + 120.0
            if hasattr(self, "market_wiki_btn"):
                self.market_wiki_btn.config(state="normal")
            self.market_wiki_lbl.config(text="Фото: нет", fg=C_DIM)

    # --- оформление: 3 пресета, цветовой круг и слоты темы ---
    def _build_theme(self):
        _load_color_picker()
        page = tk.Frame(self.pages_host, bg=C_BG)
        self.pages["theme"] = page
        outer = ScrollFrame(page)
        outer.pack(fill="both", expand=True, padx=(24, 10), pady=(6, 0))
        box = tk.Frame(outer.inner, bg=C_BG)
        box.pack(fill="both", expand=True, padx=(0, 14), pady=(0, 24))

        saved = load_theme(self.app.kassa)
        self._theme_preset = saved.get("preset", "custom")
        self._theme_values = {
            field: list(_theme_rgb(saved[field])) for field, _label in THEME_FIELDS}
        self._theme_updating = False
        self._theme_active_field = THEME_FIELDS[0][0]
        self._theme_preset_cards = {}
        self._theme_preset_canvases = {}
        self._theme_slot_rows = {}
        self._theme_slot_swatches = {}
        self._theme_slot_hex = {}
        self._theme_save_job = None
        self._theme_picker = None

        head_card, hi = card(box)
        head_card.pack(fill="x", pady=(0, 14))
        SLabel(hi, text="ОФОРМЛЕНИЕ", bg=C_CARD, fg=C_DIM,
               font=(F, 11, "bold")).pack(anchor="w")
        SLabel(hi, text="Три пресета применяются в один клик. Свой цвет выбери "
                        "слотом слева и кругом/пипеткой справа: предпросмотр и "
                        "сохранение в конфиг/БД идут сразу, а кнопка внизу "
                        "перезапускает окно с новой темой.",
               bg=C_CARD, fg=C_MUTED, font=(F, 11), justify="left",
               wraplength=760).pack(anchor="w", pady=(4, 0))

        presets_card, pi = card(box)
        presets_card.pack(fill="x", pady=(0, 14))
        SLabel(pi, text="ПРЕСЕТЫ ТЕМЫ", bg=C_CARD, fg=C_DIM,
               font=(F, 11, "bold")).pack(anchor="w")
        self._theme_preset_hint = SLabel(pi, text="", bg=C_CARD, fg=C_MUTED,
                                         font=(F, 11))
        row = tk.Frame(pi, bg=C_CARD)
        row.pack(fill="x", pady=(8, 0))
        for key in THEME_PRESETS:
            cell = tk.Frame(row, bg=C_CARD, cursor="hand2")
            cell.pack(side="left", padx=(0, 12))
            canvas = tk.Canvas(cell, width=210, height=160, bg=C_CARD,
                               highlightthickness=0, bd=0, cursor="hand2")
            canvas.pack()
            canvas.bind("<Button-1>",
                        lambda _e, k=key: self._theme_load_preset(k))
            self._theme_preset_cards[key] = cell
            self._theme_preset_canvases[key] = canvas
        self._theme_preset_hint.pack(anchor="w", pady=(7, 0))

        edit_card, ei = card(box)
        edit_card.pack(fill="x", pady=(0, 14))
        SLabel(ei, text="ЦВЕТА ТЕМЫ", bg=C_CARD, fg=C_DIM,
               font=(F, 11, "bold")).pack(anchor="w")
        body_row = tk.Frame(ei, bg=C_CARD)
        body_row.pack(fill="x", pady=(10, 0))

        slots = tk.Frame(body_row, bg=C_CARD)
        slots.pack(side="left", anchor="n", padx=(0, 18))
        for field, label in THEME_FIELDS:
            slot_row = tk.Frame(slots, bg=C_CARD2, padx=10, pady=9,
                                cursor="hand2", highlightthickness=2,
                                highlightbackground=C_CARD2)
            slot_row.pack(fill="x", pady=(0, 8))
            swatch = tk.Frame(slot_row, bg="#000000", width=42, height=28,
                              highlightthickness=1, highlightbackground=C_LINE)
            swatch.pack(side="left")
            swatch.pack_propagate(False)
            info = tk.Frame(slot_row, bg=C_CARD2)
            info.pack(side="left", padx=(10, 0))
            name_lbl = tk.Label(info, text=label, bg=C_CARD2, fg=C_TEXT,
                                font=(F, 12, "bold"), anchor="w")
            name_lbl.pack(anchor="w")
            hex_lbl = tk.Label(info, text="#000000", bg=C_CARD2, fg=C_DIM,
                               font=(F, 10), anchor="w")
            hex_lbl.pack(anchor="w")
            for widget in (slot_row, swatch, info, name_lbl, hex_lbl):
                widget.bind("<Button-1>",
                            lambda _e, f=field: self._theme_select_field(f))
            self._theme_slot_rows[field] = slot_row
            self._theme_slot_swatches[field] = swatch
            self._theme_slot_hex[field] = hex_lbl

        picker_host = tk.Frame(body_row, bg=C_CARD)
        picker_host.pack(side="left", anchor="n", fill="x", expand=True)
        if ColorPicker is not None:
            active = self._theme_active_field
            r, g, b = self._theme_values[active]
            self._theme_picker = ColorPicker(
                picker_host, color="#%02X%02X%02X" % (r, g, b),
                on_change=self._theme_picker_changed, size=220,
                bg=C_CARD, card=C_CARD, fg=C_TEXT, muted=C_MUTED,
                line=C_LINE, accent=C_ACCENT)
            self._theme_picker.pack(anchor="n")
        else:
            SLabel(picker_host, text="Модуль color_picker.py не найден — "
                                     "цветовой круг недоступен.",
                   bg=C_CARD, fg=C_AMBER, font=(F, 11), wraplength=360,
                   justify="left").pack(anchor="w")

        preview_wrap = tk.Frame(ei, bg=C_CARD)
        preview_wrap.pack(fill="x", pady=(12, 0))
        SLabel(preview_wrap, text="ПРЕДПРОСМОТР (ОБНОВЛЯЕТСЯ СРАЗУ)",
               bg=C_CARD, fg=C_DIM, font=(F, 11, "bold")).pack(anchor="w")
        self._theme_preview = tk.Frame(preview_wrap, bg="#0A0A0E", padx=14,
                                       pady=12, highlightthickness=1,
                                       highlightbackground=C_LINE)
        self._theme_preview.pack(fill="x", pady=(6, 0))
        self._theme_preview_card = tk.Frame(
            self._theme_preview, bg="#121218", padx=12, pady=10,
            highlightthickness=1, highlightbackground=C_LINE)
        self._theme_preview_card.pack(side="left", fill="both", expand=True)
        self._theme_preview_title = tk.Label(
            self._theme_preview_card, text="Заголовок карточки", bg="#121218",
            fg="#F4F4F5", font=(F, 12, "bold"), anchor="w")
        self._theme_preview_title.pack(anchor="w")
        self._theme_preview_text = tk.Label(
            self._theme_preview_card,
            text="Текст интерфейса и подписи на фоне карточки",
            bg="#121218", fg="#F4F4F5", font=(F, 10), anchor="w")
        self._theme_preview_text.pack(anchor="w", pady=(2, 0))
        self._theme_preview_btn = tk.Label(
            self._theme_preview, text="Акцентная кнопка", bg="#E11D48",
            fg="#FFFFFF", font=(F, 10, "bold"), padx=14, pady=8)
        self._theme_preview_btn.pack(side="left", padx=(12, 0))

        self.theme_status = SLabel(ei, text="", bg=C_CARD, fg=C_MUTED,
                                   font=(F, 11), wraplength=760, justify="left",
                                   anchor="w")
        self.theme_status.pack(anchor="w", pady=(12, 8))
        actions = tk.Frame(ei, bg=C_CARD)
        actions.pack(fill="x")
        RButton(actions, text="Применить и перезапустить",
                style="Accent.TButton",
                command=self._theme_apply).pack(side="left")
        RButton(actions, text="Сбросить на «По умолчанию»",
                style="Ghost.TButton",
                command=self._theme_reset).pack(side="left", padx=(8, 0))
        self._build_overlay_constructor(box)
        self._theme_show(saved)

    def _build_overlay_constructor(self, box):
        _load_pil()
        cfg = self._ov_cfg = overlay_config_load(self.app.kassa)
        self._ov_updating = False
        self._ov_save_job = None
        self._ov_controls = {}
        self._ov_enabled_vars = {}
        self._ov_color_vars = {}
        self._ov_color_widgets = {}
        card_w, ci = card(box)
        card_w.pack(fill="x", pady=(0, 14))
        SLabel(ci, text="КОНСТРУКТОР МИНИ-ОВЕРЛЕЯ", bg=C_CARD, fg=C_DIM,
               font=(F, 11, "bold")).pack(anchor="w")
        SLabel(ci, text="Соберите игровой мини-оверлей под себя: включайте и "
                        "двигайте элементы, меняйте размеры, шрифт, цвета и "
                        "выравнивание. Предпросмотр обновляется сразу, а боевой "
                        "оверлей в игре рендерится по этим же настройкам.",
               bg=C_CARD, fg=C_MUTED, font=(F, 11), justify="left",
               wraplength=760).pack(anchor="w", pady=(4, 10))

        prev_wrap = tk.Frame(ci, bg="#0B0D10", highlightthickness=1,
                             highlightbackground=C_LINE)
        prev_wrap.pack(fill="x", pady=(0, 12))
        self._ov_preview_canvas = tk.Canvas(
            prev_wrap, width=700, height=300, bg="#0B0D10",
            highlightthickness=0, bd=0)
        self._ov_preview_canvas.pack(fill="x")
        self._ov_preview_canvas.bind(
            "<Configure>", lambda _e: None)

        SLabel(ci, text="ЭЛЕМЕНТЫ ОВЕРЛЕЯ (ВКЛЮЧЕНИЕ И ПОРЯДОК)",
               bg=C_CARD, fg=C_DIM, font=(F, 11, "bold")).pack(anchor="w")
        self._ov_rows_host = tk.Frame(ci, bg=C_CARD)
        self._ov_rows_host.pack(fill="x", pady=(6, 10))

        SLabel(ci, text="РАСПОЛОЖЕНИЕ И ВЫРАВНИВАНИЕ", bg=C_CARD, fg=C_DIM,
               font=(F, 11, "bold")).pack(anchor="w")
        self._ov_layout_var = tk.StringVar(value=cfg["layout"])
        lrow = tk.Frame(ci, bg=C_CARD)
        lrow.pack(fill="x", pady=(6, 0))
        SLabel(lrow, text="Расположение", bg=C_CARD, fg=C_MUTED,
               font=(F, 10), width=18, anchor="w").pack(side="left")
        Segmented(lrow, [("vertical", "Вертикально (списком)"),
                         ("inline", "Компактно в строку")],
                  self._ov_layout_var, command=self._ov_on_layout,
                  bg=C_CARD).pack(side="left", padx=(8, 0))
        self._ov_align_var = tk.StringVar(value=cfg["align"])
        arow = tk.Frame(ci, bg=C_CARD)
        arow.pack(fill="x", pady=(4, 0))
        SLabel(arow, text="Выравнивание текста", bg=C_CARD, fg=C_MUTED,
               font=(F, 10), width=18, anchor="w").pack(side="left")
        Segmented(arow, [("left", "Слева"), ("center", "По центру"),
                         ("right", "Справа")],
                  self._ov_align_var, command=self._ov_on_align,
                  bg=C_CARD).pack(side="left", padx=(8, 0))

        frow = tk.Frame(ci, bg=C_CARD)
        frow.pack(fill="x", pady=(8, 0))
        SLabel(frow, text="Шрифт оверлея", bg=C_CARD, fg=C_MUTED,
               font=(F, 10), width=18, anchor="w").pack(side="left")
        self._ov_font_var = tk.StringVar(
            value=OVERLAY_FONT_LABELS.get(cfg["font"], OVERLAY_FONTS[0][1]))
        Select(frow, self._ov_font_var,
               [label for _key, label in OVERLAY_FONTS],
               command=self._ov_on_font, width=360, height=34,
               bg=C_CARD).pack(side="left", padx=(8, 0))

        brow = tk.Frame(ci, bg=C_CARD)
        brow.pack(fill="x", pady=(8, 0))
        self._ov_bold_digits_var = tk.BooleanVar(value=cfg["bold_digits"])
        check_button(brow, "Жирные цифры и суммы", self._ov_bold_digits_var,
                     self._ov_on_bold).pack(side="left")
        self._ov_theme_colors_var = tk.BooleanVar(value=cfg["theme_colors"])
        check_button(brow, "Цвета по текущей теме программы",
                     self._ov_theme_colors_var,
                     self._ov_on_theme_colors).pack(side="left", padx=(16, 0))

        crow = tk.Frame(ci, bg=C_CARD)
        crow.pack(fill="x", pady=(8, 4))
        SLabel(crow, text="Свои цвета: фон / рамка / цифры",
               bg=C_CARD, fg=C_MUTED, font=(F, 10)).pack(side="left")
        for key, label in (("bg", "фон"), ("border", "рамка"),
                           ("accent", "цифры")):
            box_c = tk.Frame(crow, bg=C_CARD)
            box_c.pack(side="left", padx=(12, 0))
            swatch = tk.Label(box_c, text="", width=3, bg=cfg[key],
                              bd=0, relief="flat")
            swatch.pack(side="left", padx=(0, 4))
            var = tk.StringVar(value=cfg[key])
            self._ov_color_vars[key] = var
            entry = ttk.Entry(box_c, textvariable=var, width=8)
            entry.pack(side="left")
            entry.bind("<KeyRelease>",
                       lambda _e, k=key: self._ov_on_color(k))
            entry.bind("<FocusOut>",
                       lambda _e, k=key: self._ov_on_color(k))
            self._ov_color_widgets[key] = (entry, swatch)

        SLabel(ci, text="РАЗМЕРЫ, ОТСТУПЫ И СТИЛЬ", bg=C_CARD, fg=C_DIM,
               font=(F, 11, "bold")).pack(anchor="w", pady=(10, 4))
        sgrid = tk.Frame(ci, bg=C_CARD)
        sgrid.pack(fill="x")
        col_l = tk.Frame(sgrid, bg=C_CARD)
        col_l.pack(side="left", fill="x", expand=True, padx=(0, 14))
        col_r = tk.Frame(sgrid, bg=C_CARD)
        col_r.pack(side="left", fill="x", expand=True)

        def slider_row(parent, text, key, lo, hi, suffix=""):
            row = tk.Frame(parent, bg=C_CARD)
            row.pack(fill="x", pady=2)
            SLabel(row, text=text, bg=C_CARD, fg=C_MUTED, font=(F, 10),
                   anchor="w", width=22).pack(side="left")
            var = tk.IntVar(value=int(cfg[key]))
            lbl = SLabel(row, text=f"{int(cfg[key])}{suffix}", bg=C_CARD,
                         fg=C_TEXT, font=(F, 10, "bold"), width=7)
            lbl.pack(side="right")

            def changed(value, k=key, lb=lbl, sf=suffix):
                val = int(float(value))
                try:
                    lb.config(text=f"{val}{sf}")
                except tk.TclError:
                    pass
                self._ov_change(k, val)

            Slider(row, var, lo, hi, command=changed, width=170,
                   bg=C_CARD).pack(side="left", padx=(8, 0))
            self._ov_controls[key] = (var, lbl, suffix)

        slider_row(col_l, "Ширина окна", "width", 200, 650, " px")
        slider_row(col_l, "Внутренние отступы", "padding", 6, 32, " px")
        slider_row(col_l, "Скругление углов", "radius", 0, 24, " px")
        slider_row(col_l, "Прозрачность фона", "bg_opacity", 30, 100, "%")
        slider_row(col_r, "Размер подписей", "title_size", 9, 18, " px")
        slider_row(col_r, "Размер цифр", "digit_size", 11, 26, " px")
        slider_row(col_r, "Толщина рамки", "border_width", 0, 3, " px")

        foot = tk.Frame(ci, bg=C_CARD)
        foot.pack(fill="x", pady=(10, 0))
        RButton(foot, text="Сбросить оверлей по умолчанию",
                style="Ghost.TButton",
                command=self._ov_reset_default).pack(side="left")
        self._ov_status = SLabel(foot, text="", bg=C_CARD, fg=C_MUTED,
                                 font=(F, 10))
        self._ov_status.pack(side="left", padx=(12, 0))
        self._ov_sync_controls()

    def _ov_rebuild_rows(self):
        if not hasattr(self, "_ov_rows_host"):
            return
        try:
            if not self._ov_rows_host.winfo_exists():
                return
        except tk.TclError:
            return
        for child in self._ov_rows_host.winfo_children():
            child.destroy()
        self._ov_enabled_vars = {}
        labels = dict(OVERLAY_ELEMENTS)
        order = self._ov_cfg["order"]
        for index, key in enumerate(order):
            row = tk.Frame(self._ov_rows_host, bg=C_CARD2, padx=10, pady=6)
            row.pack(fill="x", pady=(0, 4))
            var = tk.BooleanVar(
                value=bool(self._ov_cfg["enabled"].get(key, True)))
            self._ov_enabled_vars[key] = var
            check_button(row, labels.get(key, key), var,
                         lambda k=key: self._ov_on_toggle(k),
                         bg=C_CARD2).pack(side="left")
            RButton(row, text="↓", style="Ghost.TButton", small=True,
                    command=lambda k=key: self._ov_move(k, 1)).pack(
                side="right", padx=(4, 0))
            RButton(row, text="↑", style="Ghost.TButton", small=True,
                    command=lambda k=key: self._ov_move(k, -1)).pack(
                side="right")

    def _ov_sync_controls(self):
        if not hasattr(self, "_ov_controls"):
            return
        cfg = self._ov_cfg
        self._ov_updating = True
        try:
            for key, (var, lbl, suffix) in self._ov_controls.items():
                var.set(int(cfg[key]))
                lbl.config(text=f"{int(cfg[key])}{suffix}")
            self._ov_font_var.set(
                OVERLAY_FONT_LABELS.get(cfg["font"], OVERLAY_FONTS[0][1]))
            self._ov_align_var.set(cfg["align"])
            self._ov_layout_var.set(cfg["layout"])
            self._ov_bold_digits_var.set(bool(cfg["bold_digits"]))
            self._ov_theme_colors_var.set(bool(cfg["theme_colors"]))
            for key, var in self._ov_color_vars.items():
                var.set(cfg[key])
            self._ov_apply_color_state()
        finally:
            self._ov_updating = False
        self._ov_rebuild_rows()
        self._ov_update_preview()

    def _ov_apply_color_state(self):
        if not hasattr(self, "_ov_theme_colors_var"):
            return
        custom = not bool(self._ov_theme_colors_var.get())
        for key, (entry, swatch) in self._ov_color_widgets.items():
            try:
                entry.configure(state="normal" if custom else "disabled")
                swatch.configure(bg=self._ov_cfg.get(key, "#000000"))
            except tk.TclError:
                pass

    def _ov_update_preview(self):
        if not hasattr(self, "_ov_preview_canvas"):
            return
        c = self._ov_preview_canvas
        try:
            if not c.winfo_exists():
                return
        except tk.TclError:
            return
        theme = None
        if self._ov_cfg.get("theme_colors", True) and hasattr(
                self, "_theme_values") and hasattr(self, "_theme_selected"):
            try:
                theme = self._theme_selected()
            except Exception:
                theme = None
        img = render_overlay_pil(self.app, self._ov_cfg, in_game=True,
                                 sample=True, theme=theme)
        if img is None:
            return
        _load_pil()
        if ImageTk is None:
            return
        try:
            iw, ih = img.size
            cw, ch = max(700, iw + 44), max(300, ih + 44)
            c.configure(width=cw, height=ch)
            c.delete("all")
            c.create_rectangle(0, 0, cw, ch, fill="#0E141B", outline="")
            c.create_rectangle(0, int(ch * 0.55), cw, ch,
                               fill="#1B262D", outline="")
            c.create_line(0, int(ch * 0.55), cw, int(ch * 0.55),
                          fill="#2B3A44", width=2)
            c.create_rectangle(14, 14, 68, 24, fill="#263B2E", outline="")
            c.create_rectangle(14, 28, 48, 33, fill="#5B8C6E", outline="")
            c.create_text(cw - 14, ch - 10, text="фон-имитация игры",
                          fill="#3E5361", font=(F, 9), anchor="se")
            photo = ImageTk.PhotoImage(img)
            self._ov_preview_photo = photo
            c.create_image(20, 20, anchor="nw", image=photo)
        except tk.TclError:
            pass

    def _ov_change(self, key, value):
        if getattr(self, "_ov_updating", False):
            return
        self._ov_cfg[key] = value
        self._ov_commit()

    def _ov_commit(self, rebuild=False):
        self._ov_cfg = normalize_overlay_config(self._ov_cfg)
        if rebuild:
            self._ov_rebuild_rows()
        self._ov_update_preview()
        self._ov_schedule_save()

    def _ov_schedule_save(self):
        job = getattr(self, "_ov_save_job", None)
        if job is not None:
            try:
                self.app.root.after_cancel(job)
            except Exception:
                pass
        self._ov_save_job = self.app.root.after(150, self._ov_save_now)

    def _ov_save_now(self):
        self._ov_save_job = None
        self._ov_cfg = overlay_config_save(self.app.kassa, self._ov_cfg)
        overlay = getattr(self.app, "overlay", None)
        if overlay is not None:
            try:
                overlay.reload_style()
            except Exception:
                pass
        if hasattr(self, "_ov_status"):
            try:
                self._ov_status.config(
                    text="Сохранено в конфиг/БД — оверлей обновлён.", fg=C_MUTED)
            except tk.TclError:
                pass

    def _ov_on_toggle(self, key):
        if getattr(self, "_ov_updating", False):
            return
        var = self._ov_enabled_vars.get(key)
        if var is None:
            return
        self._ov_cfg["enabled"][key] = bool(var.get())
        self._ov_commit()

    def _ov_move(self, key, delta):
        if getattr(self, "_ov_updating", False):
            return
        order = list(self._ov_cfg["order"])
        if key not in order:
            return
        index = order.index(key)
        other = index + delta
        if not (0 <= other < len(order)):
            return
        order[index], order[other] = order[other], order[index]
        self._ov_cfg["order"] = order
        self._ov_commit(rebuild=True)

    def _ov_on_layout(self):
        if getattr(self, "_ov_updating", False):
            return
        self._ov_cfg["layout"] = self._ov_layout_var.get()
        self._ov_commit()

    def _ov_on_align(self):
        if getattr(self, "_ov_updating", False):
            return
        self._ov_cfg["align"] = self._ov_align_var.get()
        self._ov_commit()

    def _ov_on_font(self, _value=None):
        if getattr(self, "_ov_updating", False):
            return
        self._ov_cfg["font"] = OVERLAY_FONT_KEYS.get(
            self._ov_font_var.get(), "inter")
        self._ov_commit()

    def _ov_on_bold(self):
        if getattr(self, "_ov_updating", False):
            return
        self._ov_cfg["bold_digits"] = bool(self._ov_bold_digits_var.get())
        self._ov_commit()

    def _ov_on_theme_colors(self):
        if getattr(self, "_ov_updating", False):
            return
        self._ov_cfg["theme_colors"] = bool(self._ov_theme_colors_var.get())
        self._ov_apply_color_state()
        self._ov_commit()

    def _ov_on_color(self, key):
        if getattr(self, "_ov_updating", False):
            return
        var = self._ov_color_vars.get(key)
        if var is None:
            return
        value = _theme_hex(var.get())
        if not value or value == self._ov_cfg.get(key):
            return
        self._ov_cfg[key] = value
        self._ov_apply_color_state()
        self._ov_commit()

    def _ov_reset_default(self):
        job = getattr(self, "_ov_save_job", None)
        if job is not None:
            try:
                self.app.root.after_cancel(job)
            except Exception:
                pass
            self._ov_save_job = None
        self._ov_cfg = overlay_default_config()
        self._ov_sync_controls()
        self._ov_schedule_save()

    def _theme_picker_color(self):
        r, g, b = self._theme_values[self._theme_active_field]
        return "#%02X%02X%02X" % (r, g, b)

    def _theme_show(self, theme, status=None):
        self._theme_preset = theme.get("preset", "custom")
        self._theme_values = {
            field: list(_theme_rgb(theme[field])) for field, _label in THEME_FIELDS}
        self._theme_refresh_widgets()
        if status:
            self.theme_status.config(text=status, fg=C_MUTED)
        else:
            name = THEME_PRESETS.get(theme.get("preset", ""), {}).get("label")
            self.theme_status.config(
                text=((f"Пресет «{name}». " if name else "Своя тема. ") +
                      "Изменения сразу сохраняются в конфиг и БД; «Применить и "
                      "перезапустить» обновит всё окно."), fg=C_MUTED)

    def _theme_refresh_widgets(self):
        if not hasattr(self, "_theme_slot_swatches"):
            return
        if getattr(self, "_theme_updating", False):
            return
        self._theme_updating = True
        try:
            for field, _label in THEME_FIELDS:
                r, g, b = self._theme_values[field]
                color = "#%02X%02X%02X" % (r, g, b)
                swatch = self._theme_slot_swatches.get(field)
                if swatch is not None:
                    swatch.configure(bg=color)
                hex_lbl = self._theme_slot_hex.get(field)
                if hex_lbl is not None:
                    hex_lbl.configure(text=color)
                slot_row = self._theme_slot_rows.get(field)
                if slot_row is not None:
                    slot_row.configure(
                        highlightbackground=(C_ACCENT
                                             if field == self._theme_active_field
                                             else C_CARD2))
            active = self._theme_preset
            self._theme_render_preset_cards()
            label = THEME_PRESETS.get(active, {}).get("label")
            hint = THEME_PRESETS.get(active, {}).get("hint")
            self._theme_preset_hint.config(
                text=(f"{label} · {hint}" if label else
                      "Своя тема — цвета заданы вручную"))
            picker = self._theme_picker
            if picker is not None:
                color = self._theme_picker_color()
                if picker.get_color() != color:
                    picker.set_color(color, notify=False)
            self._theme_update_preview()
        finally:
            self._theme_updating = False
        if (hasattr(self, "_ov_preview_canvas")
                and getattr(self, "_ov_cfg", {}).get("theme_colors", True)):
            try:
                self._ov_update_preview()
            except Exception:
                pass

    def _theme_render_preset_cards(self):
        if not hasattr(self, "_theme_preset_canvases"):
            return
        _load_pil()
        if ImageTk is None:
            return
        active = getattr(self, "_theme_preset", "")
        for key, canvas in self._theme_preset_canvases.items():
            try:
                img = render_theme_preset_card(key, key == active)
                if img is None:
                    continue
                photo = ImageTk.PhotoImage(img)
                canvas.delete("all")
                canvas.create_image(0, 0, anchor="nw", image=photo)
                canvas.image = photo
            except Exception:
                pass

    def _theme_update_preview(self):
        if not hasattr(self, "_theme_preview"):
            return
        def hex_of(field):
            r, g, b = self._theme_values[field]
            return "#%02X%02X%02X" % (r, g, b)
        bg, card = hex_of("bg"), hex_of("card")
        accent, text = hex_of("accent"), hex_of("text")
        line = _theme_mix(card, accent, 0.10)
        on_accent = "#09090B" if _theme_lum(accent) > 0.55 else "#FFFFFF"
        self._theme_preview.configure(bg=bg, highlightbackground=line)
        self._theme_preview_card.configure(bg=card, highlightbackground=line)
        self._theme_preview_title.configure(bg=card, fg=text)
        self._theme_preview_text.configure(bg=card, fg=text)
        self._theme_preview_btn.configure(bg=accent, fg=on_accent)

    def _theme_select_field(self, field):
        if field not in self._theme_values:
            return
        self._theme_active_field = field
        self._theme_refresh_widgets()

    def _theme_picker_changed(self, color):
        _load_color_picker()
        if getattr(self, "_theme_updating", False):
            return
        value = (_theme_hex(color) if parse_hex_color is None
                 else (parse_hex_color(color) or ""))
        if not value:
            return
        rgb = _theme_rgb(value)
        field = self._theme_active_field
        if tuple(self._theme_values[field]) == rgb:
            return
        self._theme_values[field] = list(rgb)
        self._theme_preset = self._theme_selected()["preset"]
        self._theme_refresh_widgets()
        self._theme_schedule_save()

    def _theme_schedule_save(self):
        if self._theme_save_job is not None:
            try:
                self.app.root.after_cancel(self._theme_save_job)
            except Exception:
                pass
        self._theme_save_job = self.app.root.after(250, self._theme_save_now)

    def _theme_save_now(self):
        self._theme_save_job = None
        if not hasattr(self, "_theme_values"):
            return
        save_theme(self._theme_selected(), self.app.kassa)
        if hasattr(self, "theme_status"):
            self.theme_status.config(
                text="Изменения сохранены в конфиг и БД. Нажми «Применить и "
                     "перезапустить», чтобы обновить всё окно.", fg=C_MUTED)

    def _theme_load_preset(self, key):
        preset = THEME_PRESETS.get(key)
        if not preset:
            return
        theme = normalize_theme(key)
        self._theme_show(theme)
        self._theme_apply()

    def _theme_selected(self):
        colors = {}
        for field, _label in THEME_FIELDS:
            r, g, b = self._theme_values[field]
            colors[field] = "#%02X%02X%02X" % (r, g, b)
        preset = next((key for key, item in THEME_PRESETS.items()
                       if all(colors[f] == item[f]
                              for f in ("bg", "card", "accent", "text"))),
                      "custom")
        return {"preset": preset, **colors}

    def _theme_apply(self):
        if self._theme_save_job is not None:
            try:
                self.app.root.after_cancel(self._theme_save_job)
            except Exception:
                pass
            self._theme_save_job = None
        theme = self._theme_selected()
        save_theme(theme, self.app.kassa)
        self.theme_status.config(text="Тема сохранена. Перезапускаю окно…",
                                 fg=C_GREEN)
        try:
            self.app.root.update_idletasks()
        except tk.TclError:
            pass
        self._restart_with_theme()

    def _theme_reset(self):
        self._theme_preset = DEFAULT_THEME_KEY
        self._theme_show(normalize_theme(DEFAULT_THEME_KEY))
        self._theme_apply()

    def _restart_with_theme(self):
        # PyInstaller --onefile передаёт дочерним процессам _PYI_*/TCL_LIBRARY/_MEIPASS2
        # на удаляемую _MEI-папку — чистим их, иначе новый .exe падает на init.tcl.
        for k in list(os.environ):
            if k.startswith("_PYI_") or k in (
                    "TCL_LIBRARY", "TK_LIBRARY", "TCLLIBPATH", "_MEIPASS2"):
                os.environ.pop(k, None)
        env = os.environ.copy()
        try:
            if getattr(sys, "frozen", False):
                os.startfile(sys.executable)
            else:
                subprocess.Popen([sys.executable] + sys.argv, env=env)
        except Exception as exc:
            self.theme_status.config(
                text=f"Тема сохранена, но перезапуск не удался: {exc}. "
                     "Закрой и открой программу вручную.", fg=C_AMBER)
            return
        self.app.root.destroy()
        sys.exit(0)

    def _build_settings(self):
        page = tk.Frame(self.pages_host, bg=C_BG)
        self.pages["settings"] = page
        outer = ScrollFrame(page)
        outer.pack(fill="both", expand=True, padx=(24, 10), pady=(6, 0))
        self._settings_scroll = outer
        box = tk.Frame(outer.inner, bg=C_BG)
        box.pack(fill="both", expand=True, pady=(0, 24))
        k = self.app.kassa

        # параметры запуска программы
        pc, pi = card(box)
        pc.pack(fill="x", pady=(0, 14))
        SLabel(pi, text="ПАРАМЕТРЫ ЗАПУСКА ПРОГРАММЫ", bg=C_CARD, fg=C_DIM,
                 font=(F, 11, "bold")).pack(anchor="w")
        SLabel(pi, text="Состояние окна при запуске", bg=C_CARD, fg=C_MUTED,
                 font=(F, 11)).pack(anchor="w", pady=(8, 4))
        self.start_window_var = tk.StringVar(
            value=launch_setting(k, "launch_window", "maximized"))
        if self.start_window_var.get() not in ("maximized", "tray"):
            self.start_window_var.set("maximized")
        Segmented(pi, [("maximized", "Развёрнуто"),
                       ("tray", "Свёрнуто в панель задач")],
                  self.start_window_var, command=self._on_start_window,
                  bg=C_CARD).pack(anchor="w")
        self.auto_var = tk.BooleanVar(value=autostart_enabled())
        check_button(pi, "Запускать вместе с Windows", self.auto_var,
                     self._on_autostart).pack(anchor="w", pady=(12, 10))
        SLabel(pi, text="Режим ожидания игры (Запуск с игрой / Без игры)",
                 bg=C_CARD, fg=C_MUTED, font=(F, 11)).pack(anchor="w", pady=(0, 4))
        self.game_mode_var = tk.StringVar(
            value="always" if launch_setting(k, "launch_with_game", "0") != "1"
            else "with_game")
        Segmented(pi, [("always", "Работать сразу при запуске"),
                       ("with_game",
                        "Запускать трекинг автоматически при старте GTA5.exe")],
                  self.game_mode_var, command=self._on_game_mode,
                  bg=C_CARD).pack(anchor="w")
        SLabel(pi, text="ВИД ПРОГРАММЫ", bg=C_CARD, fg=C_MUTED,
               font=(F, 11)).pack(anchor="w", pady=(12, 4))
        self.lite_var = tk.BooleanVar(
            value=k.get_setting("lite_mode", "0") == "1")
        check_button(pi, "Упрощённый режим — только база: обзор, операции, "
                         "настройки", self.lite_var,
                     self._on_lite_toggle).pack(anchor="w")

        # оверлей
        oc, oi = card(box)
        self.overlay_card = oc
        oc.pack(fill="x", pady=(0, 14))
        SLabel(oi, text="КАРТИНКА ПОВЕРХ ИГРЫ", bg=C_CARD, fg=C_DIM,
                 font=(F, 11, "bold")).pack(anchor="w")
        SLabel(oi, text="Маленькое окно с балансом в углу игры. Оно не мешает "
                          "играть: клики проходят сквозь него.",
                 bg=C_CARD, fg=C_MUTED, font=(F, 11), justify="left",
                 wraplength=700).pack(anchor="w", pady=(2, 10))
        self.overlay_var = tk.BooleanVar(value=k.get_setting("overlay_on", "0") == "1")
        check_button(oi, "Показывать баланс в игре", self.overlay_var,
                     self._on_overlay_toggle).pack(anchor="w")
        self.overlay_only_game_var = tk.BooleanVar(
            value=k.get_setting("overlay_only_game", "1") == "1")
        check_button(oi, "Показывать всплывающий оверлей только при активном "
                         "окне игры", self.overlay_only_game_var,
                     self._on_overlay_only_game).pack(anchor="w", pady=(6, 0))
        self.overlay_drag_enabled_var = tk.BooleanVar(
            value=k.get_setting("overlay_drag_enabled", "0") == "1")
        check_button(oi, "Разрешить перетаскивание оверлея мышкой",
                     self.overlay_drag_enabled_var,
                     self._on_overlay_drag_toggle).pack(anchor="w", pady=(6, 0))

        line = tk.Frame(oi, bg=C_CARD)
        line.pack(fill="x", pady=(10, 0))
        SLabel(line, text="Насколько видно", bg=C_CARD, fg=C_MUTED, font=(F, 11)).pack(
            side="left")
        self.opacity_var = tk.IntVar(value=int(k.get_setting("overlay_opacity", "85")))
        self.opacity_lbl = SLabel(line, text=f"{self.opacity_var.get()}%",
                                    bg=C_CARD, fg=C_TEXT, font=(F, 12), width=5)
        self.opacity_lbl.pack(side="left", padx=(10, 0))
        Slider(line, self.opacity_var, 20, 100, command=self._on_opacity,
               on_release=self._save_opacity, width=220,
               bg=C_CARD).pack(side="left", padx=(8, 0))

        line2 = tk.Frame(oi, bg=C_CARD)
        line2.pack(fill="x", pady=(10, 0))
        SLabel(line2, text="Где показывать", bg=C_CARD,
                      fg=C_MUTED, font=(F, 11)).pack(side="left")
        self.pos_var = tk.StringVar(value=normalize_overlay_position(
            k.get_setting("overlay_pos", OVERLAY_DEFAULT_POS)))
        pos = Select(line2, self.pos_var, list(OVERLAY_POSITION_OPTIONS),
                     command=self._on_position, width=220, height=34, bg=C_CARD)
        pos.pack(side="left", padx=(8, 0))
        RButton(oi, text="Задать положение оверлея на экране", style="Ghost.TButton",
                small=True, command=self._open_overlay_position).pack(
            anchor="w", pady=(10, 0))
        SLabel(oi, text="Если окна не видно — в GTA выбери режим экрана "
                          "«Полноэкранный в окне».",
                 bg=C_CARD, fg=C_DIM, font=(F, 10), justify="left",
                 wraplength=700).pack(anchor="w", pady=(8, 0))

        # лимит
        lc, li = card(box)
        self._limit_card = lc
        lc.pack(fill="x", pady=(0, 14))
        SLabel(li, text="ЛИМИТ РАСХОДОВ НА ДЕНЬ", bg=C_CARD, fg=C_DIM,
                 font=(F, 11, "bold")).pack(anchor="w")
        SLabel(li, text="Необязательно. Если потратил больше — в оверлее лимит "
                          "станет красным. Напиши 0, чтобы выключить.",
                 bg=C_CARD, fg=C_MUTED, font=(F, 11), justify="left",
                 wraplength=700).pack(anchor="w", pady=(2, 8))
        lim = tk.Frame(li, bg=C_CARD)
        lim.pack(fill="x")
        self.limit_var = tk.StringVar(value=k.get_setting("limit_day", "0"))
        ttk.Entry(lim, textvariable=self.limit_var, width=14).pack(side="left")
        RButton(lim, text="Сохранить", command=self._save_limit).pack(
            side="left", padx=(8, 0))

        # правила
        rc, ri = card(box)
        self.rules_card = rc
        rc.pack(fill="x", pady=(0, 14))
        SLabel(ri, text="ПРАВИЛА КАТЕГОРИЙ", bg=C_CARD, fg=C_DIM,
                 font=(F, 11, "bold")).pack(anchor="w")
        SLabel(ri, text="Например: если в предмете есть «sultan» — категория "
                          "«Продажа». Работает само.",
                 bg=C_CARD, fg=C_MUTED, font=(F, 11)).pack(anchor="w", pady=(2, 8))
        self.rules_tree = ttk.Treeview(ri, columns=("pattern", "category"),
                                       show="headings", height=4)
        self.rules_tree.heading("pattern", text="Если в предмете есть")
        self.rules_tree.heading("category", text="Категория")
        self.rules_tree.column("pattern", width=320)
        self.rules_tree.column("category", width=220)
        self.rules_tree.pack(fill="x")
        rf = tk.Frame(ri, bg=C_CARD)
        rf.pack(anchor="w", pady=(8, 0))
        RButton(rf, text="Добавить правило",
                   command=self._add_rule).pack(side="left")
        RButton(rf, text="Удалить", style="Danger.TButton",
                   command=self._delete_rule).pack(side="left", padx=(8, 0))

        # система
        sc, si = card(box)
        self._system_card = sc
        sc.pack(fill="x")
        SLabel(si, text="СИСТЕМА", bg=C_CARD, fg=C_DIM,
                 font=(F, 11, "bold")).pack(anchor="w")
        sb = tk.Frame(si, bg=C_CARD)
        sb.pack(fill="x", pady=(8, 0))
        RButton(sb, text="Сохранить таблицу в Excel (CSV)",
                   command=self._export).pack(side="left")
        RButton(sb, text="Сделать резервную копию", command=self._backup).pack(
            side="left", padx=(8, 0))
        RButton(sb, text="Открыть папку с данными",
                   command=lambda: os.startfile(BASE)).pack(side="left",
                                                            padx=(8, 0))
        SLabel(si, text="Горячие клавиши:  " + "   ·   ".join(
            HOTKEYS[i][2].replace("  ", " — ") for i in sorted(HOTKEYS)),
            bg=C_CARD, fg=C_MUTED, font=(F, 11), wraplength=700,
            justify="left").pack(anchor="w", pady=(10, 0))
        self.hk_warn = SLabel(si, text="", bg=C_CARD, fg=C_AMBER, font=(F, 11),
                                justify="left", anchor="w", wraplength=700)
        self.hk_warn.pack(anchor="w")
        SLabel(si, text=f"Majestic Helper v{VERSION} • Хранилище: локальная база данных",
               bg=C_CARD, fg=C_DIM, font=(F, 10)).pack(anchor="w", pady=(10, 0))

        # сброс данных
        dc, di = card(box)
        self.reset_card = dc
        dc.pack(fill="x", pady=(0, 14))
        SLabel(di, text="СБРОС ДАННЫХ", bg=C_CARD, fg=C_DIM,
                 font=(F, 11, "bold")).pack(anchor="w")
        SLabel(di, text="Удаляет API-ключ, цены маркетплейса, кеш фото и "
                        "историю операций. Программа вернётся в состояние "
                        "первого запуска.",
                 bg=C_CARD, fg=C_MUTED, font=(F, 11), justify="left",
                 wraplength=700).pack(anchor="w", pady=(2, 10))
        RButton(di, text="Сбросить все настройки, цены и API-ключ",
                kind="danger_solid",
                command=self._reset_everything).pack(anchor="w")

    # --- помощь ---
    def _build_help(self):
        page = tk.Frame(self.pages_host, bg=C_BG)
        self.pages["help"] = page
        outer = ScrollFrame(page)
        outer.pack(fill="both", expand=True, padx=(24, 10), pady=(6, 0))
        box = tk.Frame(outer.inner, bg=C_BG)
        box.pack(fill="both", expand=True, pady=(12, 24))
        box.columnconfigure(0, weight=1, uniform="help")
        box.columnconfigure(1, weight=1, uniform="help")
        wrap = 330

        def heading(parent, text):
            tk.Label(parent, text=text, bg=C_CARD, fg=C_ACCENT,
                     font=(F, 11, "bold"), anchor="w").pack(anchor="w",
                                                            pady=(0, 8))

        def bullet(parent, text, fg=None, marker="•"):
            fg = fg or C_TEXT
            line = tk.Frame(parent, bg=C_CARD)
            line.pack(fill="x", pady=3)
            tk.Label(line, text=marker, bg=C_CARD, fg=C_ACCENT,
                     font=(F, 13, "bold")).pack(side="left", anchor="n")
            tk.Label(line, text=text, bg=C_CARD, fg=fg, font=(F, 12),
                     justify="left", anchor="w", wraplength=wrap).pack(
                side="left", padx=(7, 0), fill="x")

        # Дисклеймер — на виду в самом верху вкладки «Помощь».
        disc_card, disc_body = card(box, 20)
        disc_card.grid(row=0, column=0, columnspan=2, sticky="nsew",
                       pady=(0, 14))
        tk.Label(disc_body, text="ДИСКЛЕЙМЕР", bg=C_CARD, fg=C_AMBER,
                 font=(F, 11, "bold"), anchor="w").pack(anchor="w", pady=(0, 6))
        tk.Label(disc_body, text=DISCLAIMER_TEXT, bg=C_CARD, fg=C_TEXT,
                 font=(F, 12), justify="left", anchor="w",
                 wraplength=690).pack(anchor="w")

        def badges(parent, combos):
            row = tk.Frame(parent, bg=C_CARD)
            row.pack(anchor="w", pady=(4, 2))
            for combo in combos:
                tk.Label(row, text=combo, bg=C_ACCENT, fg=C_ON_ACCENT,
                         font=("Consolas", 10, "bold"), padx=8, pady=3,
                         highlightthickness=1,
                         highlightbackground=C_ACCENT_HOVER).pack(
                    side="left", padx=(0, 6))

        def key_row(parent, combos, text):
            line = tk.Frame(parent, bg=C_CARD)
            line.pack(fill="x", pady=3)
            badges(line, combos)
            tk.Label(line, text=text, bg=C_CARD, fg=C_MUTED, font=(F, 12),
                     justify="left", anchor="w", wraplength=wrap).pack(
                anchor="w", pady=(2, 0))

        # 1. Быстрый старт
        c1, b1 = card(box, 20)
        c1.grid(row=1, column=0, sticky="nsew", padx=(0, 7), pady=(0, 14))
        heading(b1, "БЫСТРЫЙ СТАРТ ЗА 3 ШАГА")
        bullet(b1, "Записывай операции сам: сумма и что это было — на главной "
                   "странице или по Ctrl+Alt+M прямо в игре.", marker="1")
        bullet(b1, "История, лимиты и средний доход в час считаются по твоим "
                   "записям и времени в игре.", marker="2")
        bullet(b1, "Если запустишь GTA V — программа сама увидит игру и будет "
                   "считать онлайн. Все суммы ты вносишь сам: программа не "
                   "читает экран и память игры.", marker="3")
        bullet(b1, "Крестик прячет окно в трей — оверлей и трекер онлайна "
                   "продолжают работать.", fg=C_DIM)

        # 2. Учёт операций
        c2, b2 = card(box, 20)
        c2.grid(row=1, column=1, sticky="nsew", padx=(7, 0), pady=(0, 14))
        heading(b2, "ДОХОДЫ, РАСХОДЫ И БАНКОМАТ")
        bullet(b2, "На главной укажи сумму, тип (доход или расход), счёт "
                   "(наличные / банк), категорию и предмет — или нажми "
                   "Ctrl + Alt + M прямо в игре.")
        bullet(b2, "Перевод между своими счетами (банкомат) запиши через "
                   "«Записать вручную»: он не меняет итог и статистику.")
        bullet(b2, "В «Истории» можно искать, править и удалять записи, а также "
                   "экспортировать их в CSV и Excel.")
        bullet(b2, "Несколько профилей — отдельные балансы и история для "
                   "каждого персонажа; переключение в шапке окна.")
        bullet(b2, "Имущество (транспорт, недвижимость, бизнес) на вкладке "
                   "«Имущество» прибавляется к общему капиталу на главной.")

        # 3. Анализ цен
        c3, b3 = card(box, 20)
        c3.grid(row=2, column=0, sticky="nsew", padx=(0, 7), pady=(0, 14))
        heading(b3, "ЦЕНЫ ПО ВСЕМ 19 СЕРВЕРАМ")
        bullet(b3, "Бесплатный API-ключ: зарегистрируйся на сайте "
                   "majestic-rp.ru, получи ключ в личном кабинете и вставь его "
                   "на вкладке «Цены маркетплейса» → «Сохранить».")
        bullet(b3, "Обновление: выбери свой сервер RU1–RU19 и нажми «Обновить "
                   "сервер». Программа сама выдерживает паузу между запросами "
                   "и хранит цены в базе 10 минут.")
        bullet(b3, "Сравнение: нажми «Обновить все сервера» или открой "
                   "товар двойным кликом — увидишь среднюю, минимальную и "
                   "максимальную цену, разницу и где выгоднее покупать.")
        bullet(b3, "Цены приходят с официального публичного API majestic-rp.ru.",
               fg=C_DIM)

        # 4. Безопасность и горячие клавиши
        c4, b4 = card(box, 20)
        c4.grid(row=2, column=1, sticky="nsew", padx=(7, 0), pady=(0, 14))
        heading(b4, "БЕЗОПАСНОСТЬ И КЛАВИШИ")
        bullet(b4, "Это безопасно для аккаунта: программа не читает память "
                   "игры, не ставит драйверы и не вмешивается в GTA5.exe.")
        bullet(b4, "Программа не смотрит на экран и не читает уведомления: "
                   "только твои ручные записи, системный список процессов "
                   "Windows и публичный API majestic-rp.ru. Личные данные "
                   "никуда не отправляются.")
        tk.Label(b4, text="ГОРЯЧИЕ КЛАВИШИ", bg=C_CARD, fg=C_DIM,
                 font=(F, 10, "bold")).pack(anchor="w", pady=(8, 2))
        key_row(b4, ["Ctrl + Alt + N"], "открыть окно программы")
        key_row(b4, ["Ctrl + Alt + M"], "быстро записать операцию")
        key_row(b4, ["Ctrl + Alt + H"], "скрыть или показать оверлей в игре")

        footer = tk.Frame(box, bg=C_BG)
        footer.grid(row=3, column=0, columnspan=2, sticky="ew")
        tk.Label(footer, text=f"Majestic Helper v{VERSION} • Хранилище: локальная "
                              "база данных",
                 bg=C_BG, fg=C_DIM, font=(F, 10), justify="left",
                 wraplength=360).pack(side="left")
        RButton(footer, text="Понятно, на главную", style="Accent.TButton",
                command=lambda: self.show_page("home")).pack(side="right")
        guide_btn = RButton(footer, text="Показать стартовый гайд",
                            style="Ghost.TButton",
                            command=self._show_welcome_guide)
        guide_btn.configure(width=250)
        guide_btn.pack(side="right", padx=(0, 8))


    def _on_start_window(self):
        value = self.start_window_var.get()
        if value not in ("maximized", "tray"):
            value = "maximized"
        save_launch_setting(self.app.kassa, "launch_window", value)
        self.app.toast("Состояние окна при запуске сохранено", C_GREEN)

    def _on_autostart(self):
        on = bool(self.auto_var.get())
        try:
            set_autostart(on)
        except OSError as exc:
            self.auto_var.set(autostart_enabled())
            self.app.toast(f"Автозагрузка недоступна: {exc}", C_RED)
            return
        save_launch_setting(self.app.kassa, "launch_autostart",
                            "1" if on else "0")
        self.app.toast("Автозагрузка включена" if on
                       else "Автозагрузка выключена", C_GREEN)

    def _on_lite_toggle(self):
        on = bool(self.lite_var.get())
        self.app.kassa.set_setting("lite_mode", "1" if on else "0")
        self._lite = on
        self._apply_lite_mode()
        self.app.toast("Упрощённый режим включён" if on
                       else "Упрощённый режим выключен", C_GREEN)

    def _on_game_mode(self):
        with_game = self.game_mode_var.get() == "with_game"
        save_launch_setting(self.app.kassa, "launch_with_game",
                            "1" if with_game else "0")
        self.app.set_game_only(with_game)
        self.app.toast(
            "Трекинг включится автоматически при старте GTA5.exe" if with_game
            else "Трекинг работает сразу при запуске", C_GREEN)

    def _on_overlay_toggle(self):
        on = self.overlay_var.get()
        self.app.kassa.set_setting("overlay_on", "1" if on else "0")
        if getattr(self.app, "overlay", None):
            self.app.overlay.set_enabled(on)

    def _on_overlay_only_game(self):
        on = bool(self.overlay_only_game_var.get())
        self.app.kassa.set_setting("overlay_only_game", "1" if on else "0")
        if getattr(self.app, "overlay", None):
            self.app.overlay.only_game = on
            self.app.overlay.refresh()

    def _on_overlay_drag_toggle(self):
        on = bool(self.overlay_drag_enabled_var.get())
        self.app.kassa.set_setting("overlay_drag_enabled", "1" if on else "0")
        if getattr(self.app, "overlay", None):
            self.app.overlay.set_drag_enabled(on)

    def _open_overlay_position(self):
        overlay = getattr(self.app, "overlay", None)
        if overlay is None:
            return
        self.overlay_drag_enabled_var.set(True)
        self._on_overlay_drag_toggle()
        old = getattr(self.app, "_overlay_pos_dialog", None)
        if old is not None:
            try:
                old.close()
            except Exception:
                pass
        self.app._overlay_pos_dialog = OverlayPositionDialog(self.app, overlay)

    def _on_opacity(self, value):
        self.opacity_lbl.config(text=f"{int(float(value))}%")
        if getattr(self.app, "overlay", None):
            self.app.overlay.set_opacity(int(float(value)) / 100)

    def _save_opacity(self, _value=None):
        self.app.kassa.set_setting("overlay_opacity", str(self.opacity_var.get()))

    def _on_position(self, _event=None):
        name = normalize_overlay_position(self.pos_var.get())
        self.pos_var.set(name)
        self.app.kassa.set_setting("overlay_pos", name)
        overlay = getattr(self.app, "overlay", None)
        if overlay is not None:
            overlay.set_position(name)
        if name == OVERLAY_CUSTOM_POS and overlay is not None:
            self._open_overlay_position()

    def _save_limit(self):
        raw = "".join(c for c in self.limit_var.get() if c.isdigit())
        value = int(raw or 0)
        self.app.kassa.set_setting("limit_day", str(value))
        self.limit_var.set(str(value))
        self.app.after_change()
        self.app.toast("Лимит на день сохранён" if value
                       else "Лимит на день выключен", C_GREEN)

    def _reset_everything(self):
        self._confirm_dialog(
            "Сброс данных", "Сбросить всё?",
            "Вы уверены? Будут удалены ваш API-ключ, загруженные цены "
            "маркетплейса, кеш фото и история операций. Программа вернётся "
            "в состояние первого запуска.",
            "Да, очистить всё", self._do_full_reset)

    def _do_full_reset(self):
        app = self.app
        try:
            self._market_close_detail()
        except Exception:
            pass
        self.market_abort = True
        self.market_busy = False
        for attr in ("market_search_job", "market_render_job",
                     "market_tick_job"):
            job = getattr(self, attr, None)
            if job is not None:
                try:
                    app.root.after_cancel(job)
                except Exception:
                    pass
                setattr(self, attr, None)
        self.market_token = getattr(self, "market_token", 0) + 1
        self._wiki_token = getattr(self, "_wiki_token", 0) + 1
        self._wiki_running = False
        if hasattr(self, "market_wiki_btn"):
            self.market_wiki_btn.config(state="normal")
        self.market_q = queue.SimpleQueue()
        try:
            app.kassa.reset_all()
        except Exception:
            pass
        try:
            config_set("majestic_api_key", "")
            config_set("default_server_id", "RU1")
            config_set("launch_window", "maximized")
            config_set("launch_with_game", "0")
        except Exception:
            pass
        try:
            set_autostart(False)
        except Exception:
            pass
        img_dir = BASE / "cache" / "images"
        try:
            if img_dir.is_dir():
                for item in img_dir.iterdir():
                    try:
                        if item.is_file():
                            item.unlink()
                    except OSError:
                        pass
        except OSError:
            pass
        cache = getattr(self, "market_images", None)
        if cache is not None:
            try:
                with cache._lock:
                    cache._mem.clear()
                    cache._pending.clear()
            except Exception:
                pass
        if "market" in getattr(self, "_built_tabs", set()):
            self.market_key_editing = False
            self.market_key_var.set("")
            self.market_search_var.set("")
            self.market_filter_var.set("all")
            self.market_clothes_gender_var.set("all")
            self.market_clothes_type_var.set("all")
            self.market_clothes_gov_var.set(False)
            self._market_clothes_toggle(False)
            self.market_server_var.set(MARKET_SERVER_LABEL["RU1"])
            self.market_rows = []
            self._market_view_ready = False
            self.market_preview = None
            self.market_detail_photo = None
            try:
                self.market_tree.delete(*self.market_tree.get_children())
            except Exception:
                pass
            self._market_hover_iid = None
            self.market_table_note.config(text="")
            self._market_progress_reset()
            self.market_refresh_btn.config(state="normal")
            self.market_all_btn.config(state="normal")
            self.market_status.config(
                text="Данные очищены. Вставь API-ключ и обнови цены.", fg=C_MUTED)
            self._market_update_key_state()
            self._market_update_wiki_label(0, None)
        self.market_key_editing = False
        self.market_rows = []
        self._market_view_ready = False
        self.market_preview = None
        self.market_detail_photo = None
        self.limit_var.set("0")
        app.overlay.apply_settings()
        app.overlay.refresh()
        self.sync_settings()
        self._load_rules()
        self.refresh()
        self._market_load()
        app.toast("Настройки, цены и API-ключ очищены", C_GREEN)

    def _add_rule(self):
        root = self.app.root
        d, dbody = make_modal_window(root, "Новое правило",
                                     lambda: close_modal(d, root), topmost=True)
        d.resizable(False, False)
        outer, frm = card(dbody, 20)
        outer.pack(fill="both", expand=True)
        ttk.Label(frm, text="Новое правило", style="Card.TLabel",
                  font=(F, 15, "bold")).pack(anchor="w", pady=(0, 10))
        ttk.Label(frm, text="Если в предмете есть",
                  style="CardMuted.TLabel").pack(anchor="w")
        pattern = tk.StringVar()
        ttk.Entry(frm, textvariable=pattern, width=26).pack(fill="x", pady=(4, 10))
        ttk.Label(frm, text="Ставить категорию",
                  style="CardMuted.TLabel").pack(anchor="w")
        category = tk.StringVar(value=INCOME_CATS[0])
        Select(frm, category, sorted(set(INCOME_CATS + EXPENSE_CATS)),
               width=240, height=34, bg=C_CARD).pack(anchor="w", pady=(4, 0))

        def save():
            self.app.kassa.add_rule(pattern.get(), category.get().strip())
            self._load_rules()
            close_modal(d, root)
            self.app.toast("Правило добавлено", C_GREEN)

        bf = tk.Frame(frm, bg=C_CARD)
        bf.pack(fill="x", pady=(14, 0))
        RButton(bf, text="Сохранить", style="Accent.TButton",
                   command=save).pack(side="right")
        RButton(bf, text="Отмена",
                command=lambda: close_modal(d, root)).pack(side="right",
                                                           padx=(0, 8))
        OpForm._center(d)
        apply_dark_window_style(d, appwindow=False)
        d.grab_set()
        d.focus_force()

    def _delete_rule(self):
        selection = self.rules_tree.selection()
        if not selection:
            return
        self.app.kassa.delete_rule(self.rules_tree.item(selection[0])["values"][0])
        self._load_rules()
        self.app.toast("Правило удалено", C_GREEN)

    def _load_rules(self):
        if "settings" not in getattr(self, "_built_tabs", set()):
            return
        self.rules_tree.delete(*self.rules_tree.get_children())
        for r in self.app.kassa.rules():
            self.rules_tree.insert("", "end", values=(r["pattern"], r["category"]))

    def _backup(self):
        path = backup_db(self.app.kassa.path)
        if path:
            self.app.toast(f"Резервная копия создана: {Path(path).name}", C_GREEN)
        else:
            self.app.toast("База ещё пустая — копировать нечего", C_AMBER)

    # --- обновление ---
    def sync_settings(self):
        if "settings" not in getattr(self, "_built_tabs", set()):
            return
        k = self.app.kassa
        self.overlay_var.set(k.get_setting("overlay_on", "0") == "1")
        if hasattr(self, "overlay_only_game_var"):
            self.overlay_only_game_var.set(
                k.get_setting("overlay_only_game", "1") == "1")
        if hasattr(self, "overlay_drag_enabled_var"):
            self.overlay_drag_enabled_var.set(
                k.get_setting("overlay_drag_enabled", "0") == "1")
        self.opacity_var.set(int(k.get_setting("overlay_opacity", "85")))
        self.opacity_lbl.config(text=f"{self.opacity_var.get()}%")
        position = normalize_overlay_position(
            k.get_setting("overlay_pos", OVERLAY_DEFAULT_POS))
        self.pos_var.set(position)
        self.limit_var.set(k.get_setting("limit_day", "0"))
        if hasattr(self, "lite_var"):
            self.lite_var.set(k.get_setting("lite_mode", "0") == "1")
        self.auto_var.set(autostart_enabled())
        if hasattr(self, "start_window_var"):
            start_window = launch_setting(k, "launch_window", "maximized")
            self.start_window_var.set(
                start_window if start_window in ("maximized", "tray")
                else "maximized")
            self.game_mode_var.set(
                "with_game" if launch_setting(k, "launch_with_game", "0") == "1"
                else "always")
        self._load_rules()
        if self.app.hk_failed:
            self.hk_warn.config(
                text="Заняты другой программой: "
                     + ", ".join(HOTKEYS[i][2].split()[0] for i in self.app.hk_failed))
        else:
            self.hk_warn.config(text="")

    def refresh(self):
        self._refresh_common()
        self._logs_dirty = True
        self._stats_dirty = True
        self._online_dirty = True
        self._market_view_ready = False
        self._refresh_current_page()

    def _refresh_common(self):
        k = self.app.kassa
        cash, bank = k.balance("cash"), k.balance("bank")
        assets = k.assets_total()
        inc, exp, _ = k.today_stats()
        total = cash + bank + assets
        if hasattr(self, "kpi_cash"):
            self.kpi_cash.config(text=f"{fmt(cash)} $")
            self.kpi_cash_sub.config(text="Наличные на руках")
            self.kpi_bank.config(text=f"{fmt(bank)} $")
            self.kpi_bank_sub.config(text="Деньги на банковском счёте")
            self.kpi_total.config(text=f"{fmt(total)} $")
            self.kpi_total_sub.config(
                text=(f"Наличные + банк + активы {fmt(assets)} $" if assets
                      else "Наличные + банк"))
            net = inc - exp
            self.kpi_today.config(text=f"{fmt_signed(net)} $",
                                  fg=C_GREEN if net >= 0 else C_RED)
            self.kpi_today_sub.config(
                text=f"Пришло +{fmt(inc)} · ушло −{fmt(exp)}")
        try:
            has_ops = k.db.execute("SELECT 1 FROM ops LIMIT 1").fetchone() is not None
        except Exception:
            has_ops = True
        if hasattr(self, "guide_card"):
            if getattr(self, "_lite", False) or has_ops or total != 0:
                self.guide_card.grid_remove()
            else:
                self.guide_card.grid()
        self._update_side_card()
        if hasattr(self, "game_pill"):
            self.game_pill.set_state(self.app.in_game)
        self._update_goal()
        self._update_online_summary()
        self._update_last_op()

    def _refresh_current_page(self):
        page = self.current_page
        if page == "logs" and getattr(self, "_logs_dirty", True):
            self._load_logs()
        elif page == "stats" and getattr(self, "_stats_dirty", True):
            self._load_stats_rate()
            self._draw_chart()
            since, _days, _title = self._stats_range()
            inc_rows, exp_rows = self.app.kassa.by_category(limit=6, since=since)
            self.cat_inc.set_rows(inc_rows)
            self.cat_exp.set_rows(exp_rows)
            self._stats_dirty = False
        elif page == "online" and getattr(self, "_online_dirty", True):
            self._refresh_online()
        elif page == "assets":
            self._refresh_assets()
        elif page == "market" and not getattr(self, "_market_view_ready", False):
            self._market_load()




class Splash:
    """Окно загрузки 460x310: тёмная карточка, свечение, прогресс 2x LANCZOS."""

    BG = "#0A0A0E"
    BORDER = "#261B24"
    BAR_BG = "#18181F"
    BAR_BORDER = "#2A222B"
    BAR_GRAD = ("#FDA4AF", "#F43F5E", "#E11D48")
    DONE_TEXT = "✓ Выполнено — запускаем..."

    PHRASES = (
        "Грузимся на сервер…",
        "Собираем наличные по карманам…",
        "Уговариваем банк не жадничать…",
        "Пересчитываем мелочь…",
        "Прячем налоги от налоговой…",
        "Ищем, куда ты спрятал банк…",
        "Договариваемся с брокером…",
        "Проверяем, не Рокфеллер ли ты…",
        "Почти готово — осталось найти деньги…",
    )

    def _apply_theme(self, theme):
        full = normalize_theme(theme if theme is not None else DEFAULT_THEME_KEY)
        pal = theme_palette(full)
        accent = full["accent"]
        self.ACCENT = accent
        self.TITLE = pal["text"]
        self.MUTED = pal["muted"]
        self.BADGE_FG = pal["on_accent"]
        self.GLOW = _theme_rgb(accent)
        if full.get("preset") == "majestic":
            self.BG = "#0A0A0E"
            self.BORDER = "#261B24"
            self.BAR_BG = "#18181F"
            self.BAR_BORDER = "#2A222B"
            self.BAR_GRAD = ("#FDA4AF", "#F43F5E", "#E11D48")
            self.ACCENT = "#E11D48"
            self.GLOW = (244, 63, 94)
            self.TITLE = "#F4F4F5"
            self.BADGE_FG = "#FFFFFF"
        else:
            self.BG = pal["bg"]
            self.BORDER = pal["line"]
            self.BAR_BG = _theme_mix(pal["card"], pal["bg"], 0.25)
            self.BAR_BORDER = pal["line"]
            self.BAR_GRAD = (_theme_mix(accent, "#FFFFFF", 0.55), accent,
                             _theme_mix(accent, "#000000", 0.18))

    def __init__(self, root, theme=None):
        self.root = root
        self._apply_theme(theme)
        self.w, self.h = 460, 310
        self.cw = self.w - 2
        self._phrase = None
        self._photos = {}
        self._bar_strip = None
        self._bar_strip_key = None
        self.win = tk.Toplevel(root)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.configure(bg=KEEP_OUT)
        sw, sh = USER32.GetSystemMetrics(0), USER32.GetSystemMetrics(1)
        self.win.geometry(f"{self.w}x{self.h}+{(sw - self.w) // 2}+{(sh - self.h) // 2}")
        self.canvas = tk.Canvas(self.win, width=self.w, height=self.h,
                                bg=KEEP_OUT, highlightthickness=0, bd=0)
        self.canvas.pack()
        try:
            # углы окна по-настоящему прозрачные, а не залиты фоном
            self.win.attributes("-transparentcolor", KEEP_OUT)
        except tk.TclError:
            self.win.configure(bg=C_BG)
            self.canvas.configure(bg=C_BG)
        self._round_window()
        self._render_loading()
        self._set_phrase(self.PHRASES[0])
        self._draw_bar(0.0, 0.0)
        self.win.attributes("-alpha", 0.0)
        self.win.lift()
        self.root.update()

    def _round_window(self):
        """Мягкие скруглённые углы окна силами Windows 11."""
        try:
            self.win.update_idletasks()
            hwnd = USER32.GetParent(self.win.winfo_id()) or self.win.winfo_id()
            dwm = ctypes.windll.dwmapi
            dwm.DwmSetWindowAttribute.argtypes = [
                wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
            dwm.DwmSetWindowAttribute.restype = ctypes.c_long
            pref = ctypes.c_int(2)          # DWMWCP_ROUND
            dwm.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(pref), 4)
            border = ctypes.c_uint(0xFFFFFFFE)  # без резкой рамки
            dwm.DwmSetWindowAttribute(hwnd, 34, ctypes.byref(border), 4)
        except Exception:
            pass

    @staticmethod
    def _font(px, bold=False):
        return _ui_pil_font(px, bold)

    def _paint_bg(self, logo_y=98, logo_size=86, glow_radius=88):
        """Фон карточки в цветах активной темы: свечение, icon.png, заголовок."""
        _load_pil()
        if Image is None or ImageDraw is None or ImageTk is None:
            return None
        s = 3
        w, h = self.w, self.h
        W, H = w * s, h * s
        base = Image.new("RGBA", (W, H), _rgb(self.BG) + (255,))
        # мягкое свечение в акцентном цвете темы позади центральной иконки
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        gx, gy, gr = (w // 2) * s, logo_y * s, glow_radius * s
        gd = ImageDraw.Draw(layer)
        glow = self.GLOW
        for rr in range(gr, 0, -2 * s):
            a = int(46 * (1 - rr / gr) ** 1.8) + 2
            gd.ellipse((gx - rr, gy - rr, gx + rr, gy + rr),
                       fill=(glow[0], glow[1], glow[2], a))
        card = Image.alpha_composite(base, layer)
        d = ImageDraw.Draw(card)
        logo = _logo_image(logo_size * s)
        if logo is not None:
            lw, lh = logo.size
            card.paste(logo, ((W - lw) // 2, logo_y * s - lh // 2), logo)
        # Заголовок «Majestic Helper» + бейдж «v{VERSION}» в акценте темы
        tf = self._font(_text_px(16) * s, True)
        bf = self._font(_text_px(9) * s, True)
        cy = int(164 * s)
        if tf is not None and bf is not None:
            tb = d.textbbox((0, 0), APP, font=tf)
            bb = d.textbbox((0, 0), f"v{VERSION}", font=bf)
            tw, bw_ = tb[2] - tb[0], bb[2] - bb[0]
            bh_ = bb[3] - bb[1]
            pad_x, pad_y = 7 * s, 3 * s
            badge_w, badge_h = bw_ + 2 * pad_x, bh_ + 2 * pad_y
            gap = 8 * s
            x0 = (W - (tw + gap + badge_w)) // 2
            d.text((x0 + tw // 2, cy), APP, font=tf,
                   fill=_rgb(self.TITLE) + (255,), anchor="mm")
            bx0 = x0 + tw + gap
            by0 = cy - badge_h // 2
            d.rounded_rectangle((bx0, by0, bx0 + badge_w, by0 + badge_h),
                                radius=6 * s, fill=_rgb(self.ACCENT) + (255,))
            d.text((bx0 + badge_w // 2, cy), f"v{VERSION}", font=bf,
                   fill=_rgb(self.BADGE_FG) + (255,), anchor="mm")
        sf = self._font(_text_px(9) * s)
        if sf is not None:
            d.text((W // 2, int(190 * s)), "учёт денег в GTA RP",
                   font=sf, fill=_rgb(self.MUTED), anchor="mm")
        d.rounded_rectangle((0, 0, W - 1, H - 1), radius=12 * s,
                            outline=_rgb(self.BORDER) + (255,), width=s)
        mask = Image.new("L", (W, H), 0)
        ImageDraw.Draw(mask).rounded_rectangle(
            (0, 0, W - 1, H - 1), radius=12 * s, fill=255)
        card_small = card.resize((w, h), _lanczos())
        mask = mask.resize((w, h), _lanczos()).point(_ALPHA_MASK_TABLE)
        out = Image.new("RGB", (w, h), _rgb(KEEP_OUT))
        out.paste(card_small.convert("RGB"), (0, 0), mask)
        photo = ImageTk.PhotoImage(out)
        self._photos["bg"] = photo
        return photo

    def _render_loading(self):
        c = self.canvas
        c.delete("all")
        bg = self._paint_bg()
        if bg is not None:
            c.create_image(self.w // 2, self.h // 2, image=bg)
        else:
            c.create_rectangle(0, 0, self.w - 1, self.h - 1, fill=self.BG,
                               outline=self.BORDER)
            _canvas_text(c, self.w // 2, 98, "M", self.ACCENT, 34, True)
            _canvas_text(c, self.w // 2, 164, f"{APP}  v{VERSION}",
                         self.TITLE, 15, True)
            _canvas_text(c, self.w // 2, 190, "учёт денег в GTA RP",
                         self.MUTED, 9)

    def _bar_gradient(self, w, h):
        """Кэш горизонтального градиента полоски в акцентных цветах темы."""
        key = (w, h)
        if self._bar_strip is not None and self._bar_strip_key == key:
            return self._bar_strip
        stops = [_rgb(col) for col in self.BAR_GRAD]
        strip = Image.new("RGBA", (w, h))
        sd = ImageDraw.Draw(strip)
        for xx in range(w):
            t = xx / max(1, w - 1) * (len(stops) - 1)
            i = min(int(t), len(stops) - 2)
            u = t - i
            col = tuple(int(stops[i][k] + (stops[i + 1][k] - stops[i][k]) * u)
                        for k in range(3))
            sd.line([(xx, 0), (xx, h - 1)], fill=col + (255,))
        self._bar_strip, self._bar_strip_key = strip, key
        return strip

    def _draw_bar(self, progress, phase=0.0):
        """Полоска высотой 10 px: рендер 2x + LANCZOS, заливка внутри желоба."""
        _load_pil()
        c = self.canvas
        progress = max(0.0, min(1.0, float(progress)))
        x1, x2 = 48, self.w - 48
        y1, y2 = self.h - 40, self.h - 30
        bw, bh = x2 - x1, y2 - y1
        c.delete("bar")
        c.delete("pct")
        if Image is not None and ImageDraw is not None and ImageTk is not None:
            s = 2
            W, H = bw * s, bh * s
            img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            d.rounded_rectangle((0, 0, W - 1, H - 1), radius=H // 2,
                                fill=_rgb(self.BAR_BG) + (255,),
                                outline=_rgb(self.BAR_BORDER) + (255,),
                                width=s)
            inset = s                       # ровно 1 px отступа со всех сторон
            inner_w, inner_h = W - 2 * inset, H - 2 * inset
            fill_w = int(round(inner_w * progress))
            if progress > 0 and fill_w > 0:
                fill_w = max(inner_h, min(inner_w, fill_w))
                strip = self._bar_gradient(inner_w, inner_h).crop(
                    (0, 0, fill_w, inner_h))
                fm = Image.new("L", (fill_w, inner_h), 0)
                ImageDraw.Draw(fm).rounded_rectangle(
                    (0, 0, fill_w - 1, inner_h - 1),
                    radius=min(inner_h // 2, fill_w // 2), fill=255)
                img.paste(strip, (inset, inset), fm)
            small = img.resize((bw, bh), _lanczos())
            flat = Image.new("RGBA", (bw, bh), _rgb(self.BG) + (255,))
            bar = Image.alpha_composite(flat, small).convert("RGB")
            photo = ImageTk.PhotoImage(bar)
            self._photos["bar"] = photo
            c.create_image(x1, y1, anchor="nw", image=photo, tags="bar")
        else:
            c.create_rectangle(x1, y1, x2, y2, fill=self.BAR_BG,
                               outline=self.BAR_BORDER, tags="bar")
            if progress > 0:
                c.create_rectangle(
                    x1 + 1, y1 + 1,
                    x1 + 1 + max(2, (bw - 2) * progress), y2 - 1,
                    fill=self.ACCENT, outline="", tags="bar")
        _canvas_text(c, x2, y1 - 7, f"{int(round(progress * 100))}%",
                     self.TITLE, 9, True, anchor="se", tags=("pct",),
                     bg=self.BG)

    def _set_phrase(self, text, color=None):
        color = color or self.MUTED
        key = (text, color)
        if key == self._phrase:
            return
        self._phrase = key
        self.canvas.delete("phrase")
        _canvas_text(self.canvas, self.w // 2, self.h - 70, text, color, 10,
                     tags=("phrase",), bg=self.BG)

    def run_loading(self, seconds=2.8):
        start = time.time()
        while True:
            elapsed = time.time() - start
            t = elapsed / seconds
            if t >= 1:
                break
            self.win.attributes("-alpha",
                                round(min(1.0, elapsed / 0.3), 3))
            eased = 1 - (1 - t) ** 1.8
            self._draw_bar(eased, elapsed / 0.9)
            self._set_phrase(
                self.PHRASES[int(elapsed / 0.75) % len(self.PHRASES)])
            self.root.update()
            time.sleep(0.03)
        self.win.attributes("-alpha", 1.0)
        self._draw_bar(1.0, 0.0)
        self._set_phrase(self.DONE_TEXT, C_GREEN)
        self.root.update()

    def show_done(self, hold=0.5):
        self.win.attributes("-alpha", 1.0)
        self._draw_bar(1.0, 0.0)
        self._set_phrase(self.DONE_TEXT, C_GREEN)
        self.win.lift()
        self.root.update()
        end = time.time() + hold
        while time.time() < end:
            self.root.update()
            time.sleep(0.02)
        fade = time.time()
        while time.time() - fade < 0.4:
            k = 1 - (time.time() - fade) / 0.4
            self.win.attributes("-alpha", max(0.0, round(k, 3)))
            self.root.update()
            time.sleep(0.02)

    def close(self):
        try:
            self.win.destroy()
        except tk.TclError:
            pass


# ---------------------------------------------------------------- приложение

class App:
    def __init__(self, root, kassa, profile_name):
        self.root = root
        set_app_icon(root)
        self.kassa = kassa
        self.profile_name = profile_name
        self.op_form = None
        self.hk_q = queue.SimpleQueue()
        self.hk_failed = []
        self.tray_q = queue.SimpleQueue()
        self.tray = None
        self._load_online_activity()
        self.in_game = game_running()
        self.game_only = launch_setting(kassa, "launch_with_game", "0") == "1"
        self.tick_job = None
        self.watch_job = None
        self.wait_job = None
        kassa.discard_stale_open()   # хвост от упавшего/закрытого запуска
        if self.in_game:
            kassa.start_session()
            kassa.start_online()

        self.main = MainWindow(self)
        self.overlay = Overlay(self)
        self._overlay_pos_dialog = None
        self.overlay.in_game = self.in_game
        self.overlay.refresh()
        self.main.refresh()
        self.main.sync_settings()

        self.tray = Tray(self.tray_q.put)
        self.root.protocol("WM_DELETE_WINDOW", self.hide_to_tray)
        self._hooks_ready = False
        self._splash_open = True
        self.root.after(100, self.poll_hotkeys)
        if self.game_only and not self.in_game:
            self._enter_game_wait()
        else:
            self._start_runtime_loops()
        # Хуки и тяжёлые стартовые операции — только после закрытия заставки
        # и запуска mainloop, чтобы не роняли FPS и не блокировали курсор.
        self.root.after(1000, self._start_hooks)
        self.root.after(2500, self._startup_background)

    def _start_hooks(self):
        if self._splash_open:
            self.root.after(250, self._start_hooks)
            return
        if self._hooks_ready:
            return
        self._hooks_ready = True
        start_hotkeys(self.hk_q, self.hk_failed)

    def _startup_background(self):
        """Ремонт каталога и разметка одежды — в фоновом потоке."""
        def run():
            try:
                self.kassa.startup_maintenance_bg()
            except Exception:
                pass

        threading.Thread(target=run, daemon=True, name="startup-bg").start()

    def _start_runtime_loops(self):
        if self.tick_job is None:
            self.tick_job = self.root.after(1000, self.tick)
        if self.watch_job is None:
            self.watch_job = self.root.after(4000, self.watch_game)

    def _enter_game_wait(self):
        """Лёгкое ожидание GTA5.exe: только проверка процесса раз в 5 секунд."""
        for attr in ("tick_job", "watch_job"):
            job = getattr(self, attr, None)
            if job is not None:
                try:
                    self.root.after_cancel(job)
                except Exception:
                    pass
                setattr(self, attr, None)
        if self.wait_job is None:
            self.wait_job = self.root.after(5000, self._wait_game_tick)

    def _wait_game_tick(self):
        self.wait_job = None
        if not (self.game_only and not self.in_game):
            return
        if game_running():
            self.in_game = True
            self.overlay.in_game = True
            self.kassa.start_session()
            self.kassa.start_online()
            self.overlay.refresh()
            self.main.refresh()
            self._start_runtime_loops()
            try:
                self.toast("GTA5 запущена — трекинг включён", C_GREEN)
            except Exception:
                pass
        else:
            self.wait_job = self.root.after(5000, self._wait_game_tick)

    def set_game_only(self, enabled):
        self.game_only = bool(enabled)
        if self.game_only:
            if not self.in_game:
                self._enter_game_wait()
            return
        if self.wait_job is not None:
            try:
                self.root.after_cancel(self.wait_job)
            except Exception:
                pass
            self.wait_job = None
        self._start_runtime_loops()

    # --- всплывающие подсказки ---
    def toast(self, text, color=None):
        """Короткое сообщение внизу окна вместо модального окошка."""
        color = color or C_GREEN
        try:
            old = getattr(self, "_toast", None)
            if old is not None and old.winfo_exists():
                old.destroy()
            text = str(text)
            tw, _line = _text_size(text, 10, True)
            cw = min(int(tw) + 62, max(260, self.root.winfo_width() - 48))
            c = tk.Canvas(self.root, width=cw, height=44, bg=C_BG,
                          highlightthickness=0, bd=0)
            round_rect(c, 1, 2, cw - 1, 43, 16, fill=C_CARD,
                       outline=C_LINE)
            c.create_oval(16, 17, 26, 27, fill=color, outline="")
            shown = text
            avail = cw - 52
            if _text_size(shown, 10, True)[0] > avail:
                while len(shown) > 1 and _text_size(shown + "…", 10, True)[0] > avail:
                    shown = shown[:-1]
                shown += "…"
            _canvas_text(c, 38, 22, shown, C_TEXT, 10, True, anchor="w")
            c.place(relx=1.0, rely=1.0, x=-22, y=-18, anchor="se")
            c.tk.call("raise", c._w)
            self._toast = c
            self._toast_job = self.root.after(
                2800, lambda: self._hide_toast(c))
        except Exception:
            pass

    def _hide_toast(self, widget):
        try:
            if widget.winfo_exists():
                widget.destroy()
        except tk.TclError:
            pass
        if getattr(self, "_toast", None) is widget:
            self._toast = None

    # --- жизненный цикл ---
    def tick(self):
        self.tick_job = None
        self._update_online_activity()
        if time.time() - getattr(self, "_recurring_check", 0.0) >= 60.0:
            self._recurring_check = time.time()
            try:
                self.main.notify_recurring()
            except Exception:
                pass
        if self.game_only and not self.in_game:
            return
        try:
            if bool(self.overlay.win and self.overlay.win.winfo_viewable()):
                self.overlay.refresh()
        except Exception:
            pass
        page = getattr(self.main, "current_page", "")
        if page == "online":
            self.main._refresh_online()
        # Без игры нечего обновлять каждую секунду — реже будим окно.
        self.tick_job = self.root.after(1000 if self.in_game else 2500, self.tick)

    def hide_to_tray(self):
        """Крестик прячет окно в трей: оверлей и учёт продолжают работать."""
        if not (self.tray and self.tray.hwnd):
            native_show_window(self.root, 6)      # SW_MINIMIZE
            return
        native_show_window(self.root, 0)          # SW_HIDE — без withdraw/мерцания
        if self.kassa.get_setting("tray_hint", "") != "1":
            self.kassa.set_setting("tray_hint", "1")
            self.tray.notify(
                "Majestic Helper",
                "Работает в трее: оверлей и учёт продолжают работать. "
                "Клик по иконке у часов — открыть окно.")

    def watch_game(self):
        self.watch_job = None
        running = game_running()
        if running != self.in_game:
            self.in_game = running
            self.overlay.in_game = running
            if running:
                self.kassa.start_session()
                self.kassa.start_online()
            else:
                self.kassa.end_online()
                ses = self.kassa.current_session()
                self.kassa.end_session()
                if ses:
                    inc, exp, cnt = self.kassa.session_stats(ses["id"])
                    if cnt and str(self.root.state()) != "withdrawn":
                        self.toast(
                            f"Сессия: +{fmt(inc)} / −{fmt(exp)} $  ·  операций: {cnt}",
                            C_GREEN)
            self.overlay.refresh()
            self.main.refresh()
            if not running and self.game_only:
                self._enter_game_wait()
                return
        self.watch_job = self.root.after(4000, self.watch_game)

    def poll_hotkeys(self):
        while not self.tray_q.empty():
            action = self.tray_q.get()
            if action == TRAY_EXIT:
                self.quit()
                return
            if action == TRAY_OPEN:
                self.show_main()
            elif action == TRAY_OVERLAY:
                self.toggle_overlay()
            elif action == TRAY_NEW_OP:
                self.open_op()
        while not self.hk_q.empty():
            hid = self.hk_q.get()
            if hid == 1:
                self.open_op()
            elif hid == 2:
                self.show_main()
            elif hid == 3:
                self.toggle_overlay()
        self.root.after(250, self.poll_hotkeys)

    def open_op(self):
        if self.op_form and self.op_form.win.winfo_exists():
            self.op_form.win.lift()
            self.op_form.entry.amount.focus_set()
            return
        self.op_form = OpForm(self)

    def show_main(self):
        root = self.root
        try:
            if root.state() == "withdrawn":
                root.deiconify()          # первый показ после старта в трее
            root.update_idletasks()
            native_show_window(root, 9)   # SW_RESTORE
            apply_dark_window_style(root)
            root.lift()
            root.attributes("-topmost", True)
            root.after(300, lambda: root.attributes("-topmost", False))
            root.focus_force()
        except tk.TclError:
            pass
        try:
            self.main.maybe_show_welcome_guide()
        except Exception:
            pass

    def toggle_overlay(self):
        on = not self.overlay.visible()
        self.overlay.set_enabled(on)
        self.kassa.set_setting("overlay_on", "1" if on else "0")
        self.main.sync_settings()

    def after_change(self):
        self.overlay.refresh()
        self.main.refresh()

    def _close_current_db(self):
        self.kassa.end_online()
        self.kassa.end_session()
        self.kassa.close()

    def _bind_profile(self, name, path):
        self.kassa = Kassa(path)
        self.kassa.discard_stale_open()
        self.profile_name = name
        write_last_profile(name)
        if game_running():
            self.kassa.start_session()
            self.kassa.start_online()
        self.overlay.apply_settings()
        self.overlay.refresh()
        self.main.sync_settings()
        self.main.refresh()
        self.main._refresh_fletcher()

    def switch_profile(self, name):
        files = list_profiles()
        path = files.get(name)
        if not path:
            return
        self._close_current_db()
        self._bind_profile(name, path)

    def new_profile(self, name):
        name = clean_profile_name(name)
        if not name:
            return
        files = list_profiles()
        path = BASE / f"kassa_{name}.db" if name != "Основной" else BASE / "kassa.db"
        if not path.exists():
            Kassa(path).close()
        self.switch_profile(name)

    def rename_profile(self, old, new):
        new = clean_profile_name(new)
        files = list_profiles()
        if not new or old not in files or new == old or new in files:
            return False
        src = files[old]
        dst = (BASE / "kassa.db" if new == "Основной"
               else BASE / f"kassa_{new}.db")
        current = old == self.profile_name
        if current:
            self._close_current_db()
        try:
            for suffix in ("", "-wal", "-shm"):
                source = Path(str(src) + suffix)
                if source.exists():
                    os.replace(source, Path(str(dst) + suffix))
        except OSError:
            if current:
                self._bind_profile(old, src if Path(src).exists() else dst)
            return False
        if current:
            self._bind_profile(new, dst)
        return True

    def delete_profile(self, name):
        files = list_profiles()
        if len(files) <= 1 or name not in files:
            return False
        path = files[name]
        other = next((n for n in files if n != name), None)
        if other is None:
            return False
        if name == self.profile_name:
            self.switch_profile(other)
        try:
            for suffix in ("", "-wal", "-shm"):
                item = Path(str(path) + suffix)
                if item.exists():
                    item.unlink()
        except (OSError, sqlite3.Error):
            return False
        return True

    def _load_online_activity(self):
        today = date.today().isoformat()
        secs = 0.0
        try:
            data = json.loads(
                self.kassa.get_setting("online_active_day", "") or "{}")
            if str(data.get("date")) == today:
                secs = max(0.0, float(data.get("seconds", 0.0)))
        except Exception:
            secs = 0.0
        self._active_today_date = today
        self._active_today_secs = secs
        self._active_hour_secs = 0.0
        self._active_chunks = []
        self._active_last_tick = time.time()
        self._active_last_save = self._active_last_tick

    def _save_online_activity(self, force=False):
        now = time.time()
        if not force and now - getattr(self, "_active_last_save", 0.0) < 30.0:
            return
        self._active_last_save = now
        try:
            self.kassa.set_setting("online_active_day", json.dumps({
                "date": self._active_today_date,
                "seconds": round(self._active_today_secs, 2),
            }))
        except Exception:
            pass

    def _update_online_activity(self):
        now = time.time()
        last = getattr(self, "_active_last_tick", now)
        dt = min(max(0.0, now - last), 2.0)
        self._active_last_tick = now
        today = date.today().isoformat()
        if getattr(self, "_active_today_date", today) != today:
            self._active_today_date = today
            self._active_today_secs = 0.0
            self._active_last_save = 0.0
        if (self.in_game and game_foreground()
                and idle_seconds() < 90.0 and dt > 0):
            self._active_today_secs = getattr(
                self, "_active_today_secs", 0.0) + dt
            chunks = getattr(self, "_active_chunks", [])
            chunks.append((now, dt))
            self._active_chunks = chunks
        cutoff = now - 3600.0
        chunks = getattr(self, "_active_chunks", [])
        if chunks and chunks[0][0] < cutoff:
            chunks = [c for c in chunks if c[0] >= cutoff]
            self._active_chunks = chunks
        self._active_hour_secs = sum(dt for _ts, dt in chunks)
        self._save_online_activity()

    def quit(self):
        global MUTEX_HANDLE
        if self.tray is not None:
            self.tray.stop()
        try:
            main = getattr(self, "main", None)
            if main is not None and main.is_maximized:
                geom = main._normal_geometry
            elif self.root.state() == "normal":
                geom = self.root.wm_geometry()
            else:
                geom = None
            if geom:
                self.kassa.set_setting("win_geom", geom)
        except tk.TclError:
            pass
        self.kassa.end_online()
        self.kassa.end_session()
        self.kassa.close()
        self.root.destroy()
        if MUTEX_HANDLE:
            try:
                k32 = ctypes.windll.kernel32
                k32.CloseHandle.argtypes = [wintypes.HANDLE]
                k32.CloseHandle(MUTEX_HANDLE)
            except Exception:
                pass
            MUTEX_HANDLE = None


# ---------------------------------------------------------------- проверка

def selftest():
    _load_pil()
    _load_image_cache()
    _load_color_picker()
    import urllib.error
    import urllib.request
    import tempfile
    assert resource_path("icon.png").exists(), "icon.png"
    if Image is not None:
        icon = _logo_image(64)
        assert icon is not None and icon.size == (64, 64), icon
    p = Path(tempfile.gettempdir()) / "kassa_selftest.db"
    for f in (p, Path(str(p) + "-wal"), Path(str(p) + "-shm")):
        f.unlink(missing_ok=True)
    k = Kassa(p)
    try:
        assert k.balance("cash") == 0 and k.balance("bank") == 0
        k.set_balance("cash", 1000)
        k.set_balance("bank", 5000)

        k.set_setting("overlay_opacity", "75")
        assert k.get_setting("overlay_opacity") == "75"
        assert k.get_setting("nope", "x") == "x"

        k.add_rule("sultan", "Продажа")
        k.add("in", 100, "cash", "Другое", "Sultan 2020")
        assert k.balance("cash") == 1100
        assert k.ops()[0]["category"] == "Продажа", k.ops()[0]["category"]

        row = k.last_op()
        k.update_op(row["id"], "out", 50, "bank", "Ремонт", "Мотор")
        assert k.balance("cash") == 1000, k.balance("cash")
        assert k.balance("bank") == 4950, k.balance("bank")

        k.delete_op(k.last_op()["id"])
        assert k.balance("bank") == 5000
        assert k.ops() == []

        if len(k.daily(14)) != 14:
            raise AssertionError("daily")
        inc, exp, cnt = k.today_stats()
        assert (inc, exp, cnt) == (0, 0, 0), (inc, exp, cnt)
        assert k.by_category() == ([], [])

        # учёт только ручной: категория и правила работают без экранного чтения
        k.add("in", 700, "cash", "Авто", "Курьер")
        inc, exp, cnt = k.today_stats()
        assert (inc, exp, cnt) == (700, 0, 1), (inc, exp, cnt)
        assert k.by_category()[0][0][0] == "Авто"
        assert k.rules()[0]["pattern"] == "sultan"

        if parse_hex_color is not None:
            from color_picker import hex_to_rgb, rgb_to_hex, rgb_to_hsv, hsv_to_rgb
            assert parse_hex_color("#e11d48") == "#E11D48"
            assert hex_to_rgb("#E11D48") == (225, 29, 72)
            assert rgb_to_hex(*hsv_to_rgb(*rgb_to_hsv(225, 29, 72))) == "#E11D48"
            assert rgb_to_hex(*hsv_to_rgb(0.0, 0.0, 0.0)) == "#000000"
        path = k.export_csv()
        text = path.read_text(encoding="utf-8-sig")
        assert "Авто" in text and "вручную" in text
        path.unlink()

        # онлайн: отрезок через полночь режется по дням, открытый идёт до «сейчас»
        rows = [{"started_at": "2026-12-17 23:30:00",
                 "ended_at": "2026-12-18 01:15:00"},
                {"started_at": "2026-12-18 14:00:00", "ended_at": None}]
        spans = online_day_slices(rows, date(2026, 12, 18),
                                  datetime(2026, 12, 18, 15, 30, 0))
        assert len(spans) == 2, spans
        assert round(online_seconds(spans)) == 75 * 60 + 90 * 60
        assert fmt_duration(75 * 60 + 90 * 60) == "2 ч 45 мин"
        assert online_day_slices(rows, date(2026, 12, 17),
                                 datetime(2026, 12, 18, 15, 30, 0))[0][0].day == 17
        k.start_online()
        assert k.current_online() is not None
        k.db.execute("UPDATE sessions SET ended_at=NULL WHERE ended_at IS NULL")
        k.db.commit()
        k.discard_stale_open()
        assert k.current_online() is None and k.current_session() is None

        # маркетплейс: кэш цен, свежесть, поиск, сравнение и вердикт покупки
        assert k.db.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
        indexes = {r[1] for r in k.db.execute("PRAGMA index_list(market_prices)")}
        assert {"idx_market_prices_server", "idx_market_prices_item"} <= indexes
        k.market_save("RU1", "items", [
            {"item_name": "Жерех", "min_price": 500, "avg_price": 625,
             "max_price": 800, "listings_count": 12},
            {"item_name": "Ацетон", "min_price": 100, "avg_price": 150,
             "max_price": 200, "listings_count": 3}])
        k.market_save("RU2", "items", [
            {"item_name": "Жерех", "min_price": 400, "avg_price": 500,
             "max_price": 700, "listings_count": 8}])
        assert not k.market_is_fresh("RU1"), "одной категории мало для свежести"
        for cat, _label, _stats in MARKET_CATEGORIES[1:]:
            k.market_save("RU1", cat, [{"item_name": "Тест " + cat,
                                        "min_price": 1, "avg_price": 2,
                                        "max_price": 3, "listings_count": 1}])
        assert k.market_is_fresh("RU1") and not k.market_is_fresh("RU2")
        assert k.market_lookup("RU1", "Жерех ×2")["avg_price"] == 625
        assert k.market_lookup("RU1", "жерех")["listings_count"] == 12
        assert k.market_lookup("RU1", "нет такого") is None
        assert len(k.market_search("RU1", "жер")) == 1
        assert len(k.market_search("RU1")) == 2 + len(MARKET_CATEGORIES) - 1
        compare_rows = k.market_compare("Жерех", "items")
        assert [(r["server_id"], r["avg_price"]) for r in compare_rows] == [
            ("RU1", 625), ("RU2", 500)], compare_rows
        assert market_item_key("Жерех ×2") == "жерех"
        assert market_item_key("BMW X5") == "bmw x5"
        assert k.market_prices_for_lookup("RU1")["жерех"] == 625
        assert k.market_prices_for_lookup("RU3") == {}
        k.add("out", 700, "cash", "Покупка", "Жерех ×2")
        assert k.market_user_purchases()["жерех"][0] == 700
        assert k.market_search("RU1", "", category="vehicles")[0]["category"] == "vehicles"
        assert len(k.market_search("RU1", "", category="items")) == 2
        assert market_verdict(500, 625) == ("-20% · выгодно", True)
        assert market_verdict(750, 625) == ("+20% · переплата", False)
        assert market_verdict(625, 625)[0] == "+0% · как средняя"
        assert market_verdict(625, 0) == ("—", None)
        assert market_image_url({"image": "/img/x.png"}) == MARKET_API + "/img/x.png"
        assert market_image_url({"icon": {"url": "https://cdn.example/x.png"}}) == \
            "https://cdn.example/x.png"
        assert market_image_url({"photo": "https://cdn.example/p.jpg"}) == \
            "https://cdn.example/p.jpg"
        assert market_image_url({"itemName": "Без фото"}) == ""
        # CDN-шаблон, id из API и чистые помощники новой версии
        assert fmt_money(125000000) == "125 000 000 $"
        assert fmt_signed_money(-75) == "−75 $"
        assert market_cdn_url("ABC-1") == MARKET_CDN + "/abc-1.png"
        assert market_cdn_url("") == ""
        assert _market_identifier({"itemId": "ABC-1"}) == "abc-1"
        assert _market_identifier({"modelId": "BMW_X5"}, "vehicles") == "bmw_x5"
        assert _market_identifier({"itemId": None}) == ""
        assert market_image_url({"itemId": "ABC"}) == MARKET_CDN + "/abc.png"
        assert market_item_cdn_url("123") == MARKET_CDN + "/123.png"
        assert market_item_cdn_url("/icons/abc") == MARKET_CDN + "/icons/abc.png"
        assert market_item_cdn_url("") == ""
        assert wiki_image_key('  "Жерех"  ') == "жерех"
        assert market_image_url({"modelId": "M1"}, "vehicles") == \
            MARKET_CDN_STATIC + "/vehicles/m1.png"
        assert CLIPBOARD_KEYCODES[67] == "copy" and CLIPBOARD_KEYCODES[86] == "paste"
        assert CLIPBOARD_KEYCODES[88] == "cut" and CLIPBOARD_KEYCODES[65] == "select_all"
        assert MainWindow._market_filter_has("storage", "warehouses")
        assert MainWindow._market_filter_has("all", "items")
        assert not MainWindow._market_filter_has("items", "vehicles")
        assert not MainWindow._market_filter_has("clothes", "items")
        assert MainWindow._market_filter_has("clothes", CLOTHES_CATEGORY)
        # таблица цен и сравнение по серверам через отдельное соединение
        page = k.market_page("RU1", "", "items", "avg_price", True)
        assert page["total"] == 2 and page["rows"][0]["item_name"] == "Жерех"
        assert page["limit"] == MARKET_MAX_ROWS and page["wiki"] == {}
        assert "жерех" in page["purchases"]
        storage = k.market_page("RU1", "", "storage")
        assert storage["total"] == 2, storage["total"]
        compare_bg = k.market_compare_bg("Жерех", "items")
        assert [(r["server_id"], r["avg_price"]) for r in compare_bg] == [
            ("RU1", 625), ("RU2", 500)], compare_bg
        # история с фильтрами: те же строки, что и в обычном запросе
        assert len(k.ops_page()["rows"]) == len(k.ops())
        assert all(item["row"]["kind"] == "out"
                   for item in k.ops_page(kind="out")["rows"])
        assert all(item["row"]["account"] == "cash"
                   for item in k.ops_page(account="cash")["rows"])
        cats = k.ops_page()["categories"]
        assert "Покупка" in cats and "Авто" in cats, cats
        # фото-каталог Wiki: сохранение и поиск по названию без учёта регистра
        wiki_saved = k.wiki_images_save_bg(
            {"Жерех": "https://cdn.example/zherekh.webp", "": "https://x/y.png"})
        assert wiki_saved == 1
        assert k.wiki_image_url("жерех") == "https://cdn.example/zherekh.webp"
        assert k.wiki_image_url("нет такого") == ""
        assert k.wiki_images_count() == 1
        wiki_n, wiki_ts = k.wiki_status_bg()
        assert wiki_n == 1 and wiki_ts, (wiki_n, wiki_ts)
        # одежда: метаданные, фильтры и тема оформления
        assert clothes_type_of("Женское платье") == "Верх"
        assert clothes_type_of("Джинсы карго") == "Низ"
        assert clothes_type_of("Жерех") == ""
        assert clothes_gender("Мужская куртка") == "male"
        assert CLOTHES_TYPES[0] == "Верх" and len(CLOTHES_TYPES) == 13
        assert "Нашивки" in CLOTHES_TYPES and "Уши" in CLOTHES_TYPES
        if parse_catalog_images is not None:
            parsed = parse_catalog_images(
                '<h2>Женская одежда</h2>'
                '<img src="https://cdn.majestic-files.net/c/p.png" '
                'alt="Платье вечернее">', with_meta=True, is_clothes=True)
            assert parsed["Платье вечернее"]["gender"] == "female", parsed
            assert parsed["Платье вечернее"]["type"] == "Верх", parsed
            assert parsed["Платье вечернее"]["is_clothes"] is True, parsed
            item_parsed = parse_catalog_images(
                '<img src="https://cdn.majestic-files.net/c/z.png" alt="Жерех">',
                with_meta=False, is_clothes=False)
            assert "Жерех" in item_parsed
            card_parsed = parse_catalog_images(
                '<div id="male-decal-2165" class="card">'
                '<div class="font-semibold">Нашивка клуба</div>'
                '<img alt="Нашивка клуба" src="https://cdn.majestic-files.net/c/d.png">'
                '<a aria-label="Нашивка клуба (синяя)">'
                '<img alt="Нашивка клуба (синяя)" '
                'src="https://cdn.majestic-files.net/c/d2.webp?texture=2"></a>'
                '<div class="mt-1 truncate text-sm text-text-secondary">Нашивки</div>'
                '<div class="mt-auto"><div class="line-clamp-2 text-text-primary">'
                '1 250 Majestic Коин</div></div>'
                '</div>', with_meta=True, is_clothes=True)
            assert card_parsed["Нашивка клуба"]["sub_category"] == "Нашивки", card_parsed
            assert card_parsed["Нашивка клуба"]["gender"] == "male", card_parsed
            assert card_parsed["Нашивка клуба"]["is_clothes"] is True, card_parsed
            assert card_parsed["Нашивка клуба"]["wiki_price"] == 1250, card_parsed
            assert card_parsed["Нашивка клуба"]["wiki_currency"] == "MC", card_parsed
            assert card_parsed["Нашивка клуба (синяя)"]["sub_category"] == "Нашивки", card_parsed
            assert card_parsed["Нашивка клуба (синяя)"]["wiki_price"] == 1250, card_parsed
            # JSON Next.js: валюта donate->MC, default->$, гос-допуск по текстуре
            next_item = {"_id": "b" * 24, "slug": "female-top-5",
                         "drawable": 5, "gender": "female",
                         "priceType": "donate", "type": "top", "price": 300000,
                         "textures": [
                             {"imageUrl": "https://cdn.majestic-files.net/z.webp",
                              "name": "Женский пуховик", "isStateAllowed": True}]}
            next_chunk = ('1:["$","div",{"initialData":{"results":['
                          + json.dumps(next_item, ensure_ascii=False)
                          + ']}}]')
            next_html = (
                '<div id="female-top-5" class="card">'
                '<img alt="Женский пуховик" '
                'src="https://cdn.majestic-files.net/z.webp"></div>'
                '<script>self.__next_f.push([1,'
                + json.dumps(next_chunk, ensure_ascii=False) + '])</script>')
            next_parsed = parse_catalog_images(
                next_html, with_meta=True, is_clothes=True)
            assert next_parsed["Женский пуховик"]["wiki_price"] == 300000, next_parsed
            assert next_parsed["Женский пуховик"]["wiki_currency"] == "MC", next_parsed
            assert next_parsed["Женский пуховик"]["gov_allowed"] == "Разрешено", next_parsed
            assert next_parsed["Женский пуховик"]["gender"] == "female", next_parsed
            next_item2 = dict(next_item, priceType="default", price=150)
            next_chunk2 = ('1:["$","div",{"initialData":{"results":['
                           + json.dumps(next_item2, ensure_ascii=False)
                           + ']}}]')
            next_html2 = (
                '<div id="female-top-5" class="card">'
                '<img alt="Женский пуховик" '
                'src="https://cdn.majestic-files.net/z.webp"></div>'
                '<script>self.__next_f.push([1,'
                + json.dumps(next_chunk2, ensure_ascii=False) + '])</script>')
            next_parsed2 = parse_catalog_images(
                next_html2, with_meta=True, is_clothes=True)
            assert next_parsed2["Женский пуховик"]["wiki_currency"] == "$", next_parsed2
            assert next_parsed2["Женский пуховик"]["wiki_price"] == 150, next_parsed2
            assert fmt_wiki_price(1250, "MC") == "1 250 MC"
            assert fmt_wiki_price(300000, "$") == "300 000 $"
            assert fmt_wiki_price(0, "MC") == "—"
        k.db.execute(
            "INSERT INTO market_prices(server_id, category, item_name, min_price, "
            "avg_price, max_price, listings_count, updated_at) "
            "VALUES ('RU1','items','Платье вечернее',10,20,30,1,?)", (now(),))
        k.db.commit()
        assert k.wiki_images_save_bg({"Платье вечернее": {
            "url": "https://cdn.majestic-files.net/c/p.png",
            "gender": "female", "type": "Верх", "is_clothes": True}}) == 1
        clothes_page = k.market_page("RU1", "", "clothes")
        assert clothes_page["total"] == 1, clothes_page
        assert clothes_page["rows"][0]["item_name"] == "Платье вечернее"
        assert clothes_page["wiki"].get("платье вечернее", "").endswith("p.png")
        assert k.market_page("RU1", "", "clothes", clothes_gender="male")["total"] == 0
        assert k.market_page("RU1", "", "clothes", clothes_gender="female",
                             clothes_type="Верх")["total"] == 1
        assert clothes_match_key("Платье вечернее (Женская) [Ж] №1") == \
            "платье вечернее"
        k.market_save("RU4", "items", [
            {"item_name": "Платье вечернее (Женская) [Ж] №1",
             "min_price": 10, "avg_price": 20, "max_price": 30,
             "listings_count": 1}])
        decorated = k.market_search("RU4")
        assert decorated[0]["category"] == CLOTHES_CATEGORY
        assert decorated[0]["sub_category"] == "Верх", dict(decorated[0])
        assert decorated[0]["gender"] == "female", dict(decorated[0])
        assert decorated[0]["image_url"].endswith("p.png"), dict(decorated[0])
        k.market_save("RU3", "items", [
            {"item_name": "Платье вечернее", "min_price": 10, "avg_price": 20,
             "max_price": 30, "listings_count": 1},
            {"item_name": "Жерех", "min_price": 10, "avg_price": 20,
             "max_price": 30, "listings_count": 1}])
        ru3 = {r["item_name"]: r["category"] for r in k.market_search("RU3")}
        assert ru3 == {"Платье вечернее": CLOTHES_CATEGORY, "Жерех": "items"}, ru3
        # база без цвета/уточнений: is_clothes=1 -> Одежда, is_clothes=0 -> Предметы
        assert clothes_base_key("Чёрная кобура с жёлтым тазером") == "кобура"
        assert k.wiki_images_save_bg({
            "Кобура": {"url": "https://cdn.majestic-files.net/c/k.png",
                       "gender": "male", "type": "Аксессуары",
                       "is_clothes": True, "wiki_price": 700},
            "Жерех": "https://cdn.example/zherekh.webp"}) == 2
        k.db.execute(
            "INSERT OR REPLACE INTO market_prices(server_id, category, item_name, "
            "min_price, avg_price, max_price, listings_count, updated_at) "
            "VALUES ('RU5','items','Чёрная кобура с жёлтым тазером',10,20,30,1,?),"
            "('RU5','items','Жерех',10,20,30,1,?)", (now(), now()))
        k.db.commit()
        k.market_tag_clothes_bg()
        ru5 = {r["item_name"]: r["category"] for r in k.market_search("RU5")}
        assert ru5["Чёрная кобура с жёлтым тазером"] == CLOTHES_CATEGORY, ru5
        assert ru5["Жерех"] == "items", ru5
        # одежда без рыночных продаж: цена берётся из wiki_price каталога Wiki
        kobra_page = k.market_page("RU1", "", "clothes", clothes_gender="male")
        assert kobra_page["total"] == 1, kobra_page
        assert kobra_page["rows"][0]["item_name"] == "Кобура", kobra_page["rows"]
        assert kobra_page["rows"][0]["avg_price"] == 700, kobra_page["rows"][0]
        assert kobra_page["rows"][0]["listings_count"] == 0, kobra_page["rows"][0]
        assert kobra_page["rows"][0]["price_source"] == "wiki", kobra_page["rows"][0]
        assert kobra_page["rows"][0]["wiki_currency"] == "$", kobra_page["rows"][0]
        assert k.market_page("RU1", "", "clothes",
                             clothes_type="Аксессуары")["total"] == 1
        # строка-URL не затирает метаданные и цену из JSON-каталога
        assert k.wiki_images_save_bg({
            "Кобура": {"url": "https://cdn.majestic-files.net/c/k2.png",
                       "gender": "male", "type": "Аксессуары",
                       "is_clothes": True, "wiki_price": 999,
                       "wiki_currency": "MC", "gov_allowed": "Разрешено"}}) == 1
        assert k.wiki_images_save_bg({
            "Кобура": "https://cdn.majestic-files.net/c/k3.png"}) == 1
        kobra_row = k.db.execute(
            "SELECT * FROM wiki_images_map WHERE name_key='кобура'").fetchone()
        assert kobra_row["wiki_price"] == 999 and kobra_row["wiki_currency"] == "MC"
        assert kobra_row["gov_allowed"] == "Разрешено"
        assert kobra_row["url"].endswith("k3.png")
        # цена/валюта/допуск из «богатой» записи перезаписываются даже в 0 и ''
        assert k.wiki_images_save_bg({
            "Кобура": {"url": "https://cdn.majestic-files.net/c/k4.png",
                       "gender": "male", "type": "Аксессуары",
                       "is_clothes": True, "wiki_price": 0,
                       "wiki_currency": "MC", "gov_allowed": ""}}) == 1
        kobra_row = k.db.execute(
            "SELECT * FROM wiki_images_map WHERE name_key='кобура'").fetchone()
        assert kobra_row["wiki_price"] == 0 and kobra_row["wiki_currency"] == ""
        assert kobra_row["gov_allowed"] == ""
        # seed-файл: атомарная запись, чтение в пустую базу, метаданные и свежесть
        seed_path = Path(tempfile.gettempdir()) / "kassa_selftest_seed.json.gz"
        seed_path.unlink(missing_ok=True)
        try:
            assert save_clothes_seed({
                "Синий свитер": {"url": "https://cdn.majestic-files.net/s.webp",
                                 "gender": "male", "type": "Верх",
                                 "sub_category": "Верх", "is_clothes": True,
                                 "wiki_price": 1500, "wiki_currency": "MC",
                                 "gov_allowed": "Разрешено"},
                "Жерех": "https://cdn.example/zherekh.webp"}, seed_path)
            with gzip.open(seed_path, "rt", encoding="utf-8") as fh:
                seed_payload = json.load(fh)
            assert seed_payload["updated_at"] and list(seed_payload["items"]) == [
                "Синий свитер"], seed_payload
            other = Kassa(Path(tempfile.gettempdir()) / "kassa_selftest_seed.db")
            try:
                assert other.wiki_images_count() == 0
                assert other.wiki_images_load_seed(seed_path) == 1
                assert other.wiki_images_load_seed(seed_path) == 0
                seeded = other.db.execute(
                    "SELECT * FROM wiki_images_map WHERE name_key='синий свитер'"
                ).fetchone()
                assert seeded["wiki_price"] == 1500 and seeded["wiki_currency"] == "MC"
                assert seeded["source"] == "wiki-seed" and seeded["gov_allowed"] == "Разрешено"
                assert other.wiki_images_updated() == seed_payload["updated_at"]
            finally:
                other.close()
                for suffix in ("", "-wal", "-shm"):
                    Path(str(other.path) + suffix).unlink(missing_ok=True)
        finally:
            seed_path.unlink(missing_ok=True)
        assert fmt_wiki_price(1250, "MC") == "1 250 MC"
        assert fmt_wiki_price(300000, "$") == "300 000 $"
        assert MARKET_SERVER_LABEL["RU12"] == "Boston", MARKET_SERVER_LABEL["RU12"]
        assert MARKET_SERVER_BY_CITY["Boston"] == "RU12"
        theme = theme_palette("majestic")
        assert (theme["bg"], theme["card"], theme["accent"]) == (
            "#0A0A0E", "#121218", "#E11D48"), theme
        assert theme["line"] == "#261B24" and theme["accent_hover"] == "#BE123C"
        assert theme_palette("obsidian")["accent"] == "#E11D48"
        assert theme_palette()["bg"] == "#0A0A0E"
        dark = theme_palette("dark")
        assert (dark["bg"], dark["card"], dark["line"], dark["accent"],
                dark["accent_hover"], dark["text"]) == (
            "#0E0F12", "#16181D", "#262932", "#E4E4E7", "#D4D4D8",
            "#F4F4F5"), dark
        light = theme_palette("light")
        assert (light["bg"], light["card"], light["text"], light["accent"],
                light["accent_hover"], light["line"]) == (
            "#F4F5F7", "#FFFFFF", "#111827", "#334155", "#1E293B",
            "#DCE0E8"), light
        assert theme_palette("blue")["accent"] == "#E4E4E7"
        assert theme_palette("blue")["bg"] == "#0E0F12"
        assert set(THEME_PRESETS) == {"majestic", "dark", "light"}
        assert (normalize_theme(None)["preset"] == "majestic"
                and THEME_PRESETS["majestic"]["label"] == "По умолчанию")
        assert normalize_theme({"preset": "blue", "text": "#E8EDF7"})["preset"] == "dark"
        custom_theme = normalize_theme({"preset": "custom", "bg": "#101010",
                                        "card": "#202020", "accent": "#303030",
                                        "text": "#F0F0F0"})
        assert custom_theme["preset"] == "custom" and "line" not in custom_theme
        # доход в час: онлайновые сессии за вчера
        yday = date.today() - timedelta(days=1)
        k.db.execute("INSERT INTO online(started_at, ended_at) VALUES (?,?)",
                     (f"{yday.isoformat()} 10:00:00",
                      f"{yday.isoformat()} 12:00:00"))
        k.db.commit()
        assert k.online_seconds_between(yday, date.today()) == 7200
        rate = k.stats_rate_data(f"{yday.isoformat()} 00:00:00", yday,
                                 date.today())
        assert rate["seconds"] == 7200 and rate["income"] >= 0, rate

        # полный сброс и очистка имён профилей
        assert clean_profile_name(' Игрок/1:*? ') == "Игрок_1___"
        k.reset_all()
        assert k.ops() == [] and k.rules() == []
        assert k.balance("cash") == 0 and k.balance("bank") == 0
        assert k.get_setting("overlay_opacity") is None
        assert k.db.execute(
            "SELECT COUNT(*) FROM market_prices").fetchone()[0] == 0
        assert k.wiki_images_count() == 0

        # config: шаблон -> config.json, запись/чтение, миграция старых настроек из базы
        base_tmp = Path(tempfile.gettempdir())
        example_p = base_tmp / "kassa_selftest_example.json"
        cfg_p = base_tmp / "kassa_selftest_config.json"
        cfg_p2 = base_tmp / "kassa_selftest_config2.json"
        for f in (example_p, cfg_p, cfg_p2, cfg_p.with_suffix(".json.bak")):
            f.unlink(missing_ok=True)
        try:
            example_p.write_text(json.dumps(CONFIG_DEFAULTS, ensure_ascii=False),
                                 encoding="utf-8")
            created = ensure_config(cfg_p, example_p)
            assert cfg_p.exists() and created["majestic_api_key"] == ""
            assert created["default_server_id"] == "RU1"
            config_set("majestic_api_key", "selftest-key", cfg_p)
            assert config_get("majestic_api_key", path=cfg_p) == "selftest-key"
            assert ensure_config(cfg_p2, example_p)["default_server_id"] == "RU1"
            k.set_setting("market_api_key", "legacy-key")
            k.set_setting("default_server_id", "RU5")
            migrated = migrate_config_from_db(k, cfg_p2)
            assert migrated["majestic_api_key"] == "legacy-key", migrated
            assert migrated["default_server_id"] == "RU5", migrated
            assert k.get_setting("market_api_key") is None
            assert k.get_setting("default_server_id") is None
            # тема и параметры запуска читаются/пишутся в config.json
            old_cfg_path = CONFIG_PATH
            globals()["CONFIG_PATH"] = cfg_p2
            try:
                k.set_setting("ui_theme", json.dumps({"preset": "dark"}))
                assert load_theme(k)["preset"] == "dark"
                saved_theme = save_theme({"preset": "light"}, k)
                assert saved_theme["preset"] == "light"
                assert config_get("ui_theme")["preset"] == "light"
                assert load_theme(k)["preset"] == "light"
                save_launch_setting(k, "launch_window", "maximized")
                assert config_get("launch_window") == "maximized"
                assert launch_setting(k, "launch_window", "tray") == "maximized"
                config_set("launch_window", "tray")
                k.set_setting("launch_window", "")
                assert launch_setting(k, "launch_window", "tray") == "tray"
                assert launch_setting(k, "launch_autostart", "0") == "0"
            finally:
                globals()["CONFIG_PATH"] = old_cfg_path
        finally:
            for f in (example_p, cfg_p, cfg_p2, cfg_p.with_suffix(".json.bak")):
                f.unlink(missing_ok=True)

        # кеш изображений: заглушка и чтение с диска без сети
        assert ImageCache is not None and image_placeholder is not None
        if Image is not None:
            img_dir = base_tmp / "kassa_selftest_images"
            cache = ImageCache(img_dir, workers=1)
            assert cache.mem_limit == 80
            got = queue.Queue()
            cache.load_async("", 64, "vehicles", lambda im: got.put(im))
            placeholder_img = got.get(timeout=3)
            assert placeholder_img is not None and placeholder_img.size == (64, 64)
            url = "https://example.invalid/cached.png"
            path = cache._path(url)
            path.parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGBA", (32, 20), (240, 90, 126, 255)).save(path, format="PNG")
            cache._download = lambda _url: (_ for _ in ()).throw(
                AssertionError("сеть не должна вызываться для кеша"))
            cache.load_async(url, 64, "items", lambda im: got.put(im))
            cached_img = got.get(timeout=3)
            assert cached_img is not None and cached_img.size == (64, 64)
            for item in path.parent.glob("*"):
                try:
                    item.unlink()
                except OSError:
                    pass
            try:
                path.parent.rmdir()
            except OSError:
                pass

        # ответ API -> строки цен и 401 без сети: подменяем urlopen
        class FakeResp:
            def __init__(self, data):
                self.data = data

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self):
                return self.data

        sample = json.dumps({"result": {"itemStatistics": [
            {"itemName": "Жерех", "minPrice": 10, "averagePrice": 20,
             "maxPrice": 30, "soldCount": 4, "itemId": 123,
             "image": "https://cdn.example/items/zherekh.png"}]}}).encode()
        old_open = urllib.request.urlopen
        # Селфтест оффлайн: отключаем curl_cffi, чтобы работал подменённый urlopen.
        old_cffi = globals().get("_cffi_session")
        globals()["_cffi_session"] = lambda: None

        globals()["_market_last"] = 0.0
        urllib.request.urlopen = lambda *_a, **_kw: FakeResp(sample)
        try:
            fetched = market_fetch("test-key", "RU1", "items")
        finally:
            globals()["_market_last"] = 0.0
        assert fetched == [{"item_name": "Жерех", "min_price": 10,
                            "avg_price": 20, "max_price": 30,
                            "listings_count": 4, "item_id": "123",
                            "image_url": "https://cdn.example/items/zherekh.png"}], fetched

        def deny_401(*_a, **_kw):
            raise urllib.error.HTTPError("u", 401, "no", {}, None)

        globals()["_market_last"] = 0.0
        urllib.request.urlopen = deny_401
        try:
            try:
                market_fetch("bad", "RU1", "items")
            except MarketError as exc:
                assert "401" in str(exc), exc
                assert "неверный" in str(exc), exc
            else:
                raise AssertionError("401 должен давать MarketError")
        finally:
            globals()["_market_last"] = 0.0

        def deny_403(*_a, **_kw):
            raise urllib.error.HTTPError("u", 403, "no", {},
                                         io.BytesIO(b'{"errorDescription":"Forbidden"}'))

        globals()["_market_last"] = 0.0
        urllib.request.urlopen = deny_403
        try:
            try:
                market_fetch("bad", "RU1", "items")
            except MarketError as exc:
                assert "403" in str(exc), exc
                assert "Forbidden" in str(exc), exc
            else:
                raise AssertionError("403 должен давать MarketError")
        finally:
            globals()["_market_last"] = 0.0
        # заголовки запроса: браузерный UA, Accept, X-API-KEY с очищенным ключом
        seen = {}

        def spy_open(request, *_a, **_kw):
            seen["headers"] = {k.lower(): v for k, v in request.header_items()}
            return FakeResp(sample)

        globals()["_market_last"] = 0.0
        urllib.request.urlopen = spy_open
        try:
            market_fetch("  'test-key'  ", "RU1", "items")
        finally:
            urllib.request.urlopen = old_open
            globals()["_cffi_session"] = old_cffi
            globals()["_market_last"] = 0.0
        hdrs = seen["headers"]
        assert hdrs.get("x-api-key") == "test-key", hdrs
        assert hdrs.get("accept") == "application/json", hdrs
        assert hdrs.get("origin") == "https://majestic-rp.ru", hdrs
        assert hdrs.get("referer", "").startswith("https://majestic-rp.ru"), hdrs
        assert hdrs.get("user-agent", "").startswith("Mozilla/5.0"), hdrs
        assert _http_error_detail(b'{"errorDescription":"Invalid key"}') == "Invalid key"
        assert len(_http_error_detail("x" * 200)) == 80
        assert _http_error_detail(b"<html>cloudflare</html>") == "блокировка Cloudflare"
        assert clean_api_key(' "abc" ') == "abc"
        assert _normalize_config({"majestic_api_key": " 'qz' "})["majestic_api_key"] == "qz"
        # 403 от API (JSON) — обычный ответ, а не блокировка Cloudflare
        def _raise403(body):
            raise urllib.error.HTTPError("u", 403, "no", {}, body)

        try:
            urllib.request.urlopen = lambda *_a, **_kw: _raise403(
                io.BytesIO(b'{"errorDescription":"Forbidden"}'))
            code, body = _market_request("https://api.example/x", {}, 45)
            assert code == 403 and b"Forbidden" in body, (code, body)
            # HTML-заглушка Cloudflare без curl_cffi возвращает исходный 403
            globals()["_cffi_session"] = lambda: None
            urllib.request.urlopen = lambda *_a, **_kw: _raise403(
                io.BytesIO(b"<html>Just a moment...</html>"))
            code, body = _market_request("https://api.example/x", {}, 45)
            assert code == 403 and b"Just a moment" in body, (code, body)
        finally:
            urllib.request.urlopen = old_open
            globals()["_cffi_session"] = old_cffi
        # ленивый сетевой слой кеша фото работает через urllib без curl_cffi
        _load_image_cache()
        from image_cache import _http_session as _probe_session
        _probe_session().close()
        # лимит запросов: после запроса до следующего ждём почти 13.5 с
        globals()["_market_last"] = time.monotonic() - 1.0
        assert 11.0 < market_wait_seconds() <= 12.6, market_wait_seconds()
        globals()["_market_last"] = 0.0
    finally:
        k.close()
        for f in (p, Path(str(p) + "-wal"), Path(str(p) + "-shm")):
            f.unlink(missing_ok=True)
    print("selftest OK")


def main():
    if "--selftest" in sys.argv:
        selftest()
        return
    if "--wait-pid" in sys.argv:
        try:
            old_pid = int(sys.argv[sys.argv.index("--wait-pid") + 1])
        except (ValueError, IndexError):
            old_pid = 0
        if old_pid > 0:
            k32 = ctypes.windll.kernel32
            k32.OpenProcess.restype = wintypes.HANDLE
            k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
            k32.CloseHandle.argtypes = [wintypes.HANDLE]
            handle = k32.OpenProcess(0x00100000, False, old_pid)  # SYNCHRONIZE
            if handle:
                k32.WaitForSingleObject(handle, 5000)
                k32.CloseHandle(handle)
            time.sleep(0.15)
    if not single_instance():
        ctypes.windll.user32.MessageBoxW(
            0, "Majestic Helper уже запущена — ищи окно на панели задач.", APP, 0x40)
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    _set_app_id()
    try:
        kassa, profile = open_database()
    except (sqlite3.Error, OSError) as exc:
        ctypes.windll.user32.MessageBoxW(
            0, f"Не получается открыть базу рядом с программой:\n{exc}\n\n"
               "Перенеси папку с программой в свою папку, например в Документы.", APP, 0x10)
        return
    backup_db(kassa.path)
    try:
        migrate_config_from_db(kassa)
    except Exception:
        pass
    theme = load_theme(kassa)
    apply_palette(theme)
    root = tk.Tk()
    root.withdraw()
    set_app_icon(root)
    splash = Splash(root, theme)
    splash.run_loading()
    app = App(root, kassa, profile)
    splash.show_done()
    splash.close()
    splash = None
    app._splash_open = False
    if launch_setting(kassa, "launch_window", "maximized") == "maximized":
        app.main.open_startup()     # 1280x820 строго по центру, шапка и панель задач видны
        app.show_main()
    else:
        root.withdraw()             # свёрнуто в панель задач (трей)
    if "--smoke" in sys.argv:
        root.after(500, app.show_main)
        root.after(1000, app.hide_to_tray)
        root.after(1500, app.quit)
    root.mainloop()


if __name__ == "__main__":
    main()
