from datetime import date, timedelta

from django.shortcuts import render
from django.utils import timezone

from apps.core.dateutils import period_range, previous_range, shift_anchor
from apps.core.models import AppSettings
from apps.core.services import ZERO, Converter, expense_by_category, group_base, monthly_series, period_totals
from apps.transactions.models import Transaction

PERIODS = [("week", "Неделя"), ("month", "Месяц"), ("quarter", "Квартал"), ("year", "Год"),
           ("custom", "Свой период")]


def _d(v, default=None):
    try:
        return date.fromisoformat(v)
    except (TypeError, ValueError):
        return default


def _f(x):
    return float(round(x, 2))


def _delta(cur, prev):
    if prev and prev != 0:
        return float((cur - prev) / abs(prev) * 100)
    return None


def build_analytics(params):
    """Показатели за выбранный период и сравнение с предыдущим."""
    s = AppSettings.get()
    conv = Converter()
    today = timezone.localdate()
    period = params.get("period") if params.get("period") in dict(PERIODS) else "month"
    anchor = _d(params.get("d"), today)
    cs, ce = _d(params.get("start")), _d(params.get("end"))
    if period == "custom" and not (cs and ce):
        cs, ce = today - timedelta(days=29), today
    start, end = period_range(period, anchor, s.week_start, cs, ce)
    pstart, pend = previous_range(period, start, end, s.week_start)

    cur, prev = period_totals(conv, start, end), period_totals(conv, pstart, pend)
    qs = Transaction.objects.filter(date__range=(start, end))
    exp_qs = qs.filter(type="expense")
    n_exp = exp_qs.count()
    avg_expense = cur["expense"] / n_exp if n_exp else ZERO

    # динамика: по дням для коротких периодов, по месяцам для длинных
    days = (end - start).days + 1
    by_day = period in ("week", "month") or (period == "custom" and days <= 62)
    labels, inc_s, exp_s = [], [], []
    if by_day:
        inc = group_base(qs.filter(type="income"), conv, "date")
        exp = group_base(exp_qs, conv, "date")
        d = start
        while d <= end:
            labels.append(d.strftime("%d.%m"))
            inc_s.append(_f(inc.get(d, ZERO)))
            exp_s.append(_f(exp.get(d, ZERO)))
            d += timedelta(days=1)
    else:
        for row in monthly_series(conv, start, end):
            labels.append(f"{row['month']:%m.%Y}")
            inc_s.append(_f(row["income"]))
            exp_s.append(_f(row["expense"]))

    cats = expense_by_category(conv, start, end)
    prev_cats = {c["id"]: c["amount"] for c in expense_by_category(conv, pstart, pend)}
    for c in cats:
        c["prev"] = prev_cats.get(c["id"], ZERO)
        c["delta"] = _delta(c["amount"], c["prev"])

    return {
        "period": period, "periods": PERIODS, "start": start, "end": end, "pstart": pstart, "pend": pend,
        "anchor": anchor, "cur": cur, "prev": prev, "n_exp": n_exp, "avg_expense": avg_expense, "conv": conv,
        "tx_count": qs.count(), "days": days,
        "avg_day": cur["expense"] / days if days else ZERO,
        "deltas": {k: _delta(cur[k], prev[k]) for k in ("income", "expense", "net")},
        "cats": cats,
        "charts": {
            "flow": {"labels": labels, "income": inc_s, "expense": exp_s},
            "cats": {"labels": [c["name"] for c in cats], "values": [_f(c["amount"]) for c in cats],
                     "colors": [c["color"] for c in cats]},
        },
        "prev_anchor": shift_anchor(period, anchor, -1), "next_anchor": shift_anchor(period, anchor, 1),
        "ratio": cur["expense_ratio"],
    }


def analytics_index(request):
    ctx = build_analytics(request.GET)
    from apps.core.constants import CURRENCY_SYMBOLS
    ctx["chart_payload"] = {"currency": CURRENCY_SYMBOLS[ctx["conv"].base], "charts": ctx["charts"]}
    ctx["conv"] = None
    return render(request, "analytics/index.html", ctx)
