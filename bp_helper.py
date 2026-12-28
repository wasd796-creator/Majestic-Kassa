# Majestic Helper 5.0 — вкладка «Зимний пропуск»: калькулятор опыта и
# распыления наград по данным fletcher-wiki.ru (сезон winter2027).
# Данные сезона лежат в bp_seed.json.gz, фото наград — в bp_images.json.gz,
# ввод пользователя — в bp_cache.json по профилю и серверу. Модуль не
# импортирует majestic_kassa: виджеты и палитра передаются через mk
# (sys.modules[__name__]). Удаление фичи: убрать bp_helper.py,
# bp_seed.json.gz, bp_images.json.gz, bp_cache.json и строки про «bp».
import gzip
import json
import math
import os
import re
import threading
from datetime import datetime, timedelta, timezone

SEED_NAME = "bp_seed.json.gz"
IMAGES_NAME = "bp_images.json.gz"
CACHE_NAME = "bp_cache.json"
_CACHE_LOCK = threading.Lock()
_MSK = timezone(timedelta(hours=3))

CATEGORIES = (
    ("items", "Предметы"),
    ("case", "Кейсы"),
    ("pool", "Карточки рандома"),
    ("tatoo", "Татуировки (Тату, Макияж, Прически)"),
    ("wheels", "Диски"),
    ("clothes", "Одежда"),
    ("clothes_set", "Комплекты одежды"),
    ("sounds", "Звуки"),
    ("animations", "Анимации"),
    ("skin_weapons", "Скины оружия"),
    ("skin_armor", "Скины бронежилетов"),
    ("cars", "Машины"),
    ("tuning_car_vynil", "Винилы"),
    ("tuning_car_kit", "Обвесы"),
    ("skin_number_plate", "Скины номеров"),
    ("death_screen", "Карточка убийцы"),
    ("barber", "Прически барбера"),
    ("premium", "Маджестик премиум"),
    ("discounts", "Скидки"),
)
DEATH_TYPES = {"deathScreenDesignSkin", "deathScreenEmojiSkin",
               "deathScreenPhraseSkin"}

DEFAULT_DATA = {
    "target_level": 0, "current_level": 0, "current_xp": 0,
    "extra_xp": 0, "paydays": 0, "xp_per_day": 0,
    "use_table": True, "use_royal": False, "include_today": True,
    "custom_days": None, "bonus_days": 0,
    "bonus_hours": 5, "gingerbread_hours": 0,
    "weekly_done": 0, "weekly_planned": 0, "sex": "male",
    "selected_categories": [], "dust_free": False, "dust_premium": False,
    "max_level": 0,
}

_SEED_CACHE = {"path": None, "mtime": None, "data": {}}
_IMAGES_CACHE = {"path": None, "mtime": None, "data": {}}
_PHOTO_CACHE = {}


def seed_path():
    """Путь к bp_seed.json.gz рядом с программой или внутри .exe."""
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
        mtime = os.path.getmtime(path)
        if _SEED_CACHE["path"] == path and _SEED_CACHE["mtime"] == mtime:
            return _SEED_CACHE["data"]
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict):
            return {}
        _SEED_CACHE.update(path=path, mtime=mtime, data=data)
        return data
    except Exception:
        return {}


def images_path():
    """Путь к bp_images.json.gz рядом с программой или внутри .exe."""
    import sys
    packed = getattr(sys, "_MEIPASS", None)
    here = os.path.dirname(os.path.abspath(__file__))
    candidates = [os.path.join(packed, IMAGES_NAME)] if packed else []
    candidates += [os.path.join(here, IMAGES_NAME), IMAGES_NAME]
    for path in candidates:
        if path and os.path.exists(path):
            return path
    return None


def load_images():
    path = images_path()
    if not path:
        return {}
    try:
        mtime = os.path.getmtime(path)
        if _IMAGES_CACHE["path"] == path and _IMAGES_CACHE["mtime"] == mtime:
            return _IMAGES_CACHE["data"]
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict):
            return {}
        _IMAGES_CACHE.update(path=path, mtime=mtime, data=data)
        _PHOTO_CACHE.clear()
        return data
    except Exception:
        return {}


def item_photo(image_id, size):
    """Миниатюра награды из bp_images.json.gz; None, если фото нет."""
    image_id = str(image_id or "")
    size = max(8, int(size))
    if not image_id:
        return None
    key = (image_id, size)
    cached = _PHOTO_CACHE.get(key)
    if cached is not None:
        return cached
    payload = load_images().get(image_id)
    if not payload:
        return None
    try:
        import base64
        import io
        from PIL import Image
        raw = base64.b64decode(payload)
        photo = Image.open(io.BytesIO(raw)).convert("RGBA")
        if photo.size != (size, size):
            resample = getattr(getattr(Image, "Resampling", Image),
                               "LANCZOS")
            photo = photo.resize((size, size), resample)
    except Exception:
        return None
    if len(_PHOTO_CACHE) > 1024:
        _PHOTO_CACHE.clear()
    _PHOTO_CACHE[key] = photo
    return photo


