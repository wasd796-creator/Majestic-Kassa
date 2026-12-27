# Majestic Helper 5.0 — два дополнительных инструмента сайдбара:
# «Калькулятор» (перекуп + себестоимость крафта) и «Таймеры и задачи»
# (ежедневный чек-лист + кулдауны). Модуль не импортирует majestic_kassa:
# виджеты и палитра передаются через mk (sys.modules[__name__]) из MainWindow.
import json
import time
from datetime import date, datetime, timedelta

PRESET_TASKS = (
    "Колесо удачи в казино",
    "Ежедневные задания БП",
    "Семейные контракты",
    "Мировое задание",
)

PRESET_TIMERS = (
    ("Угон авто", 20),
    ("Почта / закладки", 10),
    ("Контракт", 60),
    ("Аренда транспорта", 60),
)


def _num(value, default=0.0):
    text = str(value or "").strip().replace(" ", "").replace(",", ".")
    try:
        return float(text) if text else default
    except ValueError:
        return default


def _placeholder(entry, var, text, mk, muted):
    """Серая подсказка внутри пустого Entry; value() не отдаёт текст подсказки."""
    state = {"active": False}
    style_name = "HelperPlaceholder.TEntry"
    try:
        mk.ttk.Style(entry).configure(style_name, foreground=muted)
    except Exception:
        pass

    def show():
        state["active"] = True
        if var.get() != text:
            var.set(text)
        try:
            entry.configure(style=style_name)
        except Exception:
            pass

    def focus_in(_event=None):
        if state["active"]:
            state["active"] = False
            var.set("")
            try:
                entry.configure(style="TEntry")
            except Exception:
                pass

    def focus_out(_event=None):
        if not var.get().strip():
            show()

    entry.bind("<FocusIn>", focus_in, add="+")
    entry.bind("<FocusOut>", focus_out, add="+")
    show()

    def value():
        return "" if state["active"] else var.get()

    def clear():
        state["active"] = False
        var.set("")
        try:
            entry.configure(style="TEntry")
        except Exception:
            pass
        try:
            if entry.focus_get() is not entry:
                show()
        except Exception:
            pass

    return value, clear


def flip_result(buy, sell, commission, qty):
    """Чистая прибыль партии и маржа (%) к цене закупки одной штуки."""
    qty = max(1, int(qty or 1))
    fee = sell * max(0.0, commission) / 100.0
    unit_profit = sell - fee - buy
    profit = unit_profit * qty
    margin = (unit_profit / buy * 100.0) if buy > 0 else 0.0
    return profit, margin


def craft_cost(rows, output=1):
    """(себестоимость партии, себестоимость 1 готовой штуки)."""
    total = sum(price * qty for _name, price, qty in rows)
    output = max(1, int(output or 1))
    return total, total / output


RECURRING_PERIODS = ((1, "Каждый день"), (7, "Каждую неделю"),
                     (30, "Каждый месяц"), (90, "Раз в квартал"))
RECURRING_KINDS = (("out", "Расход"), ("in", "Доход"))
RECURRING_ACCOUNTS = (("cash", "Наличные"), ("bank", "Банк"))


def payback(price, income_day, expense_day=0.0):
    """(чистыми в день, дней окупаемости или None, профит за 30 дней)."""
    net = income_day - expense_day
    profit_month = net * 30  # shortcut: месяц = 30 дней, для оценки окупаемости достаточно
    if price <= 0:
        days = 0.0
    elif net > 0:
        days = price / net
    else:
        days = None
    return net, days, profit_month


def advance_recurring(next_date, period_days, today=None):
    """Следующая дата после записи платежа: шаг period_days вперёд от срока."""
    step = max(1, int(period_days or 1))
    day = date.fromisoformat(str(next_date))
    ref = today or date.today()
    if isinstance(ref, str):
        ref = date.fromisoformat(ref)
    while True:
        day += timedelta(days=step)
        if day > ref:
            return day.isoformat()


def recurring_status(next_date, today=None):
    """(срок наступил, дней до срока; отрицательное — просрочено)."""
    ref = today or date.today()
    if isinstance(ref, str):
        ref = date.fromisoformat(ref)
    day = date.fromisoformat(str(next_date))
    delta = (day - ref).days
    return delta <= 0, delta


def _self_check():
    profit, margin = flip_result(1000, 1500, 10, 2)
    assert abs(profit - 700.0) < 1e-9, profit
    assert abs(margin - 35.0) < 1e-9, margin
    assert flip_result(0, 100, 0, 1)[1] == 0.0
    total, unit = craft_cost([("a", 100, 2), ("b", 50, 3)], 7)
    assert abs(total - 350.0) < 1e-9, total
    assert abs(unit - 50.0) < 1e-9, unit
    assert craft_cost([], 1) == (0, 0.0)
    assert dict(PRESET_TIMERS)["Угон авто"] == 20
    assert len(PRESET_TIMERS) == 4
    net, days, month = payback(100000, 5000, 1000)
    assert abs(net - 4000) < 1e-9 and abs(days - 25) < 1e-9 and abs(month - 120000) < 1e-9
    assert payback(1000, 100, 100)[1] is None
    assert payback(0, 100)[1] == 0.0
    assert advance_recurring("2026-01-01", 7, "2026-01-03") == "2026-01-08"
    assert advance_recurring("2026-01-01", 7, "2026-01-01") == "2026-01-08"
    assert advance_recurring("2026-01-10", 7, "2026-01-03") == "2026-01-17"
    assert recurring_status("2026-01-03", "2026-01-03") == (True, 0)
    assert recurring_status("2026-01-01", "2026-01-03") == (True, -2)
    assert recurring_status("2026-01-05", "2026-01-03") == (False, 2)


