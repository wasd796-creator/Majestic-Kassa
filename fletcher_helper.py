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


def build_fletcher(main, page, mk):
    tk, ttk = mk.tk, mk.ttk
    F, card = mk.F, mk.card
    C_CARD, C_BG, C_ACCENT = mk.C_CARD, mk.C_BG, mk.C_ACCENT
    C_CARD2 = getattr(mk, "C_CARD2", C_CARD)
    C_TEXT, C_MUTED, C_DIM = mk.C_TEXT, mk.C_MUTED, mk.C_DIM
    C_GREEN, C_RED, C_AMBER = mk.C_GREEN, mk.C_RED, mk.C_AMBER
    C_ON_ACCENT = mk.C_ON_ACCENT
    C_ROW_ALT = getattr(mk, "C_ROW_ALT", C_CARD2)
    C_HOVER = getattr(mk, "C_HOVER", C_CARD2)
    C_LINE = getattr(mk, "C_LINE", C_CARD2)
    root = main.app.root
    base = getattr(mk, "BASE", os.getcwd())

    data = load_seed()
    cache = load_cache(base)

    try:
        style = ttk.Style()
        style.configure("Fletcher.Treeview", background=C_CARD,
                        fieldbackground=C_CARD, foreground=C_TEXT,
                        rowheight=28, borderwidth=0, font=(F, 9))
        style.configure("Fletcher.Treeview.Heading", background=C_CARD2,
                        foreground=C_MUTED, font=(F, 9, "bold"))
        style.map("Fletcher.Treeview",
                  background=[("selected", C_ACCENT)],
                  foreground=[("selected", C_ON_ACCENT)])
    except Exception:
        pass

    def current_server():
        try:
            code = mk.config_get("default_server_id", "RU1") or "RU1"
        except Exception:
            code = "RU1"
        if code not in getattr(mk, "MARKET_SERVER_LABEL", {}):
            code = "RU1"
        city = getattr(mk, "MARKET_SERVER_LABEL", {}).get(code, code)
        return code, city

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

    def pill(parent, text, fg, bg=C_CARD2):
        return tk.Label(parent, text=text, bg=bg, fg=fg,
                        font=(F, 9, "bold"), padx=10, pady=4)

    scroll = mk.ScrollFrame(page)
    scroll.pack(fill="both", expand=True, padx=(24, 10), pady=(6, 0))
    box = tk.Frame(scroll.inner, bg=C_BG)
    box.pack(fill="both", expand=True, pady=(12, 24))

    # --- компактная строка сервера/профиля (без дублирующего баннера) ----
    pills = tk.Frame(box, bg=C_BG)
    pills.pack(fill="x", pady=(0, 8))
    server_pill = pill(pills, "", C_ACCENT)
    server_pill.pack(side="left", padx=(0, 6))
    profile_pill = pill(pills, "", C_TEXT)
    profile_pill.pack(side="left", padx=(0, 6))
    offline_pill = pill(pills, "● локальный кэш", C_GREEN)
    offline_pill.pack(side="left")

    # --- KPI-карточки ----------------------------------------------------
    stats_row = tk.Frame(box, bg=C_BG)
    stats_row.pack(fill="x", pady=(0, 10))
    for col in range(4):
        stats_row.columnconfigure(col, weight=1, uniform="fletcher_stat")
    stat_labels = {}
    for col, (key, caption) in enumerate((
        ("total", "ЗАПИСЕЙ В ТАБЛИЦЕ"),
        ("shown", "ПОСЛЕ ФИЛЬТРА"),
        ("edited", "ИЗМЕНЕНО ВРУЧНУЮ"),
        ("source", "ИСТОЧНИК ДАННЫХ"),
    )):
        stat_card, si = card(stats_row, 12, radius=12)
        stat_card.grid(row=0, column=col, sticky="nsew",
                       padx=(0 if col == 0 else 5, 0 if col == 3 else 5))
        label(si, caption, C_DIM, True, 8).pack(anchor="w")
        value_lbl = label(si, "0", C_TEXT, True, 16)
        value_lbl.pack(anchor="w", pady=(3, 0))
        stat_labels[key] = value_lbl
    stat_labels["source"].config(text="fletcher-wiki.ru", fg=C_ACCENT)

    # --- основная карточка ----------------------------------------------
    main_card, mi = card(box, 16)
    main_card.pack(fill="both", expand=True)

    toolbar = tk.Frame(mi, bg=C_CARD)
    toolbar.pack(fill="x")
    tab_var = tk.StringVar(value="minmax")

    search_box = tk.Frame(toolbar, bg=C_CARD)
    search_box.pack(side="right")
    label(search_box, "Поиск", C_MUTED, size=11).pack(side="left")
    search_var = tk.StringVar()
    search_entry = ttk.Entry(search_box, textvariable=search_var, width=28)
    search_entry.pack(side="left", padx=(8, 0))
    mk.RButton(search_box, text="✕", style="Ghost.TButton", small=True,
               command=lambda: search_var.set("")).pack(side="left",
                                                         padx=(4, 0))

    filter_row = tk.Frame(mi, bg=C_CARD)
    filter_row.pack(fill="x", pady=(10, 0))
    filter_frame = tk.Frame(filter_row, bg=C_CARD)
    filter_frame.pack(side="left")
    reset_btn = mk.RButton(filter_row, text="↺ Сбросить по умолчанию",
                           style="Ghost.TButton", small=True,
                           command=lambda: reset_default())
    reset_btn.pack(side="right")
    dir_var = tk.StringVar(value="all")
    rarity_var = tk.StringVar(value="all")

    table_head = tk.Frame(mi, bg=C_CARD)
    table_head.pack(fill="x", pady=(12, 6))
    note_lbl = label(table_head, "", C_DIM, size=10)
    note_lbl.pack(side="left")
    count_lbl = label(table_head, "", C_MUTED, size=10)
    count_lbl.pack(side="right")

    tree_wrap = tk.Frame(mi, bg=C_CARD)
    tree_wrap.pack(fill="both", expand=True)
    tree = ttk.Treeview(tree_wrap, show="headings", height=15,
                        selectmode="browse", style="Fletcher.Treeview")
    vsb = ttk.Scrollbar(tree_wrap, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=vsb.set)
    tree.pack(side="left", fill="both", expand=True)
    vsb.pack(side="right", fill="y")
    tree.tag_configure("even", background=C_ROW_ALT)
    tree.tag_configure("odd", background=C_CARD)
    tree.tag_configure("hover", background=C_HOVER)
    for rarity, color in RARITY_COLORS.items():
        tree.tag_configure(f"rar_{rarity}", foreground=color)
    skills_wrap = tk.Frame(tree_wrap, bg=C_CARD)
    skill_cards = []

    # --- карточка выбранного предмета -----------------------------------
    detail_frame = tk.Frame(mi, bg=C_CARD2)
    detail_frame.pack(fill="x", pady=(10, 0))
    detail = tk.Frame(detail_frame, bg=C_CARD2)
    detail.pack(fill="x", padx=16, pady=12)
    detail_top = tk.Frame(detail, bg=C_CARD2)
    detail_top.pack(fill="x")
    detail_titles = tk.Frame(detail_top, bg=C_CARD2)
    detail_titles.pack(side="left", fill="x", expand=True)
    detail_title = label(detail_titles, "Выберите строку", C_TEXT, True, 14,
                         bg=C_CARD2)
    detail_title.pack(anchor="w")
    detail_sub = label(detail_titles, "Кликните по строке таблицы — здесь "
                       "появится карточка предмета.", C_DIM, size=10,
                       bg=C_CARD2)
    detail_sub.pack(anchor="w", pady=(2, 0))
    detail_actions = tk.Frame(detail_top, bg=C_CARD2)
    detail_actions.pack(side="right", anchor="ne")
    copy_btn = mk.RButton(detail_actions, text="⧉ Копировать",
                          style="Ghost.TButton", small=True,
                          command=lambda: copy_selected())
    edit_btn = mk.RButton(detail_actions, text="✎ Изменить цены",
                          style="Accent.TButton", small=True,
                          command=lambda: edit_selected())
    row_reset_btn = mk.RButton(detail_actions, text="↺ Значение сайта",
                               style="Ghost.TButton", small=True,
                               command=lambda: reset_selected())
    detail_stats = tk.Frame(detail, bg=C_CARD2)
    detail_stats.pack(fill="x", pady=(10, 0))
    detail_desc = label(detail, "", C_MUTED, size=10, bg=C_CARD2, wrap=860)
    detail_desc.pack(anchor="w", pady=(8, 0))

    current_rows = []
    hover_iid = [None]
    sort_state = {}

    def sort_key(dataset, col):
        def key(item):
            row = item[1]
            if col == "name":
                return str(row.get("name") or "").lower()
            if dataset == "robbery" and col == "rarity":
                return RARITY_ORDER.get(row.get("rarity") or "", -1)
            if dataset == "minmax" and col == "dir":
                return 0 if row.get("dir") == "buy" else 1
            if dataset == "weapons" and col in ("code", "ammo"):
                return str(row.get(col) or "").lower()
            number = _sort_num(row.get(col))
            return -1e300 if number is None else number
        return key

    def toggle_sort(cid):
        dataset = tab_var.get()
        row, _kind = selected_row()
        keep = str(row.get("name")) if row else None
        prev = sort_state.get(dataset)
        desc = bool(prev and prev[0] == cid and not prev[1])
        sort_state[dataset] = (cid, desc)
        render(keep_name=keep)

    def dataset_rows(dataset):
        """Строки выбранной таблицы с применёнными правками сервера."""
        code, _city = current_server()
        profile = current_profile()
        overrides = _bucket(cache, profile, code, dataset)
        out = []
        for item in data.get(dataset) or []:
            if (dataset == "skills"
                    and item.get("code") not in CHARACTER_SKILL_CODES):
                continue
            row = dict(item)
            row.update(overrides.get(item.get("name"), {}) or {})
            out.append(row)
        return out

    def matches(query, *values):
        if not query:
            return True
        q = query.lower().replace("ё", "е")
        return any(q in str(v or "").lower().replace("ё", "е")
                   for v in values)

    def rebuild_filters(dataset):
        for child in filter_frame.winfo_children():
            child.destroy()
        if dataset == "minmax":
            label(filter_frame, "Бот", C_MUTED, size=11).pack(side="left")
            mk.Segmented(
                filter_frame,
                [("all", "Все"), ("buy", "▲ Бот покупает"),
                 ("sell", "▼ Бот продаёт")],
                dir_var, command=lambda *_a: render(), bg=C_CARD
            ).pack(side="left", padx=(8, 0))
        elif dataset == "robbery":
            rarities = []
            for item in data.get("robbery") or []:
                rarity = item.get("rarity") or ""
                if rarity and rarity not in rarities:
                    rarities.append(rarity)
            options = [("all", "Все")] + [(r, r) for r in rarities]
            if rarity_var.get() not in {v for v, _l in options}:
                rarity_var.set("all")
            label(filter_frame, "Редкость", C_MUTED, size=11).pack(
                side="left")
            mk.Segmented(filter_frame, options, rarity_var,
                         command=lambda *_a: render(),
                         bg=C_CARD).pack(side="left", padx=(8, 0))

    def selected_row():
        selection = tree.selection()
        if not selection:
            return None, None
        try:
            row, kind, _base = current_rows[int(selection[0])]
        except (ValueError, IndexError):
            return None, None
        return row, kind

    def fill_stats(pairs):
        for child in detail_stats.winfo_children():
            child.destroy()
        for caption, value, color in pairs:
            block = tk.Frame(detail_stats, bg=C_CARD2)
            block.pack(side="left", padx=(0, 26))
            label(block, caption.upper(), C_DIM, True, 8,
                  bg=C_CARD2).pack(anchor="w")
            label(block, str(value), color or C_TEXT, True, 13,
                  bg=C_CARD2).pack(anchor="w", pady=(1, 0))

    def update_detail(_event=None):
        row, kind = selected_row()
        for btn in (copy_btn, edit_btn, row_reset_btn):
            if btn.winfo_manager():
                btn.pack_forget()
        if row is None:
            detail_title.config(text="Выберите строку")
            detail_sub.config(text="Кликните по строке таблицы — здесь "
                                   "появится карточка предмета.")
            detail_desc.config(text="")
            fill_stats([])
            return
        detail_title.config(text=str(row.get("name") or "Предмет"))
        copy_btn.pack(side="left")
        if kind in EDITABLE:
            edit_btn.pack(side="left", padx=(6, 0))
            row_reset_btn.pack(side="left", padx=(6, 0))
        if kind == "minmax":
            buy = row.get("dir") == "buy"
            detail_sub.config(
                text="Бот покупает у Вас" if buy else "Бот продаёт Вам",
                fg=C_GREEN if buy else C_AMBER)
            fill_stats([
                ("Мин · стандарт", _fmt_money(row.get("min")), C_TEXT),
                ("Макс · стандарт", _fmt_money(row.get("max")), C_TEXT),
                ("Мин · Premium", _fmt_money(row.get("pmin")), C_ACCENT),
                ("Макс · Premium", _fmt_money(row.get("pmax")), C_ACCENT),
            ])
            detail_desc.config(text=row.get("desc") or
                               "Описание предмета отсутствует.")
        elif kind == "robbery":
            rarity = row.get("rarity") or "—"
            detail_sub.config(text=f"Редкость: {rarity}", fg=C_DIM)
            weight = _weight_kg(row.get("weight"))
            weight_text = (f"{_fmt_weight(row.get('weight'))} кг"
                           if row.get("weight") is not None else "—")
            per_kg = "—"
            try:
                if weight:
                    per_kg = _fmt_money(float(row.get("std")) / weight)
            except (TypeError, ValueError, ZeroDivisionError):
                pass
            fill_stats([
                ("Стандарт", _fmt_money(row.get("std")), C_TEXT),
                ("Premium", _fmt_money(row.get("prem")), C_ACCENT),
                ("Вес", weight_text, C_TEXT),
                ("Цена за 1 кг", per_kg, C_GREEN),
            ])
            detail_desc.config(
                text="Добыча с ограбления домов и квартир. Цены указаны "
                     "за одну штуку.")
        elif kind == "weapons":
            detail_sub.config(text=str(row.get("code") or "—"), fg=C_DIM)
            fill_stats([
                ("ID", row.get("id") or "—", C_TEXT),
                ("Голова", row.get("head") or "—", C_TEXT),
                ("Тело", row.get("body") or "—", C_TEXT),
                ("Патроны", row.get("ammo") or "—", C_ACCENT),
                ("Вес", row.get("weight") or "—", C_TEXT),
                ("Клетки", row.get("size") or "—", C_TEXT),
            ])
            detail_desc.config(text="Справочник оружия Majestic RP: урон, "
                                   "боеприпасы и размер в инвентаре.")
        else:
            detail_sub.config(text=str(row.get("code") or "—"), fg=C_DIM)
            fill_stats([
                ("Максимум", row.get("max") or "—", C_ACCENT),
                ("Прокачка", row.get("method") or "—", C_TEXT),
            ])
            detail_desc.config(text=row.get("desc") or "—")

    def copy_selected():
        row, kind = selected_row()
        if row is None:
            toast("Выберите строку в таблице", C_AMBER)
            return
        name = str(row.get("name") or "")
        if kind == "minmax":
            text = (f"{name} — бот "
                    f"{'покупает' if row.get('dir') == 'buy' else 'продаёт'}: "
                    f"мин {_fmt_money(row.get('min'))}, "
                    f"макс {_fmt_money(row.get('max'))} "
                    f"(Premium: {_fmt_money(row.get('pmin'))} – "
                    f"{_fmt_money(row.get('pmax'))})")
        elif kind == "robbery":
            text = (f"{name} ({row.get('rarity') or '—'}, "
                    f"{_fmt_weight(row.get('weight'))} кг) — стандарт "
                    f"{_fmt_money(row.get('std'))}, Premium "
                    f"{_fmt_money(row.get('prem'))}")
        elif kind == "weapons":
            text = (f"{name} ({row.get('code') or '—'}, "
                    f"{row.get('id') or '—'}): голова "
                    f"{row.get('head') or '—'}, тело {row.get('body') or '—'}, "
                    f"патроны {row.get('ammo') or '—'}")
        else:
            text = (f"{name} ({row.get('code') or '—'}): максимум "
                    f"{row.get('max') or '—'}. {row.get('desc') or ''}")
        try:
            root.clipboard_clear()
            root.clipboard_append(text)
            root.update_idletasks()
            toast("Строка скопирована в буфер обмена")
        except Exception:
            toast("Не удалось скопировать", C_RED)

    def edit_selected(focus_field=None):
        dataset = tab_var.get()
        if dataset not in EDITABLE:
            toast("В этом справочнике нет цен для редактирования", C_AMBER)
            return
        row, _kind = selected_row()
        if row is None:
            toast("Выберите строку в таблице", C_AMBER)
            return
        code, city = current_server()
        fields = EDITABLE[dataset]
        titles = {"min": "Мин (стандарт)", "max": "Макс (стандарт)",
                  "pmin": "Мин (Premium)", "pmax": "Макс (Premium)",
                  "std": "Стандарт", "prem": "Premium"}
        d, body = mk.make_modal_window(
            root, "Изменить цены", lambda: mk.close_modal(d, root),
            topmost=True)
        d.resizable(False, False)
        outer, frm = card(body, 20)
        outer.pack(fill="both", expand=True)
        label(frm, str(row.get("name") or "Предмет"), C_TEXT, True,
              13, bg=C_CARD).pack(anchor="w")
        label(frm, f"Сервер: {city} ({code})  ·  Профиль: "
                   f"{current_profile()}", C_DIM, size=10,
              bg=C_CARD).pack(anchor="w", pady=(2, 10))
        vars_map = {}
        entries_map = {}
        for field in fields:
            line = tk.Frame(frm, bg=C_CARD)
            line.pack(fill="x", pady=4)
            tk.Label(line, text=titles.get(field, field), bg=C_CARD,
                     fg=C_MUTED, font=(F, 11), width=18, anchor="w").pack(
                side="left")
            var = tk.StringVar(value=str(row.get(field, 0)).replace(
                ".", ","))
            entry = ttk.Entry(line, textvariable=var, width=16)
            entry.pack(side="left")
            vars_map[field] = var
            entries_map[field] = entry
        if dataset == "minmax":
            label(frm, "Мин/Макс Premium пересчитываются автоматически × 1.25.",
                  C_DIM, size=10, bg=C_CARD).pack(anchor="w", pady=(6, 0))

        def save():
            values = {}
            for field in fields:
                number = _num(vars_map[field].get())
                if number is None or number < 0:
                    mk.messagebox.showinfo(
                        getattr(mk, "APP", "Majestic Helper"),
                        "Введите неотрицательное число.", parent=d)
                    return
                values[field] = number
            if dataset == "minmax":
                values["pmin"] = round(values["min"] * 1.25, 2)
                values["pmax"] = round(values["max"] * 1.25, 2)
            bucket = _bucket(cache, current_profile(), code, dataset,
                             create=True)
            bucket[str(row.get("name"))] = values
            if not save_cache(base, cache):
                toast("Не удалось сохранить файл кэша", C_RED)
            mk.close_modal(d, root)
            toast("Цены сохранены для выбранного сервера")
            render(keep_name=str(row.get("name")))

        def reset_row():
            bucket = _bucket(cache, current_profile(), code, dataset)
            if str(row.get("name")) in bucket:
                bucket.pop(str(row.get("name")), None)
                save_cache(base, cache)
            mk.close_modal(d, root)
            toast("Строка сброшена к данным сайта")
            render(keep_name=str(row.get("name")))

        btns = tk.Frame(frm, bg=C_CARD)
        btns.pack(fill="x", pady=(14, 0))
        mk.RButton(btns, text="Сохранить", style="Accent.TButton",
                   command=save).pack(side="right")
        mk.RButton(btns, text="Отмена", command=lambda: mk.close_modal(
            d, root)).pack(side="right", padx=(0, 8))
        mk.RButton(btns, text="Значение сайта", style="Ghost.TButton",
                   command=reset_row).pack(side="left")
        d.bind("<Return>", lambda _e: save())
        mk.OpForm._center(d)
        mk.apply_dark_window_style(d, appwindow=False)
        try:
            d.transient(root)
        except Exception:
            pass
        d.grab_set()
        d.focus_force()
        if focus_field in entries_map:
            entries_map[focus_field].focus_set()
            entries_map[focus_field].select_range(0, "end")

    def reset_selected():
        row, _kind = selected_row()
        if row is None:
            toast("Выберите строку в таблице", C_AMBER)
            return
        dataset = tab_var.get()
        code, _city = current_server()
        bucket = _bucket(cache, current_profile(), code, dataset)
        name = str(row.get("name"))
        if name not in bucket:
            toast("Эта строка уже совпадает с данными сайта", C_AMBER)
            return
        bucket.pop(name, None)
        save_cache(base, cache)
        toast("Значение строки сброшено к данным сайта")
        render(keep_name=name)

    def reset_default():
        dataset = tab_var.get()
        code, city = current_server()
        profile = current_profile()
        bucket = _bucket(cache, profile, code, dataset)
        if not bucket:
            toast("Правок для этого сервера ещё нет", C_AMBER)
            return
        title = getattr(mk, "APP", "Majestic Helper")
        try:
            ok = mk.messagebox.askyesno(
                title, f"Сбросить все правки таблицы для сервера {city} "
                       f"({code}) и профиля {profile}?", parent=root)
        except Exception:
            ok = True
        if not ok:
            return
        bucket.clear()
        save_cache(base, cache)
        toast("Значения сброшены к данным сайта")
        render()

    def on_tree_wheel(event):
        try:
            steps = mk._wheel_steps(getattr(event, "delta", 0))
            if steps:
                tree.yview_scroll(-steps * 3, "units")
        except Exception:
            pass
        return "break"

    def on_tree_hover(event):
        try:
            iid = tree.identify_row(event.y)
        except tk.TclError:
            return
        old = hover_iid[0]
        if iid == old:
            return
        if old is not None and old.isdigit() and int(old) < len(current_rows):
            try:
                tree.item(old, tags=current_rows[int(old)][2])
            except tk.TclError:
                pass
        hover_iid[0] = iid or None
        if iid:
            try:
                tree.item(iid, tags=("hover",))
            except tk.TclError:
                pass

    def on_tree_leave(_event=None):
        old = hover_iid[0]
        hover_iid[0] = None
        if old is not None and old.isdigit() and int(old) < len(current_rows):
            try:
                tree.item(old, tags=current_rows[int(old)][2])
            except tk.TclError:
                pass

    def on_tree_double(event):
        iid = tree.identify_row(event.y)
        if not iid:
            return
        try:
            tree.selection_set(iid)
            tree.focus(iid)
        except tk.TclError:
            pass
        update_detail()
        focus_field = None
        if tab_var.get() == "minmax":
            col = tree.identify_column(event.x)
            if col == "#3":
                focus_field = "min"
            elif col == "#4":
                focus_field = "max"
        edit_selected(focus_field)

    def on_skills_wheel(event):
        try:
            steps = mk._wheel_steps(getattr(event, "delta", 0))
            if steps:
                scroll.canvas.yview_scroll(-steps * 3, "units")
        except Exception:
            pass
        return "break"

    def bind_skill_wheel(widget):
        widget.bind("<MouseWheel>", on_skills_wheel)
        for child in widget.winfo_children():
            bind_skill_wheel(child)

    def layout_skill_cards(*_args):
        if not skill_cards:
            return
        width = tree_wrap.winfo_width()
        if width <= 1:
            width = 1100
        cols = 3 if width >= 900 else 2
        wrap = max(200, (width - 24 * cols) // cols - 36)
        state = (cols, wrap)
        if getattr(layout_skill_cards, "state", None) == state:
            return
        layout_skill_cards.state = state
        for col in range(3):
            skills_wrap.columnconfigure(col, weight=0, uniform="")
        for col in range(cols):
            skills_wrap.columnconfigure(col, weight=1, uniform="skill")
        for index, (tile, wrap_labels) in enumerate(skill_cards):
            tile.grid(row=index // cols, column=index % cols,
                      sticky="nsew", padx=6, pady=6)
            for wrap_lbl in wrap_labels:
                wrap_lbl.config(wraplength=wrap)

    def render_skill_cards(rows):
        for child in skills_wrap.winfo_children():
            child.destroy()
        skill_cards.clear()
        layout_skill_cards.state = None
        if not rows:
            label(skills_wrap, "Ничего не найдено", C_MUTED,
                  size=11).pack(anchor="w", padx=6, pady=12)
            return
        for row in rows:
            tile, ti = card(skills_wrap, 14, radius=12)
            top = tk.Frame(ti, bg=C_CARD)
            top.pack(fill="x")
            label(top, str(row.get("name") or "Навык"), C_TEXT, True,
                  13).pack(side="left", anchor="w")
            label(top, f"до {row.get('max') or '—'}", C_ACCENT, True,
                  10).pack(side="right", anchor="e")
            label(ti, str(row.get("code") or "—"), C_DIM,
                  size=9).pack(anchor="w", pady=(2, 0))
            label(ti, "ЧТО ДАЁТ ПРОКАЧКА", C_DIM, True,
                  8).pack(anchor="w", pady=(8, 0))
            desc_lbl = label(ti, str(row.get("desc") or "—"), C_MUTED,
                             size=10, wrap=260)
            desc_lbl.pack(anchor="w", pady=(3, 0), fill="x")
            label(ti, "СПОСОБ ПРОКАЧКИ", C_DIM, True,
                  8).pack(anchor="w", pady=(8, 0))
            method_lbl = label(ti, str(row.get("method") or "—"), C_GREEN,
                               size=10, wrap=260)
            method_lbl.pack(anchor="w", pady=(3, 0), fill="x")
            skill_cards.append((tile, (desc_lbl, method_lbl)))
        layout_skill_cards()
        bind_skill_wheel(skills_wrap)

    tree_wrap.bind("<Configure>", lambda _e: (
        layout_skill_cards() if tab_var.get() == "skills" else None))

    tree.bind("<MouseWheel>", on_tree_wheel)
    tree.bind("<Double-1>", on_tree_double)
    tree.bind("<Return>", lambda _e: edit_selected())
    tree.bind("<Motion>", on_tree_hover)
    tree.bind("<Leave>", on_tree_leave)
    tree.bind("<<TreeviewSelect>>", update_detail)

    def render(keep_name=None):
        dataset = tab_var.get()
        code, city = current_server()
        profile = current_profile()
        server_pill.config(text=f"СЕРВЕР · {city} ({code})")
        profile_pill.config(text=f"ПРОФИЛЬ · {profile}")
        rebuild_filters(dataset)
        query = search_var.get().strip()
        rows = dataset_rows(dataset)
        tree.delete(*tree.get_children())
        current_rows.clear()
        hover_iid[0] = None
        skill_rows = []
        is_skills = dataset == "skills"

        if dataset == "minmax":
            columns = (
                ("name", "Предмет", 220, "w"),
                ("dir", "Бот", 110, "center"),
                ("min", "Мин", 90, "e"), ("max", "Макс", 90, "e"),
                ("pmin", "Мин Premium", 105, "e"),
                ("pmax", "Макс Premium", 105, "e"),
            )
            shown = []
            for row in rows:
                if dir_var.get() != "all" and row.get("dir") != dir_var.get():
                    continue
                buy = row.get("dir") == "buy"
                if not matches(query, row.get("name"), row.get("desc"),
                               "Бот покупает" if buy else "Бот продаёт"):
                    continue
                shown.append((
                    (row.get("name"),
                     "▲ Покупает" if buy else "▼ Продаёт",
                     _fmt_money(row.get("min")),
                     _fmt_money(row.get("max")),
                     _fmt_money(row.get("pmin")),
                     _fmt_money(row.get("pmax"))),
                    row, "minmax",
                ))
            note_lbl.config(text="Двойной клик по строке или по «Мин»/«Макс» "
                                 "— изменить цены (Premium × 1.25).")
        elif dataset == "robbery":
            columns = (
                ("name", "Предмет", 260, "w"),
                ("rarity", "Редкость", 135, "center"),
                ("weight", "Вес, кг", 90, "e"),
                ("std", "Стандарт", 120, "e"),
                ("prem", "Premium", 120, "e"),
            )
            shown = []
            for row in rows:
                rarity = row.get("rarity") or ""
                if (rarity_var.get() != "all"
                        and rarity != rarity_var.get()):
                    continue
                if not matches(query, row.get("name"), rarity):
                    continue
                weight_text = _fmt_weight(row.get("weight"))
                shown.append((
                    (row.get("name"), f"● {rarity or '—'}", weight_text,
                     _fmt_money(row.get("std")), _fmt_money(row.get("prem"))),
                    row, "robbery",
                ))
            note_lbl.config(text="Двойной клик по строке — изменить цену "
                                 "для выбранного сервера и профиля.")
        elif dataset == "weapons":
            columns = (
                ("name", "Оружие", 200, "w"),
                ("code", "Код", 200, "w"),
                ("id", "ID", 85, "center"),
                ("head", "Голова", 90, "center"),
                ("body", "Тело", 90, "center"),
                ("ammo", "Патроны", 130, "center"),
                ("weight", "Вес", 75, "center"),
                ("size", "Клетки", 110, "center"),
            )
            shown = []
            for row in rows:
                if not matches(query, row.get("name"), row.get("code"),
                               row.get("id"), row.get("ammo")):
                    continue
                shown.append((
                    (row.get("name"), row.get("code") or "—",
                     row.get("id") or "—", row.get("head") or "—",
                     row.get("body") or "—", row.get("ammo") or "—",
                     row.get("weight") or "—", row.get("size") or "—"),
                    row, "weapons",
                ))
            note_lbl.config(text="Справочник оружия: урон, патроны, вес и "
                                 "размер в инвентаре.")
        else:
            columns = ()
            shown = []
            for row in rows:
                if not matches(query, row.get("name"), row.get("code"),
                               row.get("desc"), row.get("method")):
                    continue
                skill_rows.append(row)
            note_lbl.config(text="Навыки персонажа: что даёт прокачка, бонусы "
                                 "и способы получения.")

        shown_count = len(skill_rows) if is_skills else len(shown)

        if is_skills:
            tree.pack_forget()
            vsb.pack_forget()
            detail_frame.pack_forget()
            if not skills_wrap.winfo_manager():
                skills_wrap.pack(fill="both", expand=True)
            render_skill_cards(skill_rows)
        else:
            skills_wrap.pack_forget()
            if not tree.winfo_manager():
                tree.pack(side="left", fill="both", expand=True)
            if not vsb.winfo_manager():
                vsb.pack(side="right", fill="y")
            if not detail_frame.winfo_manager():
                detail_frame.pack(fill="x", pady=(10, 0))

            state = sort_state.get(dataset)
            if state:
                shown.sort(key=sort_key(dataset, state[0]),
                           reverse=state[1])

            tree.configure(columns=[c[0] for c in columns])
            for index, (cid, title, width, anchor) in enumerate(columns):
                arrow = ""
                if state and state[0] == cid:
                    arrow = " ▼" if state[1] else " ▲"
                tree.heading(cid, text=title + arrow, anchor=anchor,
                             command=lambda c=cid: toggle_sort(c))
                tree.column(cid, width=width, minwidth=55, anchor=anchor,
                            stretch=(index == 0))

            for index, (values, row, kind) in enumerate(shown):
                base_tags = ["even" if index % 2 == 0 else "odd"]
                if kind == "robbery":
                    rarity_tag = f"rar_{row.get('rarity') or ''}"
                    if row.get("rarity") in RARITY_COLORS:
                        base_tags.append(rarity_tag)
                base_tags = tuple(base_tags)
                tree.insert("", "end", iid=str(index), values=values,
                            tags=base_tags)
                current_rows.append((row, kind, base_tags))

        overrides = _bucket(cache, profile, code, dataset)
        stat_labels["total"].config(text=str(len(rows)))
        stat_labels["shown"].config(text=str(shown_count))
        edited = len(overrides)
        stat_labels["edited"].config(
            text=str(edited), fg=C_AMBER if edited else C_TEXT)
        count_lbl.config(text=f"Показано {shown_count} из {len(rows)}")
        scroll.canvas.yview_moveto(0.0)

        if is_skills:
            return

        target_iid = None
        if keep_name:
            for index, (row, _kind, _tags) in enumerate(current_rows):
                if str(row.get("name")) == keep_name:
                    target_iid = str(index)
                    break
        if target_iid is None and current_rows:
            target_iid = "0"
        if target_iid is not None:
            tree.selection_set(target_iid)
            tree.focus(target_iid)
            tree.see(target_iid)
        update_detail()

    def select_tab(value):
        if value not in {key for key, _title in DATASETS}:
            return
        if tab_var.get() != value:
            tab_var.set(value)
        render()

    main.fletcher_select = select_tab
    search_var.trace_add("write", lambda *_a: render())
    refresh = render
    main.fletcher_refresh = refresh
    render()
