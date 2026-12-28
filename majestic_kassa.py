# Majestic Helper ? backend ??? GUI: SQLite/Kassa, ???????, ?????????,
# ???????????, ??????-???????, ??????????? ?????????? GTA5. ????????????
# ??????????? pyside_app (PySide6); tkinter-???????? ???????.
import ctypes
import csv
import gzip
import hashlib
import json
import os
import random
import re
import sqlite3
import sys
import threading
import time
import winreg
from ctypes import wintypes
from datetime import datetime, timedelta
from pathlib import Path

# Тяжёлые библиотеки грузятся лениво, при первом реальном обращении:
# запуск окна не ждёт PIL и requests.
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
VERSION = "5.1.0"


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
    ("clothes", "Одежда", "clothesStatistics"),
    ("vehicles", "Транспорт", "vehicleStatistics"),
    ("houses", "Дома", "houseStatistics"),
    ("apartments", "Квартиры", "apartmentStatistics"),
)
FLETCHER_BASE = "https://fletcher-wiki.ru"
FLETCHER_PAGE = FLETCHER_BASE + "/majestic/marketplace-prices"
FLETCHER_CATEGORIES = {
    "items": "items", "clothes": "clothes", "vehicles": "transport",
    "houses": "houses", "apartments": "apartments",
}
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
    exact, partial = {}, {}
    for row in rows:
        meta = {"name_key": row["name_key"], "url": row["url"] or "",
                "gender": row["gender"] or "",
                "sub_category": row["sub_category"] or ""}
        variants = {clothes_match_key(row["name"]), clothes_base_key(row["name"])}
        for base in variants:
            if not base:
                continue
            exact.setdefault(base, meta)
            if len(base) >= 5 and base not in partial:
                partial[base] = meta
    return exact, partial


def match_clothes_catalog(name, index, keys=None):
    """Подобрать вещь из одежды Wiki по названию товара из API."""
    exact, partial = index
    if keys is None:
        keys = [key for key in (clothes_match_key(name), clothes_base_key(name))
                if key]
    if not keys:
        return None
    for key in keys:
        hit = exact.get(key)
        if hit:
            return hit
    # Самый длинный base-ключ, входящий в название: перебор подстрок
    # вместо линейного прохода по всему каталогу на каждый товар.
    for key in keys:
        for size in range(len(key), 4, -1):
            for start in range(0, len(key) - size + 1):
                hit = partial.get(key[start:start + size])
                if hit is not None:
                    return hit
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
            CREATE INDEX IF NOT EXISTS idx_ops_category ON ops(category);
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
        keys = [key for key in (clothes_match_key(name), clothes_base_key(name))
                if key]
        if not keys:
            return None
        item_meta = match_clothes_catalog(name, items_index, keys)
        if item_meta:
            return "items", item_meta
        clothes_meta = match_clothes_catalog(name, clothes_index, keys)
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
        db_category = CLOTHES_CATEGORY if category == "clothes" else category
        is_items = db_category in ("items", CLOTHES_CATEGORY)
        clothes_index = items_index = None
        if is_items:
            clothes_index = Kassa._clothes_index_conn(conn)
            items_index = Kassa._items_index_conn(conn)
        data = []
        for idx, row in enumerate(rows):
            if idx and idx % 200 == 0:
                time.sleep(0.001)  # отдаём GIL GUI-потоку
            if not row["item_name"]:
                continue
            row_category = row.get("category") or db_category
            sub_category = row.get("sub_category") or ""
            gender = row.get("gender") or ""
            image_url = row.get("image_url") or ""
            if is_items:
                matched = Kassa._match_market_meta(
                    row["item_name"], clothes_index, items_index)
                if matched:
                    meta_category, meta = matched
                    if meta_category == CLOTHES_CATEGORY:
                        if not row.get("category"):
                            row_category = CLOTHES_CATEGORY
                        sub_category = (sub_category or meta["sub_category"]
                                        or clothes_type_of(row["item_name"]))
                        gender = (gender or meta["gender"]
                                  or clothes_gender(row["item_name"]))
                    # каталог Wiki/CDN надёжнее ссылок нового API Fletcher
                    image_url = meta["url"] or image_url
            data.append((server_id, row_category, row["item_name"],
                         row["min_price"], row["avg_price"], row["max_price"],
                         row["listings_count"], image_url,
                         row.get("item_id") or "", sub_category, gender, ts))
        # Одна пакетная транзакция: DELETE + executemany всех позиций сразу.
        with conn:
            cursor = conn.cursor()
            cursor.execute(
                "DELETE FROM market_prices WHERE server_id=? AND category=?",
                (server_id, db_category))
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
                    vcol = lambda k, v=value: str(v.get(k) or "").strip()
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
                if entry["url"]:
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
                if entry["url"]:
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
        row = self.db.execute(
            "SELECT COALESCE(SUM(CASE WHEN kind='in' THEN amount END),0) inc, "
            "COALESCE(SUM(CASE WHEN kind='out' THEN amount END),0) exp, "
            f"COUNT(*) cnt FROM ops WHERE {where}", args).fetchone()
        return row["inc"], row["exp"], row["cnt"]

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
    elif url.startswith("/"):
        url = FLETCHER_BASE + url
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