def item_preview_photo(image_id, size=360):
    """Увеличенное фото награды для окна просмотра: LANCZOS + резкость."""
    image_id = str(image_id or "")
    size = max(32, int(size))
    if not image_id:
        return None
    key = ("preview", image_id, size)
    cached = _PHOTO_CACHE.get(key)
    if cached is not None:
        return cached
    payload = load_images().get(image_id)
    if not payload:
        return None
    try:
        import base64
        import io
        from PIL import Image, ImageFilter
        raw = base64.b64decode(payload)
        photo = Image.open(io.BytesIO(raw)).convert("RGBA")
        resample = getattr(getattr(Image, "Resampling", Image), "LANCZOS")
        if photo.size != (size, size):
            photo = photo.resize((size, size), resample)
        alpha = photo.getchannel("A")
        rgb = photo.convert("RGB").filter(
            ImageFilter.UnsharpMask(radius=1.4, percent=120, threshold=2))
        photo = rgb.convert("RGBA")
        photo.putalpha(alpha)
    except Exception:
        return None
    if len(_PHOTO_CACHE) > 1024:
        _PHOTO_CACHE.clear()
    _PHOTO_CACHE[key] = photo
    return photo


def parse_dt(value):
    if not value:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=_MSK)
    try:
        dt = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except Exception:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=_MSK)


def pass_end(seed):
    return parse_dt((seed or {}).get("ends")) or datetime(
        2027, 2, 28, 23, 59, 59, tzinfo=_MSK)


def is_available(seed=None):
    """Показывать ли пункт меню: есть seed и пропуск ещё не закончился."""
    seed = seed if seed is not None else load_seed()
    if not seed or not seed.get("rewards"):
        return False
    return datetime.now(timezone.utc) < pass_end(seed)


def _cache_path(base):
    return os.path.join(str(base or os.getcwd()), CACHE_NAME)


def load_cache(base):
    try:
        with open(_cache_path(base), "r", encoding="utf-8") as fh:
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


def _bucket(cache, profile, server_code, create=False):
    """Ввод пользователя: cache[профиль][сервер] = {data, selected}."""
    node = cache
    for key in (str(profile or "Основной"), str(server_code or "RU1")):
        if not isinstance(node.get(key), dict):
            if not create:
                return {}
            node[key] = {}
        node = node[key]
    return node


def _int(value, default=0):
    match = re.search(r"-?\d+", str(value if value is not None else ""))
    return int(match.group()) if match else default


def _clamp(value, low, high):
    return max(low, min(high, int(value)))


def level_xp(level):
    e = int(level)
    if e <= 100:
        return 1100 + (e - 1) * 230
    if e <= 150:
        return 15000
    return 20000


def total_xp(level):
    e = int(level)
    if e <= 0:
        return 0
    if e <= 100:
        return e * (2200 + (e - 1) * 230) // 2
    if e <= 150:
        return 1248500 + (e - 100) * 15000
    return 1998500 + (e - 150) * 20000


def weekly_xp(week):
    return 12000 if int(week) in (4, 8, 13) else 6000


def weekly_total(count):
    n = _clamp(count, 0, 13)
    return sum(weekly_xp(i) for i in range(1, n + 1))


def final_level(xp):
    for level in range(1, 1001):
        if total_xp(level) > xp:
            return level - 1
    return 1000


def is_pool_item(item):
    return bool(item) and len(item.get("pool") or []) > 1


def pool_variants(item):
    return list(item.get("pool") or []) if item else []


def pool_average_xp(item):
    variants = pool_variants(item)
    if not variants:
        return int((item or {}).get("xp") or 0)
    total = sum(int(v.get("xp") or 0) for v in variants)
    if total == 0:
        return int((item or {}).get("xp") or 0)
    return int(math.floor(total / len(variants) + 0.5))


def item_xp(item, variant_id=None):
    if not item:
        return 0
    if is_pool_item(item):
        if not variant_id:
            return pool_average_xp(item)
        for variant in pool_variants(item):
            if variant.get("id") == variant_id:
                xp = int(variant.get("xp") or 0)
                return xp if xp else int(item.get("xp") or 0)
        return int(item.get("xp") or 0)
    return int(item.get("xp") or 0)


def category_of(item):
    typ = (item or {}).get("type") or ""
    title = (item or {}).get("title") or ""
    if typ == "skin_weapons" and re.match(r"^\s*карточка убийцы", title,
                                          re.I):
        return {"death_screen"}
    if typ in DEATH_TYPES:
        return {"death_screen"}
    if typ == "case_pool":
        return {"case"}
    return {typ}


def matches_categories(item, categories):
    if not categories:
        return False
    return bool(category_of(item) & set(categories))


def reward_item(seed, sex, level, branch, index):
    try:
        return seed["rewards"][sex][str(level)][branch][int(index)]
    except Exception:
        return None


def levels_for(seed, sex):
    try:
        return sorted(int(key) for key in seed["rewards"][sex].keys())
    except Exception:
        return []


