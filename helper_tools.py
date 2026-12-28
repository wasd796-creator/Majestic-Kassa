# Majestic Helper 5.0 — два дополнительных инструмента сайдбара:
# «Калькулятор» (перекуп + себестоимость крафта) и «Таймеры и задачи»
# (ежедневный чек-лист + кулдауны). Модуль не импортирует majestic_kassa:
# виджеты и палитра передаются через mk (sys.modules[__name__]) из MainWindow.
from datetime import date, timedelta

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


if __name__ == "__main__":
    _self_check()
    print("helper_tools self-check OK")