# ---------------------------------------------------------------- калькулятор

def build_calculator(main, page, mk):
    tk, ttk = mk.tk, mk.ttk
    F, card = mk.F, mk.card
    C_CARD, C_BG, C_ACCENT = mk.C_CARD, mk.C_BG, mk.C_ACCENT
    C_TEXT, C_MUTED, C_DIM = mk.C_TEXT, mk.C_MUTED, mk.C_DIM
    C_GREEN, C_RED = mk.C_GREEN, mk.C_RED

    scroll = mk.ScrollFrame(page)
    scroll.pack(fill="both", expand=True, padx=(24, 10), pady=(6, 0))
    box = tk.Frame(scroll.inner, bg=C_BG)
    box.pack(fill="both", expand=True, pady=(12, 24))
    box.columnconfigure(0, weight=1, uniform="calc")
    box.columnconfigure(1, weight=1, uniform="calc")

    def label(parent, text, fg=C_MUTED, bold=False, size=11, bg=C_CARD):
        return tk.Label(parent, text=text, bg=bg, fg=fg,
                        font=(F, size, "bold" if bold else "normal"),
                        anchor="w", justify="left")

    def field(parent, caption, var, width=18):
        line = tk.Frame(parent, bg=C_CARD)
        line.pack(fill="x", pady=4)
        tk.Label(line, text=caption, bg=C_CARD, fg=C_MUTED, font=(F, 11),
                 width=19, anchor="w").pack(side="left")
        entry = ttk.Entry(line, textvariable=var, width=width)
        entry.pack(side="left", fill="x", expand=True)
        return entry

    # --- перекуп / флип ---
    flip_card, fl = card(box, 18)
    flip_card.grid(row=0, column=0, sticky="nsew", padx=(0, 7))
    label(fl, "КАЛЬКУЛЯТОР ФЛИПА", C_ACCENT, True).pack(anchor="w")
    label(fl, "Прибыль с перепродажи: комиссия вычитается из цены продажи.",
          C_DIM, size=10).pack(anchor="w", pady=(2, 10))

    name_var = tk.StringVar()
    buy_var = tk.StringVar(value="0")
    sell_var = tk.StringVar(value="0")
    comm_var = tk.StringVar(value="0")
    qty_var = tk.StringVar(value="1")
    field(fl, "Название", name_var, 24)
    field(fl, "Цена закупки ($)", buy_var, 14)
    field(fl, "Цена продажи ($)", sell_var, 14)
    field(fl, "Комиссия (%)", comm_var, 14)
    field(fl, "Кол-во", qty_var, 14)

    lookup_row = tk.Frame(fl, bg=C_CARD)
    lookup_row.pack(fill="x", pady=(8, 0))
    market_hint = tk.Label(lookup_row, text="", bg=C_CARD, fg=C_DIM,
                           font=(F, 9), anchor="w", justify="left")
    market_hint.pack(side="left", fill="x", expand=True, padx=(8, 0))

    def open_market_picker():
        root = main.app.root
        kassa = main.app.kassa
        server = mk.config_get("default_server_id", "RU1")
        city = mk.MARKET_SERVER_LABEL.get(server, server)
        try:
            rows = kassa.db.execute(
                "SELECT item_name, MAX(avg_price) avg_price, "
                "MAX(min_price) min_price, MAX(max_price) max_price, "
                "MAX(listings_count) listings_count FROM market_prices "
                "WHERE server_id=? GROUP BY item_name ORDER BY item_name",
                (server,)).fetchall()
        except Exception:
            rows = []
        items = [{"name": r["item_name"], "avg": int(r["avg_price"] or 0),
                  "min": int(r["min_price"] or 0), "max": int(r["max_price"] or 0),
                  "count": int(r["listings_count"] or 0)}
                 for r in rows if r["item_name"]]
        d, dbody = mk.make_modal_window(
            root, f"Цены рынка · {city}", lambda: mk.close_modal(d, root))
        d.resizable(False, False)
        outer, frm = mk.card(dbody, 20)
        outer.pack(fill="both", expand=True)
        tk.Label(frm, text=f"ЦЕНЫ НА СЕРВЕРЕ {city.upper()}", bg=C_CARD,
                 fg=C_ACCENT, font=(F, 11, "bold")).pack(anchor="w")
        tk.Label(frm, text="Выбери предмет: закупка подставится по минимальной "
                           "цене, продажа — по средней. Цены берутся из кэша "
                           "вкладки «Маркетплейс».",
                 bg=C_CARD, fg=C_DIM, font=(F, 10), anchor="w", justify="left",
                 wraplength=520).pack(anchor="w", pady=(2, 8))
        search_var = tk.StringVar(value=name_var.get().strip())
        search_entry = ttk.Entry(frm, textvariable=search_var, width=48)
        search_entry.pack(anchor="w", fill="x")
        lb = tk.Listbox(frm, height=11, activestyle="none", exportselection=False,
                        bg=mk.C_CARD2, fg=C_TEXT, selectbackground=C_ACCENT,
                        selectforeground=mk.C_ON_ACCENT, highlightthickness=0,
                        bd=0, font=(F, 10))
        lb.pack(fill="x", pady=(8, 0))
        shown = []

        def refill(*_args):
            lb.delete(0, "end")
            shown.clear()
            q = search_var.get().strip().lower()
            for it in items:
                if q and q not in it["name"].lower():
                    continue
                shown.append(it)
                lb.insert("end", f"{it['name']}  ·  мин {mk.fmt(it['min'] or it['avg'])} $"
                                 f"  ·  средняя {mk.fmt(it['avg'])} $")
                if len(shown) >= 200:
                    break
            if not shown:
                lb.insert("end", "Ничего не найдено — обнови цены на вкладке "
                                 "«Маркетплейс»" if items else
                                 "Цены ещё не загружены — открой «Маркетплейс» "
                                 "и нажми «Обновить сервер»")

        def pick(_event=None):
            sel = lb.curselection()
            if not sel or sel[0] >= len(shown):
                return
            it = shown[sel[0]]
            name_var.set(it["name"])
            buy_var.set(str(it["min"] or it["avg"]))
            sell_var.set(str(it["avg"]))
            market_hint.config(
                text=f"{city}: мин {mk.fmt(it['min'])} $ · средняя "
                     f"{mk.fmt(it['avg'])} $ · объявлений {it['count']}")
            mk.close_modal(d, root)

        search_var.trace_add("write", refill)
        refill()
        lb.bind("<Double-Button-1>", pick)
        lb.bind("<Return>", pick)
        search_entry.bind("<Return>", lambda _e: pick() if len(shown) == 1
                          else lb.focus_set())
        bf = tk.Frame(frm, bg=C_CARD)
        bf.pack(fill="x", pady=(12, 0))
        mk.RButton(bf, text="Подставить", style="Accent.TButton",
                   command=pick).pack(side="right")
        mk.RButton(bf, text="Отмена",
                   command=lambda: mk.close_modal(d, root)).pack(
            side="right", padx=(0, 8))
        try:
            mk.OpForm._center(d)
        except Exception:
            pass
        mk.apply_dark_window_style(d, appwindow=False)
        try:
            d.transient(root)
        except Exception:
            pass
        d.bind("<Escape>", lambda _e: mk.close_modal(d, root))
        d.grab_set()
        search_entry.focus_set()
        search_entry.icursor("end")

    mk.RButton(lookup_row, text="Цены с рынка сервера", style="Ghost.TButton",
               small=True, command=open_market_picker).pack(side="left")

    res = tk.Frame(fl, bg=C_CARD)
    res.pack(fill="x", pady=(12, 4))
    label(res, "ЧИСТАЯ ПРИБЫЛЬ", C_DIM, True, 10).pack(anchor="w")
    profit_lbl = label(res, "0 $", C_TEXT, True, 20)
    profit_lbl.pack(anchor="w", pady=(2, 0))
    margin_lbl = label(res, "Маржа: 0.0%", C_MUTED, False, 11)
    margin_lbl.pack(anchor="w", pady=(2, 0))

    def flip_values():
        buy = max(0.0, _num(buy_var.get()))
        sell = max(0.0, _num(sell_var.get()))
        comm = _num(comm_var.get())
        qty = max(1, int(_num(qty_var.get(), 1)))
        return flip_result(buy, sell, comm, qty)

    def update_flip(*_args):
        profit, margin = flip_values()
        rounded = int(round(profit))
        profit_lbl.config(text=f"{mk.fmt(rounded)} $",
                          fg=C_GREEN if rounded > 0 else
                          C_RED if rounded < 0 else C_TEXT)
        margin_lbl.config(text=f"Маржа: {margin:.1f}%")

    for var in (buy_var, sell_var, comm_var, qty_var):
        var.trace_add("write", update_flip)
    update_flip()

    def save_profit():
        profit, _margin = flip_values()
        amount = int(round(profit))
        if amount <= 0:
            mk.messagebox.showinfo(
                APP_TITLE(mk), "Нужна положительная чистая прибыль для записи.",
                parent=main.app.root)
            return
        kassa = main.app.kassa
        item = name_var.get().strip() or "Перекуп"
        kassa.add("in", amount, "cash", "Перекуп", item)
        main.app.after_change()
        main.app.toast(f"Профит {mk.fmt(amount)} $ записан в кассу", C_GREEN)

    mk.RButton(fl, text="Записать профит в кассу", style="Accent.TButton",
               command=save_profit).pack(anchor="w", pady=(12, 0))

    # --- себестоимость крафта ---
    craft_card, cr = card(box, 18)
    craft_card.grid(row=0, column=1, sticky="nsew", padx=(7, 0))
    label(cr, "СЕБЕСТОИМОСТЬ КРАФТА", C_ACCENT, True).pack(anchor="w")
    label(cr, "Добавь ресурсы партии — итог и цена одной штуки посчитаются сами.",
          C_DIM, size=10, bg=C_CARD).pack(anchor="w", pady=(2, 10))

    head = tk.Frame(cr, bg=C_CARD)
    head.pack(fill="x")
    for text, width in (("Ресурс", 16), ("Цена 1 шт.", 9), ("Кол-во", 6)):
        tk.Label(head, text=text, bg=C_CARD, fg=C_DIM, font=(F, 9, "bold"),
                 width=width, anchor="w").pack(side="left")

    rows_box = tk.Frame(cr, bg=C_CARD)
    rows_box.pack(fill="x", pady=(4, 6))
    rows = []
    output_var = tk.StringVar(value="1")
    total_lbl = label(cr, "Себестоимость партии: 0 $", C_TEXT, True, 13)
    unit_lbl = label(cr, "Себестоимость 1 шт.: 0 $", C_MUTED, False, 11)

    def recalc_craft(*_args):
        data = [("", max(0.0, _num(r["price"].get())),
                 max(0.0, _num(r["qty"].get()))) for r in rows]
        output = max(1, int(_num(output_var.get(), 1)))
        total, unit = craft_cost(data, output)
        total_lbl.config(text=f"Себестоимость партии: {mk.fmt(round(total))} $")
        unit_lbl.config(text=f"Себестоимость 1 шт.: {mk.fmt(round(unit))} $")

    def add_row(name="", price="", qty="1"):
        line = tk.Frame(rows_box, bg=C_CARD)
        line.pack(fill="x", pady=2)
        v_name = tk.StringVar(value=name)
        v_price = tk.StringVar(value=price)
        v_qty = tk.StringVar(value=qty)
        ttk.Entry(line, textvariable=v_name, width=16).pack(side="left", padx=(0, 4))
        ttk.Entry(line, textvariable=v_price, width=9).pack(side="left", padx=(0, 4))
        ttk.Entry(line, textvariable=v_qty, width=6).pack(side="left", padx=(0, 4))
        row = {"frame": line, "name": v_name, "price": v_price, "qty": v_qty}

        def remove():
            if row in rows:
                rows.remove(row)
            line.destroy()
            recalc_craft()

        mk.RButton(line, text="✕", style="Ghost.TButton", small=True,
                   command=remove).pack(side="left")
        rows.append(row)
        for var in (v_price, v_qty):
            var.trace_add("write", recalc_craft)
        recalc_craft()
        return line

    add_row("", "0", "1")

    out_row = tk.Frame(cr, bg=C_CARD)
    out_row.pack(fill="x", pady=(4, 8))
    tk.Label(out_row, text="Выход готовых, шт.", bg=C_CARD, fg=C_MUTED,
             font=(F, 11), width=19, anchor="w").pack(side="left")
    ttk.Entry(out_row, textvariable=output_var, width=8).pack(side="left")
    output_var.trace_add("write", recalc_craft)

    total_lbl.pack(anchor="w", pady=(2, 2))
    unit_lbl.pack(anchor="w")
    mk.RButton(cr, text="+ Добавить ресурс", style="Ghost.TButton",
               command=lambda: add_row("", "0", "1")).pack(anchor="w",
                                                            pady=(12, 0))
    recalc_craft()

    def load_craft(rows_in, output=1):
        for row in list(rows):
            row["frame"].destroy()
        rows.clear()
        for item_name, price, qty in rows_in:
            add_row(str(item_name), str(price), str(qty))
        output_var.set(str(max(1, int(output or 1))))
        recalc_craft()

    main.helper_load_craft = load_craft

    # --- окупаемость бизнеса ---
    pay_card, pb = card(box, 18)
    pay_card.grid(row=1, column=0, columnspan=2, sticky="nsew", pady=(14, 0))
    label(pb, "ОКУПАЕМОСТЬ БИЗНЕСА", C_ACCENT, True).pack(anchor="w")
    label(pb, "Впиши цену покупки и сколько бизнес приносит и тратит в день — "
              "посчитаем срок окупаемости и прибыль за 30 дней.",
          C_DIM, size=10).pack(anchor="w", pady=(2, 10))
    pay_fields = tk.Frame(pb, bg=C_CARD)
    pay_fields.pack(fill="x")
    for col in range(3):
        pay_fields.columnconfigure(col, weight=1, uniform="pay")

    def pay_field(col, caption, var):
        cell = tk.Frame(pay_fields, bg=C_CARD)
        cell.grid(row=0, column=col, sticky="ew", padx=(0 if col == 0 else 12, 0))
        tk.Label(cell, text=caption, bg=C_CARD, fg=C_MUTED, font=(F, 11),
                 anchor="w").pack(anchor="w")
        ttk.Entry(cell, textvariable=var, width=14).pack(anchor="w", fill="x",
                                                         pady=(4, 0))

    price_var = tk.StringVar(value="0")
    income_var = tk.StringVar(value="0")
    expense_var = tk.StringVar(value="0")
    pay_field(0, "Цена покупки ($)", price_var)
    pay_field(1, "Доход в день ($)", income_var)
    pay_field(2, "Расходы в день ($)", expense_var)

    pay_res = tk.Frame(pb, bg=C_CARD)
    pay_res.pack(fill="x", pady=(12, 0))
    pay_main = label(pay_res, "Окупаемость: —", C_TEXT, True, 16)
    pay_main.pack(anchor="w")
    pay_sub = label(pay_res, "", C_MUTED, False, 11)
    pay_sub.pack(anchor="w", pady=(2, 0))

    def update_pay(*_args):
        price = max(0.0, _num(price_var.get()))
        income = max(0.0, _num(income_var.get()))
        expense = max(0.0, _num(expense_var.get()))
        net, days, month = payback(price, income, expense)
        if days is None:
            pay_main.config(text="Не окупается: расходы съедают весь доход",
                            fg=C_RED)
        elif days == 0:
            pay_main.config(text="Укажи цену покупки", fg=C_MUTED)
        else:
            pay_main.config(
                text=f"Окупится за {int(round(days))} дн. "
                     f"(~{days / 30.0:.1f} мес.)",
                fg=C_GREEN if net > 0 else C_TEXT)
        pay_sub.config(text=f"Чистыми в день: {mk.fmt(round(net))} $ · "
                            f"за 30 дней: {mk.fmt(round(month))} $")

    for var in (price_var, income_var, expense_var):
        var.trace_add("write", update_pay)
    update_pay()


