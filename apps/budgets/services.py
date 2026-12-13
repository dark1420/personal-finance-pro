from decimal import Decimal

from apps.core.dateutils import month_end, month_start
from apps.core.models import AppSettings
from apps.core.services import ZERO, Converter, group_base

from .models import Budget


def _spent(conv, month):
    from apps.transactions.models import Transaction
    qs = Transaction.objects.filter(type="expense", date__range=(month_start(month), month_end(month)))
    return qs, group_base(qs, conv, "category")


def _state(pct, threshold):
    if pct >= 100:
        return "over"
    if pct >= threshold:
        return "warn"
    return "ok"


def month_status(month, conv: Converter | None = None) -> dict | None:
    """Статус бюджета месяца: общий лимит, факт, лимиты по категориям. None — если бюджет не задан."""
    month = month_start(month)
    budget = Budget.objects.filter(month=month).prefetch_related("limits__category").first()
    if not budget:
        return None
    conv = conv or Converter()
    threshold = AppSettings.get().warn_threshold
    qs, by_cat = _spent(conv, month)
    total_spent = sum(by_cat.values(), ZERO)

    total_limit = budget.total_limit

    rows = []
    for lim in budget.limits.all():
        spent = by_cat.get(lim.category_id, ZERO)
        pct = (spent / lim.limit * 100) if lim.limit else ZERO
        rows.append({"limit_obj": lim, "category": lim.category, "limit": lim.limit, "spent": spent,
                     "left": lim.limit - spent, "pct": pct, "bar": min(100, int(pct)),
                     "state": _state(pct, threshold)})
    rows.sort(key=lambda r: r["pct"], reverse=True)
    planned_cats = {r["category"].id for r in rows}
    unplanned = sum((v for k, v in by_cat.items() if k not in planned_cats), ZERO)
    pct_total = (total_spent / total_limit * 100) if total_limit else ZERO
    return {
        "budget": budget, "total_limit": total_limit, "spent": total_spent,
        "left": total_limit - total_spent, "pct": pct_total, "bar": min(100, int(pct_total)),
        "state": _state(pct_total, threshold) if total_limit else "ok",
        "rows": rows, "unplanned": unplanned, "planned_sum": sum((r["limit"] for r in rows), ZERO),
        "threshold": threshold,
    }


def alerts(today, conv: Converter | None = None) -> list[dict]:
    """Предупреждения по бюджету текущего месяца: превышения и приближение к лимиту."""
    st = month_status(today, conv)
    if not st:
        return []
    out = []
    if st["total_limit"] and st["state"] != "ok":
        out.append({"level": st["state"], "title": "Общий бюджет месяца", "pct": int(st["pct"]),
                    "spent": st["spent"], "limit": st["total_limit"]})
    for r in st["rows"]:
        if r["state"] != "ok":
            out.append({"level": r["state"], "title": r["category"].name, "pct": int(r["pct"]),
                        "spent": r["spent"], "limit": r["limit"]})
    return out