def category_options(seed, sex):
    present = set()
    try:
        for branches in seed["rewards"][sex].values():
            for branch in ("free", "premium"):
                for item in branches.get(branch) or []:
                    if item.get("type") == "pool" and item.get("pt"):
                        present.add(item["pt"])
    except Exception:
        pass
    titles = seed.get("pool_type_titles") or {}
    names = sorted(str(titles.get(pt, pt)).lower() for pt in present)
    options = []
    for cid, title in CATEGORIES:
        if cid == "pool" and names:
            title = f"{title} ({', '.join(names)})"
        options.append((cid, title))
    return options


def compute(seed, data, now=None):
    """Полный расчёт сайта: опыт, уровень, остаток и докупка."""
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    sex = data.get("sex") if data.get("sex") in ("male", "female") else "male"
    server = (seed.get("servers") or {}).get(data.get("server_code") or "", {})
    mult = float(server.get("multiplier") or 1)
    till = parse_dt(server.get("multiplier_till"))
    date_mult = server.get("date_multiplier")
    tr = mult
    if till is not None and date_mult is not None and now < till:
        tr = float(date_mult)

    ends = pass_end(seed)
    days_left = max(0, int(math.ceil((ends - now).total_seconds() / 86400.0)))
    custom = data.get("custom_days")
    days_plan = days_left if custom in (None, "") else max(0, _int(custom))
    days = days_plan if data.get("include_today", True) else max(
        0, days_plan - 1)

    te = _clamp(_int(data.get("current_level")), 0, 500)
    tt = _clamp(_int(data.get("current_xp")), 0, level_xp(te + 1) - 1)
    ts = _clamp(_int(data.get("target_level")), 0, 500)
    tl = _clamp(_int(data.get("paydays")), 0, 24)
    ta = _clamp(_int(data.get("xp_per_day")), 0, 20000)
    tc = _clamp(_int(data.get("extra_xp")), 0, 2000000)
    bonus_days = _clamp(_int(data.get("bonus_days")), 0, days)
    bonus_hours = 3 if _int(data.get("bonus_hours"), 5) == 3 else 5
    ginger_hours = _clamp(_int(data.get("gingerbread_hours")), 0, 400)
    w_done = _clamp(_int(data.get("weekly_done")), 0, 13)
    w_planned = _clamp(_int(data.get("weekly_planned")), 0, 13)
    if w_planned < w_done:
        w_planned = w_done

    td = (total_xp(te) + tt + tc) if te > 0 else tc
    tm = total_xp(ts) if ts > 0 else 0

    selected = data.get("selected_items") or {}
    dusting = 0
    dusted_selected = 0
    for state in selected.values():
        if not state.get("selected"):
            continue
        dusted_selected += 1
        level = _int(state.get("level"))
        item = reward_item(seed, sex, level, state.get("branch"),
                           state.get("index"))
        if not item:
            continue
        # Распылить можно награду любого уровня, в т.ч. уже пройденного.
        dusting += item_xp(item, state.get("variant"))
    use_table = bool(data.get("use_table", True))
    dusting = math.floor(dusting * tr) if use_table else 0

    payday = 0
    if till is not None and date_mult is not None:
        if now < till:
            soon = max(0, int(math.ceil(
                (till - now).total_seconds() / 86400.0)))
            later = max(0, days - soon)
            payday = (math.floor(300 * tl * float(date_mult)) * soon
                      + math.floor(300 * tl * mult) * later)
        else:
            payday = 300 * tl * mult * days
    else:
        payday = 300 * tl * tr * days

    tasks = ta * days
    royal = 300000 if data.get("use_royal") else 0
    bonus = bonus_days * (500 if bonus_hours == 3 else 1000)
    gingerbread = 300 * ginger_hours * tr
    weekly = max(0, weekly_total(w_planned) - weekly_total(w_done)) * tr
    gain = tasks + payday + dusting + royal + bonus + gingerbread + weekly or 0
    final = final_level(td + gain)
    remaining = max(0, tm - (td + gain)) if ts > 0 else 0

    in_level = td + gain - total_xp(final)
    need_next = level_xp(final + 1)
    short_next = total_xp(final + 1) - (td + gain)
    coins = int(math.ceil(short_next / 2.0))

    return {
        "days_left": days_left, "days_plan": days_plan, "days": days,
        "multiplier": tr, "server_multiplier": mult,
        "current_level": te, "target_level": ts,
        "current_total": td, "target_total": tm,
        "tasks": tasks, "payday": payday, "dusting": dusting,
        "royal": royal, "bonus": bonus, "gingerbread": gingerbread,
        "weekly": weekly, "gain": gain,
        "final_level": final, "remaining": remaining,
        "in_level": in_level, "need_next": need_next,
        "short_next": short_next, "coins": coins,
        "selected_count": dusted_selected, "already_dusted": 0,
    }


def _fmt(value):
    try:
        number = int(round(float(value)))
    except (TypeError, ValueError):
        return "0"
    return f"{number:,}".replace(",", " ")
