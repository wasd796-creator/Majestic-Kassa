# Majestic Helper — локальный кеш изображений маркетплейса.
# Сетевые запросы и ресайз идут только в фоновых потоках; GUI получает
# готовые PIL-миниатюры через свой callback (обычно кладёт их в queue).
from __future__ import annotations

import gzip
import itertools
import hashlib
import html
import json
import math
import os
import queue
import re
import threading
import time
import urllib.error
import urllib.request
from collections import OrderedDict
from pathlib import Path
from urllib.parse import urljoin

_HTTP_LOCK = threading.Lock()
_HTTP_CF = None
_HTTP_CF_TRIED = False
_BLOCK_CODES = (403, 429, 503)


def _http_cffi():
    """curl_cffi (TLS как Chrome) — только фоллбэк: urllib отдаёт те же страницы."""
    global _HTTP_CF, _HTTP_CF_TRIED
    with _HTTP_LOCK:
        if not _HTTP_CF_TRIED:
            _HTTP_CF_TRIED = True
            try:
                from curl_cffi import requests as _mod
                _HTTP_CF = _mod
            except Exception:  # pragma: no cover - без curl-cffi остаётся urllib
                _HTTP_CF = None
        return _HTTP_CF


class _Resp:
    """Ответ в том виде, который ожидают загрузчики фото: .content/.headers/..."""

    def __init__(self, raw):
        self._raw = raw
        self._data = None
        self.status_code = int(getattr(raw, "status", 200) or 200)
        self.headers = raw.headers
        self.encoding = "utf-8"

    @property
    def content(self):
        if self._data is None:
            self._data = self._raw.read()
        return self._data

    def iter_content(self, size=65536):
        while True:
            chunk = self._raw.read(size)
            if not chunk:
                return
            yield chunk

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def close(self):
        try:
            self._raw.close()
        except Exception:
            pass


class _Session:
    """Фоновый загрузчик поверх urllib; при блокировке (403/429/503) — curl_cffi."""

    def __init__(self):
        self.headers = {}

    def _open(self, url, headers, timeout):
        merged = {"User-Agent": UA}
        merged.update(self.headers)
        merged.update(headers or {})
        if isinstance(timeout, (tuple, list)):
            timeout = max(timeout)
        request = urllib.request.Request(url, headers=merged)
        return _Resp(urllib.request.urlopen(request, timeout=timeout))

    def get(self, url, headers=None, timeout=20, stream=False):
        try:
            return self._open(url, headers, timeout)
        except urllib.error.HTTPError as exc:
            if exc.code not in _BLOCK_CODES:
                try:
                    exc.close()
                except Exception:
                    pass
                raise
            saved = exc
        except Exception as exc:
            saved = exc
        cffi = _http_cffi()
        if cffi is not None:
            try:
                return cffi.get(url, headers={**self.headers, **(headers or {})},
                                timeout=timeout, stream=stream,
                                impersonate="chrome")
            except Exception:
                pass
        try:
            if hasattr(saved, "close"):
                saved.close()
        except Exception:
            pass
        raise saved

    def close(self):
        pass


def _http_session():
    return _Session()


def _http_get(url, headers=None, timeout=20, stream=False):
    return _Session().get(url, headers=headers, timeout=timeout, stream=stream)


try:
    from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageOps
except Exception:  # pragma: no cover - без Pillow останутся заглушки-подписи
    Image = ImageChops = ImageDraw = ImageFont = ImageOps = None

MAX_BYTES = 8 * 1024 * 1024
UA = "MajesticHelper/4.1 (+local price analytics)"

PALETTE = {
    "items": ("#f05a7e", "#3a2030", "#ffe3ec"),
    "vehicles": ("#5aa9f0", "#1d2b3f", "#e5f2ff"),
    "houses": ("#63d39b", "#1d352b", "#e4fff2"),
    "apartments": ("#8e8cf0", "#27263f", "#eeedff"),
    "warehouses": ("#f0c674", "#3a3220", "#fff6de"),
    "offices": ("#5ac8d8", "#1b3439", "#e3fbff"),
}


def _rrect(draw, box, radius, **kw):
    try:
        draw.rounded_rectangle(box, radius=radius, **kw)
    except Exception:
        draw.rectangle(box, **kw)


def _draw_icon(draw, category, s, color, dark):
    def pt(x, y):
        return (x * s, y * s)

    if category == "vehicles":
        _rrect(draw, (0.24 * s, 0.29 * s, 0.76 * s, 0.49 * s),
               0.07 * s, fill=color)
        _rrect(draw, (0.14 * s, 0.45 * s, 0.86 * s, 0.70 * s),
               0.08 * s, fill=color)
        draw.rectangle((0.21 * s, 0.55 * s, 0.45 * s, 0.61 * s), fill=dark)
        draw.rectangle((0.55 * s, 0.55 * s, 0.79 * s, 0.61 * s), fill=dark)
        for cx in (0.30, 0.70):
            draw.ellipse(((cx - 0.09) * s, 0.62 * s, (cx + 0.09) * s,
                          0.80 * s), fill=dark, outline=color, width=max(2, int(0.025 * s)))
            draw.ellipse(((cx - 0.03) * s, 0.68 * s, (cx + 0.03) * s,
                          0.74 * s), fill=color)
    elif category == "houses":
        draw.polygon([pt(0.50, 0.20), pt(0.82, 0.47), pt(0.18, 0.47)], fill=color)
        _rrect(draw, (0.27 * s, 0.46 * s, 0.73 * s, 0.79 * s),
               0.03 * s, fill=color)
        _rrect(draw, (0.44 * s, 0.58 * s, 0.56 * s, 0.79 * s),
               0.02 * s, fill=dark)
        draw.rectangle((0.33 * s, 0.53 * s, 0.40 * s, 0.61 * s), fill=dark)
    elif category == "warehouses":
        draw.polygon([pt(0.16, 0.44), pt(0.50, 0.24), pt(0.84, 0.44)], fill=color)
        _rrect(draw, (0.22 * s, 0.43 * s, 0.78 * s, 0.79 * s),
               0.02 * s, fill=color)
        _rrect(draw, (0.38 * s, 0.54 * s, 0.62 * s, 0.79 * s),
               0.015 * s, fill=dark)
        for x in (0.43, 0.50, 0.57):
            draw.line((x * s, 0.56 * s, x * s, 0.78 * s), fill=color,
                      width=max(2, int(0.02 * s)))
    elif category in ("apartments", "offices"):
        _rrect(draw, (0.30 * s, 0.21 * s, 0.70 * s, 0.80 * s),
               0.04 * s, fill=color)
        for row in range(3 if category == "offices" else 4):
            y = (0.30 + row * 0.11) * s
            for x in (0.38, 0.50, 0.62):
                draw.rectangle((x * s, y, (x + 0.07) * s, y + 0.06 * s), fill=dark)
        _rrect(draw, (0.44 * s, 0.68 * s, 0.56 * s, 0.80 * s),
               0.01 * s, fill=dark)
    else:  # items — огранённый камень/коробка
        draw.polygon([pt(0.50, 0.20), pt(0.76, 0.38), pt(0.68, 0.73),
                      pt(0.50, 0.82), pt(0.32, 0.73), pt(0.24, 0.38)], fill=color)
        draw.line([pt(0.24, 0.39), pt(0.50, 0.49), pt(0.76, 0.39)],
                  fill=dark, width=max(2, int(0.025 * s)), joint="curve")
        draw.line([pt(0.50, 0.49), pt(0.50, 0.81)], fill=dark,
                  width=max(2, int(0.025 * s)))
        draw.line([pt(0.35, 0.35), pt(0.50, 0.28), pt(0.64, 0.35)],
                  fill=dark, width=max(2, int(0.018 * s)))


