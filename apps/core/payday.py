"""Расчёты для зарплатника: «сколько можно тратить в день до зарплаты» и запас прочности.

Деньги, доступные до зарплаты = баланс
                                 минус накопленное в целях (если включено в настройках)
                                 минус обязательные платежи, которые наступят до зарплаты.
Обязательные платежи: повторяющиеся расходы, ежемесячные платежи по кредитам и рассрочкам,
долги знакомым с датой возврата. Кредиты и долги считаются в основной валюте.
"""
import calendar
from datetime import date, timedelta
from decimal import Decimal

from .dateutils import add_months, month_end, month_start
from .models import AppSettings
from .services import ZERO, Converter, period_totals, total_balance


def _clamp(year: int, month: int, day: int) -> date:
    return date(year, month, min(day, calendar.monthrange(year, month)[1]))


def _pay_days(s: AppSettings) -> list[int]:
    return [d for d in (s.salary_day, s.advance_day) if d]


def _candidates(today: date, days: list[int], offsets) -> list[date]:
    out = []
    for off in offsets:
        y, m = divmod(today.year * 12 + today.month - 1 + off, 12)
        out += [_clamp(y, m + 1, d) for d in days]
    return out


def next_pay_date(today: date, s: AppSettings | None = None) -> date | None:
    """Ближайшая дата зарплаты или аванса строго после сегодняшнего дня."""
    s = s or AppSettings.get()
    days = _pay_days(s)
    if not days:
        return None
    return min(c for c in _candidates(today, days, (0, 1, 2)) if c > today)


def last_pay_date(today: date, s: AppSettings | None = None) -> date | None:
    """Последняя дата зарплаты или аванса не позже сегодняшнего дня."""
    s = s or AppSettings.get()
    days = _pay_days(s)
    if not days:
        return None
    return max(c for c in _candidates(today, days, (-2, -1, 0)) if c <= today)


def obligations(today: date, end: date, conv: Converter) -> list[dict]:
    """Платежи, которые наступят раньше даты end (включая просроченные)."""
    from apps.debts.models import Debt
    from apps.loans.models import Loan
    from apps.recurring.models import RecurringPayment

    items = []
    for rp in RecurringPayment.objects.filter(is_active=True, type="expense").select_related("account"):
        d, guard = rp.next_date, 0
        while d < end and guard < 60:
            if rp.end_date and d > rp.end_date:
                break
            items.append({"title": rp.title, "date": d, "kind": "Платёж",
                          "amount": conv.to_base(rp.amount, rp.account.currency)})
            d = rp.following(d)
            guard += 1
    for loan in Loan.objects.prefetch_related("payments"):
        for d, amt in loan.dues_before(end):
            items.append({"title": loan.name, "date": d, "kind": loan.get_kind_display(), "amount": amt})
    for debt in Debt.objects.filter(direction=Debt.I_OWE, due_date__isnull=False, due_date__lt=end) \
            .prefetch_related("payments"):
        if not debt.is_closed:
            items.append({"title": f"Долг: {debt.person}", "date": debt.due_date, "kind": "Долг",
                          "amount": debt.remaining})
    for it in items:
        it["overdue"] = it["date"] < today
    items.sort(key=lambda i: (i["date"], i["title"]))
    return items


def goals_saved_base(conv: Converter) -> Decimal:
    from apps.goals.models import Goal
    total = ZERO
    for g in Goal.objects.prefetch_related("contributions"):
        total += conv.convert(max(g.current, ZERO), g.currency, conv.base)
    return total


def payday_status(today: date, conv: Converter | None = None, s: AppSettings | None = None) -> dict | None:
    """None, если день зарплаты в настройках не указан."""
    s = s or AppSettings.get()
    nxt = next_pay_date(today, s)
    if nxt is None:
        return None
    conv = conv or Converter()
    days_left = (nxt - today).days
    balance = total_balance(conv)
    saved = goals_saved_base(conv) if s.payday_exclude_goals else ZERO
    items = obligations(today, nxt, conv)
    oblig = sum((i["amount"] for i in items), ZERO)
    available = balance - saved - oblig
    per_day = available / days_left if available > 0 else ZERO
    recent = period_totals(conv, today - timedelta(days=29), today)["expense"] / 30
    if available <= 0:
        level = "danger"
    elif recent > 0 and per_day < recent * Decimal("0.8"):
        level = "warn"
    else:
        level = "ok"
    return {"next": nxt, "last": last_pay_date(today, s), "days_left": days_left, "balance": balance,
            "goals_saved": saved, "obligations": oblig, "items": items, "available": available,
            "per_day": per_day, "recent_per_day": recent, "level": level,
            "excluded_goals": s.payday_exclude_goals}


def cushion(today: date, conv: Converter | None = None) -> dict | None:
    """На сколько месяцев хватит денег при обычных расходах (среднее за 3 последних полных месяца)."""
    conv = conv or Converter()
    totals = []
    for i in (1, 2, 3):
        m = add_months(month_start(today), -i)
        totals.append(period_totals(conv, m, month_end(m))["expense"])
    spent = [t for t in totals if t > 0]
    if not spent:
        return None
    avg = sum(spent, ZERO) / len(spent)
    balance = max(ZERO, total_balance(conv))
    return {"months": balance / avg, "avg": avg, "balance": balance, "based_on": len(spent)}