def _fletcher_ref_id(ref):
    if not isinstance(ref, dict):
        return ""
    for key in ("id", "itemId", "item_id", "modelId", "model_id"):
        value = ref.get(key)
        if value is not None and str(value).strip():
            return str(value).strip()
    return ""


def _fletcher_image_url(raw, ref, category="items"):
    """Фото позиции Fletcher API: быстрый CDN по id, затем явный URL."""
    explicit = _market_explicit_image(raw, category)
    if not explicit:
        explicit = _market_explicit_image(ref, category)
    if explicit.startswith(MARKET_API):
        explicit = FLETCHER_BASE + explicit[len(MARKET_API):]
    ident = _fletcher_ref_id(ref) or _market_identifier(raw, category)
    cdn = ""
    # у одежды свои hashed-пути clothesImages, шаблон inventory/items/{id} не подходит
    if ident and category != CLOTHES_CATEGORY:
        cdn = market_cdn_url(ident, category) or market_item_cdn_url(ident)
    if explicit and "fletcher-wiki.ru" not in explicit:
        return explicit
    return cdn or explicit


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


_FLETCHER_LOCK = threading.Lock()
_FLETCHER_SESSION = None
_FLETCHER_CLEAR_UNTIL = 0.0
FLETCHER_INTERVAL = 2.0          # пауза между запросами к API Fletcher
_FLETCHER_API_GATE = threading.Lock()
_FLETCHER_API_LAST = 0.0


def _fletcher_gate():
    """Не чаще одного запроса к API Fletcher раз в FLETCHER_INTERVAL."""
    global _FLETCHER_API_LAST
    with _FLETCHER_API_GATE:
        wait = FLETCHER_INTERVAL - (time.monotonic() - _FLETCHER_API_LAST)
        if wait > 0:
            time.sleep(wait)
        _FLETCHER_API_LAST = time.monotonic()
_FLETCHER_MARK_HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "Content-Type": "application/json",
    "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8",
}


def _fletcher_mark_headers():
    return {**_FLETCHER_MARK_HEADERS, "Origin": FLETCHER_BASE,
            "Referer": FLETCHER_PAGE, "sec-fetch-site": "same-origin",
            "sec-fetch-mode": "cors", "sec-fetch-dest": "empty"}


def _fletcher_solve_challenge(session):
    """Анти-бот fletcher-wiki: proof-of-work + cookie __Host-l7_clearance."""
    page = session.get(
        FLETCHER_PAGE, impersonate="chrome", timeout=30,
        headers={"Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
                 "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8"})
    text = page.text or ""
    if "l7-config" not in text:
        return
    match = re.search(r'data-flow="([^"]*)"', text)
    flow = match.group(1) if match else ""
    headers = _fletcher_mark_headers()
    resp = session.post(
        FLETCHER_BASE + "/_r/init", impersonate="chrome", timeout=30,
        json={"webdriver": False, "automation": [], "flow": flow},
        headers=headers)
    if not resp.ok:
        raise MarketError(f"Fletcher Wiki: проверка браузера HTTP {resp.status_code}.")
    data = resp.json()
    nonce = bytes.fromhex(str(data["nonce"]))
    difficulty = int(data.get("difficulty") or 0)
    shift = max(0, 32 - difficulty)
    hi = random.getrandbits(32)
    prefix = nonce + hi.to_bytes(4, "big")
    started = time.monotonic()
    lo_found = -1
    lo = 0
    while lo < (1 << 32):
        digest = hashlib.sha256(prefix + lo.to_bytes(4, "big")).digest()
        if int.from_bytes(digest[:4], "big") >> shift == 0:
            lo_found = lo
            break
        lo += 1
    if lo_found < 0:
        raise MarketError("Fletcher Wiki: не удалось пройти проверку браузера.")
    elapsed = int((time.monotonic() - started) * 1000)
    resp = session.post(
        FLETCHER_BASE + "/_r/verify", impersonate="chrome", timeout=30,
        json={"token": data["token"],
              "counter": str((hi << 32) | lo_found),
              "solve_ms": elapsed, "flow": data.get("flow", flow),
              "delivery": ""}, headers=headers)
    if not resp.ok:
        raise MarketError(f"Fletcher Wiki: проверка браузера HTTP {resp.status_code}.")
    receipt = (resp.json() or {}).get("receipt")
    if receipt:
        resp = session.post(
            FLETCHER_BASE + "/_r/confirm", impersonate="chrome", timeout=30,
            json={"receipt": receipt}, headers=headers)
        if not resp.ok:
            raise MarketError(
                f"Fletcher Wiki: подтверждение HTTP {resp.status_code}.")