def placeholder(size, category="items"):
    """Аккуратная стилизованная заглушка, если фото отсутствует или не скачалось."""
    if Image is None or ImageDraw is None:
        return None
    accent, dark, light = PALETTE.get(category, PALETTE["items"])
    scale = 3
    s = int(size * scale)
    img = Image.new("RGBA", (s, s), "#1d2230")
    draw = ImageDraw.Draw(img)
    radius = max(4, int(s * 0.18))
    _rrect(draw, (0, 0, s - 1, s - 1), radius, fill=dark)
    draw.ellipse((-0.30 * s, -0.42 * s, 0.60 * s, 0.48 * s), fill=(255, 255, 255, 13))
    draw.ellipse((0.45 * s, 0.50 * s, 1.28 * s, 1.35 * s), fill=(0, 0, 0, 48))
    _draw_icon(draw, category, s, accent, dark)
    _rrect(draw, (0, 0, s - 1, s - 1), radius, outline=accent, width=max(2, s // 48))
    return img.resize((size, size), Image.LANCZOS if Image else None)


def _thumb_from_image(image, size):
    if Image is None:
        return None
    image = image.convert("RGBA")
    big = size * 2
    base = Image.new("RGBA", (big, big), "#1d2230")
    draw = ImageDraw.Draw(base)
    radius = max(6, int(big * 0.18))
    _rrect(draw, (0, 0, big - 1, big - 1), radius, fill="#1d2230")
    src = image.copy()
    src.thumbnail((big - 10, big - 10), Image.LANCZOS)  # пропорции сохраняются
    base.alpha_composite(src, ((big - src.width) // 2, (big - src.height) // 2))
    mask = Image.new("L", (big, big), 0)
    _rrect(ImageDraw.Draw(mask), (0, 0, big - 1, big - 1), radius, fill=255)
    base.putalpha(mask)
    return base.resize((size, size), Image.LANCZOS)


class ImageCache:
    """Дисковый + памяти кеш миниатюр с фоновой загрузкой через urllib/Pillow."""

    def __init__(self, cache_dir, workers=4, mem_limit=80):
        self.dir = Path(cache_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.workers = max(1, int(workers))
        self.mem_limit = max(1, min(80, int(mem_limit)))
        self._lock = threading.Lock()
        self._mem = OrderedDict()
        self._pending = {}
        self._q = queue.PriorityQueue()
        self._seq = itertools.count()
        for index in range(self.workers):
            threading.Thread(target=self._worker, name=f"img-cache-{index}",
                             daemon=True).start()

    def _path(self, url):
        digest = hashlib.sha1(url.encode("utf-8", "replace")).hexdigest()
        return self.dir / f"{digest}.img"

    @staticmethod
    def _mem_key(url, size, category):
        if url:
            return (url, int(size))
        return (None, int(size), category or "items")

    def _cache_dir_has(self, url):
        return self._path(url).is_file()

    def _read_disk(self, url):
        path = self._path(url)
        if not path.is_file():
            return None
        if Image is None:
            return False
        try:
            with Image.open(path) as img:
                img.load()
                return img.copy()
        except Exception:
            try:
                path.unlink()
            except OSError:
                pass
            return None

    def _download(self, url):
        response = _http_get(url, timeout=(6, 18), stream=True,
                             headers={"User-Agent": UA,
                                      "Accept": "image/*,*/*;q=0.8"})
        try:
            response.raise_for_status()
            ctype = (response.headers.get("Content-Type") or "").lower()
            if ctype and not ctype.startswith("image/") and "octet-stream" not in ctype:
                raise ValueError(f"не изображение: {ctype}")
            chunks = []
            total = 0
            for chunk in response.iter_content(64 * 1024):
                if not chunk:
                    continue
                total += len(chunk)
                if total > MAX_BYTES:
                    raise ValueError("файл слишком большой")
                chunks.append(chunk)
            data = b"".join(chunks)
        finally:
            response.close()
        if Image is None:
            return False
        import io
        image = Image.open(io.BytesIO(data))
        image.load()
        image = image.convert("RGBA")
        path = self._path(url)
        tmp = path.with_name(f"{path.name}.{threading.get_ident()}.part")
        try:
            image.save(tmp, format="PNG")
            os.replace(tmp, path)
        except Exception:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
        return image

    def _load_picture(self, urls, size, category):
        if isinstance(urls, str):
            urls = [urls]
        urls = [str(u).strip() for u in (urls or []) if str(u or "").strip()]
        # фото не тянем с самого Fletcher: прямые запросы туда ведут к бану
        urls = [u for u in urls if "fletcher-wiki.ru" not in u.lower()]
        if not urls:
            return placeholder(size, category), False
        for url in urls:
            image = None
            try:
                image = self._read_disk(url)
                if image is None:
                    image = self._download(url)
            except Exception:
                image = None
            if image is False:  # нет Pillow — заглушку тоже не нарисовать
                return None, False
            if image is not None:
                try:
                    return _thumb_from_image(image, size), True
                except Exception:
                    continue
        return placeholder(size, category), False

    @staticmethod
    def _norm_urls(url):
        if isinstance(url, (list, tuple)):
            out = []
            for item in url:
                text = str(item or "").strip()
                if text and text not in out:
                    out.append(text)
            return out
        text = str(url or "").strip()
        return [text] if text else []

    def load_async(self, url, size, category, callback, report=None,
                   priority=False):
        """Миниатюра в callback(image) из фона; report(image, найдено_ли_фото).
        priority=True ставит запрос в начало очереди (открытая карточка товара)."""
        urls = self._norm_urls(url)
        size = max(16, int(size))
        key = self._mem_key(tuple(urls) if len(urls) > 1 else (urls[0] if urls else ""),
                            size, category)
        hit = None
        with self._lock:
            if key in self._mem:
                self._mem.move_to_end(key)
                hit = self._mem[key]
            elif key in self._pending:
                self._pending[key].append((callback, report))
                return
            else:
                self._pending[key] = [(callback, report)]
        if hit is not None:
            for fn, args in ((callback, (hit,)), (report, (hit, True))):
                if fn:
                    try:
                        fn(*args)
                    except Exception:
                        pass
            return
        self._q.put((0 if priority else 1, next(self._seq),
                     (key, urls, size, category or "items")))

    def _worker(self):
        while True:
            _prio, _seq, (key, urls, size, category) = self._q.get()
            found = False
            try:
                thumb, found = self._load_picture(urls, size, category)
            except Exception:
                try:
                    thumb, found = placeholder(size, category), False
                except Exception:
                    thumb = None
            with self._lock:
                callbacks = self._pending.pop(key, [])
                if thumb is not None:
                    self._mem[key] = thumb
                    self._mem.move_to_end(key)
                    while len(self._mem) > self.mem_limit:
                        self._mem.popitem(last=False)
            for callback, report in callbacks:
                if report:
                    try:
                        report(thumb, found)
                    except Exception:
                        pass
                if callback:
                    try:
                        callback(thumb)
                    except Exception:
                        pass

    def preload(self, urls, size=96, category="items"):
        """Необязательная фоновая догрузка: просто ставит URL в очередь кеша."""
        for url in urls:
            if url:
                self.load_async(url, size, category, None)


# --- каталог фото с официального сайта и Wiki Majestic RP -------------------

WIKI_BASE = "https://wiki.majestic-rp.ru"
SITE_BASE = "https://majestic-rp.ru"
CATALOG_UA = "MajesticHelper/4.1 (+local image catalog)"
_IMG_TAG_RE = re.compile(r"<img\b[^>]*>", re.I)
_GENERIC_NAMES = {
    "logo", "icon", "icons", "back", "human", "biker", "particles", "image",
    "img", "photo", "picture", "banner", "avatar", "sprite", "arrow", "close",
    "play", "pause", "loading", "preview", "background", "bg", "slide", "next",
    "prev", "prev.", "next.", "police", "mafia", "doctor", "military", "criminal",
}


def catalog_key(name):
    """Ключ сопоставления названия: регистр, кавычки, лишние пробелы и ё/е не важны."""
    text = str(name or "").strip().lower().replace("ё", "е")
    text = re.sub(r"[\"'«»“”„‟`]+", "", text)
    return re.sub(r"\s+", " ", text).strip()


# --- одежда: пол и подкатегория по названию/контексту страницы ---------------

CLOTHES_TYPES = ("Верх", "Низ", "Майки", "Обувь", "Часы", "Маски",
                 "Нашивки", "Аксессуары", "Головные уборы", "Рюкзаки",
                 "Очки", "Уши", "Перчатки")
CLOTHES_GENDERS = (("all", "Все"), ("male", "Мужская"), ("female", "Женская"))
CLOTHES_SLUGS = {
    "top": "Верх", "legs": "Низ", "undershirt": "Майки", "shoes": "Обувь",
    "watch": "Часы", "mask": "Маски", "decal": "Нашивки",
    "accessory": "Аксессуары", "head": "Головные уборы", "bag": "Рюкзаки",
    "glasses": "Очки", "ear": "Уши", "gloves": "Перчатки",
}

_TYPE_RULES = (
    ("Майки", ("майк", "тельняшк", "борцовк", "синглет", "алкоголичк"),
     ("топ", "топы", "топов", "топам")),
    ("Обувь", ("обувь", "обуви", "кроссовк", "ботинк", "сапог", "сапож",
               "туфл", "тапк", "сандал", "босонож", "мокасин", "лофер", "угг",
               "валенк", "берц", "слипон", "чешк", "балетк", "каблук",
               "ботильон", "кеды", "кедов", "кедах", "сникерс", "галош",
               "sneaker", "boot"), ()),
    ("Часы", ("часы", "часов", "часами", "часам", "часах", "наручные час",
              "watch", "хронограф"), ()),
    ("Маски", ("маск", "балаклав", "респиратор", "противогаз", "mask"), ()),
    ("Нашивки", ("нашивк", "шеврон", "декал", "патч", "эмблем",
                 "patch", "decal"), ()),
    ("Очки", ("очк", "пенсне", "монокл", "glasses", "sunglass"), ()),
    ("Уши", ("уши", "ушек", "ушк", "ушаст", "ушей"),
     ("ear", "ears", "neko", "kemonomimi")),
    ("Перчатки", ("перчат", "краг", "варежк", "митенк", "нарукавник",
                  "рукавиц", "glove"), ()),
    ("Рюкзаки", ("рюкзак", "ранец", "сумк", "барсетк", "портфел", "backpack",
                 "bag"), ()),
    ("Верх", ("курт", "пальто", "пуховик", "ветровк", "пиджак", "блейзер",
              "костюм", "комбинезон", "рубашк", "рубах", "футболк", "кофт",
              "свитер", "джемпер", "худи", "дубленк", "кител", "мундир",
              "шинел", "ватник", "олимпийк", "безрукавк", "купальник",
              "бюстгальтер", "лифчик", "корсет", "пуловер", "пижам",
              "толстовк", "свитшот", "жилет", "плать", "туник", "блузк",
              "кардиган", "плащ", "шуб", "бомбер", "джинсовк", "фрак",
              "смокинг", "лонгслив", "водолазк", "реглан", "макинтош", "тренч",
              "бушлат", "полушуб", "телогрейк", "косоворотк", "jacket", "shirt",
              "tshirt", "hoodie", "sweater", "coat", "dress"),
     ("поло", "верх", "верхняя", "боди")),
    ("Низ", ("штаны", "штан", "брюк", "джинс", "шорт", "юбк", "легинс",
             "леггинс", "карго", "слакс", "бридж", "капри", "трус", "боксер",
             "кальсон", "рейтуз", "плавк", "колготк", "чулк", "гамаш",
             "шаровар", "бермуд", "джоггер", "pants", "jeans", "shorts",
             "skirt"), ("низ", "нижняя", "нижнее")),
    ("Головные уборы", ("шапк", "шапочк", "кепк", "бейсболк", "шляп", "панам",
                        "бандан", "берет", "ушанк", "котелок", "цилиндр",
                        "тюбетейк", "капор", "капюшон", "шлем", "каск",
                        "малахай", "пилотк", "фуражк", "папах", "треуголк",
                        "косынк", "чалм", "тюрбан", "головн", "beanie",
                        "helmet"), ("hat", "cap")),
    ("Аксессуары", ("ремень", "ремн", "галстук", "бабочк", "шарф", "платок",
                    "платк", "ожерель", "цепь", "цепочк", "браслет", "кольц",
                    "серег", "серьг", "пирсинг", "зонт", "кошел", "бумажник",
                    "пояс", "подтяжк", "значок", "медал", "повязк", "напульсник",
                    "носк", "брелок", "зажим", "запонк", "бант", "ободок",
                    "диадем", "тиар", "колье", "кулон", "амулет", "талисман",
                    "палантин", "ошейник", "погон",
                    "заколк", "подвеск", "аксессуар", "accessor", "belt", "tie",
                    "scarf", "ring", "necklace", "bracelet"), ()),
)
_FEMALE_STEMS = ("женск", "женщин", "девуш", "девич", "леди", "мисс", "плать",
                 "юбк", "блузк", "туфл", "босонож", "балетк", "каблук",
                 "легинс", "леггинс", "колготк", "чулк", "лифчик",
                 "бюстгальтер", "свадебн")
_MALE_STEMS = ("мужск", "мужчин", "мальчик")
_EN_FEMALE_RE = re.compile(r"(?<![a-z])(female|women|woman)(?![a-z])")
_EN_MALE_RE = re.compile(r"(?<![a-z])(male|men|man)(?![a-z])")
_HEADING_RE = re.compile(r"<h[1-6][^>]*>(.*?)</h[1-6]>", re.I | re.S)
_CTX_GENDER_RE = re.compile(
    r"(женск[а-яё]*|женщин[а-яё]*|девуш[а-яё]*|female|women|"
    r"мужск[а-яё]*|мужчин[а-яё]*|male|(?<![a-z])men(?![a-z]))", re.I)


def _stem_hit(text, stems, words=()):
    for stem in stems:
        if stem in text:
            return True
    for word in words:
        if re.search(r"(?<![а-яa-z])" + re.escape(word) + r"(?![а-яa-z])", text):
            return True
    return False


def clothes_type_of(name="", hint=""):
    """Подкатегория одежды по названию (или подсказке раздела); '' — не одежда."""
    for source in (name, hint):
        text = catalog_key(source)
        if not text:
            continue
        for label, stems, words in _TYPE_RULES:
            if _stem_hit(text, stems, words):
                return label
    return ""


def clothes_gender(name="", hint=""):
    """'male' / 'female' / '' по названию или подсказке со страницы."""
    for source in (name, hint):
        text = catalog_key(source)
        if not text:
            continue
        fem = _stem_hit(text, _FEMALE_STEMS) or bool(_EN_FEMALE_RE.search(text))
        male = _stem_hit(text, _MALE_STEMS) or bool(_EN_MALE_RE.search(text))
        if fem and not male:
            return "female"
        if male and not fem:
            return "male"
    return ""


def clothes_meta(name, wiki_gender="", wiki_type=""):
    """(пол, подкатегория) позиции: метаданные каталога важнее ключевых слов."""
    return (wiki_gender or clothes_gender(name),
            wiki_type or clothes_type_of(name))


def _context_hints(before):
    """Пол (по ближайшему слову) и последний заголовок раздела перед <img>."""
    gender = ""
    last = None
    for match in _CTX_GENDER_RE.finditer(before[-700:]):
        last = match
    if last is not None:
        word = last.group(1).lower()
        gender = "female" if word.startswith(
            ("женск", "женщин", "девуш", "female", "women")) else "male"
    head = ""
    heads = _HEADING_RE.findall(before[-3000:])
    if heads:
        head = html.unescape(re.sub(r"<[^>]+>", " ", heads[-1]))
        head = re.sub(r"\s+", " ", head).strip()[:120]
    return gender, head


def _tag_attr(tag, name):
    match = re.search(
        rf"""(?:^|\s){re.escape(name)}\s*=\s*(?:"([^"]*)"|'([^']*)')""", tag, re.I)
    if not match:
        return ""
    value = match.group(1) if match.group(1) is not None else match.group(2)
    return html.unescape(value).strip()


_CARD_RE = re.compile(
    r'<[a-z0-9]+\b[^>]*\bid="(male|female)-([a-z0-9_-]+)-(\d+)"[^>]*>', re.I)
_CARD_LABEL_RE = re.compile(
    r'<div\b[^>]*\bclass="[^"]*text-text-secondary[^"]*"[^>]*>(.*?)</div>',
    re.I | re.S)
_CARD_PRICE_RE = re.compile(
    r'<div\b[^>]*\bclass="[^"]*(?:text-text-primary|yzrmm2wI)[^"]*"[^>]*>(.*?)</div>',
    re.I | re.S)
_CARD_MONEY_RE = re.compile(
    r'\$\s*([\d\s\u00a0\u202f]+)'
    r'|([\d][\d\s\u00a0\u202f]*)\s*(?:\$|₽|Majestic|MC\b|MCL\b)',
    re.I)
_MC_LABEL_RE = re.compile(r"Стоимость\s*([\d][\d\s\u00a0\u202f]*)", re.I)


def _card_wiki_price(block):
    """(цена, валюта '$'|'MC') из карточки одежды Wiki: (0, '') — не продаётся."""
    for fragment in _CARD_PRICE_RE.findall(block):
        text = _clean_text(fragment)
        match = _CARD_MONEY_RE.search(text)
        if match:
            digits = re.sub(r"\D", "", match.group(1) or match.group(2) or "")
            if digits and len(digits) <= 12:
                currency = "MC" if re.search(
                    r"Majestic|MCL?\b", text, re.I) else "$"
                return int(digits), currency
    # Новая вёрстка: подпись «Стоимость» и число (SVG-монета — Majestic Coins).
    match = _MC_LABEL_RE.search(_clean_text(block))
    if match:
        digits = re.sub(r"\D", "", match.group(1) or "")
        if digits and len(digits) <= 12:
            return int(digits), "MC"
    return 0, ""


_CARD_GOV_RE = re.compile(r"(разрешено|запрещено)\s+в\s+гос", re.I)


def _card_gov_allowed(block):
    """Разрешение одежды в гос. структурах из текста карточки Wiki."""
    text = _clean_text(block)
    for match in _CARD_GOV_RE.finditer(text):
        prefix = text[max(0, match.start() - 8):match.start()].lower()
        if match.group(1).lower() == "разрешено" and not re.search(r"\bне\s*$", prefix):
            return "Разрешено"
        return "Запрещено"
    return ""


def _clean_text(fragment):
    text = html.unescape(re.sub(r"<[^>]+>", " ", fragment or ""))
    return re.sub(r"\s+", " ", text).strip()


def _image_from_tag(tag, base, skip_src):
    src = (_tag_attr(tag, "src") or _tag_attr(tag, "data-src")
           or _tag_attr(tag, "data-lazy-src"))
    if not src:
        style = _tag_attr(tag, "style")
        match = re.search(r"url\(\s*['\"]?([^'\")\s]+)", style or "", re.I)
        if match:
            src = match.group(1)
    if not src:
        srcset = _tag_attr(tag, "srcset") or _tag_attr(tag, "data-srcset")
        if srcset:
            src = srcset.split(",")[0].strip().split(" ")[0]
    if not src or src.startswith(("data:", "javascript:")):
        return "", ""
    url = urljoin(base, src)
    if skip_src and any(part in url for part in skip_src):
        return "", ""
    lower_url = url.lower()
    if (not re.search(r"\.(png|jpe?g|webp|gif|svg)(\?|$)", lower_url)
            and "majestic-files.net" not in lower_url):
        return "", ""
    raw_name = (_tag_attr(tag, "alt") or _tag_attr(tag, "title")
                or _tag_attr(tag, "aria-label"))
    name = re.sub(r"\s+", " ", raw_name).strip()
    if not 2 <= len(name) <= 80 or name.lower() in _GENERIC_NAMES:
        return "", ""
    if not catalog_key(name):
        return "", ""
    return name, url


_CARD_TITLE_RE = re.compile(
    r'<(?:h[1-6]|div)\b[^>]*\bclass="[^"]*(?:font-semibold|font-bold)[^"]*"'
    r'[^>]*>(.*?)</(?:h[1-6]|div)>', re.I | re.S)


def _valid_catalog_name(name):
    text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", name or ""))).strip()
    if not 2 <= len(text) <= 80 or text.lower() in _GENERIC_NAMES:
        return ""
    if not re.search(r"[A-Za-zА-Яа-яЁё]{2}", text) or not catalog_key(text):
        return ""
    return text


def _card_title(block):
    for pattern in (_HEADING_RE, _CARD_TITLE_RE):
        for match in pattern.finditer(block):
            title = _valid_catalog_name(_clean_text(match.group(1)))
            if title:
                return title
    return ""


def _img_context_name(block, match, main_title=""):
    """Название миниатюры из aria-label/title ссылки или соседнего текста."""
    start, end = match.start(), match.end()
    before = block[max(0, start - 500):start]
    anchors = list(re.finditer(r"<a\b[^>]*>", before, re.I))
    if anchors:
        tail = before[anchors[-1].end():]
        if "</a>" not in tail.lower():
            attrs = anchors[-1].group(0)
            name = _valid_catalog_name(_tag_attr(attrs, "title")
                                       or _tag_attr(attrs, "aria-label"))
            if name:
                return name
    prev_open = before.rfind("<")
    if prev_open >= 0:
        snippet = before[prev_open:]
        if snippet.lower().startswith("<") and not snippet.lower().startswith(("<img", "</")):
            name = _valid_catalog_name(_tag_attr(snippet, "title")
                                       or _tag_attr(snippet, "aria-label"))
            if name:
                return name
    for fragment in (block[end:end + 160], before[-160:]):
        text = fragment.lstrip()
        if text.startswith("<"):
            continue
        node = re.match(r"([^<]{2,100})", text)
        if node:
            name = _valid_catalog_name(_clean_text(node.group(1)).strip(" ·•—–-"))
            if name:
                return name
    return _valid_catalog_name(main_title)


def _parse_clothes_cards(markup, cards, base, skip_src, is_clothes=True):
    """Карточки одежды: имя/фото + текст подкатегории и пол из id/карточки."""
    found = {}
    for index, match in enumerate(cards):
        start = match.start()
        end = cards[index + 1].start() if index + 1 < len(cards) else len(markup)
        block = markup[start:end]
        gender_val = "female" if match.group(1).lower() == "female" else "male"
        slug = match.group(2).lower()
        main_title = _card_title(block)
        type_val = ""
        for label_html in _CARD_LABEL_RE.findall(block):
            label = _clean_text(label_html)
            if label in CLOTHES_TYPES:
                type_val = label
                break
        type_val = type_val or CLOTHES_SLUGS.get(slug, "")
        price_val, currency_val = _card_wiki_price(block)
        gov_val = _card_gov_allowed(block)
        for img_index, img in enumerate(_IMG_TAG_RE.finditer(block)):
            name, url = _image_from_tag(img.group(0), base, skip_src)
            if not name:
                name = _img_context_name(block, img,
                                         main_title if img_index == 0 else "")
            if not name or not url:
                continue
            kind = type_val or clothes_type_of(name) or "Одежда"
            names = [name]
            if img_index == 0 and main_title and main_title != name:
                names.append(main_title)
            for item_name in names:
                prev = found.get(item_name)
                prev_url = prev.get("url", "") if isinstance(prev, dict) else ""
                replace = (prev is None or ("majestic-files.net" in url.lower()
                                            and "majestic-files.net" not in prev_url.lower()))
                if replace:
                    found[item_name] = {"url": url, "gender": gender_val,
                                        "type": kind, "sub_category": kind,
                                        "is_clothes": bool(is_clothes),
                                        "wiki_price": price_val,
                                        "wiki_currency": currency_val,
                                        "gov_allowed": gov_val}
                else:
                    if isinstance(prev, dict):
                        prev["gender"] = prev.get("gender") or gender_val
                        prev["type"] = prev.get("type") or kind
                        prev["sub_category"] = prev.get("sub_category") or kind
                        prev["is_clothes"] = prev.get("is_clothes") or bool(is_clothes)
                        if price_val and not prev.get("wiki_price"):
                            prev["wiki_price"] = price_val
                            prev["wiki_currency"] = currency_val
                        if gov_val and not prev.get("gov_allowed"):
                            prev["gov_allowed"] = gov_val
    _merge_next_into(found, markup, is_clothes)
    return found


_NEXT_DATA_RE = re.compile(
    r'<script\b[^>]*\bid="__NEXT_DATA__"[^>]*>(.*?)</script>', re.I | re.S)
_RSC_PUSH_RE = re.compile(
    r'self\.__next_f\.push\(\[1,\s*"((?:[^"\\]|\\.)*)"\]\)', re.S)
_NEXT_SLUG_RE = re.compile(
    r'"slug"\s*:\s*"(male|female)-([a-z0-9_-]+)-(\d+)"', re.I)
_NEXT_CURRENCY = {"donate": "MC", "default": "$"}


def _next_data_text(markup):
    """JSON-поток Next.js: __NEXT_DATA__ или склеенные self.__next_f.push."""
    text = markup or ""
    match = _NEXT_DATA_RE.search(text)
    if match:
        return match.group(1)
    chunks = _RSC_PUSH_RE.findall(text)
    if not chunks:
        return ""
    parts = []
    for chunk in chunks:
        try:
            parts.append(json.loads('"' + chunk + '"'))
        except ValueError:
            continue
    return "".join(parts)


def _next_item_object(text, decoder, slug_pos):
    """Объект вещи, содержащий slug: откат к ближайшей '{' слева и raw_decode."""
    start = text.rfind("{", 0, slug_pos)
    while start >= 0:
        try:
            obj, end = decoder.raw_decode(text, start)
        except ValueError:
            obj = None
        if isinstance(obj, dict) and "slug" in obj:
            return obj
        start = text.rfind("{", 0, start)
    return None


def _parse_next_clothes(markup, is_clothes=True):
    """Одежда из JSON Next.js: фото, цена, валюта (MC/$), гос-допуск."""
    text = _next_data_text(markup)
    if not text:
        return {}
    decoder = json.JSONDecoder()
    found = {}
    for match in _NEXT_SLUG_RE.finditer(text):
        item = _next_item_object(text, decoder, match.start())
        if not item:
            continue
        price = item.get("price")
        if price is None:
            price = item.get("buyPrice") or 0
        try:
            price = max(0, int(price or 0))
        except (TypeError, ValueError):
            price = 0
        currency = _NEXT_CURRENCY.get(str(item.get("priceType") or ""), "")
        if not currency:
            currency = "MC" if item.get("value") == "donate" else "$"
        if not price:
            currency = ""
        gender_val = "female" if match.group(1).lower() == "female" else "male"
        kind = CLOTHES_SLUGS.get(
            str(item.get("type") or "").lower(),
            "") or CLOTHES_SLUGS.get(match.group(2).lower(), "")
        for texture in item.get("textures") or ():
            if not isinstance(texture, dict):
                continue
            name = _valid_catalog_name(str(texture.get("name") or ""))
            url = str(texture.get("imageUrl") or "").strip()
            if not name or not url:
                continue
            item_kind = kind or clothes_type_of(name) or "Одежда"
            found[name] = {
                "url": url, "gender": gender_val,
                "type": item_kind, "sub_category": item_kind,
                "is_clothes": bool(is_clothes), "wiki_price": price,
                "wiki_currency": currency,
                "gov_allowed": ("Разрешено" if texture.get("isStateAllowed")
                                else "Запрещено")}
    return found


def _merge_next_into(found, markup, is_clothes=True):
    """Дополнить карточки HTML ценой/валютой/допуском из JSON Next.js."""
    next_items = _parse_next_clothes(markup, is_clothes)
    if not next_items or not found:
        return
    by_key = {catalog_key(name): found[name] for name in found}
    for name, meta in next_items.items():
        entry = by_key.get(catalog_key(name))
        if not isinstance(entry, dict):
            continue
        if meta["wiki_price"]:
            entry["wiki_price"] = meta["wiki_price"]
            entry["wiki_currency"] = meta["wiki_currency"]
        if meta["gov_allowed"]:
            entry["gov_allowed"] = meta["gov_allowed"]


_VEHICLE_TYPES = {
    "car": "Легковые", "moto": "Мотоциклы", "truck": "Грузовики",
    "boat": "Водный транспорт", "heli": "Вертолёты", "plane": "Самолёты",
    "bicycle": "Велосипеды",
}


def _rsc_stream_json(markup):
    """Next.js RSC-поток streamController.enqueue(...) -> JSON-массив ссылок."""
    chunks = re.findall(
        r'streamController\.enqueue\(("(?:[^"\\]|\\.)*")\)', markup or "", re.S)
    if not chunks:
        return None
    try:
        raw = "".join(json.loads(chunk) for chunk in chunks)
        data = json.loads(raw)
    except (ValueError, TypeError):
        return None
    return data if isinstance(data, list) else None


def _parse_vehicles_page(markup):
    """Транспорт Wiki из RSC JSON: фото, гос. цена, класс, багажник, топливо."""
    arr = _rsc_stream_json(markup)
    if not arr:
        return {}
    special = {i: None for i in range(-1, -8, -1)}

    def resolve(index, depth=0):
        if isinstance(index, bool) or index is None or depth > 200:
            return index
        if isinstance(index, (int, float)):
            if index < 0:
                return special.get(int(index))
            if int(index) >= len(arr):
                return None
            return resolve_value(arr[int(index)], depth + 1)
        return index

    def resolve_value(value, depth=0):
        if isinstance(value, dict):
            out = {}
            for key, val in value.items():
                if isinstance(key, str) and key.startswith("_") and key[1:].isdigit():
                    key = resolve(int(key[1:]), depth + 1)
                out[str(key)] = resolve(val, depth + 1)
            return out
        if isinstance(value, list):
            return [resolve(item, depth + 1) for item in value]
        return value

    root = resolve_value(arr[0])
    found = {}
    stack = [root]
    seen = 0
    while stack and seen < 20000:
        seen += 1
        node = stack.pop()
        if isinstance(node, dict):
            name = node.get("name")
            price = node.get("price")
            url = node.get("imageUrl")
            if (isinstance(name, str) and isinstance(price, (int, float))
                    and isinstance(node.get("brand"), str)
                    and isinstance(node.get("model"), str)
                    and isinstance(url, str) and url.startswith("http")
                    and name not in found):
                mc_price = node.get("mcPrice")
                wiki_price = max(0, int(price or 0))
                currency = "$"
                if not wiki_price and isinstance(mc_price, (int, float)):
                    wiki_price = max(0, int(mc_price))
                    currency = "MC" if wiki_price else ""
                if not wiki_price:
                    currency = ""
                vtype = str(node.get("type") or "").strip()
                found[name] = {
                    "url": url, "gender": "", "is_clothes": False,
                    "is_vehicle": True,
                    "type": _VEHICLE_TYPES.get(vtype, vtype or "Транспорт"),
                    "sub_category": _VEHICLE_TYPES.get(vtype, vtype or "Транспорт"),
                    "wiki_price": wiki_price, "wiki_currency": currency,
                    "gov_allowed": "",
                    "vehicle_class": str(node.get("vehicleClass") or "").strip(),
                    "max_speed": str(node.get("maxSpeed") or "").strip(),
                    "trunk": str(node.get("trunkCapacity") or "").strip(),
                    "fuel": str(node.get("fuelType") or "").strip(),
                }
                continue
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)
    return found


def parse_catalog_images(markup, base=WIKI_BASE,
                         skip_src=("/images/home/",), with_meta=False,
                         default_gender="", is_clothes=False, vehicles=False):
    """HTML -> {название: URL} или {название: {url, gender, type, sub_category, is_clothes}}."""
    found = {}
    if not markup:
        return found
    if vehicles:
        return _parse_vehicles_page(markup)
    if with_meta:
        cards = list(_CARD_RE.finditer(markup))
        if cards:
            return _parse_clothes_cards(markup, cards, base, skip_src, is_clothes)
    for match in _IMG_TAG_RE.finditer(markup):
        tag = match.group(0)
        name, url = _image_from_tag(tag, base, skip_src)
        if not name:
            continue
        gender_val = type_val = ""
        if with_meta and is_clothes:
            gender_hint, head = _context_hints(markup[:match.start()])
            gender_val = clothes_gender(name, gender_hint or head) or default_gender
            type_val = (clothes_type_of(name) or clothes_type_of("", head)
                        or "Одежда")
        prev = found.get(name)
        prev_url = ""
        if prev is not None:
            prev_url = prev.get("url", "") if isinstance(prev, dict) else str(prev)
        replace = (prev is None or ("majestic-files.net" in url.lower()
                                    and "majestic-files.net" not in prev_url.lower()))
        if with_meta:
            if replace:
                found[name] = {"url": url, "gender": gender_val,
                               "type": type_val, "sub_category": type_val,
                               "is_clothes": bool(is_clothes), "wiki_price": 0,
                               "wiki_currency": "", "gov_allowed": ""}
            elif isinstance(prev, dict):
                prev["gender"] = prev.get("gender") or gender_val
                prev["type"] = prev.get("type") or type_val
                prev["sub_category"] = prev.get("sub_category") or type_val
                prev["is_clothes"] = prev.get("is_clothes") or bool(is_clothes)
        elif replace:
            found[name] = url
    if with_meta:
        _merge_next_into(found, markup, is_clothes)
    return found


def _catalog_url(value):
    if isinstance(value, dict):
        return str(value.get("url") or "")
    return str(value or "")


def _merge_catalog(target, pairs):
    existing = {catalog_key(name): name for name in target}
    for name, value in pairs.items():
        key = catalog_key(name)
        if not key:
            continue
        if key not in existing:
            target[name] = value
            existing[key] = name
            continue
        old_name = existing[key]
        old = target.get(old_name)
        if isinstance(value, dict) and not isinstance(old, dict):
            kind = value.get("sub_category") or value.get("type") or clothes_type_of(old_name)
            target[old_name] = {"url": value.get("url") or _catalog_url(old),
                                "gender": value.get("gender") or clothes_gender(old_name),
                                "type": kind, "sub_category": kind,
                                "is_clothes": bool(value.get("is_clothes")),
                                "wiki_price": int(value.get("wiki_price") or 0),
                                "wiki_currency": str(value.get("wiki_currency") or ""),
                                "gov_allowed": str(value.get("gov_allowed") or ""),
                                "is_vehicle": bool(value.get("is_vehicle")),
                                "vehicle_class": str(value.get("vehicle_class") or ""),
                                "max_speed": str(value.get("max_speed") or ""),
                                "trunk": str(value.get("trunk") or ""),
                                "fuel": str(value.get("fuel") or "")}
        elif isinstance(value, dict) and isinstance(old, dict):
            old["gender"] = old.get("gender") or value.get("gender") or ""
            kind = (old.get("sub_category") or old.get("type")
                    or value.get("sub_category") or value.get("type") or "")
            old["type"] = kind
            old["sub_category"] = kind
            # Совпадение с is_clothes=0 (например, /ru/items) оставляет в Предметах.
            old["is_clothes"] = bool(old.get("is_clothes")
                                     and value.get("is_clothes"))
            old["is_vehicle"] = bool(old.get("is_vehicle")
                                     or value.get("is_vehicle"))
            for field in ("vehicle_class", "max_speed", "trunk", "fuel"):
                if not old.get(field) and value.get(field):
                    old[field] = value.get(field)
            old["wiki_price"] = int(value.get("wiki_price")
                                    or old.get("wiki_price") or 0)
            if value.get("wiki_price"):
                old["wiki_currency"] = str(value.get("wiki_currency")
                                           or old.get("wiki_currency") or "")
            old["gov_allowed"] = (old.get("gov_allowed")
                                  or value.get("gov_allowed") or "")
            if not old.get("url") and value.get("url"):
                old["url"] = value.get("url")
        elif isinstance(value, str) and isinstance(old, dict):
            if not old.get("url") and value:
                old["url"] = value


CLOTHES_SUBPAGES = tuple(
    (f"/ru/clothes/{_gender}/{_slug}",
     f"{'мужская' if _gender == 'male' else 'женская'} одежда — {_label.lower()}")
    for _gender in ("male", "female")
    for _slug, _label in CLOTHES_SLUGS.items())

WIKI_CATALOG_SECTIONS = (
    ("/ru/vehicles", "транспорт"),
    ("/ru/standard-vehicles", "стандартный транспорт"),
    ("/ru/items", "предметы"),
    ("/ru/clothes/male", "мужская одежда"),
    ("/ru/clothes/female", "женская одежда"),
    ("/ru/accessories", "аксессуары"),
    ("/ru/tuning", "обвесы"),
    ("/ru/wheels", "диски"),
    ("/ru/customization", "кастомизация"),
) + CLOTHES_SUBPAGES


def sync_catalog_images(max_pages=20, status=None, timeout=20):
    """Фоновый сбор фото: главная majestic-rp.ru + все разделы каталога Wiki."""

    def note(text):
        if status:
            try:
                status(text)
            except Exception:
                pass

    result = {}
    session = _http_session()
    if session is None:
        return {}
    session.headers.update({"User-Agent": CATALOG_UA})

    def get_text(url):
        try:
            response = session.get(url, timeout=timeout)
            try:
                if response.status_code != 200:
                    return ""
                response.encoding = "utf-8"
                return response.content.decode("utf-8", errors="replace")
            finally:
                response.close()
        except Exception:
            return ""

    try:
        note("Фото-каталог: majestic-rp.ru…")
        _merge_catalog(result, parse_catalog_images(get_text(SITE_BASE + "/"),
                                                    base=SITE_BASE))
        for section, label in WIKI_CATALOG_SECTIONS:
            note(f"Фото-каталог Wiki: {label}…")
            is_clothes = section.startswith("/ru/clothes/")
            is_vehicles = section in ("/ru/vehicles", "/ru/standard-vehicles")
            # Мета нужна всем разделам: явный is_clothes=0 для /ru/items и др.
            with_meta = True
            default_gender = ("male" if "/clothes/male" in section
                              else "female" if "/clothes/female" in section
                              else "")
            section_seen = set()
            for page in range(1, max(1, int(max_pages)) + 1):
                url = WIKI_BASE + section + ("" if page == 1 else f"?page={page}")
                pairs = parse_catalog_images(get_text(url), base=WIKI_BASE,
                                             with_meta=with_meta,
                                             default_gender=default_gender,
                                             is_clothes=is_clothes,
                                             vehicles=is_vehicles)
                if not pairs:
                    break
                fresh = {name: link for name, link in pairs.items()
                         if catalog_key(name) not in section_seen}
                if page > 1 and not fresh:
                    break
                section_seen.update(catalog_key(name) for name in pairs)
                _merge_catalog(result, pairs)
                note(f"Фото-каталог Wiki: {label} — стр. {page}, всего {len(result)}")
                time.sleep(0.05)
    finally:
        try:
            session.close()
        except Exception:
            pass
    return result


# --- официальные эмблемы серверов Majestic RP ---------------------------------

SERVER_EMBLEM_URLS = (
    "https://majestic-rp.ru/images/servers/emphasis/{code}.svg",
    "https://majestic-rp.ru/images/servers/gray/{code}.svg",
    "https://cdn.majestic-files.net/public/master/static/img/servers/{code}.png",
)


def _svg_tokens(d):
    return re.findall(
        r"[MmLlHhVvCcSsQqTtAaZz]|[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?",
        d or "")


def _arc_points(p0, rx, ry, phi, large, sweep, p1):
    if rx == 0 or ry == 0 or p0 == p1:
        return [p1]
    rad = math.radians(phi)
    cos_p, sin_p = math.cos(rad), math.sin(rad)
    dx, dy = (p0[0] - p1[0]) / 2.0, (p0[1] - p1[1]) / 2.0
    x1 = cos_p * dx + sin_p * dy
    y1 = -sin_p * dx + cos_p * dy
    rx, ry = abs(rx), abs(ry)
    lam = x1 * x1 / (rx * rx) + y1 * y1 / (ry * ry)
    if lam > 1:
        rx *= math.sqrt(lam)
        ry *= math.sqrt(lam)
    den = rx * rx * y1 * y1 + ry * ry * x1 * x1
    num = max(0.0, (rx * rx * ry * ry - den) / den) if den else 0.0
    coef = (-1 if bool(large) == bool(sweep) else 1) * math.sqrt(num)
    cx1 = coef * rx * y1 / ry
    cy1 = coef * -ry * x1 / rx
    cx = cos_p * cx1 - sin_p * cy1 + (p0[0] + p1[0]) / 2.0
    cy = sin_p * cx1 + cos_p * cy1 + (p0[1] + p1[1]) / 2.0
    t1 = math.atan2((y1 - cy1) / ry, (x1 - cx1) / rx)
    t2 = math.atan2((-y1 - cy1) / ry, (-x1 - cx1) / rx)
    delta = t2 - t1
    if sweep and delta < 0:
        delta += math.pi * 2
    elif not sweep and delta > 0:
        delta -= math.pi * 2
    points = []
    for step in range(1, 13):
        th = t1 + delta * step / 12.0
        points.append((
            cx + rx * math.cos(th) * cos_p - ry * math.sin(th) * sin_p,
            cy + rx * math.cos(th) * sin_p + ry * math.sin(th) * cos_p))
    return points


def _svg_subpaths(d):
    tokens = _svg_tokens(d)
    index = 0
    cmd = None
    cur = start = (0.0, 0.0)
    last_cmd = ""
    ctrl = None
    polys, poly = [], []

    def read():
        nonlocal index
        value = float(tokens[index])
        index += 1
        return value

    while index < len(tokens):
        if tokens[index] in "MmLlHhVvCcSsQqTtAaZz":
            cmd = tokens[index]
            index += 1
            if cmd in "Zz":
                if poly:
                    polys.append(poly)
                    poly = []
                cur = start
                last_cmd = "Z"
                continue
        if cmd is None:
            break
        rel = cmd.islower()
        kind = cmd.upper()
        if kind == "M":
            x, y = read(), read()
            if rel:
                x += cur[0]
                y += cur[1]
            if poly:
                polys.append(poly)
            poly = [(x, y)]
            cur = start = (x, y)
            cmd = "l" if rel else "L"
            last_cmd = "M"
        elif kind == "L":
            x, y = read(), read()
            if rel:
                x += cur[0]
                y += cur[1]
            cur = (x, y)
            poly.append(cur)
            last_cmd = "L"
        elif kind == "H":
            x = read() + (cur[0] if rel else 0)
            cur = (x, cur[1])
            poly.append(cur)
            last_cmd = "H"
        elif kind == "V":
            y = read() + (cur[1] if rel else 0)
            cur = (cur[0], y)
            poly.append(cur)
            last_cmd = "V"
        elif kind in ("C", "S"):
            if kind == "C":
                x1, y1, x2, y2, x, y = (read() for _ in range(6))
                if rel:
                    x1 += cur[0]; y1 += cur[1]
                    x2 += cur[0]; y2 += cur[1]
                    x += cur[0]; y += cur[1]
            else:
                x2, y2, x, y = (read() for _ in range(4))
                if rel:
                    x2 += cur[0]; y2 += cur[1]
                    x += cur[0]; y += cur[1]
                x1, y1 = ((2 * cur[0] - ctrl[0], 2 * cur[1] - ctrl[1])
                          if ctrl and last_cmd in ("C", "S") else cur)
            p0 = cur
            for step in range(1, 11):
                t = step / 10.0
                mt = 1.0 - t
                poly.append((
                    mt ** 3 * p0[0] + 3 * mt * mt * t * x1
                    + 3 * mt * t * t * x2 + t ** 3 * x,
                    mt ** 3 * p0[1] + 3 * mt * mt * t * y1
                    + 3 * mt * t * t * y2 + t ** 3 * y))
            cur = (x, y)
            ctrl = (x2, y2)
            last_cmd = kind
        elif kind in ("Q", "T"):
            if kind == "Q":
                x1, y1, x, y = (read() for _ in range(4))
                if rel:
                    x1 += cur[0]; y1 += cur[1]
                    x += cur[0]; y += cur[1]
            else:
                x, y = read(), read()
                if rel:
                    x += cur[0]; y += cur[1]
                x1, y1 = ((2 * cur[0] - ctrl[0], 2 * cur[1] - ctrl[1])
                          if ctrl and last_cmd in ("Q", "T") else cur)
            p0 = cur
            for step in range(1, 11):
                t = step / 10.0
                mt = 1.0 - t
                poly.append((mt * mt * p0[0] + 2 * mt * t * x1 + t * t * x,
                             mt * mt * p0[1] + 2 * mt * t * y1 + t * t * y))
            cur = (x, y)
            ctrl = (x1, y1)
            last_cmd = kind
        elif kind == "A":
            rx, ry, phi, large, sweep, x, y = (read() for _ in range(7))
            if rel:
                x += cur[0]
                y += cur[1]
            poly.extend(_arc_points(cur, rx, ry, phi, large, sweep, (x, y)))
            cur = (x, y)
            last_cmd = "A"
        else:
            break
    if poly:
        polys.append(poly)
    return polys


def _rasterize_svg(text, size=128):
    if Image is None or ImageChops is None or ImageDraw is None:
        return None
    view = re.search(r'viewBox="([^"]+)"', text or "", re.I)
    try:
        if view:
            minx, miny, vw, vh = (float(v) for v in
                                  view.group(1).replace(",", " ").split())
        else:
            minx = miny = 0.0
            vw = float(re.search(r'width="([\d.]+)', text, re.I).group(1))
            vh = float(re.search(r'height="([\d.]+)', text, re.I).group(1))
    except Exception:
        return None
    polys = []
    for attrs in re.findall(r"<path\b([^>]*)>", text or "", re.I | re.S):
        if re.search(r'fill\s*=\s*"(?:none|transparent)"', attrs, re.I):
            continue
        match = re.search(r'\bd\s*=\s*"([^"]+)"', attrs, re.I | re.S)
        if match:
            polys.extend(_svg_subpaths(match.group(1)))
    if not polys or vw <= 0 or vh <= 0:
        return None
    ss = 3
    canvas = size * ss
    scale = canvas * 0.86 / max(vw, vh)
    off_x = (canvas - vw * scale) / 2.0 - minx * scale
    off_y = (canvas - vh * scale) / 2.0 - miny * scale
    acc = Image.new("1", (canvas, canvas), 0)
    for poly in polys:
        if len(poly) < 3:
            continue
        pts = [((x * scale + off_x), (y * scale + off_y)) for x, y in poly]
        layer = Image.new("1", (canvas, canvas), 0)
        ImageDraw.Draw(layer).polygon(pts, fill=1)
        acc = ImageChops.logical_xor(acc, layer)
    try:
        alpha = acc.convert("L").resize((size, size), Image.LANCZOS)
    except Exception:
        alpha = acc.convert("L").resize((size, size))
    white = Image.new("L", (size, size), 255)
    return Image.merge("RGBA", (white, white, white, alpha))


def _fallback_emblem(city, size=128):
    """Белый монохромный щит-заглушка (без цветов) для отсутствующей эмблемы."""
    if Image is None or ImageDraw is None:
        return None
    scale = 2
    w = size * scale
    img = Image.new("RGBA", (w, w), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    stroke = max(2, w // 32)
    shield = [(w * 0.50, w * 0.06), (w * 0.88, w * 0.19),
              (w * 0.86, w * 0.56), (w * 0.50, w * 0.94),
              (w * 0.14, w * 0.56), (w * 0.12, w * 0.19)]
    draw.line(shield + [shield[0]], fill="#FFFFFF", width=stroke,
              joint="curve")
    words = [p for p in str(city or "?").strip().split() if p]
    if len(words) >= 2:
        initials = "".join(word[0] for word in words[:2]).upper()
    else:
        initials = (words[0][:2] if words else "?").upper()
    font = None
    for name in ("segoeuib.ttf", "arialbd.ttf"):
        try:
            font = ImageFont.truetype(name, int(w * 0.29))
            break
        except Exception:
            continue
    if font is None:
        font = ImageFont.load_default()
    try:
        draw.text((w * 0.50, w * 0.47), initials, fill="#FFFFFF",
                  font=font, anchor="mm")
    except Exception:
        draw.text((w * 0.38, w * 0.36), initials, fill="#FFFFFF", font=font)
    return img.resize((size, size), Image.LANCZOS)


def _mono_silhouette(img):
    """Растр -> белый монохромный силуэт по альфа-каналу (как SVG-эмблемы)."""
    if img is None or Image is None:
        return None
    if img.mode != "RGBA":
        img = img.convert("RGBA")
    alpha = img.split()[-1]
    white = Image.new("L", img.size, 255)
    return Image.merge("RGBA", (white, white, white, alpha))


def _fit_emblem(img, size):
    if img is None:
        return None
    if img.mode != "RGBA":
        img = img.convert("RGBA")
    side = max(img.size)
    if img.size != (side, side):
        canvas = Image.new("RGBA", (side, side), (0, 0, 0, 0))
        canvas.paste(img, ((side - img.size[0]) // 2,
                           (side - img.size[1]) // 2), img)
        img = canvas
    if img.size != (size, size):
        try:
            img = img.resize((size, size), Image.LANCZOS)
        except Exception:
            img = img.resize((size, size))
    return img


class ServerEmblemCache:
    """Эмблемы серверов Majestic RP: сеть -> cache/servers, иначе герб-бейдж."""

    def __init__(self, cache_dir, seed_path=None):
        self.dir = Path(cache_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        old_memphis = self.dir / "memphis.png"
        if old_memphis.is_file():
            try:
                old_memphis.unlink()
            except OSError:
                pass
        self._lock = threading.Lock()
        self._mem = {}
        self._failed = set()
        if seed_path:
            self._import_seed(seed_path)

    def _import_seed(self, seed_path):
        """Разложить стартовые SVG-эмблемы из архива в cache/servers."""
        try:
            path = Path(seed_path)
            if not path.is_file():
                return
            opener = gzip.open if path.suffix == ".gz" else open
            with opener(path, "rt", encoding="utf-8") as fh:
                payload = json.load(fh)
        except Exception:
            return
        emblems = payload.get("emblems") if isinstance(payload, dict) else None
        if not isinstance(emblems, dict):
            return
        for code, svg in emblems.items():
            if not isinstance(svg, str) or "<svg" not in svg.lower():
                continue
            code = str(code).strip().lower()
            if not code or self._png(code).is_file() or self._svg(code).is_file():
                continue
            try:
                self._svg(code).write_text(svg, encoding="utf-8")
            except OSError:
                pass

    def _png(self, code):
        return self.dir / f"{code}.png"

    def _svg(self, code):
        return self.dir / f"{code}.svg"

    def _download(self, code):
        headers = {"User-Agent": UA, "Accept": "image/*,*/*;q=0.8"}
        for template in SERVER_EMBLEM_URLS:
            url = template.format(code=code)
            try:
                response = _http_get(url, timeout=(4, 8), headers=headers)
                try:
                    if response.status_code != 200:
                        continue
                    data = response.content
                finally:
                    response.close()
                if not data or len(data) > MAX_BYTES:
                    continue
                head = data[:500].decode("utf-8", "ignore")
                if "<svg" in head.lower():
                    return "svg", data.decode("utf-8", "replace")
                if Image is not None:
                    import io
                    image = Image.open(io.BytesIO(data))
                    image.load()
                    return "image", image.convert("RGBA")
            except Exception:
                continue
        return None, None

    def _base_image(self, code, city):
        png = self._png(code)
        if png.is_file() and Image is not None:
            try:
                with Image.open(png) as image:
                    image.load()
                    return _mono_silhouette(image)
            except Exception:
                try:
                    png.unlink()
                except OSError:
                    pass
        svg_path = self._svg(code)
        svg_text = ""
        if svg_path.is_file():
            try:
                svg_text = svg_path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                svg_text = ""
        if svg_text:
            image = _rasterize_svg(svg_text)
            if image is not None:
                try:
                    image.save(png, format="PNG")
                except Exception:
                    pass
                return image
        if code in self._failed:
            return _fallback_emblem(city)
        kind, payload = self._download(code)
        if kind == "svg" and payload:
            try:
                svg_path.write_text(payload, encoding="utf-8")
            except OSError:
                pass
            image = _rasterize_svg(payload)
            if image is not None:
                try:
                    image.save(png, format="PNG")
                except Exception:
                    pass
                return image
        elif kind == "image" and payload is not None:
            image = _fit_emblem(_mono_silhouette(payload), 128)
            try:
                image.save(png, format="PNG")
            except Exception:
                pass
            return image
        self._failed.add(code)
        return _fallback_emblem(city)

    def load(self, code, city, size=32):
        if Image is None:
            return None
        code = str(code or "ru1").strip().lower()
        size = max(12, int(size))
        key = (code, size)
        with self._lock:
            cached = self._mem.get(key)
            if cached is not None:
                return cached
        raw = self._base_image(code, city)
        if raw is None:
            return None
        image = _fit_emblem(raw, size)
        with self._lock:
            self._mem[key] = image
        return image

    def peek(self, code, size=32):
        """Эмблема из памяти/готового PNG в cache/servers без сетевых запросов."""
        if Image is None:
            return None
        code = str(code or "ru1").strip().lower()
        size = max(12, int(size))
        key = (code, size)
        with self._lock:
            cached = self._mem.get(key)
            if cached is not None:
                return cached
        png = self._png(code)
        if not png.is_file():
            return None
        try:
            with Image.open(png) as image:
                image.load()
                raw = _mono_silhouette(image)
        except Exception:
            return None
        image = _fit_emblem(raw, size)
        with self._lock:
            self._mem[key] = image
        return image

    def fallback(self, city, size=32):
        if Image is None:
            return None
        return _fallback_emblem(city, max(12, int(size)))
