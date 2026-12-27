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
    "use_table": False, "use_royal": False, "include_today": True,
    "exclude_dusted": True, "custom_days": None, "bonus_days": 0,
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
    already_dusted = 0
    for state in selected.values():
        if not state.get("selected"):
            continue
        dusted_selected += 1
        level = _int(state.get("level"))
        item = reward_item(seed, sex, level, state.get("branch"),
                           state.get("index"))
        if not item:
            continue
        xp = item_xp(item, state.get("variant"))
        if data.get("exclude_dusted", True) and level <= te:
            already_dusted += xp
            continue
        dusting += xp
    use_table = bool(data.get("use_table"))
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
        "selected_count": dusted_selected, "already_dusted": already_dusted,
    }


def _fmt(value):
    try:
        number = int(round(float(value)))
    except (TypeError, ValueError):
        return "0"
    return f"{number:,}".replace(",", " ")


def _self_check():
    assert level_xp(1) == 1100 and level_xp(100) == 23870
    assert level_xp(101) == 15000 and level_xp(151) == 20000
    assert total_xp(1) == 1100 and total_xp(100) == 1248500
    assert total_xp(101) == 1263500 and total_xp(150) == 1998500
    assert total_xp(151) == 2018500
    assert weekly_xp(4) == 12000 and weekly_xp(5) == 6000
    assert weekly_total(13) == 96000 and weekly_total(0) == 0
    assert final_level(0) == 0 and final_level(1100) == 1
    assert final_level(2429) == 1 and final_level(2430) == 2
    pool_item = {"id": "p", "xp": 0, "type": "pool",
                 "pool": [{"id": "a", "xp": 1000}, {"id": "b", "xp": 2000}]}
    assert is_pool_item(pool_item)
    assert pool_average_xp(pool_item) == 1500
    assert item_xp(pool_item) == 1500
    assert item_xp(pool_item, "a") == 1000
    assert item_xp(pool_item, "missing") == 0
    assert not is_pool_item({"xp": 5, "pool": [{"id": "a", "xp": 5}]})
    assert category_of({"type": "skin_weapons",
                        "title": "Карточка убийцы (Фраза): Тест"}) == {
        "death_screen"}
    assert category_of({"type": "deathScreenPhraseSkin"}) == {"death_screen"}
    assert category_of({"type": "items"}) == {"items"}
    assert matches_categories({"type": "pool"}, ["pool"])
    assert not matches_categories({"type": "pool"}, ["cars"])

    seed = {
        "ends": "2027-02-28T23:59:59+03:00",
        "servers": {"RU1": {"title": "New York", "multiplier": 1.15}},
        "rewards": {"male": {"1": {
            "free": [{"id": "a", "title": "A", "xp": 100, "type": "items"}],
            "premium": [pool_item],
        }}},
    }
    now = datetime(2026, 12, 28, 12, 0, tzinfo=_MSK)
    selected = {
        "1-free-0": {"selected": True, "level": 1, "branch": "free",
                     "index": 0, "variant": None},
        "1-premium-0": {"selected": True, "level": 1, "branch": "premium",
                        "index": 0, "variant": None},
    }
    data = {
        "server_code": "RU1", "sex": "male", "current_level": 0,
        "current_xp": 0, "target_level": 5, "paydays": 2,
        "xp_per_day": 1000, "extra_xp": 0, "use_table": True,
        "exclude_dusted": True, "include_today": True, "use_royal": False,
        "custom_days": 10, "bonus_days": 0, "bonus_hours": 5,
        "gingerbread_hours": 0, "weekly_done": 0, "weekly_planned": 0,
        "selected_items": selected,
    }
    res = compute(seed, data, now)
    assert res["days_left"] == 63 and res["days"] == 10
    assert res["tasks"] == 10000
    assert abs(res["payday"] - 6900) < 1e-6
    assert res["dusting"] == math.floor(1600 * 1.15)
    assert abs(res["gain"] - (16900 + res["dusting"])) < 1e-6
    assert res["final_level"] == final_level(res["gain"])
    assert res["remaining"] == max(0, total_xp(5) - res["gain"])
    assert res["coins"] == int(math.ceil(
        (total_xp(res["final_level"] + 1) - res["gain"]) / 2.0))
    data["current_level"] = 1
    data["exclude_dusted"] = True
    res2 = compute(seed, data, now)
    assert res2["dusting"] == 0 and res2["already_dusted"] == 1600
    data["exclude_dusted"] = False
    assert compute(seed, data, now)["dusting"] == math.floor(1600 * 1.15)
    data["use_royal"] = True
    assert compute(seed, data, now)["royal"] == 300000
    data["use_royal"] = False
    data["bonus_days"] = 2
    data["bonus_hours"] = 3
    assert compute(seed, data, now)["bonus"] == 1000
    data["bonus_hours"] = 5
    assert compute(seed, data, now)["bonus"] == 2000
    data["weekly_done"] = 3
    data["weekly_planned"] = 5
    assert abs(compute(seed, data, now)["weekly"] - 18000 * 1.15) < 1e-6
    data["include_today"] = False
    assert compute(seed, data, now)["days"] == 9

    cache = {}
    bucket = _bucket(cache, "Профиль", "RU1", create=True)
    bucket["data"] = {"paydays": 3}
    assert _bucket(cache, "Профиль", "RU1")["data"]["paydays"] == 3
    assert _bucket(cache, "Профиль", "RU2") == {}
    assert _bucket(cache, "Другой", "RU1") == {}
    assert _fmt(1234567) == "1 234 567"
    assert _luminance("#000000") == 0.0
    assert abs(_luminance("#FFFFFF") - 1.0) < 1e-6
    geom = _strip_geometry(1400)
    assert geom["cols"] == STRIP_COLS and 150 < geom["col_w"] < 200
    assert geom["free_y"] + geom["free_h"] < geom["h"]
    assert (geom["prem_h"] - 12 - 3 * 4) / 4.0 >= 24


STRIP_COLS = 7


def _hex_to_rgb(color):
    color = str(color or "").strip().lstrip("#")
    if len(color) == 3:
        color = "".join(ch * 2 for ch in color)
    try:
        return tuple(int(color[i:i + 2], 16) for i in (0, 2, 4))
    except Exception:
        return (0, 0, 0)


def _rgba(color, alpha=255):
    r, g, b = _hex_to_rgb(color)
    return (r, g, b, int(alpha))