def _fletcher_session(note=None):
    global _FLETCHER_SESSION, _FLETCHER_CLEAR_UNTIL
    if _FLETCHER_SESSION is None:
        session = _cffi_session()
        if session is None:
            raise MarketError("Fletcher Wiki: не установлен curl-cffi.")
        _FLETCHER_SESSION = session
        _FLETCHER_CLEAR_UNTIL = 0.0
    if time.monotonic() >= _FLETCHER_CLEAR_UNTIL:
        if note:
            note("Fletcher Wiki: проверка браузера…")
        _fletcher_solve_challenge(_FLETCHER_SESSION)
        _FLETCHER_CLEAR_UNTIL = time.monotonic() + 3600
    return _FLETCHER_SESSION


def _fletcher_api_page(session, server_id, fletcher_category, page):
    params = {"categories": fletcher_category, "server": server_id or "all",
              "page": page, "limit": 100, "project": "majestic"}
    url = FLETCHER_BASE + "/api/marketplace/prices"
    headers = {"Accept": "application/json",
               "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8",
               "Referer": FLETCHER_PAGE}
    _fletcher_gate()
    resp = session.get(url, params=params, impersonate="chrome",
                       timeout=45, headers=headers)
    if resp.status_code in (401, 403) or "l7-config" in (resp.text or "")[:4000]:
        global _FLETCHER_CLEAR_UNTIL
        _FLETCHER_CLEAR_UNTIL = 0.0
        session = _fletcher_session()
        _fletcher_gate()
        resp = session.get(url, params=params, impersonate="chrome",
                           timeout=45, headers=headers)
    if resp.status_code == 429:
        raise MarketError(
            "Fletcher Wiki временно ограничил запросы (HTTP 429). "
            "Подождите несколько минут и не обновляйте цены слишком часто.")
    if resp.status_code != 200:
        raise MarketError(f"Fletcher Wiki ответил HTTP {resp.status_code}.")
    try:
        data = resp.json()
    except ValueError:
        raise MarketError("Fletcher Wiki вернул некорректный ответ.") from None
    if not isinstance(data, dict) or data.get("status") != "ok":
        raise MarketError("Fletcher Wiki вернул ошибку.")
    return data


def market_fetch(api_key, server_id, category, note=None):
    """Цены и фото с fletcher-wiki.ru/majestic/marketplace-prices (api_key не нужен)."""
    fletcher_category = FLETCHER_CATEGORIES.get(category)
    if not fletcher_category:
        return []
    cache_mod = _load_image_cache()
    slug_map = getattr(cache_mod, "CLOTHES_SLUGS", {}) if cache_mod else {}
    with _FLETCHER_LOCK:
        rows = []
        page = 1
        total = None
        while True:
            if note and page == 1:
                note("Fletcher Wiki: загрузка цен…")
            data = _fletcher_api_page(
                _fletcher_session(note), server_id, fletcher_category, page)
            raw_rows = data.get("rows") or []
            total = int(data.get("total") or total or 0)
            if not raw_rows:
                break
            for raw in raw_rows:
                if not isinstance(raw, dict):
                    continue
                name = str(raw.get("name") or "").strip()
                if not name:
                    continue
                stats = raw
                if server_id and server_id != "all":
                    stats = next(
                        (item for item in (raw.get("servers") or [])
                         if str(item.get("serverId") or "") == str(server_id)),
                        None)
                    if stats is None:
                        continue
                source_cat = str(raw.get("category") or fletcher_category)
                if source_cat == "clothes":
                    db_category = CLOTHES_CATEGORY
                elif source_cat == "transport":
                    db_category = "vehicles"
                else:
                    db_category = source_cat
                sub_category = gender = ""
                if db_category == CLOTHES_CATEGORY:
                    gender = str(raw.get("gender") or "")
                    slug = str(raw.get("clothesType") or "")
                    sub_category = (slug_map.get(slug, "")
                                    or clothes_type_of(name))
                ref = raw.get("ref") or {}
                rows.append({
                    "item_name": name,
                    "category": db_category,
                    "min_price": int(stats.get("minPrice") or 0),
                    "avg_price": int(stats.get("averagePrice") or 0),
                    "max_price": int(stats.get("maxPrice") or 0),
                    "listings_count": int(stats.get("soldCount") or 0),
                    "image_url": _fletcher_image_url(raw, ref, db_category),
                    "item_id": _fletcher_ref_id(ref),
                    "sub_category": sub_category,
                    "gender": gender,
                })
            if len(raw_rows) < 100 or (total and page * 100 >= total):
                break
            page += 1
        if not rows:
            raise MarketError("Fletcher Wiki вернул пустой список — попробуй позже.")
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
