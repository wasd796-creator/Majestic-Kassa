"""Пресеты оформления PySide6: majestic (по умолчанию), dark, light.

Палитра и формулы смешивания цветов один-в-один повторяют majestic_kassa.theme_palette.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

PRESETS = {
    "majestic": {"label": "По умолчанию", "hint": "Малиново-чёрная тема Majestic",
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
THEME_LABELS = tuple((key, PRESETS[key]["label"]) for key in PRESETS)

# Базовые цвета — показываются сразу в разделе «Оформление».
CUSTOM_BASE = (
    ("bg", "Фон окна"),
    ("card", "Карточки"),
    ("card2", "Поля и кнопки"),
    ("accent", "Акцент"),
    ("text", "Основной текст"),
    ("muted", "Второстепенный текст"),
    ("line", "Рамки и разделители"),
)
# Остальные токены — в окне «Расширенная настройка цвета».
CUSTOM_EXTRA = (
    ("hover", "Наведение"),
    ("press", "Нажатие"),
    ("nav_active", "Активный пункт меню"),
    ("nav_active_fg", "Текст активного пункта"),
    ("accent_hover", "Акцент при наведении"),
    ("accent_soft", "Мягкая плашка акцента"),
    ("on_accent", "Текст на акценте"),
    ("select", "Выделение в таблицах"),
    ("on_select", "Текст выделения"),
    ("head", "Шапка таблиц"),
    ("row_alt", "Чётные строки таблиц"),
    ("dialog", "Фон диалогов"),
    ("scroll", "Ползунок прокрутки"),
    ("green", "Доход (зелёный)"),
    ("red", "Расход (красный)"),
    ("amber", "Предупреждение (янтарный)"),
    ("danger_fg", "Текст опасных кнопок"),
)
CUSTOM_FIELDS = CUSTOM_BASE + CUSTOM_EXTRA
_CUSTOM_KEYS = frozenset(key for key, _ in CUSTOM_FIELDS)
_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
_custom_colors = {}


def parse_custom_colors(raw):
    """Строка JSON из настройки ui_custom_colors -> {токен: #RRGGBB}."""
    if isinstance(raw, dict):
        data = raw
    else:
        try:
            data = json.loads(raw or "{}")
        except (ValueError, TypeError):
            return {}
    if not isinstance(data, dict):
        return {}
    return {k: v.upper() for k, v in data.items()
            if k in _CUSTOM_KEYS and isinstance(v, str) and _HEX.match(v)}


def set_custom_colors(colors):
    """Задаёт глобальные пользовательские цвета; читается всеми вызовами palette()."""
    _custom_colors.clear()
    _custom_colors.update(parse_custom_colors(colors or {}))


def get_custom_colors():
    return dict(_custom_colors)


def normalize_key(theme_key):
    key = str(theme_key or "").strip()
    key = THEME_ALIASES.get(key, key)
    return key if key in PRESETS else DEFAULT_THEME_KEY


def _rgb(color):
    text = str(color or "#000000").lstrip("#")
    return tuple(int(text[i:i + 2], 16) for i in (0, 2, 4))


def _mix(c1, c2, t):
    a, b = _rgb(c1), _rgb(c2)
    return "#%02X%02X%02X" % tuple(
        int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def _lum(color):
    r, g, b = _rgb(color)
    return (0.299 * r + 0.587 * g + 0.114 * b) / 255.0


def palette(theme_key="majestic", overrides=None):
    """4 базовых цвета -> полный набор токенов, как в majestic_kassa.theme_palette.

    overrides: None — взять глобальные пользовательские цвета, {} — чистый пресет.
    """
    key = normalize_key(theme_key)
    ov = _custom_colors if overrides is None else parse_custom_colors(overrides)
    t = PRESETS[key]
    bg = ov.get("bg", t["bg"])
    card = ov.get("card", t["card"])
    accent = ov.get("accent", t["accent"])
    text = ov.get("text", t["text"])
    light = _lum(bg) > 0.5
    line = ov.get("line", t["line"] or _mix(card, accent, 0.10))
    card2 = _mix(card, text, 0.07)
    hover = _mix(card2, text, 0.08)
    press = _mix(card2, text, 0.15)
    accent_hover = (_mix(accent, bg, 0.16)
                    if "accent" in ov else (t.get("hover") or _mix(accent, bg, 0.16)))
    accent_press = ("#9F1239" if key == "majestic" and "accent" not in ov
                    else _mix(accent_hover, bg, 0.14))
    select = _mix(accent, card, 0.70)
    pal = {
        "bg": bg, "card": card, "card2": card2, "line": line, "text": text,
        "muted": "#4B5563" if light else "#9CA3AF",
        "dim": "#4B5563" if light else "#9CA3AF",
        "accent": accent, "accent_hover": accent_hover,
        "accent_press": accent_press,
        "on_accent": "#09090B" if _lum(accent) > 0.55 else "#FFFFFF",
        "hover": hover, "press": press,
        "dialog": card if light else _mix(card, text, 0.05),
        "head": _mix(card, bg, 0.45),
        "row_alt": _mix(card, text, 0.03),
        "ghost": _mix(card, text, 0.03),
        "select": select,
        "on_select": "#09090B" if _lum(select) > 0.55 else "#FFFFFF",
        "accent_soft": _mix(accent, card, 0.80),
        "scroll": _mix(card2, text, 0.12),
        "scroll_hover": _mix(card2, text, 0.22),
        "danger_bg": _mix(card, "#EF4444", 0.14 if light else 0.24),
        "danger_bg_hover": _mix(card, "#EF4444", 0.22 if light else 0.34),
        "danger_fg": "#B91C1C" if light else "#FCA5A5",
        "green": "#059669" if light else "#10B981",
        "red": "#DC2626" if light else "#EF4444",
        "amber": "#D97706" if light else "#F59E0B",
        "nav_active": "#27272E" if not light else _mix(card, text, 0.10),
        "nav_active_fg": "#FFFFFF" if not light else text,
        "pill_on_bg": "#DCFCE7" if light else "#132620",
        "pill_on_fg": "#047857" if light else "#10B981",
        "pill_off_bg": "#FEE2E2" if light else "#261419",
        "pill_off_fg": "#B91C1C" if light else "#EF4444",
        "winter_bg": "#EFF6FF" if light else "#131A24",
        "winter_fg": "#0284C7" if light else "#5AC8FA",
        "winter_line": "#BFDBFE" if light else "#1F2A3A",
        "preset": key,
    }
    pal.update(ov)
    return pal


_TOKEN = re.compile(r"@([a-z0-9_]+)")


def stylesheet(theme_key="majestic"):
    path = Path(__file__).resolve().parents[1] / "ui" / "theme.qss"
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return ""
    tokens = palette(theme_key)
    ui = path.parent.as_posix()
    light = _lum(tokens["bg"]) > 0.5
    tokens["check_img"] = f"{ui}/{'check_light' if _lum(tokens['on_accent']) > 0.5 else 'check_dark'}.svg"
    tokens["arrow_down"] = f"{ui}/{'chevron_down_light' if light else 'chevron_down_dark'}.svg"
    tokens["arrow_up"] = f"{ui}/{'chevron_up_light' if light else 'chevron_up_dark'}.svg"
    return _TOKEN.sub(
        lambda m: tokens.get(m.group(1), m.group(0)), text)


def apply_theme(app, theme_key="majestic"):
    key = normalize_key(theme_key)
    qss = stylesheet(key)
    if qss:
        app.setStyleSheet(qss)
    return key