def APP_TITLE(mk):
    return getattr(mk, "APP", "Majestic Helper")


# ------------------------------------------------------- таймеры и задачи

def build_timers(main, page, mk):
    tk, ttk = mk.tk, mk.ttk
    F, card = mk.F, mk.card
    C_CARD, C_BG, C_ACCENT = mk.C_CARD, mk.C_BG, mk.C_ACCENT
    C_TEXT, C_MUTED, C_DIM, C_AMBER = mk.C_TEXT, mk.C_MUTED, mk.C_DIM, mk.C_AMBER
    C_GREEN, C_RED = mk.C_GREEN, mk.C_RED
    kassa, root = main.app.kassa, main.app.root

    scroll = mk.ScrollFrame(page)
    scroll.pack(fill="both", expand=True, padx=(24, 10), pady=(6, 0))
    box = tk.Frame(scroll.inner, bg=C_BG)
    box.pack(fill="both", expand=True, pady=(12, 24))
    box.columnconfigure(0, weight=1, uniform="tools")
    box.columnconfigure(1, weight=1, uniform="tools")

    def label(parent, text, fg=C_MUTED, bold=False, size=11):
        return tk.Label(parent, text=text, bg=C_CARD, fg=fg,
                        font=(F, size, "bold" if bold else "normal"),
                        anchor="w", justify="left")

    # --- ежедневный чек-лист ---
    daily_card, dl = card(box, 18)
    daily_card.grid(row=0, column=0, sticky="nsew", padx=(0, 7))
    label(dl, "ЕЖЕДНЕВНЫЙ ЧЕК-ЛИСТ", C_ACCENT, True).pack(anchor="w")
    label(dl, "Отметки сбрасываются автоматически в 00:00.",
          C_DIM, size=10).pack(anchor="w", pady=(2, 8))

    today_iso = date.today().isoformat()
    if (kassa.get_setting("helper_daily_date", "") or "") != today_iso:
        kassa.set_setting("helper_daily_date", today_iso)
        kassa.set_setting("helper_daily_done", "[]")
    try:
        done = set(json.loads(kassa.get_setting("helper_daily_done", "[]") or "[]"))
    except (ValueError, TypeError):
        done = set()
    try:
        custom = list(json.loads(
            kassa.get_setting("helper_daily_custom", "[]") or "[]"))
    except (ValueError, TypeError):
        custom = []

    progress_lbl = label(dl, "", C_MUTED, size=10)
    progress_lbl.pack(anchor="w", pady=(0, 4))
    tasks_box = tk.Frame(dl, bg=C_CARD)
    tasks_box.pack(fill="x")

    def save_done():
        kassa.set_setting("helper_daily_done",
                          json.dumps(sorted(done), ensure_ascii=False))

    def save_custom():
        kassa.set_setting("helper_daily_custom",
                          json.dumps(custom, ensure_ascii=False))

    def update_progress():
        all_tasks = list(PRESET_TASKS) + custom
        finished = sum(1 for t in all_tasks if t in done)
        progress_lbl.config(text=f"Выполнено: {finished} из {len(all_tasks)}")

    def toggle_task(task, var):
        if var.get():
            done.add(task)
        else:
            done.discard(task)
        save_done()
        update_progress()

    def remove_custom(task):
        if task in custom:
            custom.remove(task)
        done.discard(task)
        save_done()
        save_custom()
        render_tasks()

    def render_tasks():
        for child in tasks_box.winfo_children():
            child.destroy()
        for task in list(PRESET_TASKS) + custom:
            line = tk.Frame(tasks_box, bg=C_CARD)
            line.pack(fill="x", pady=2)
            var = tk.BooleanVar(value=task in done)
            mk.check_button(line, task, var,
                            lambda t=task, v=var: toggle_task(t, v),
                            bg=C_CARD).pack(side="left")
            if task in custom:
                mk.RButton(line, text="✕", style="Ghost.TButton", small=True,
                           command=lambda t=task: remove_custom(t)).pack(
                    side="right")
        update_progress()

    render_tasks()

    add_row = tk.Frame(dl, bg=C_CARD)
    add_row.pack(fill="x", pady=(12, 0))
    new_task_var = tk.StringVar()
    task_entry = ttk.Entry(add_row, textvariable=new_task_var, width=22)
    task_entry.pack(side="left", fill="x", expand=True)
    task_value, clear_task = _placeholder(
        task_entry, new_task_var,
        "Новая задача на день (напр. Оплатить дом)...", mk, C_DIM)

    def add_custom(_event=None):
        name = task_value().strip()
        if not name:
            return "break"
        if name in PRESET_TASKS or name in custom:
            main.app.toast("Такая задача уже есть", C_AMBER)
            return "break"
        custom.append(name)
        save_custom()
        clear_task()
        render_tasks()
        return "break"

    mk.RButton(add_row, text="Добавить", style="Accent.TButton", small=True,
               command=add_custom).pack(side="left", padx=(6, 0))
    task_entry.bind("<Return>", add_custom)

    # --- таймеры кулдаунов ---
    timer_card, tm = card(box, 18)
    timer_card.grid(row=0, column=1, sticky="nsew", padx=(7, 0))
    label(tm, "ТАЙМЕРЫ КУЛДАУНОВ", C_ACCENT, True).pack(anchor="w")
    label(tm, "Пресеты запускаются в один клик, сигнал — по нулю.",
          C_DIM, size=10).pack(anchor="w", pady=(2, 8))

    preset_box = tk.Frame(tm, bg=C_CARD)
    preset_box.pack(fill="x")
    for col in range(2):
        preset_box.columnconfigure(col, weight=1)

    timers_box = tk.Frame(tm, bg=C_CARD)
    timers_box.pack(fill="x", pady=(10, 0))
    timers = []

    def signal_done(name):
        try:
            root.bell()
        except Exception:
            pass
        try:
            import winsound
            winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
        except Exception:
            pass
        try:
            main.app.toast(f"Таймер «{name}» завершён", C_AMBER)
        except Exception:
            pass

    # shortcut: таймеры живут в памяти окна и сбрасываются при перезапуске
    def add_timer(name, minutes):
        name = str(name or "Кулдаун").strip() or "Кулдаун"
        seconds = max(1.0, float(minutes) * 60.0)
        row = tk.Frame(timers_box, bg=C_CARD)
        row.pack(fill="x", pady=3)
        name_lbl = tk.Label(row, text=name, bg=C_CARD, fg=C_TEXT,
                            font=(F, 11), anchor="w")
        name_lbl.pack(side="left", fill="x", expand=True)
        time_lbl = tk.Label(row, text="", bg=C_CARD, fg=C_ACCENT,
                            font=("Consolas", 13, "bold"))
        time_lbl.pack(side="left", padx=(6, 8))
        timer = {"name": name, "end": time.time() + seconds,
                 "fired": False, "row": row, "time_lbl": time_lbl}

        def remove():
            if timer in timers:
                timers.remove(timer)
            row.destroy()

        mk.RButton(row, text="✕", style="Ghost.TButton", small=True,
                   command=remove).pack(side="left")
        timers.append(timer)
        paint_timer(timer, time.time())
        return timer

    main.helper_start_timer = add_timer

    def paint_timer(timer, now_ts):
        remaining = max(0.0, timer["end"] - now_ts)
        if remaining > 0:
            mins = int(remaining // 60)
            secs = int(remaining % 60)
            text = f"{mins:02d}:{secs:02d}"
            if timer.get("_shown") != text:
                timer["_shown"] = text
                timer["time_lbl"].config(text=text, fg=C_ACCENT)
        else:
            if timer.get("_shown") != "ГОТОВО":
                timer["_shown"] = "ГОТОВО"
                timer["time_lbl"].config(text="ГОТОВО", fg=C_GREEN)
            if not timer["fired"]:
                timer["fired"] = True
                signal_done(timer["name"])

    for idx, (name, minutes) in enumerate(PRESET_TIMERS):
        mk.RButton(preset_box, text=f"{name} · {minutes} мин",
                   style="Ghost.TButton", small=True,
                   command=lambda n=name, m=minutes: add_timer(n, m)).grid(
            row=idx // 2, column=idx % 2, sticky="w", padx=(0, 6), pady=3)

    custom_row = tk.Frame(tm, bg=C_CARD)
    custom_row.pack(fill="x", pady=(8, 0))
    t_name_var = tk.StringVar()
    t_min_var = tk.StringVar(value="15")
    timer_name_entry = ttk.Entry(custom_row, textvariable=t_name_var, width=15)
    timer_name_entry.pack(side="left", fill="x", expand=True)
    timer_name_value, clear_timer_name = _placeholder(
        timer_name_entry, t_name_var,
        "Название таймера (напр. Угон или Тайник)...", mk, C_DIM)
    ttk.Entry(custom_row, textvariable=t_min_var, width=5).pack(
        side="left", padx=(6, 6))
    tk.Label(custom_row, text="мин", bg=C_CARD, fg=C_MUTED,
             font=(F, 10)).pack(side="left")

    def add_custom_timer():
        minutes = _num(t_min_var.get())
        if minutes <= 0:
            main.app.toast("Укажи минуты больше нуля", C_AMBER)
            return
        name = timer_name_value().strip() or "Кулдаун"
        add_timer(name, minutes)
        clear_timer_name()

    mk.RButton(tm, text="Запустить свой таймер", style="Accent.TButton",
               small=True, command=add_custom_timer).pack(anchor="w",
                                                          pady=(8, 0))

    # --- регулярные платежи ---
    rec_card, rc = card(box, 18)
    rec_card.grid(row=1, column=0, columnspan=2, sticky="nsew", pady=(14, 0))
    label(rc, "РЕГУЛЯРНЫЕ ПЛАТЕЖИ", C_ACCENT, True).pack(anchor="w")
    label(rc, "Подписки, аренда, налоги и зарплата: запись в кассу в один клик, "
              "а когда подходит срок — программа напомнит.", C_DIM,
          size=10).pack(anchor="w", pady=(2, 10))
    try:
        recurring = [it for it in json.loads(
            kassa.get_setting("helper_recurring", "[]") or "[]")
            if isinstance(it, dict) and it.get("name")]
    except (ValueError, TypeError):
        recurring = []
    rec_box = tk.Frame(rc, bg=C_CARD)
    rec_box.pack(fill="x")

    def save_recurring():
        kassa.set_setting("helper_recurring",
                          json.dumps(recurring, ensure_ascii=False))

    def render_recurring():
        for child in rec_box.winfo_children():
            child.destroy()
        if not recurring:
            label(rec_box, "Пока нет регулярных платежей. Добавь первый — "
                           "например, подписку Majestic Премиум раз в месяц.",
                  C_MUTED, size=10).pack(anchor="w", pady=(0, 4))
            return
        period_label = dict(RECURRING_PERIODS)
        account_label = dict(RECURRING_ACCOUNTS)
        today = date.today()
        for item in sorted(recurring, key=lambda it: it.get("next_date") or ""):
            next_date = item.get("next_date") or today.isoformat()
            try:
                due, delta = recurring_status(next_date, today)
                when_short = date.fromisoformat(next_date).strftime("%d.%m.%Y")
            except ValueError:
                due, delta, when_short = False, 0, "—"
            if delta < 0:
                when = f"просрочено на {-delta} дн. ({when_short})"
                color = C_RED
            elif delta == 0:
                when, color = "сегодня", C_AMBER
            else:
                when, color = f"через {delta} дн. ({when_short})", C_MUTED
            line = tk.Frame(rec_box, bg=C_CARD)
            line.pack(fill="x", pady=3)
            tk.Label(line, text="●", bg=C_CARD, fg=color,
                     font=(F, 10)).pack(side="left", anchor="n", pady=(3, 0))
            info = tk.Frame(line, bg=C_CARD)
            info.pack(side="left", fill="x", expand=True, padx=(8, 0))
            head_name = item.get("name") or "Платёж"
            sign = "+" if item.get("kind") == "in" else "−"
            amount_text = f"{sign}{mk.fmt(int(item.get('amount') or 0))} $"
            top = tk.Frame(info, bg=C_CARD)
            top.pack(fill="x")
            tk.Label(top, text=head_name, bg=C_CARD, fg=C_TEXT,
                     font=(F, 11, "bold"), anchor="w").pack(side="left")
            tk.Label(top, text=amount_text, bg=C_CARD,
                     fg=C_GREEN if item.get("kind") == "in" else C_RED,
                     font=(F, 11, "bold")).pack(side="left", padx=(8, 0))
            details = " · ".join((
                account_label.get(item.get("account"), "Наличные"),
                period_label.get(int(item.get("period_days") or 30),
                                 f"раз в {item.get('period_days')} дн."),
                when))
            tk.Label(info, text=details, bg=C_CARD, fg=color, font=(F, 10),
                     anchor="w", justify="left").pack(anchor="w")

            def record(it=item):
                amount = int(it.get("amount") or 0)
                if amount <= 0:
                    return
                kassa.add(it.get("kind") or "out", amount,
                          it.get("account") or "cash",
                          it.get("category") or "Регулярные",
                          it.get("name") or "Регулярный платёж")
                it["next_date"] = advance_recurring(
                    it.get("next_date") or date.today().isoformat(),
                    it.get("period_days") or 30)
                save_recurring()
                main.app.after_change()
                render_recurring()
                sign_ = "+" if it.get("kind") == "in" else "−"
                main.app.toast(
                    f"{it.get('name')}: {sign_}{mk.fmt(amount)} $ записано в кассу",
                    C_GREEN)

            def remove(it=item):
                if it in recurring:
                    recurring.remove(it)
                save_recurring()
                render_recurring()

            mk.RButton(line, text="✕", style="Ghost.TButton", small=True,
                       command=remove).pack(side="right", anchor="n")
            mk.RButton(line, text="Записать",
                       style="Accent.TButton" if due else "Ghost.TButton",
                       small=True, command=record).pack(
                side="right", anchor="n", padx=(0, 6))

    render_recurring()
    main.helper_refresh_recurring = render_recurring

    form = tk.Frame(rc, bg=C_CARD)
    form.pack(fill="x", pady=(12, 0))
    r_name_var = tk.StringVar()
    r_amount_var = tk.StringVar()
    r_cat_var = tk.StringVar()
    r_first_var = tk.StringVar()
    r_kind_var = tk.StringVar(value="out")
    r_acc_var = tk.StringVar(value="cash")
    r_period_var = tk.StringVar(value=RECURRING_PERIODS[2][1])
    line1 = tk.Frame(form, bg=C_CARD)
    line1.pack(fill="x", pady=(0, 6))
    r_name_entry = ttk.Entry(line1, textvariable=r_name_var, width=24)
    r_name_entry.pack(side="left", fill="x", expand=True)
    r_name_value, clear_r_name = _placeholder(
        r_name_entry, r_name_var, "Название (напр. Премиум)...", mk, C_DIM)
    ttk.Entry(line1, textvariable=r_amount_var, width=9).pack(
        side="left", padx=(6, 0))
    tk.Label(line1, text="$", bg=C_CARD, fg=C_MUTED,
             font=(F, 10)).pack(side="left", padx=(4, 8))
    ttk.Combobox(line1, textvariable=r_period_var, state="readonly", width=16,
                 values=[lab for _days, lab in RECURRING_PERIODS]).pack(
        side="left")
    line2 = tk.Frame(form, bg=C_CARD)
    line2.pack(fill="x")
    mk.Segmented(line2, RECURRING_KINDS, r_kind_var, bg=C_CARD).pack(side="left")
    mk.Segmented(line2, RECURRING_ACCOUNTS, r_acc_var, bg=C_CARD).pack(
        side="left", padx=(8, 0))
    r_cat_entry = ttk.Entry(line2, textvariable=r_cat_var, width=12)
    r_cat_entry.pack(side="left", padx=(8, 0))
    r_cat_value, clear_r_cat = _placeholder(
        r_cat_entry, r_cat_var, "Категория", mk, C_DIM)
    r_first_entry = ttk.Entry(line2, textvariable=r_first_var, width=24)
    r_first_entry.pack(side="left", padx=(8, 0))
    r_first_value, clear_r_first = _placeholder(
        r_first_entry, r_first_var, "Первый срок: дд.мм.гггг", mk, C_DIM)

    def add_recurring(_event=None):
        name = r_name_value().strip()
        amount = int(round(_num(r_amount_var.get())))
        if not name or amount <= 0:
            main.app.toast("Укажи название и сумму больше нуля", C_AMBER)
            return
        next_date = date.today()
        first_raw = r_first_value().strip()
        if first_raw:
            try:
                next_date = datetime.strptime(first_raw, "%d.%m.%Y").date()
            except ValueError:
                main.app.toast("Дата в формате дд.мм.гггг — или оставь поле пустым",
                               C_AMBER)
                return
        period_days = next((d for d, lab in RECURRING_PERIODS
                            if lab == r_period_var.get()), 30)
        recurring.append({
            "id": str(int(time.time() * 1000)),
            "name": name, "kind": r_kind_var.get(), "amount": amount,
            "account": r_acc_var.get(),
            "category": r_cat_value().strip() or "Регулярные",
            "period_days": period_days,
            "next_date": next_date.isoformat(),
        })
        save_recurring()
        r_amount_var.set("")
        clear_r_name()
        clear_r_cat()
        clear_r_first()
        render_recurring()
        main.app.toast(f"Платёж «{name}» добавлен", C_GREEN)

    mk.RButton(line2, text="+ Добавить", style="Accent.TButton", small=True,
               command=add_recurring).pack(side="right")
    r_name_entry.bind("<Return>", add_recurring)
    r_amount_var.set("")

    # тик: обратный отсчёт, сигнал и автосброс чек-листа в полночь
    day_check = [0.0]

    def tick():
        try:
            if not timers_box.winfo_exists():
                return
            now_ts = time.time()
            for timer in list(timers):
                paint_timer(timer, now_ts)
            # Дату проверяем раз в 30 с, а не 2 раза в секунду (лишний запрос к БД).
            if now_ts - day_check[0] >= 30.0:
                day_check[0] = now_ts
                today = date.today().isoformat()
                if (kassa.get_setting("helper_daily_date", "") or "") != today:
                    kassa.set_setting("helper_daily_date", today)
                    kassa.set_setting("helper_daily_done", "[]")
                    done.clear()
                    render_tasks()
        except Exception:
            pass
        try:
            root.after(500, tick)
        except Exception:
            pass

    root.after(500, tick)


if __name__ == "__main__":
    _self_check()
    print("helper_tools self-check OK")
