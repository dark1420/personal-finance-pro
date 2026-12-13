"""Финансовые расчёты. Все агрегаты считаются в основной валюте через Converter.

Переводы между своими счетами (Transfer) НЕ участвуют в доходах/расходах — только в балансах счетов.
"""
from collections import defaultdict
from decimal import Decimal

from django.db.models import F, Sum
from django.db.models.functions import TruncMonth

from .dateutils import add_months, month_end, month_start
from .models import AppSettings, ExchangeRate

ZERO = Decimal(0)


class Converter:
    """Конвертация валют по сохранённым (ручным) курсам. 1 ед. валюты = rate_uzs сум."""

    def __init__(self, base: str | None = None):
        self.base = base or AppSettings.get().base_currency
        self.rates = {r.code: r.rate_uzs for r in ExchangeRate.objects.all()}
        self.rates.setdefault("UZS", Decimal(1))

    def convert(self, amount, frm: str, to: str) -> Decimal:
        amount = Decimal(amount or 0)
        if frm == to:
            return amount
        return amount * self.rates.get(frm, Decimal(1)) / self.rates.get(to, Decimal(1))

    def to_base(self, amount, ccy: str) -> Decimal:
        return self.convert(amount, ccy, self.base)


def sum_base(qs, conv: Converter) -> Decimal:
    total = ZERO
    for r in qs.order_by().values("account__currency").annotate(s=Sum("amount")):
        total += conv.to_base(r["s"], r["account__currency"])
    return total


def group_base(qs, conv: Converter, key) -> dict:
    """Суммы транзакций в основной валюте, сгруппированные по ключу (имя поля или выражение)."""
    expr = F(key) if isinstance(key, str) else key
    out = defaultdict(lambda: ZERO)
    rows = qs.annotate(grp=expr).order_by().values("grp", "account__currency").annotate(s=Sum("amount"))
    for r in rows:
        out[r["grp"]] += conv.to_base(r["s"], r["account__currency"])
    return out


def account_balances(conv: Converter) -> list[dict]:
    from apps.accounts.models import Account, Transfer
    from apps.transactions.models import Transaction

    def agg(qs, group, field="amount"):
        return {r[group]: r["s"] for r in qs.order_by().values(group).annotate(s=Sum(field))}

    inc = agg(Transaction.objects.filter(type="income"), "account")
    exp = agg(Transaction.objects.filter(type="expense"), "account")
    sav_out = agg(Transaction.objects.filter(type="saving", category__is_return=False), "account")
    sav_back = agg(Transaction.objects.filter(type="saving", category__is_return=True), "account")
    t_out = agg(Transfer.objects.all(), "from_account")
    t_in = agg(Transfer.objects.all(), "to_account", "to_amount")
    rows = []
    for a in Account.objects.all():
        bal = (a.initial_balance + inc.get(a.id, ZERO) - exp.get(a.id, ZERO) - sav_out.get(a.id, ZERO)
               + sav_back.get(a.id, ZERO) - t_out.get(a.id, ZERO) + t_in.get(a.id, ZERO))
        rows.append({"account": a, "balance": bal, "base": conv.to_base(bal, a.currency),
                     "income": inc.get(a.id, ZERO), "expense": exp.get(a.id, ZERO)})
    return rows


def total_balance(conv: Converter, rows=None) -> Decimal:
    rows = rows if rows is not None else account_balances(conv)
    return sum((r["base"] for r in rows), ZERO)


def savings_net(conv: Converter, start=None, end=None) -> Decimal:
    """Сколько денег ушло в накопления (с учётом возвратов). Это не расход: баланс уменьшается, расходы нет."""
    from apps.transactions.models import Transaction
    qs = Transaction.objects.filter(type="saving")
    if start is not None:
        qs = qs.filter(date__range=(start, end))
    out = sum_base(qs.filter(category__is_return=False), conv)
    back = sum_base(qs.filter(category__is_return=True), conv)
    return out - back


def period_totals(conv: Converter, start, end) -> dict:
    from apps.transactions.models import Transaction
    qs = Transaction.objects.filter(date__range=(start, end))
    income = sum_base(qs.filter(type="income"), conv)
    expense = sum_base(qs.filter(type="expense"), conv)
    net = income - expense
    return {"income": income, "expense": expense, "net": net, "saved": savings_net(conv, start, end),
            "savings_rate": (net / income * 100) if income > 0 else None,
            "expense_ratio": (expense / income * 100) if income > 0 else None}


def monthly_series(conv: Converter, start, end) -> list[dict]:
    """Доходы/расходы по каждому месяцу в диапазоне (включая пустые)."""
    from apps.transactions.models import Transaction
    from .dateutils import months_between
    qs = Transaction.objects.filter(date__range=(start, end))
    inc = group_base(qs.filter(type="income"), conv, TruncMonth("date"))
    exp = group_base(qs.filter(type="expense"), conv, TruncMonth("date"))
    out = []
    for m in months_between(start, end):
        i, e = inc.get(m, ZERO), exp.get(m, ZERO)
        out.append({"month": m, "income": i, "expense": e, "net": i - e})
    return out


def expense_by_category(conv: Converter, start, end) -> list[dict]:
    from apps.categories.models import Category
    from apps.transactions.models import Transaction
    data = group_base(Transaction.objects.filter(type="expense", date__range=(start, end)), conv, "category")
    cats = {c.id: c for c in Category.objects.filter(id__in=list(data))}
    rows = [{"id": i, "name": cats[i].name, "color": cats[i].color, "icon": cats[i].icon, "amount": v}
            for i, v in data.items() if i in cats]
    rows.sort(key=lambda r: r["amount"], reverse=True)
    total = sum((r["amount"] for r in rows), ZERO)
    for r in rows:
        r["share"] = (r["amount"] / total * 100) if total else ZERO
    return rows


def balance_history(conv: Converter, today, months: int = 12) -> list[dict]:
    """Баланс на конец каждого из последних месяцев (текущий месяц — актуальный баланс)."""
    from apps.transactions.models import Transaction
    now_total = total_balance(conv)
    first = add_months(month_start(today), -(months - 1))
    qs = Transaction.objects.filter(date__gte=first)
    inc = group_base(qs.filter(type="income"), conv, TruncMonth("date"))
    exp = group_base(qs.filter(type="expense"), conv, TruncMonth("date"))
    sav = group_base(qs.filter(type="saving", category__is_return=False), conv, TruncMonth("date"))
    back = group_base(qs.filter(type="saving", category__is_return=True), conv, TruncMonth("date"))
    pts, running = [], now_total
    cur = month_start(today)
    for _ in range(months):
        pts.append({"month": cur, "balance": running})
        running -= inc.get(cur, ZERO) - exp.get(cur, ZERO) - sav.get(cur, ZERO) + back.get(cur, ZERO)
        cur = add_months(cur, -1)
    pts.reverse()
    return pts


def avg_daily_expense(conv: Converter, today) -> Decimal:
    """Средний ежедневный расход за текущий месяц (по прошедшим дням месяца)."""
    start = month_start(today)
    totals = period_totals(conv, start, today)
    return totals["expense"] / today.day


def top_expenses(start, end, limit=10):
    from apps.transactions.models import Transaction
    conv = Converter()
    items = list(Transaction.objects.filter(type="expense", date__range=(start, end))
                 .select_related("category", "account").order_by("-amount")[:50])
    for t in items:
        t.base_amount = conv.to_base(t.amount, t.account.currency)
    items.sort(key=lambda t: t.base_amount, reverse=True)
    return items[:limit]


def full_month_range(d):
    return month_start(d), month_end(d)