def _luminance(color):
    r, g, b = _hex_to_rgb(color)
    return (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255.0


_RARITY = {"gray": "#8A9AA8", "blue": "#4FA3FF", "purple": "#A879FF",
           "red": "#FF5A6E", "gold": "#F5C451", "unique": "#FF9B4A"}


def _strip_palette(light):
    pal = {"rarity": dict(_RARITY)}
    if light:
        pal.update({
            "bg_top": "#F3FAFF", "bg_bot": "#D7ECFA",
            "panel": "#FFFFFF", "border": "#B9D9EE", "line": "#C6E2F4",
            "tile_prem": "#FFFAEF", "tile_free": "#F4FAFF",
            "row": "#FFFFFF", "row_line": "#D6E8F5", "row_sel": "#D2F0FF",
            "text": "#102A43", "text_soft": "#173A57", "muted": "#4F6E88",
            "dim": "#7E9AB0", "accent": "#0B7FB5", "accent2": "#2E9FD4",
            "ice": "#0B7FB5", "node_done": "#9AD9F5", "ink_dark": "#062033",
            "gold": "#C48812", "success": "#0F8A66",
            "check_outline": "#8DB7D3", "chip": "#E4F5FF",
            "glow": "#7FD0FF", "glow2": "#B6E6FF", "snow": "#FFFFFF",
        })
    else:
        pal.update({
            "bg_top": "#0B1628", "bg_bot": "#0F2138",
            "panel": "#13253E", "border": "#24425F", "line": "#213C58",
            "tile_prem": "#1A2A42", "tile_free": "#132741",
            "row": "#162B46", "row_line": "#213C58", "row_sel": "#123F5C",
            "text": "#F2FAFF", "text_soft": "#D5E9F7", "muted": "#8FAAC6",
            "dim": "#5F7E9C", "accent": "#5AC8FA", "accent2": "#8BE1FF",
            "ice": "#EAF8FF", "node_done": "#8FD2F2", "ink_dark": "#071523",
            "gold": "#F5C451", "success": "#5BE3B0",
            "check_outline": "#54799B", "chip": "#123A56",
            "glow": "#3FB7F0", "glow2": "#7A6CFF", "snow": "#FFFFFF",
        })
    return pal


def _strip_geometry(width):
    width = max(940, int(width))
    pad, gutter, gap = 18, 86, 10
    cols = STRIP_COLS
    grid_x0 = pad + gutter
    col_w = (width - grid_x0 - pad - gap * (cols - 1)) / float(cols)
    return {"w": width, "cols": cols, "pad": pad, "gutter": gutter,
            "gap": gap, "grid_x0": grid_x0, "col_w": col_w,
            "header_y": 23, "map_y": 36, "map_h": 12, "flag_y": 58,
            "track_y": 94, "radius": 18,
            "prem_y": 120, "prem_h": 132, "free_y": 262, "free_h": 132,
            "footer_y": 408, "h": 436}


def _pil_font_for(mk, px, bold=False):
    fn = getattr(mk, "_ui_pil_font", None)
    if callable(fn):
        try:
            return fn(px, bold)
        except Exception:
            pass
    try:
        from PIL import ImageFont
        names = (("seguisb.ttf", "segoeuib.ttf", "arialbd.ttf") if bold
                 else ("segoeui.ttf", "arial.ttf"))
        for name in names:
            try:
                return ImageFont.truetype(name, int(px))
            except Exception:
                pass
        return ImageFont.load_default()
    except Exception:
        return None


def _text_w(draw, text, font):
    try:
        return draw.textlength(str(text), font=font)
    except Exception:
        try:
            box = draw.textbbox((0, 0), str(text), font=font)
            return box[2] - box[0]
        except Exception:
            return len(str(text)) * 6


def _fit_text(draw, text, font, max_w):
    text = str(text or "")
    if _text_w(draw, text, font) <= max_w:
        return text
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        probe = text[:mid].rstrip() + "…"
        if _text_w(draw, probe, font) <= max_w:
            lo = mid
        else:
            hi = mid - 1
    return (text[:lo].rstrip() or "…") + "…"


def _wrap_lines(draw, text, font, max_w, max_lines=2):
    words = str(text or "").split()
    if not words:
        return [""]
    lines, cur = [], ""
    for word in words:
        if not cur:
            if _text_w(draw, word, font) <= max_w:
                cur = word
            else:
                lines.append(_fit_text(draw, word, font, max_w))
            continue
        probe = cur + " " + word
        if _text_w(draw, probe, font) <= max_w:
            cur = probe
        else:
            lines.append(cur)
            if _text_w(draw, word, font) <= max_w:
                cur = word
            else:
                lines.append(_fit_text(draw, word, font, max_w))
                cur = ""
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = _fit_text(draw, lines[-1] + " …", font, max_w)
    return lines


def _set_btn_state(btn, enabled):
    try:
        btn.state = "normal" if enabled else "disabled"
        btn._draw()
    except Exception:
        pass


def _render_strip(mk, seed, sex, window, width, cur_level, final_level,
                  target_level, selected, pal, total_count, season):
    """Рисует ленту батлпасса (PIL, 2x) и отдаёт карту кликабельных зон."""
    from PIL import Image, ImageDraw
    g = _strip_geometry(width)
    W, H, S = g["w"], g["h"], 2
    p = pal
    col_w, gap = g["col_w"], g["gap"]
    step = col_w + gap

    def font(px, bold=False):
        return _pil_font_for(mk, px * S, bold)

    # фон с вертикальным градиентом
    top, bot = _hex_to_rgb(p["bg_top"]), _hex_to_rgb(p["bg_bot"])
    total_h = H * S
    base = Image.new("RGBA", (W * S, total_h), _rgba(p["bg_top"]))
    bd = ImageDraw.Draw(base)
    for yy in range(total_h):
        t = yy / float(max(1, total_h - 1))
        col = tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3))
        bd.line([(0, yy), (W * S, yy)], fill=col + (255,))

    # декор: сияние и снежинки под контентом
    overlay = Image.new("RGBA", (W * S, total_h), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    od.ellipse((-90 * S, -150 * S, 430 * S, 110 * S),
               fill=_rgba(p["glow"], 26))
    od.ellipse(((W - 380) * S, -140 * S, (W + 130) * S, 150 * S),
               fill=_rgba(p["glow2"], 20))
    for i in range(54):
        sx = (i * 197 + 53) % W
        sy = 8 + (i * 113 + 29) % max(1, H - 16)
        sr = 1.0 if i % 5 else 1.8
        alpha = 34 if i % 3 else 56
        od.ellipse(((sx - sr) * S, (sy - sr) * S, (sx + sr) * S,
                    (sy + sr) * S), fill=_rgba(p["snow"], alpha))
    img = Image.alpha_composite(base, overlay)
    d = ImageDraw.Draw(img)

    def rrect(x0, y0, x1, y1, r, fill=None, outline=None, width=1):
        d.rounded_rectangle((x0 * S, y0 * S, x1 * S, y1 * S),
                            radius=max(0, r) * S, fill=fill,
                            outline=outline,
                            width=max(1, int(round(width * S))))

    def line(pts, fill, width=1.5):
        d.line([(x * S, y * S) for x, y in pts], fill=fill,
               width=max(1, int(round(width * S))), joint="curve")

    def circle(cx, cy, r, fill=None, outline=None, width=1.5):
        d.ellipse(((cx - r) * S, (cy - r) * S, (cx + r) * S, (cy + r) * S),
                  fill=fill, outline=outline,
                  width=max(1, int(round(width * S))))

    def text(x, y, value, fnt, fill, anchor="la"):
        d.text((x * S, y * S), str(value), font=fnt, fill=fill, anchor=anchor)

    def text_w(value, fnt):
        return _text_w(d, str(value), fnt) / float(S)

    # шапка
    text(g["pad"], g["header_y"],
         f"{str(season).upper()}  ·  ПОЛОСА ПРОПУСКА",
         font(11, True), p["accent"], "lm")
    first_lv, last_lv = window[0], window[-1]
    text(W - g["pad"], g["header_y"],
         f"Уровни {first_lv}–{last_lv} из {total_count}  ·  "
         f"колесо мыши — листать", font(8.5), p["muted"], "rm")

    # мини-карта всех уровней
    mx0, mx1 = g["pad"], W - g["pad"]
    my0, mh = g["map_y"], g["map_h"]
    my1 = my0 + mh
    rrect(mx0, my0, mx1, my1, mh / 2.0, fill=p["panel"],
          outline=p["border"])
    span = max(1.0, float(total_count))

    def map_x(level):
        return mx0 + (mx1 - mx0) * max(
            0.0, min(span, float(level))) / span

    cur_c = max(0, min(int(cur_level), int(total_count)))
    fin_c = max(0, min(int(final_level), int(total_count)))
    if cur_c > 0:
        rrect(mx0 + 1, my0 + 3, max(mx0 + 5, map_x(cur_c)), my1 - 3,
              (mh - 6) / 2.0, fill=p["node_done"])
    if fin_c > cur_c:
        rrect(max(mx0 + 1, map_x(cur_c)), my0 + 3, map_x(fin_c), my1 - 3,
              (mh - 6) / 2.0, fill=p["accent"])
    if 0 < target_level <= total_count:
        tx = map_x(target_level)
        line([(tx, my0 - 3), (tx, my1 + 3)], p["gold"], 2)
    if cur_c > 0:
        circle(map_x(cur_c), (my0 + my1) / 2.0, 5, fill=p["text"],
               outline=p["bg_top"], width=1.5)
    rrect(map_x(first_lv - 1) - 1, my0 - 4, map_x(last_lv) + 1, my1 + 4,
          6, outline=p["accent2"], width=1.5)

    # трек уровней
    tx0, tx1 = g["grid_x0"], W - g["pad"]
    ty = g["track_y"]
    rrect(tx0, ty - 2.5, tx1, ty + 2.5, 2.5, fill=p["line"])
    cx0 = g["grid_x0"] + col_w / 2.0

    def fill_x(level):
        return max(tx0, min(tx1, cx0 + (level - first_lv) * step))

    x_cur = fill_x(cur_level)
    x_fin = fill_x(final_level)
    if cur_level > 0 and x_cur > tx0:
        rrect(tx0, ty - 2.5, x_cur, ty + 2.5, 2.5, fill=p["node_done"])
    start_x = tx0 if cur_level <= 0 else max(tx0, x_cur)
    if final_level > cur_level and x_fin > start_x:
        rrect(start_x, ty - 2.5, x_fin, ty + 2.5, 2.5, fill=p["accent"])
    if cur_level <= 0:
        circle(tx0 + 3, ty, 4.5, fill=p["ice"], outline=p["accent"],
               width=1.5)

    sel_per_level = {}
    for key, st in (selected or {}).items():
        if not st.get("selected"):
            continue
        lvl_key = str(key).split("-", 1)[0]
        sel_per_level[lvl_key] = sel_per_level.get(lvl_key, 0) + 1

    # узлы уровней
    for i, level in enumerate(window):
        cx = cx0 + i * step
        achieved = level <= cur_level
        planned = level <= final_level
        if achieved:
            fill, txt = p["node_done"], p["ink_dark"]
        elif planned:
            fill, txt = p["accent"], p["ink_dark"]
        else:
            fill, txt = p["panel"], p["muted"]
        if target_level == level:
            circle(cx, ty, 21, outline=p["gold"], width=2.5)
        if level == cur_level:
            circle(cx, ty, 19, outline=p["ice"], width=2)
        elif planned and not achieved:
            circle(cx, ty, 18.5, outline=p["accent2"], width=1.5)
        circle(cx, ty, 16, fill=fill)
        text(cx, ty, level, font(11 if level < 100 else 10, True), txt, "mm")
        count = sel_per_level.get(str(level), 0)
        if count:
            circle(cx + 13, ty - 12, 8, fill=p["accent"],
                   outline=p["bg_top"], width=1.5)
            text(cx + 13, ty - 12, str(count) if count < 10 else "9+",
                 font(7.5, True), p["ink_dark"], "mm")

    # флажки над узлами
    flag_font = font(7.5, True)
    for i, level in enumerate(window):
        label_parts = []
        if level == cur_level and cur_level > 0:
            label_parts.append("СЕЙЧАС")
        if level == final_level and final_level > 0 and level != cur_level:
            label_parts.append("БУДЕТ")
        if level == target_level and target_level > 0:
            label_parts.append("ЦЕЛЬ")
        if not label_parts:
            continue
        label = " · ".join(label_parts)
        if "ЦЕЛЬ" in label_parts:
            bg = p["gold"]
        elif "СЕЙЧАС" in label_parts:
            bg = p["accent"]
        else:
            bg = p["success"]
        cx = cx0 + i * step
        pill_w = text_w(label, flag_font) + 14
        pill_h = 16
        px0 = max(g["pad"], min(W - g["pad"] - pill_w, cx - pill_w / 2.0))
        py0 = g["flag_y"]
        rrect(px0, py0, px0 + pill_w, py0 + pill_h, pill_h / 2.0, fill=bg)
        d.polygon([((cx - 4) * S, (py0 + pill_h) * S),
                   ((cx + 4) * S, (py0 + pill_h) * S),
                   (cx * S, (py0 + pill_h + 4) * S)], fill=bg)
        text(px0 + pill_w / 2.0, py0 + pill_h / 2.0, label, flag_font,
             p["ink_dark"], "mm")

    # подписи веток в желобе слева
    gx = (g["pad"] + g["grid_x0"]) / 2.0

    def lane_label(cy, title, sub, color, kind):
        icy = cy - 16
        if kind == "premium":
            r = 5.5
            d.polygon([(gx * S, (icy - r) * S), ((gx + r) * S, icy * S),
                       (gx * S, (icy + r) * S), ((gx - r) * S, icy * S)],
                      fill=color)
        else:
            for ang in (0, 60, 120):
                rad = math.radians(ang)
                dx, dy = 6.5 * math.cos(rad), 6.5 * math.sin(rad)
                line([(gx - dx, icy - dy), (gx + dx, icy + dy)], color, 1.2)
        text(gx, cy + 1, title, font(9, True), color, "mm")
        text(gx, cy + 15, sub, font(7.5), p["dim"], "mm")

    lane_label(g["prem_y"] + g["prem_h"] / 2.0, "PREMIUM", "привилегия",
               p["gold"], "premium")
    lane_label(g["free_y"] + g["free_h"] / 2.0, "FREE", "бесплатно",
               p["accent"], "free")

    hotspots = {"checks": {}, "chips": {}, "photos": {},
                "minimap": (mx0, my0 - 6, mx1, my1 + 6)}
    rewards = (seed.get("rewards") or {}).get(sex) or {}

    for i, level in enumerate(window):
        cell_x = g["grid_x0"] + i * step
        level_data = rewards.get(str(level)) or {}
        for branch, lane_y, lane_h, tile_col in (
                ("premium", g["prem_y"], g["prem_h"], p["tile_prem"]),
                ("free", g["free_y"], g["free_h"], p["tile_free"])):
            items = level_data.get(branch) or []
            rrect(cell_x, lane_y, cell_x + col_w, lane_y + lane_h, 12,
                  fill=tile_col, outline=p["border"], width=1)
            n = len(items)
            if not n:
                text(cell_x + col_w / 2.0, lane_y + lane_h / 2.0, "—",
                     font(10), p["dim"], "mm")
                continue
            ipad, rgap = 6, 4
            row_h = (lane_h - 2 * ipad - (n - 1) * rgap) / float(n)
            for j, item in enumerate(items):
                key = f"{level}-{branch}-{j}"
                st = selected.get(key) or {}
                is_sel = bool(st.get("selected"))
                variant_id = st.get("variant")
                rx0 = cell_x + ipad
                rx1 = cell_x + col_w - ipad
                ry0 = lane_y + ipad + j * (row_h + rgap)
                ry1 = ry0 + row_h
                if is_sel:
                    rrect(rx0, ry0, rx1, ry1, 7, fill=p["row_sel"],
                          outline=p["accent"], width=1.5)
                else:
                    rrect(rx0, ry0, rx1, ry1, 7, fill=p["row"],
                          outline=p["row_line"], width=1)
                rarity = item.get("rarity") or ""
                rrect(rx0 + 3, ry0 + 4, rx0 + 5.5, ry1 - 4, 1.2,
                      fill=p["rarity"].get(rarity, p["dim"]))
                compact = row_h < 44
                half = 6.5 if compact else 7.5
                cxc = rx0 + (14 if compact else 15.5)
                cyc = (ry0 + ry1) / 2.0
                bx0, by0 = cxc - half, cyc - half
                bx1, by1 = cxc + half, cyc + half
                if is_sel:
                    rrect(bx0, by0, bx1, by1, 3.5, fill=p["accent"],
                          outline=p["accent"], width=1.2)
                    d.line([((cxc - 3.6) * S, cyc * S),
                            ((cxc - 1.0) * S, (cyc + 3.0) * S),
                            ((cxc + 4.0) * S, (cyc - 3.0) * S)],
                           fill=p["ink_dark"],
                           width=max(1, int(round(1.6 * S))),
                           joint="curve")
                else:
                    rrect(bx0, by0, bx1, by1, 3.5, fill=p["panel"],
                          outline=p["check_outline"], width=1.2)
                hotspots["checks"][key] = (
                    bx0 - 3, by0 - 3, bx1 + 3, by1 + 3)
                r = half
                is_pool = is_pool_item(item)
                image_id = item.get("imageId") or ""
                if is_pool and variant_id:
                    for variant in pool_variants(item):
                        if variant.get("id") == variant_id:
                            image_id = variant.get("imageId") or image_id
                            break
                tx0 = cxc + r + 4
                if image_id:
                    photo_size = (min(28.0, max(14.0, row_h - 4))
                                  if compact else 30.0)
                    pxc = tx0
                    pyc = cyc - photo_size / 2.0
                    rrect(pxc, pyc, pxc + photo_size, pyc + photo_size, 5,
                          fill=p["panel"], outline=p["row_line"], width=1)
                    photo_px = max(8, int(
                        round((photo_size - 2) * S)))
                    photo = item_photo(image_id, photo_px)
                    if photo is None and image_id != item.get("imageId"):
                        photo = item_photo(item.get("imageId") or "",
                                           photo_px)
                    if photo is not None:
                        img.paste(photo, (
                            int(round((pxc + 1) * S)),
                            int(round((pyc + 1) * S))), photo)
                        hotspots["photos"][key] = (
                            pxc, pyc, pxc + photo_size, pyc + photo_size)
                    tx0 = pxc + photo_size + 4
                if is_pool:
                    if variant_id:
                        xp_text = f"{_fmt(item_xp(item, variant_id))} XP"
                    else:
                        xp_text = f"≈ {_fmt(pool_average_xp(item))} XP"
                else:
                    xp_text = f"{_fmt(int(item.get('xp') or 0))} XP"
                title = item.get("title") or "Награда"
                chip_rect = None
                if not compact:
                    title_font = font(9.5, is_sel)
                    max_tw = max(20.0, (rx1 - 6 - tx0)) * S
                    lines = _wrap_lines(d, title, title_font, max_tw, 2)
                    ty_text = ry0 + max(
                        5.0, (row_h - 38 - (len(lines) - 1) * 12) / 2.0)
                    for ln in lines:
                        text(tx0, ty_text, ln, title_font,
                             p["text"] if is_sel else p["text_soft"], "la")
                        ty_text += 12
                    xp_font = font(8, True)
                    xp_color = p["accent"] if is_sel else p["muted"]
                    text(tx0, ry1 - 10, xp_text, xp_font, xp_color, "lm")
                    if is_pool:
                        cw, chh = 44, 16
                        cx1 = rx1 - 5
                        cx0 = cx1 - cw
                        cy1 = ry1 - 4
                        cy0 = cy1 - chh
                        rrect(cx0, cy0, cx1, cy1, chh / 2.0,
                              fill=p["chip"], outline=p["accent"], width=1)
                        text((cx0 + cx1) / 2.0, (cy0 + cy1) / 2.0,
                             "ПУЛ ▾", font(7, True), p["accent"], "mm")
                        chip_rect = (cx0, cy0, cx1, cy1)
                else:
                    title_font = font(8.2, is_sel)
                    xp_font = font(7.2, True)
                    xp_color = p["accent"] if is_sel else p["muted"]
                    reserve = 15 if is_pool else 0
                    if reserve:
                        max_w = (rx1 - 5 - reserve) - tx0
                    else:
                        xp_x = rx1 - 4
                        xp_w = text_w(xp_text, xp_font)
                        text(xp_x, cyc, xp_text, xp_font, xp_color, "rm")
                        max_w = (xp_x - xp_w - 4) - tx0
                    title_fit = _fit_text(d, title, title_font,
                                          max(18.0, max_w) * S)
                    text(tx0, cyc, title_fit, title_font,
                         p["text"] if is_sel else p["text_soft"], "lm")
                    if is_pool:
                        cx1 = rx1 - 3
                        cx0 = cx1 - 13
                        cy0 = cyc - 7.5
                        cy1 = cy0 + 15
                        rrect(cx0, cy0, cx1, cy1, 4.5,
                              fill=p["chip"], outline=p["accent"], width=1)
                        text((cx0 + cx1) / 2.0, cyc, "▾",
                             font(7, True), p["accent"], "mm")
                        chip_rect = (cx0, cy0, cx1, cy1)
                if chip_rect:
                    hotspots["chips"][key] = chip_rect

    # легенда внизу
    fy = g["footer_y"]
    lf = font(8.3)
    lx = g["pad"]
    rrect(lx, fy - 1, lx + 13, fy + 12, 3.5, fill=p["row_sel"],
          outline=p["accent"], width=1.2)
    line([(lx + 3.2, fy + 5.5), (lx + 5.6, fy + 8),
          (lx + 9.8, fy + 3.2)], p["accent"], 1.4)
    text(lx + 19, fy + 5.5, "выбрано для распыления", lf, p["muted"], "lm")
    lx2 = lx + 19 + text_w("выбрано для распыления", lf) + 22
    circle(lx2 + 4, fy + 5.5, 5, fill=p["node_done"])
    text(lx2 + 14, fy + 5.5, "текущий уровень", lf, p["muted"], "lm")
    lx3 = lx2 + 14 + text_w("текущий уровень", lf) + 22
    circle(lx3 + 4, fy + 5.5, 5, fill=p["accent"])
    text(lx3 + 14, fy + 5.5, "прогноз к концу БП", lf, p["muted"], "lm")
    text(W - g["pad"], fy + 5.5,
         "Галочка — распылить · клик по фото — увеличить · "
         "ПУЛ ▾ — вариант · мини-карта — переход", lf, p["dim"], "rm")

    # скругление углов и рамка
    mask = Image.new("L", (W * S, H * S), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (0, 0, W * S - 1, H * S - 1), radius=g["radius"] * S, fill=255)
    img.putalpha(mask)
    border = Image.new("RGBA", (W * S, H * S), (0, 0, 0, 0))
    ImageDraw.Draw(border).rounded_rectangle(
        (S, S, W * S - 1 - S, H * S - 1 - S),
        radius=g["radius"] * S, outline=_rgba(p["border"], 255), width=S)
    img = Image.alpha_composite(img, border)
    resample = getattr(getattr(Image, "Resampling", Image), "LANCZOS")
    img = img.resize((W, H), resample)
    return img, hotspots


def build_bp(main, page, mk):
    tk, ttk = mk.tk, mk.ttk
    F, card = mk.F, mk.card
    C_CARD, C_BG, C_ACCENT = mk.C_CARD, mk.C_BG, mk.C_ACCENT
    C_CARD2 = getattr(mk, "C_CARD2", C_CARD)
    C_TEXT, C_MUTED, C_DIM = mk.C_TEXT, mk.C_MUTED, mk.C_DIM
    C_GREEN, C_RED, C_AMBER = mk.C_GREEN, mk.C_RED, mk.C_AMBER
    C_LINE = getattr(mk, "C_LINE", C_CARD2)
    root = main.app.root
    base = getattr(mk, "BASE", os.getcwd())

    seed = load_seed()
    if not seed or not seed.get("rewards"):
        tk.Label(page, text="Не найден файл данных bp_seed.json.gz",
                 bg=C_BG, fg=C_RED, font=(F, 12, "bold")).pack(pady=40)
        return
    cache = load_cache(base)

    def current_profile():
        return getattr(main.app, "profile_name", None) or "Основной"

    def toast(text, color=None):
        try:
            main.app.toast(text, color or C_GREEN)
        except Exception:
            pass

    def label(parent, text, fg=C_MUTED, bold=False, size=11, bg=C_CARD,
              wrap=0):
        return tk.Label(parent, text=text, bg=bg, fg=fg,
                        font=(F, size, "bold" if bold else "normal"),
                        anchor="w", justify="left",
                        wraplength=wrap if wrap else 0)

    servers = seed.get("servers") or {}
    server_codes = sorted(servers, key=lambda c: servers[c].get("raw_id", 999))

    def server_display(code):
        info = servers.get(code) or {}
        mult = info.get("multiplier") or 1
        return f"{info.get('title', code)}  ×{mult:g}"

    display_to_code = {server_display(code): code for code in server_codes}
    try:
        default_code = mk.config_get("default_server_id", "RU1") or "RU1"
    except Exception:
        default_code = "RU1"
    if default_code not in servers and server_codes:
        default_code = server_codes[0]

    scroll = mk.ScrollFrame(page)
    scroll.pack(fill="both", expand=True, padx=(24, 10), pady=(6, 0))
    box = tk.Frame(scroll.inner, bg=C_BG)
    box.pack(fill="both", expand=True, pady=(12, 24))

    # --- шапка ------------------------------------------------------------
    head = tk.Frame(box, bg=C_BG)
    head.pack(fill="x", pady=(0, 8))
    label(head, f"Калькулятор опыта · {seed.get('season', 'Зимний пропуск')}",
          C_TEXT, True, 16, C_BG).pack(side="left")
    status_lbl = label(head, "", C_ACCENT, True, 10, C_BG)
    status_lbl.pack(side="right")

    # --- состояние --------------------------------------------------------
    _loading = {"on": False}
    bound_profile = current_profile()
    server_code = default_code
    selected_items = {}
    dust_state = {"selected_categories": [], "dust_free": False,
                  "dust_premium": False, "max_level": ""}
    page_state = {"table_page": 1}

    v_server = tk.StringVar(value=server_display(server_code))
    v_target = tk.StringVar(value="0")
    v_cur_level = tk.StringVar(value="0")
    v_cur_xp = tk.StringVar(value="0")
    v_paydays = tk.StringVar(value="0")
    v_xp_day = tk.StringVar(value="0")
    v_extra = tk.StringVar(value="0")
    v_bonus_days = tk.StringVar(value="0")
    v_bonus_hours = tk.StringVar(value="5")
    v_ginger = tk.StringVar(value="0")
    v_custom_days = tk.StringVar(value="")
    v_weekly_done = tk.StringVar(value="0")
    v_weekly_planned = tk.StringVar(value="0")
    v_use_table = tk.BooleanVar(value=False)
    v_use_royal = tk.BooleanVar(value=False)
    v_include_today = tk.BooleanVar(value=True)
    v_exclude_dusted = tk.BooleanVar(value=True)
    v_sex = tk.StringVar(value="male")
    v_view = tk.StringVar(value="strip")

    def read_data():
        te = _clamp(_int(v_cur_level.get()), 0, 500)
        tt = _clamp(_int(v_cur_xp.get()), 0, level_xp(te + 1) - 1)
        ts = _clamp(_int(v_target.get()), 0, 500)
        tl = _clamp(_int(v_paydays.get()), 0, 24)
        ta = _clamp(_int(v_xp_day.get()), 0, 20000)
        tc = _clamp(_int(v_extra.get()), 0, 2000000)
        raw_custom = v_custom_days.get().strip()
        custom = None if not raw_custom else max(0, _int(raw_custom))
        wd = _clamp(_int(v_weekly_done.get()), 0, 13)
        wp = _clamp(_int(v_weekly_planned.get()), 0, 13)
        if wp < wd:
            wp = wd
        return {
            "server_code": server_code,
            "sex": v_sex.get() if v_sex.get() in ("male", "female") else "male",
            "target_level": ts, "current_level": te, "current_xp": tt,
            "extra_xp": tc, "paydays": tl, "xp_per_day": ta,
            "use_table": bool(v_use_table.get()),
            "use_royal": bool(v_use_royal.get()),
            "include_today": bool(v_include_today.get()),
            "exclude_dusted": bool(v_exclude_dusted.get()),
            "custom_days": custom,
            "bonus_days": _clamp(_int(v_bonus_days.get()), 0, 100000),
            "bonus_hours": 3 if v_bonus_hours.get() == "3" else 5,
            "gingerbread_hours": _clamp(_int(v_ginger.get()), 0, 400),
            "weekly_done": wd, "weekly_planned": wp,
            "selected_categories": list(dust_state["selected_categories"]),
            "dust_free": bool(dust_state["dust_free"]),
            "dust_premium": bool(dust_state["dust_premium"]),
            "max_level": _clamp(_int(dust_state["max_level"]), 0, 150),
        }

    def save_now():
        if _loading["on"]:
            return
        data = read_data()
        data["selected_items"] = {
            key: {"selected": bool(state.get("selected")),
                  "variant": state.get("variant") or None,
                  "level": int(state.get("level") or 0),
                  "branch": state.get("branch") or "free",
                  "index": int(state.get("index") or 0)}
            for key, state in selected_items.items()
        }
        bucket = _bucket(cache, bound_profile, server_code, create=True)
        bucket["data"] = data
        bucket["selected"] = data["selected_items"]
        save_cache(base, cache)

    def apply_data_to_ui(data, selected_raw):
        _loading["on"] = True
        try:
            v_target.set(str(data.get("target_level") or 0))
            v_cur_level.set(str(data.get("current_level") or 0))
            v_cur_xp.set(str(data.get("current_xp") or 0))
            v_paydays.set(str(data.get("paydays") or 0))
            v_xp_day.set(str(data.get("xp_per_day") or 0))
            v_extra.set(str(data.get("extra_xp") or 0))
            v_bonus_days.set(str(data.get("bonus_days") or 0))
            v_bonus_hours.set("3" if data.get("bonus_hours") == 3 else "5")
            v_ginger.set(str(data.get("gingerbread_hours") or 0))
            custom = data.get("custom_days")
            v_custom_days.set("" if custom in (None, "") else str(custom))
            wd = _clamp(_int(data.get("weekly_done")), 0, 13)
            wp = max(wd, _clamp(_int(data.get("weekly_planned")), 0, 13))
            v_weekly_done.set(str(wd))
            v_weekly_planned.set(str(wp))
            v_use_table.set(bool(data.get("use_table")))
            v_use_royal.set(bool(data.get("use_royal")))
            v_include_today.set(bool(data.get("include_today", True)))
            v_exclude_dusted.set(bool(data.get("exclude_dusted", True)))
            sex = data.get("sex") if data.get("sex") in ("male",
                                                         "female") else "male"
            v_sex.set(sex)
            v_server.set(server_display(server_code))
            dust_state["selected_categories"] = list(
                data.get("selected_categories") or [])
            dust_state["dust_free"] = bool(data.get("dust_free"))
            dust_state["dust_premium"] = bool(data.get("dust_premium"))
            max_lvl = data.get("max_level")
            dust_state["max_level"] = ("" if not max_lvl
                                       else str(max_lvl))
            selected_items.clear()
            for key, state in (selected_raw or {}).items():
                if not isinstance(state, dict):
                    continue
                try:
                    level = int(state.get("level") or str(key).split("-")[0])
                    branch = state.get("branch") or str(key).split("-")[1]
                    index = int(state.get("index") if state.get("index")
                                is not None else str(key).split("-")[2])
                except Exception:
                    continue
                item = reward_item(seed, sex, level, branch, index)
                if not item:
                    continue
                variant = state.get("variant") or None
                if variant and not any(v.get("id") == variant
                                       for v in pool_variants(item)):
                    variant = None
                selected_items[f"{level}-{branch}-{index}"] = {
                    "selected": bool(state.get("selected")),
                    "variant": variant, "level": level,
                    "branch": branch, "index": index,
                }
        finally:
            _loading["on"] = False

    def load_bucket():
        bucket = _bucket(cache, bound_profile, server_code)
        data = dict(DEFAULT_DATA)
        if isinstance(bucket.get("data"), dict):
            data.update(bucket["data"])
        apply_data_to_ui(data, bucket.get("selected") or {})
        page_state["table_page"] = max(
            0, _clamp(_int(data.get("current_level")), 0, 500) - 1
        ) // STRIP_COLS + 1

    def ensure_profile():
        nonlocal bound_profile
        prof = current_profile()
        if prof == bound_profile:
            return False
        save_now()
        bound_profile = prof
        load_bucket()
        return True

    load_bucket()



    # --- вкладки «Лента пропуска» / «Данные и расчёт» ----------------------
    view_bar = tk.Frame(box, bg=C_BG)
    view_bar.pack(fill="x", pady=(0, 10))
    mk.Segmented(view_bar, (("strip", "Лента пропуска"),
                            ("data", "Данные и расчёт")),
                 v_view, bg=C_BG).pack(side="left")

    strip_view = tk.Frame(box, bg=C_BG)
    data_view = tk.Frame(box, bg=C_BG)
    light_theme = _luminance(C_BG) > 0.55
    W_ACCENT = _strip_palette(light_theme)["accent"]
    W_GOLD = _strip_palette(light_theme)["gold"]
    strip_state = {"width": 0, "sig": None, "photo": None,
                   "hotspots": {}, "job": None, "res": None}

    def switch_view(*_args):
        for frame in (strip_view, data_view):
            frame.pack_forget()
        if v_view.get() == "data":
            data_view.pack(fill="both", expand=True)
        else:
            strip_view.pack(fill="both", expand=True)
            try:
                draw_bar()
            except Exception:
                pass
            page.after(80, prime_strip_width)

    v_view.trace_add("write", lambda *_: switch_view())

    # --- герой-карточка с прогнозом --------------------------------------
    hero_card, hbody = card(strip_view, 16)
    hero_card.pack(fill="x", pady=(0, 10))
    hero_top = tk.Frame(hbody, bg=C_CARD)
    hero_top.pack(fill="x")
    label(hero_top, str(seed.get("season", "Зимний пропуск")).upper(),
          W_ACCENT, True, 10).pack(side="left")
    status_lbl = label(hero_top, "", C_DIM, False, 9)
    status_lbl.pack(side="right")

    hero_mid = tk.Frame(hbody, bg=C_CARD)
    hero_mid.pack(fill="x", pady=(8, 0))
    cur_box = tk.Frame(hero_mid, bg=C_CARD)
    cur_box.pack(side="left")
    label(cur_box, "СЕЙЧАС", C_DIM, True, 8).pack(anchor="w")
    cur_line = tk.Frame(cur_box, bg=C_CARD)
    cur_line.pack(anchor="w")
    cur_val_lbl = label(cur_line, "0 lvl", C_TEXT, True, 24)
    cur_val_lbl.pack(side="left")
    label(cur_line, "→", C_DIM, True, 18).pack(side="left", padx=(10, 10))
    fin_val_lbl = label(cur_line, "0 lvl", W_ACCENT, True, 24)
    fin_val_lbl.pack(side="left")
    target_lbl = label(cur_line, "", W_GOLD, True, 10)
    target_lbl.pack(side="left", padx=(12, 0))
    cur_sub_lbl = label(cur_box, "", C_DIM, False, 9)
    cur_sub_lbl.pack(anchor="w", pady=(2, 0))

    gain_box = tk.Frame(hero_mid, bg=C_CARD)
    gain_box.pack(side="right", anchor="e")
    label(gain_box, "ПОЛУЧИТЕ ОПЫТА", C_DIM, True, 8).pack(anchor="e")
    gain_val_lbl = label(gain_box, "+0 exp", C_TEXT, True, 20)
    gain_val_lbl.pack(anchor="e")
    gain_extra_lbl = label(gain_box, "", C_MUTED, False, 9)
    gain_extra_lbl.pack(anchor="e")

    bar = tk.Canvas(hbody, height=20, bg=C_CARD, highlightthickness=0, bd=0)
    bar.pack(fill="x", pady=(8, 10))
    bar.bind("<Configure>", lambda _e: draw_bar())

    kpi = tk.Frame(hbody, bg=C_CARD)
    kpi.pack(fill="x")
    for col in range(4):
        kpi.columnconfigure(col, weight=1, uniform="bp_kpi")
    result_labels = {}

    def kpi_card(col, key, caption):
        frame = tk.Frame(kpi, bg=C_CARD2, highlightthickness=1,
                         highlightbackground=C_LINE)
        frame.grid(row=0, column=col, sticky="nsew",
                   padx=(0 if col == 0 else 6, 0))
        inner = tk.Frame(frame, bg=C_CARD2)
        inner.pack(fill="both", expand=True, padx=12, pady=8)
        label(inner, caption, C_DIM, True, 8, bg=C_CARD2, wrap=220).pack(
            anchor="w")
        value = label(inner, "0", C_TEXT, True, 14, bg=C_CARD2)
        value.pack(anchor="w", pady=(2, 0))
        extra = label(inner, "", C_MUTED, False, 9, bg=C_CARD2, wrap=220)
        extra.pack(anchor="w")
        result_labels[key] = (value, extra)

    kpi_card(0, "inlevel", "ОПЫТ В УРОВНЕ")
    kpi_card(1, "remaining", "ОСТАНЕТСЯ ДО ЦЕЛИ")
    kpi_card(2, "buyout", "ДОКУПКА СЛЕДУЮЩЕГО УРОВНЯ")
    kpi_card(3, "days", "РАСЧЁТНЫХ ДНЕЙ")
    breakdown_lbl = label(hbody, "", C_MUTED, False, 9, wrap=1100)
    breakdown_lbl.pack(anchor="w", pady=(8, 0))

    def draw_bar(*_args):
        res = strip_state.get("res")
        try:
            w = max(60, bar.winfo_width())
        except Exception:
            return
        bar.delete("all")
        bar.create_rectangle(0, 0, w, 20, fill=C_CARD, outline="")
        x0, x1 = 4, w - 4
        mk.round_rect(bar, x0, 6, x1, 14, 4, fill=C_CARD2, outline=C_CARD2)
        if not res:
            return
        data = read_data()
        sex = data.get("sex") if data.get("sex") in ("male", "female") \
            else "male"
        total = max(1, len(levels_for(seed, sex)))

        def fx(level):
            return x0 + (x1 - x0) * max(
                0.0, min(float(total), float(level))) / float(total)

        cur = int(res["current_level"])
        fin = int(res["final_level"])
        tgt = int(res["target_level"])
        if fin > cur:
            bar.create_line(fx(cur), 10, fx(fin), 10, width=8,
                            fill=W_ACCENT, capstyle="round")
        if cur > 0:
            bar.create_line(x0, 10, fx(cur), 10, width=8,
                            fill="#7CC8EA" if not light_theme else "#8FC8E6",
                            capstyle="round")
        if tgt > 0:
            xt = fx(tgt)
            bar.create_line(xt, 2, xt, 18, fill=W_GOLD, width=2)
        bar.create_oval(fx(fin) - 5, 5, fx(fin) + 5, 15,
                        fill=W_ACCENT, outline=C_CARD, width=1)
        if cur > 0:
            bar.create_oval(fx(cur) - 4, 6, fx(cur) + 4, 14,
                            fill="#FFFFFF" if light_theme else C_TEXT,
                            outline=W_ACCENT, width=1)

    # --- лента батлпасса ---------------------------------------------------
    strip_ctrl = tk.Frame(strip_view, bg=C_BG)
    strip_ctrl.pack(fill="x", pady=(0, 8))
    mk.Segmented(strip_ctrl, (("male", "Мужская ветка"),
                              ("female", "Женская ветка")),
                 v_sex, command=lambda: on_sex_change(), bg=C_BG).pack(
        side="left")
    label(strip_ctrl, "Цвет полоски — редкость · ✓ — распыляется",
          C_DIM, False, 9, C_BG).pack(side="left", padx=(14, 0))
    btns = tk.Frame(strip_ctrl, bg=C_BG)
    btns.pack(side="right")
    mk.RButton(btns, text="Снять все галочки", style="Ghost.TButton",
               small=True, command=lambda: clear_checks()).pack(
        side="left", padx=(0, 6))
    mk.RButton(btns, text="Очистить всё", style="Danger.TButton",
               small=True, command=lambda: clear_all()).pack(
        side="left", padx=(0, 6))
    mk.RButton(btns, text="Автораспыление", style="Accent.TButton",
               small=True, command=lambda: open_auto_dialog()).pack(
        side="left")

    strip_host = tk.Frame(strip_view, bg=C_BG)
    strip_host.pack(fill="x")
    strip_canvas = tk.Canvas(strip_host, height=_strip_geometry(1200)["h"],
                             bg=C_BG, highlightthickness=0, bd=0)
    strip_canvas.pack(fill="x")

    page_row = tk.Frame(strip_view, bg=C_BG)
    page_row.pack(fill="x", pady=(8, 0))
    prev_btn = mk.RButton(page_row, text="‹ Назад", style="Ghost.TButton",
                          small=True, command=lambda: goto_page(-1))
    prev_btn.pack(side="left")
    page_lbl = label(page_row, "", C_MUTED, False, 10, C_BG)
    page_lbl.pack(side="left", padx=12)
    next_btn = mk.RButton(page_row, text="Вперёд ›", style="Ghost.TButton",
                          small=True, command=lambda: goto_page(1))
    next_btn.pack(side="left", padx=(0, 16))
    tk.Label(page_row, text="Уровень:", bg=C_BG, fg=C_DIM,
             font=(F, 9)).pack(side="left")
    v_jump = tk.StringVar()
    ttk.Entry(page_row, textvariable=v_jump, width=6).pack(
        side="left", padx=(6, 6))
    mk.RButton(page_row, text="Перейти", style="Ghost.TButton", small=True,
               command=lambda: jump_to_level()).pack(side="left")
    mk.RButton(page_row, text="К текущему", style="Ghost.TButton",
               small=True, command=lambda: jump_to_current()).pack(
        side="left", padx=(8, 0))
    label(page_row, "Колесо мыши над лентой — листать уровни",
          C_DIM, False, 9, C_BG).pack(side="right")

    # --- данные «Ваши данные» ---------------------------------------------
    data_card, dbody = card(data_view, 16)
    data_card.pack(fill="x")
    label(dbody, "ДАННЫЕ ДЛЯ РАСЧЁТА", W_ACCENT, True, 10).pack(
        anchor="w", pady=(0, 8))
    fields = tk.Frame(dbody, bg=C_CARD)
    fields.pack(fill="x")
    for col in range(3):
        fields.columnconfigure(col, weight=1, uniform="bp_fields")

    def field_block(row, col, caption, widget_builder, colspan=1):
        block = tk.Frame(fields, bg=C_CARD)
        block.grid(row=row, column=col, columnspan=colspan, sticky="nsew",
                   padx=(0 if col == 0 else 8, 0), pady=(0, 10))
        label(block, caption, C_DIM, False, 9, wrap=280).pack(anchor="w")
        line = tk.Frame(block, bg=C_CARD)
        line.pack(fill="x", pady=(4, 0))
        widget_builder(line)
        return block

    def entry_builder(var, width=12, prefix=None):
        def build(line):
            if prefix:
                tk.Label(line, text=prefix, bg=C_CARD, fg=W_ACCENT,
                         font=(F, 10, "bold")).pack(side="left",
                                                    padx=(0, 6))
            entry = ttk.Entry(line, textvariable=var, width=width)
            entry.pack(side="left", fill="x", expand=True)
        return build

    def combo_builder(var, values, width=16):
        def build(line):
            combo = ttk.Combobox(line, textvariable=var, values=values,
                                 state="readonly", width=width)
            combo.pack(side="left", fill="x", expand=True)
            combo.bind("<<ComboboxSelected>>", lambda _e: on_change())
        return build

    def server_builder(line):
        combo = ttk.Combobox(line, textvariable=v_server,
                             values=[server_display(c)
                                     for c in server_codes],
                             state="readonly", width=22)
        combo.pack(side="left", fill="x", expand=True)
        combo.bind("<<ComboboxSelected>>", lambda _e: on_server_change())
        return combo

    field_block(0, 0, "Сервер, на котором вы играете", server_builder)
    field_block(0, 1, "Желаемый уровень БП (до 500)",
                entry_builder(v_target, 12, "lvl"))
    field_block(0, 2, "Текущий уровень БП",
                entry_builder(v_cur_level, 12, "lvl"))
    field_block(1, 0, "Текущее кол-во опыта на уровне (exp)",
                entry_builder(v_cur_xp, 12, "exp"))
    field_block(1, 1, "PayDay в день (среднее)",
                combo_builder(v_paydays, [str(i) for i in range(25)], 10))
    field_block(1, 2, "Опыт в день за задания (среднее) (~10200 без рейтов)",
                entry_builder(v_xp_day, 12, "exp"))
    field_block(2, 0, "Любой дополнительный опыт (необязательно)",
                entry_builder(v_extra, 12, "exp"))
    field_block(2, 1, "Отыгранные часы с имбирным пряником",
                entry_builder(v_ginger, 12, "ч"))
    field_block(2, 2, "Сколько дней до конца БП считать (пусто = авто)",
                entry_builder(v_custom_days, 12, "дн"))

    bonus_block = tk.Frame(fields, bg=C_CARD)
    bonus_block.grid(row=3, column=0, columnspan=2, sticky="nsew",
                     padx=(0, 8), pady=(0, 10))
    label(bonus_block, "Сколько дней будете отыгрывать (бонус за часы)",
          C_DIM, False, 9, wrap=280).pack(anchor="w")
    bonus_line = tk.Frame(bonus_block, bg=C_CARD)
    bonus_line.pack(fill="x", pady=(4, 0))
    ttk.Entry(bonus_line, textvariable=v_bonus_days, width=8).pack(
        side="left")
    tk.Label(bonus_line, text="дней", bg=C_CARD, fg=C_MUTED,
             font=(F, 9)).pack(side="left", padx=(6, 12))
    mk.Segmented(bonus_line, (("3", "3 ч (500 XP)"), ("5", "5 ч (1000 XP)")),
                 v_bonus_hours, command=lambda: on_change(), bg=C_CARD).pack(
        side="left")

    weekly_block = tk.Frame(fields, bg=C_CARD)
    weekly_block.grid(row=3, column=2, sticky="nsew", pady=(0, 10))
    label(weekly_block, "Еженедельные задания (из 13)", C_DIM, False, 9,
          wrap=280).pack(anchor="w")
    weekly_line = tk.Frame(weekly_block, bg=C_CARD)
    weekly_line.pack(fill="x", pady=(4, 0))
    tk.Label(weekly_line, text="Выполнено", bg=C_CARD, fg=C_MUTED,
             font=(F, 9)).pack(side="left")
    wd_box = ttk.Combobox(weekly_line, textvariable=v_weekly_done,
                          values=[str(i) for i in range(14)],
                          state="readonly", width=4)
    wd_box.pack(side="left", padx=(6, 12))
    wd_box.bind("<<ComboboxSelected>>", lambda _e: on_weekly_change())
    tk.Label(weekly_line, text="Планируете", bg=C_CARD, fg=C_MUTED,
             font=(F, 9)).pack(side="left")
    wp_box = ttk.Combobox(weekly_line, textvariable=v_weekly_planned,
                          values=[str(i) for i in range(14)],
                          state="readonly", width=4)
    wp_box.pack(side="left", padx=(6, 0))
    wp_box.bind("<<ComboboxSelected>>", lambda _e: on_weekly_change())

    toggles = tk.Frame(dbody, bg=C_CARD)
    toggles.pack(fill="x", pady=(2, 0))
    for col in range(2):
        toggles.columnconfigure(col, weight=1, uniform="bp_toggles")
    toggle_items = (
        (v_use_royal, "Покупка Королевского опыта (300 000 XP)"),
        (v_include_today, "Учитывать сегодняшний день"),
        (v_use_table, "Учитывать таблицу распыления?"),
        (v_exclude_dusted,
         "Не учитывать распыление до текущего уровня"),
    )
    for i, (var, text) in enumerate(toggle_items):
        mk.check_button(toggles, text, var, lambda *_: on_change(),
                        bg=C_CARD).grid(
            row=i // 2, column=i % 2, sticky="w", padx=(0, 12), pady=3)

    link_row = tk.Frame(dbody, bg=C_CARD)
    link_row.pack(fill="x", pady=(6, 0))
    mk.RButton(link_row, text="Открыть ленту пропуска",
               style="Ghost.TButton", small=True,
               command=lambda: v_view.set("strip")).pack(side="left")
    label(link_row,
          "Галочки на карточках в ленте работают вместе с переключателем "
          "«Учитывать таблицу распыления».",
          C_DIM, False, 9).pack(side="left", padx=(12, 0))

    # --- общие обработчики полей -----------------------------------------
    def on_change(*_args):
        if _loading["on"]:
            return
        if ensure_profile():
            recalc()
            return
        recalc()
        save_now()

    def on_weekly_change(*_args):
        if _loading["on"]:
            return
        wd = _clamp(_int(v_weekly_done.get()), 0, 13)
        wp = _clamp(_int(v_weekly_planned.get()), 0, 13)
        if wp < wd:
            wp = wd
        if str(wd) != v_weekly_done.get() or str(wp) != v_weekly_planned.get():
            _loading["on"] = True
            try:
                v_weekly_done.set(str(wd))
                v_weekly_planned.set(str(wp))
            finally:
                _loading["on"] = False
        on_change()

    def on_server_change():
        nonlocal server_code
        if _loading["on"]:
            return
        if ensure_profile():
            recalc()
            return
        code = display_to_code.get(v_server.get())
        if not code or code == server_code:
            return
        save_now()
        server_code = code
        load_bucket()
        recalc()

    def current_sex():
        sex = v_sex.get()
        return sex if sex in ("male", "female") else "male"

    def on_sex_change():
        if _loading["on"]:
            return
        if ensure_profile():
            recalc()
            return
        sex = current_sex()
        for key in list(selected_items):
            state = selected_items[key]
            if not reward_item(seed, sex, state["level"], state["branch"],
                               state["index"]):
                selected_items.pop(key, None)
        recalc()
        save_now()

    def clear_checks():
        if ensure_profile():
            recalc()
            return
        for state in selected_items.values():
            state["selected"] = False
        save_now()
        recalc()

    def clear_all():
        if ensure_profile():
            recalc()
            return
        selected_items.clear()
        save_now()
        recalc()

    # --- лента: отрисовка и взаимодействие --------------------------------
    def page_count():
        levels = levels_for(seed, current_sex())
        return max(1, int(math.ceil(len(levels) / float(STRIP_COLS))))

    def update_page_bar(window, pages):
        cur_page = page_state["table_page"]
        page_lbl.config(
            text=f"Стр. {cur_page} / {pages}  ·  "
                 f"уровни {window[0]}–{window[-1]}")
        _set_btn_state(prev_btn, cur_page > 1)
        _set_btn_state(next_btn, cur_page < pages)

    def selection_signature():
        return tuple(sorted(
            (key, bool(st.get("selected")), st.get("variant") or "")
            for key, st in selected_items.items()
            if st.get("selected") or st.get("variant")))

    try:
        from PIL import ImageTk as _ImageTk  # noqa: F401 (ленивый импорт)
        _strip_pil_ok = True
    except Exception:
        _strip_pil_ok = False

    def render_strip(force=False):
        strip_state["job"] = None
        res = strip_state.get("res")
        if not _strip_pil_ok or res is None:
            return
        width = strip_canvas.winfo_width()
        if width < 200:
            width = strip_state.get("width") or 1200
        width = max(940, int(width))
        strip_state["width"] = width
        sex = current_sex()
        levels = levels_for(seed, sex)
        if not levels:
            return
        pages = max(1, int(math.ceil(len(levels) / float(STRIP_COLS))))
        page_state["table_page"] = _clamp(page_state["table_page"], 1, pages)
        start = (page_state["table_page"] - 1) * STRIP_COLS
        window = levels[start:start + STRIP_COLS]
        cur = int(res["current_level"])
        fin = int(res["final_level"])
        tgt = int(res["target_level"])
        sig = (sex, tuple(window), width, cur, fin, tgt,
               selection_signature(), light_theme)
        if not force and sig == strip_state.get("sig"):
            update_page_bar(window, pages)
            return
        pal = _strip_palette(light_theme)
        try:
            img, hotspots = _render_strip(
                mk, seed, sex, window, width, cur, fin, tgt,
                selected_items, pal, len(levels),
                seed.get("season", "Зимний пропуск"))
            photo = _ImageTk.PhotoImage(img)
        except Exception:
            return
        strip_state["photo"] = photo
        strip_state["hotspots"] = hotspots
        strip_state["sig"] = sig
        strip_canvas.delete("all")
        strip_canvas.create_image(0, 0, anchor="nw", image=photo)
        strip_canvas.config(height=img.height)
        update_page_bar(window, pages)

    def set_page(page_no):
        page_state["table_page"] = _clamp(page_no, 1, page_count())
        render_strip(force=True)

    def goto_page(delta):
        set_page(page_state["table_page"] + delta)

    def jump_to_level():
        value = _int(v_jump.get(), 0)
        levels = levels_for(seed, current_sex())
        if not levels or value <= 0:
            return
        idx = len(levels) - 1
        for i, lvl in enumerate(levels):
            if lvl >= value:
                idx = i
                break
        set_page(idx // STRIP_COLS + 1)

    def jump_to_current():
        res = strip_state.get("res") or {}
        lvl = max(1, int(res.get("current_level") or 0))
        v_jump.set(str(lvl))
        jump_to_level()

    def on_strip_configure(event):
        new_w = int(event.width)
        if new_w <= 200 or abs(new_w - strip_state["width"]) < 8:
            return
        first = strip_state["width"] == 0
        strip_state["width"] = new_w
        if first:
            render_strip(force=True)
        elif strip_state["job"] is None:
            strip_state["job"] = strip_canvas.after(
                80, lambda: render_strip(force=True))

    def prime_strip_width():
        try:
            strip_canvas.update_idletasks()
        except Exception:
            pass
        w = strip_canvas.winfo_width()
        if w > 200 and abs(w - strip_state["width"]) >= 8:
            strip_state["width"] = w
            render_strip(force=True)

    def parse_key(key):
        try:
            level_s, branch, index_s = str(key).split("-", 2)
            return int(level_s), branch, int(index_s)
        except Exception:
            return None

    def toggle_key(key):
        if ensure_profile():
            recalc()
            return
        parsed = parse_key(key)
        if not parsed:
            return
        level, branch, index = parsed
        entry = selected_items.setdefault(
            key, {"selected": False, "variant": None, "level": level,
                  "branch": branch, "index": index})
        entry["selected"] = not bool(entry.get("selected"))
        recalc()
        save_now()

    def hit(rect, x, y):
        return bool(rect) and rect[0] <= x <= rect[2] and \
            rect[1] <= y <= rect[3]

    def on_strip_click(event):
        hs = strip_state.get("hotspots") or {}
        x, y = event.x, event.y
        for key, rect in (hs.get("chips") or {}).items():
            if hit(rect, x, y):
                open_pool_dialog(key)
                return
        for key, rect in (hs.get("photos") or {}).items():
            if hit(rect, x, y):
                open_item_preview(key)
                return
        for key, rect in (hs.get("checks") or {}).items():
            if hit(rect, x, y):
                toggle_key(key)
                return
        mm = hs.get("minimap")
        if hit(mm, x, y):
            levels = levels_for(seed, current_sex())
            if not levels:
                return
            frac = (x - mm[0]) / float(max(1, mm[2] - mm[0]))
            idx = _clamp(int(frac * len(levels)), 0, len(levels) - 1)
            set_page(idx // STRIP_COLS + 1)

    def on_strip_motion(event):
        hs = strip_state.get("hotspots") or {}
        x, y = event.x, event.y
        over = False
        for kind in ("chips", "photos", "checks"):
            for rect in (hs.get(kind) or {}).values():
                if hit(rect, x, y):
                    over = True
                    break
            if over:
                break
        if not over and hit(hs.get("minimap"), x, y):
            over = True
        cursor = "hand2" if over else ""
        if str(strip_canvas.cget("cursor")) != cursor:
            strip_canvas.config(cursor=cursor)

    def on_strip_wheel(event):
        try:
            delta = int(event.delta)
        except Exception:
            delta = 0
        if delta:
            goto_page(-1 if delta > 0 else 1)
        return "break"

    strip_canvas.bind("<Configure>", on_strip_configure)
    strip_canvas.bind("<Button-1>", lambda e: on_strip_click(e))
    strip_canvas.bind("<Motion>", on_strip_motion)
    strip_canvas.bind("<Leave>", lambda _e: strip_canvas.config(cursor=""))
    strip_canvas.bind("<MouseWheel>", on_strip_wheel)

    # --- увеличенный просмотр фото награды --------------------------------
    def open_item_preview(key):
        parsed = parse_key(key)
        if not parsed:
            return
        level, branch, index = parsed
        item = reward_item(seed, current_sex(), level, branch, index)
        if not item:
            return
        variant_id = (selected_items.get(key) or {}).get("variant")
        base_image = item.get("imageId") or ""
        image_id = base_image
        title = item.get("title") or "Награда"
        if is_pool_item(item) and variant_id:
            for variant in pool_variants(item):
                if variant.get("id") == variant_id:
                    image_id = variant.get("imageId") or image_id
                    title = variant.get("title") or title
                    break
        preview_px = 360
        photo = item_preview_photo(image_id, preview_px)
        if photo is None and image_id != base_image:
            photo = item_preview_photo(base_image, preview_px)

        def close():
            mk.close_modal(dialog, root)

        dialog, body = mk.make_modal_window(
            root, "Просмотр награды", close, topmost=True)
        dialog.unbind("<ButtonPress-1>")
        dialog.resizable(False, False)
        outer, frm = card(body, 16)
        outer.pack(fill="both", expand=True)
        if photo is not None:
            try:
                tk_photo = _ImageTk.PhotoImage(photo)
                dialog._bp_preview_photo = tk_photo
                tk.Label(frm, image=tk_photo, bg=C_CARD, bd=0).pack(
                    pady=(0, 10))
            except Exception:
                photo = None
        if photo is None:
            label(frm, "Изображение недоступно", C_DIM, False, 10).pack(
                pady=20)
        label(frm, title, C_TEXT, True, 13, wrap=380).pack(anchor="w")
        branch_name = ("Премиум ветка" if branch == "premium"
                       else "Бесплатная ветка")
        xp_value = item_xp(item, variant_id)
        xp_prefix = "≈ " if is_pool_item(item) and not variant_id else ""
        label(frm, f"Уровень {level} · {branch_name} · "
                   f"{xp_prefix}{_fmt(xp_value)} XP",
              C_MUTED, False, 9).pack(anchor="w", pady=(2, 0))
        mk.RButton(frm, text="Закрыть", style="Ghost.TButton", small=True,
                   command=close).pack(anchor="e", pady=(10, 0))
        dialog.update_idletasks()
        dw = max(dialog.winfo_reqwidth(), 360)
        dh = dialog.winfo_reqheight()
        rx, ry = root.winfo_rootx(), root.winfo_rooty()
        rw, rh = root.winfo_width(), root.winfo_height()
        dialog.geometry(f"{dw}x{dh}+{rx + max(0, (rw - dw) // 2)}"
                        f"+{ry + max(0, (rh - dh) // 2)}")
        mk.apply_dark_window_style(dialog, appwindow=False)
        try:
            dialog.transient(root)
        except Exception:
            pass
        dialog.grab_set()
        dialog.lift()
        dialog.focus_force()

    # --- диалог выбора варианта пула -------------------------------------
    def open_pool_dialog(key):
        if ensure_profile():
            recalc()
            return
        parsed = parse_key(key)
        if not parsed:
            return
        level, branch, index = parsed
        item = reward_item(seed, current_sex(), level, branch, index)
        if not item:
            return
        state = selected_items.get(key) or {}
        current_variant = state.get("variant")

        def close():
            mk.close_modal(dialog, root)

        dialog, body = mk.make_modal_window(
            root, "Выберите награду из пула", close, topmost=True)
        dialog.resizable(False, False)
        outer, frm = card(body, 16)
        outer.pack(fill="both", expand=True)
        label(frm, item.get("title") or "Пул наград", C_TEXT, True, 13).pack(
            anchor="w")
        label(frm, f"Уровень {level} · можно оставить среднее или выбрать "
                   f"вариант.", C_DIM, False, 9).pack(anchor="w",
                                                      pady=(2, 10))

        def choose(variant_id):
            entry = selected_items.setdefault(
                key, {"level": level, "branch": branch, "index": index,
                      "variant": None, "selected": False})
            entry["selected"] = True
            entry["variant"] = variant_id
            save_now()
            recalc()
            close()

        average = pool_average_xp(item)
        mk.RButton(
            frm, text=f"Не выбирать вариант  ·  ≈ {_fmt(average)} XP (среднее)",
            style="Accent.TButton" if not current_variant else "Ghost.TButton",
            small=True,
            command=lambda: choose(None)).pack(fill="x", pady=2)
        for variant in pool_variants(item):
            vid = variant.get("id")
            title = variant.get("title") or vid or "Вариант"
            xp = int(variant.get("xp") or 0)
            mk.RButton(
                frm, text=f"{title}  ·  {_fmt(xp)} XP",
                style="Accent.TButton" if current_variant == vid
                else "Ghost.TButton", small=True,
                command=lambda v=vid: choose(v)).pack(fill="x", pady=2)
        mk.RButton(frm, text="Закрыть", style="Ghost.TButton", small=True,
                   command=close).pack(anchor="e", pady=(10, 0))
        mk.OpForm._center(dialog)
        mk.apply_dark_window_style(dialog, appwindow=False)
        try:
            dialog.transient(root)
        except Exception:
            pass
        dialog.grab_set()
        dialog.focus_force()

    # --- диалог автораспыления -------------------------------------------
    def open_auto_dialog():
        if ensure_profile():
            recalc()
            return

        def close():
            mk.close_modal(dialog, root)

        dialog, body = mk.make_modal_window(
            root, "Автораспыление", close, topmost=True)
        dialog.resizable(False, False)
        outer, frm = card(body, 16)
        outer.pack(fill="both", expand=True)
        label(frm, "АВТОМАТИЧЕСКОЕ РАСПЫЛЕНИЕ", W_ACCENT, True, 10).pack(
            anchor="w")
        label(frm, "Выберите категории и ветки, затем уровень.", C_DIM,
              False, 9).pack(anchor="w", pady=(2, 8))

        chosen = set(dust_state["selected_categories"])

        def toggle_cat(cid, var):
            if var.get():
                chosen.add(cid)
            else:
                chosen.discard(cid)
            dust_state["selected_categories"] = sorted(chosen)
            save_now()

        holder = tk.Frame(frm, bg=C_CARD, height=240)
        holder.pack(fill="x")
        holder.pack_propagate(False)
        cat_scroll = mk.ScrollFrame(holder)
        cat_scroll.pack(fill="both", expand=True)
        cat_inner = cat_scroll.inner
        for cid, title in category_options(seed, current_sex()):
            var = tk.BooleanVar(value=cid in chosen)
            mk.check_button(cat_inner, title, var,
                            lambda c=cid, v=var: toggle_cat(c, v),
                            bg=C_BG).pack(anchor="w", pady=1, padx=4)

        branch_row = tk.Frame(frm, bg=C_CARD)
        branch_row.pack(fill="x", pady=(8, 0))
        var_free = tk.BooleanVar(value=dust_state["dust_free"])
        var_prem = tk.BooleanVar(value=dust_state["dust_premium"])

        def on_free():
            dust_state["dust_free"] = bool(var_free.get())
            save_now()

        def on_prem():
            dust_state["dust_premium"] = bool(var_prem.get())
            save_now()

        mk.check_button(branch_row, "Бесплатная ветка", var_free, on_free,
                        bg=C_CARD).pack(side="left", padx=(0, 12))
        mk.check_button(branch_row, "Премиум ветка", var_prem, on_prem,
                        bg=C_CARD).pack(side="left")

        level_row = tk.Frame(frm, bg=C_CARD)
        level_row.pack(fill="x", pady=(10, 0))
        label(level_row, "Распылить выбранные категории до уровня:",
              C_MUTED, False, 9).pack(anchor="w")
        level_line = tk.Frame(level_row, bg=C_CARD)
        level_line.pack(fill="x", pady=(4, 0))
        tk.Label(level_line, text="до lvl", bg=C_CARD, fg=W_ACCENT,
                 font=(F, 10, "bold")).pack(side="left", padx=(0, 6))
        v_max = tk.StringVar(value=dust_state["max_level"])
        ttk.Entry(level_line, textvariable=v_max, width=8).pack(side="left")

        def on_max_level(*_args):
            dust_state["max_level"] = v_max.get()
            save_now()

        v_max.trace_add("write", on_max_level)
        label(frm, "Будут выбраны все предметы выбранных категорий с 1 "
                   "по указанный уровень (максимум 150).", C_DIM, False,
              9, wrap=420).pack(anchor="w", pady=(4, 0))

        hint_lbl = label(frm, "", C_AMBER, False, 9, wrap=420)
        hint_lbl.pack(anchor="w", pady=(4, 0))

        def apply_auto():
            max_level = _clamp(_int(dust_state["max_level"]), 0, 150)
            categories = list(dust_state["selected_categories"])
            free = bool(dust_state["dust_free"])
            prem = bool(dust_state["dust_premium"])
            if max_level <= 0:
                hint_lbl.config(text="Укажите уровень от 1 до 150.")
                return
            if not categories:
                hint_lbl.config(
                    text="Сначала выберите категории для распыления.")
                return
            if not free and not prem:
                hint_lbl.config(
                    text="Необходимо выбрать ветку для распыления.")
                return
            sex = current_sex()
            added = 0
            for level in levels_for(seed, sex):
                if level > max_level:
                    break
                branches = []
                if free:
                    branches.append("free")
                if prem:
                    branches.append("premium")
                for branch in branches:
                    try:
                        items = seed["rewards"][sex][str(level)][branch]
                    except Exception:
                        continue
                    for idx, item in enumerate(items):
                        if not matches_categories(item, categories):
                            continue
                        key = f"{level}-{branch}-{idx}"
                        if key in selected_items:
                            continue
                        selected_items[key] = {
                            "selected": True, "variant": None,
                            "level": level, "branch": branch, "index": idx,
                        }
                        added += 1
            save_now()
            recalc()
            close()
            toast(f"Выбрано предметов для распыления: {added}")

        btn_row = tk.Frame(frm, bg=C_CARD)
        btn_row.pack(fill="x", pady=(10, 0))
        mk.RButton(btn_row, text="Автоматически распылить категории",
                   style="Accent.TButton", small=True,
                   command=apply_auto).pack(side="left")
        mk.RButton(btn_row, text="Закрыть", style="Ghost.TButton",
                   small=True, command=close).pack(side="right")
        mk.OpForm._center(dialog)
        mk.apply_dark_window_style(dialog, appwindow=False)
        try:
            dialog.transient(root)
        except Exception:
            pass
        dialog.grab_set()
        dialog.focus_force()

    # --- пересчёт ---------------------------------------------------------
    def recalc():
        data = read_data()
        data["selected_items"] = selected_items
        try:
            res = compute(seed, data)
        except Exception:
            return
        strip_state["res"] = res
        status_lbl.config(
            text=f"До конца БП: {res['days_left']} дн.  ·  "
                 f"множитель ×{res['multiplier']:g}")
        cur_val_lbl.config(text=f"{res['current_level']} lvl")
        fin_val_lbl.config(text=f"{res['final_level']} lvl")
        target_lbl.config(
            text=(f"цель {res['target_level']} lvl"
                  if res["target_level"] > 0 else "цель не указана"))
        cur_sub_lbl.config(
            text=(f"в уровне: {_fmt(res['in_level'])} / "
                  f"{_fmt(res['need_next'])} exp"
                  if res["current_level"] > 0 else
                  f"до 1 уровня: {_fmt(res['need_next'])} exp"))
        gain_val_lbl.config(text=f"+{_fmt(res['gain'])} exp")
        if not data.get("use_table"):
            dust_note = "распыление не учитывается"
        elif res["dusting"] > 0:
            dust_note = f"в т.ч. распыление {_fmt(res['dusting'])} exp"
        elif res["selected_count"] > 0:
            dust_note = "распыление: 0 exp (всё до текущего уровня)"
        else:
            dust_note = "выберите награды в ленте для распыления"
        gain_extra_lbl.config(text=dust_note)

        in_val, in_ex = result_labels["inlevel"]
        in_val.config(text=f"{_fmt(res['in_level'])} exp")
        in_ex.config(
            text=f"из {_fmt(res['need_next'])} до "
                 f"{res['final_level'] + 1} lvl")
        rem_val, rem_ex = result_labels["remaining"]
        rem_val.config(text=f"{_fmt(res['remaining'])} exp")
        rem_ex.config(
            text=(f"до {res['target_level']} уровня"
                  if res["target_level"] > 0 else "цель не указана"))
        buy_val, buy_ex = result_labels["buyout"]
        buy_val.config(
            text=f"{res['final_level']} → {res['final_level'] + 1} lvl")
        buy_ex.config(
            text=f"{_fmt(res['short_next'])} exp = {res['coins']} монет")
        days_val, days_ex = result_labels["days"]
        days_val.config(text=f"{res['days']} дн.")
        days_ex.config(
            text=f"до конца БП: {res['days_left']} дн."
                 + ("" if data.get("include_today", True)
                    else " · без сегодняшнего"))
        breakdown_lbl.config(
            text="  ·  ".join((
                f"Задания: {_fmt(res['tasks'])}",
                f"PayDay: {_fmt(res['payday'])}",
                f"Распыление: {_fmt(res['dusting'])}",
                f"Еженедельные: {_fmt(res['weekly'])}",
                f"Королевский опыт: {_fmt(res['royal'])}",
                f"Бонусные дни: {_fmt(res['bonus'])}",
                f"Пряник: {_fmt(res['gingerbread'])}",
            )))
        draw_bar()
        render_strip()

    for var in (v_target, v_cur_level, v_cur_xp, v_paydays, v_xp_day, v_extra,
                v_bonus_days, v_ginger, v_custom_days):
        var.trace_add("write", lambda *_: on_change())
    for var in (v_use_table, v_use_royal, v_include_today, v_exclude_dusted):
        var.trace_add("write", lambda *_: on_change())

    def refresh():
        nonlocal bound_profile
        prof = current_profile()
        if prof != bound_profile:
            bound_profile = prof
        load_bucket()
        recalc()

    main.bp_refresh = refresh
    switch_view()
    recalc()
