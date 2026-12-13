import calendar
from datetime import date, timedelta


def add_months(d: date, n: int, day: int | None = None) -> date:
    """Сдвиг на n месяцев с учётом длины месяца (31 января + 1 мес = 28/29 февраля)."""
    y, m = divmod(d.year * 12 + d.month - 1 + n, 12)
    m += 1
    day = day or d.day
    return date(y, m, min(day, calendar.monthrange(y, m)[1]))


def month_start(d: date) -> date:
    return d.replace(day=1)


def month_end(d: date) -> date:
    return d.replace(day=calendar.monthrange(d.year, d.month)[1])


def parse_month(value: str | None, default: date) -> date:
    """'2026-11' -> date(2026, 11, 1)."""
    try:
        y, m = value.split("-")
        return date(int(y), int(m), 1)
    except (AttributeError, ValueError):
        return month_start(default)


def period_range(period: str, anchor: date, week_start: int = 0,
                 custom_start: date | None = None, custom_end: date | None = None):
    """Возвращает (start, end) включительно для week/month/quarter/year/custom."""
    if period == "week":
        shift = (anchor.weekday() - week_start) % 7
        start = anchor - timedelta(days=shift)
        return start, start + timedelta(days=6)
    if period == "quarter":
        qm = 3 * ((anchor.month - 1) // 3) + 1
        start = date(anchor.year, qm, 1)
        return start, month_end(add_months(start, 2))
    if period == "year":
        return date(anchor.year, 1, 1), date(anchor.year, 12, 31)
    if period == "custom" and custom_start and custom_end:
        if custom_end < custom_start:
            custom_start, custom_end = custom_end, custom_start
        return custom_start, custom_end
    return month_start(anchor), month_end(anchor)


def previous_range(period: str, start: date, end: date, week_start: int = 0):
    if period == "week":
        return start - timedelta(days=7), start - timedelta(days=1)
    if period == "month":
        p = add_months(start, -1)
        return p, month_end(p)
    if period == "quarter":
        p = add_months(start, -3)
        return p, month_end(add_months(p, 2))
    if period == "year":
        return date(start.year - 1, 1, 1), date(start.year - 1, 12, 31)
    days = (end - start).days + 1
    return start - timedelta(days=days), start - timedelta(days=1)


def shift_anchor(period: str, anchor: date, direction: int) -> date:
    if period == "week":
        return anchor + timedelta(days=7 * direction)
    if period == "month":
        return add_months(anchor, direction)
    if period == "quarter":
        return add_months(anchor, 3 * direction)
    if period == "year":
        return add_months(anchor, 12 * direction)
    return anchor


def months_between(start: date, end: date):
    """Список первых чисел месяцев от start до end включительно."""
    cur, out = month_start(start), []
    while cur <= end:
        out.append(cur)
        cur = add_months(cur, 1)
    return out
