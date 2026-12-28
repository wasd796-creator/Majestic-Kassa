# Majestic Helper 5.0 — вкладка «Fletcher Wiki»: справочные таблицы с
# fletcher-wiki.ru (мин/макс цен рынка, ограбление домов, оружие, навыки).
# Сайт закрыт анти-ботом и не отдаёт открытого API, поэтому данные лежат в
# локальном сжатом seed, а правки пользователя хранятся отдельно по профилю
# и серверу в fletcher_cache.json. Модуль не импортирует majestic_kassa:
# виджеты и палитра передаются через mk (sys.modules[__name__]).
import gzip
import json
import os
import re
import threading

SEED_NAME = "fletcher_seed.json.gz"
CACHE_NAME = "fletcher_cache.json"
_CACHE_LOCK = threading.Lock()

DATASETS = (
    ("minmax", "Мин/Макс рынка"),
    ("robbery", "Ограбление домов"),
    ("weapons", "Оружие"),
    ("skills", "Навыки"),
)
EDITABLE = {"minmax": ("min", "max"),
            "robbery": ("std", "prem")}
RARITY_COLORS = {
    "Обычный": "#94A3B8",
    "Необычный": "#4ADE80",
    "Редкий": "#60A5FA",
    "Эпический": "#C084FC",
    "Легендарный": "#FBBF24",
}
RARITY_ORDER = {name: index for index, name in enumerate(RARITY_COLORS)}
CHARACTER_SKILL_CODES = {
    "wheelie_ability", "stamina", "lung_capacity", "flying_ability",
    "strength", "stealth_ability", "shooting_ability",
}


def seed_path():
    """Путь к fletcher_seed.json.gz рядом с программой или внутри .exe."""
    import sys
    packed = getattr(sys, "_MEIPASS", None)
    here = os.path.dirname(os.path.abspath(__file__))
    candidates = [os.path.join(packed, SEED_NAME)] if packed else []
    candidates += [os.path.join(here, SEED_NAME), SEED_NAME]
    for path in candidates:
        if path and os.path.exists(path):
            return path
    return None


def load_seed():
    path = seed_path()
    if not path:
        return {}
    try:
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            data = json.load(fh)
    except Exception:
        return {}
    if not isinstance(data, dict):
        return {}
    return {key: list(data.get(key) or []) for key, _title in DATASETS}


def _cache_path(base):
    return os.path.join(str(base or os.getcwd()), CACHE_NAME)


def load_cache(base):
    path = _cache_path(base)
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_cache(base, cache):
    path = _cache_path(base)
    tmp = path + ".tmp"
    try:
        with _CACHE_LOCK:
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(cache, fh, ensure_ascii=False, indent=1)
            os.replace(tmp, path)
        return True
    except Exception:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
        return False


def _bucket(cache, profile, server, dataset, create=False):
    """Правки цен: cache[профиль][сервер][таблица][название предмета]."""
    node = cache
    for key in (profile, server, dataset):
        if not isinstance(node.get(key), dict):
            if not create:
                return {}
            node[key] = {}
        node = node[key]
    return node


def _num(value):
    text = str(value if value is not None else "").strip()
    text = text.replace(" ", "").replace(",", ".")
    text = "".join(ch for ch in text if ch.isdigit() or ch in ".-")
    try:
        return float(text)
    except ValueError:
        return None


def _sort_num(value):
    """Число из строки вроде «0,52 $», «1 980 $», «24 hp», «3.3kg»."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    text = str(value if value is not None else "").replace("\xa0", "")
    text = text.replace(" ", "").replace(",", ".")
    match = re.search(r"-?\d+(?:\.\d+)?", text)
    return float(match.group()) if match else None


def _weight_kg(value):
    """Вес с сайта хранится в сотых долях кг: 865 -> 8.65 кг."""
    try:
        return float(str(value).replace(",", ".")) / 100.0
    except (TypeError, ValueError):
        return None


def _fmt_weight(value):
    if value is None or value == "":
        return "—"
    number = _weight_kg(value)
    if number is None:
        return str(value)
    if abs(number - round(number)) < 1e-9:
        return str(int(round(number)))
    return f"{number:.2f}".rstrip("0").rstrip(".").replace(".", ",")


def _fmt_money(value):
    try:
        value = float(value)
    except (TypeError, ValueError):
        return "—"
    if abs(value - round(value)) < 1e-9:
        return f"{int(round(value)):,}".replace(",", " ") + " $"
    return f"{value:,.2f}".replace(",", " ").replace(".", ",") + " $"


def _self_check():
    assert _num("1 234,5 $") == 1234.5
    assert _num("abc") is None
    assert _sort_num("1 980 $") == 1980.0
    assert _sort_num("0,52 $") == 0.52
    assert _sort_num("24 hp") == 24.0
    assert _sort_num("3.3kg") == 3.3
    assert _sort_num("—") is None
    assert _fmt_weight(865) == "8,65"
    assert _fmt_weight(2) == "0,02"
    assert _fmt_weight(100) == "1"
    assert _fmt_money(1980) == "1 980 $"
    assert _fmt_money(1913.75) == "1 913,75 $"
    cache = {}
    bucket = _bucket(cache, "Профиль", "RU1", "minmax", create=True)
    bucket["Альбула"] = {"min": 1.0}
    assert _bucket(cache, "Профиль", "RU1", "minmax")["Альбула"]["min"] == 1.0
    assert _bucket(cache, "Профиль", "RU2", "minmax") == {}
    assert _bucket(cache, "Другой", "RU1", "minmax") == {}
