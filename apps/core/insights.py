"""Финансовые рекомендации — только на основе реальных данных пользователя."""
from datetime import timedelta
from decimal import Decimal

from apps.budgets.services import alerts as budget_alerts
from apps.core.dateutils import add_months, month_start
from apps.core.services import ZERO, Converter, expense_by_category, period_totals


def build(today, conv: Converter, fmt) -> list[dict]:
    """fmt(amount) -> строка с валютой."""
    from apps.goals.models import Goal
    from apps.recurring.models import RecurringPayment
    from apps.transactions.models import Transaction

    tips = []
    if not Transaction.objects.exists():
        return [{"level": "info", "icon": "sparkles",
                 "text": "Добавьте первые операции — и здесь появятся персональные рекомендации."}]

    start = month_start(today)
    cur = period_totals(conv, start, today)
    prev_start = add_months(start, -1)
    prev_same = period_totals(conv, prev_start, add_months(today, -1))  # тот же день прошлого месяца

    if cur["income"] > 0:
        rate = cur["savings_rate"]
        if rate < 0:
            tips.append({"level": "danger", "icon": "triangle-alert",
                         "text": f"В этом месяце расходы превышают доходы на {fmt(-cur['net'])}."})
        elif rate < 10:
            tips.append({"level": "warning", "icon": "circle-alert",
                         "text": f"Норма сбережений {rate:.0f}% — ниже ориентира в 10–20%. Проверьте крупные категории."})
        elif rate >= 20:
            tips.append({"level": "success", "icon": "trophy",
                         "text": f"Отлично: вы откладываете {rate:.0f}% доходов этого месяца."})

    if prev_same["expense"] > 0 and cur["expense"] > prev_same["expense"] * Decimal("1.2"):
        diff = (cur["expense"] / prev_same["expense"] - 1) * 100
        tips.append({"level": "warning", "icon": "trending-up",
                     "text": f"Расходы к этому дню месяца на {diff:.0f}% больше, чем в прошлом месяце."})

    cats = expense_by_category(conv, start, today)
    if cats and cats[0]["share"] > 35 and cur["expense"] > 0:
        tips.append({"level": "info", "icon": "chart-pie",
                     "text": f"Категория «{cats[0]['name']}» — {cats[0]['share']:.0f}% расходов месяца "
                             f"({fmt(cats[0]['amount'])})."})

    for a in budget_alerts(today, conv)[:3]:
        word = "превышен" if a["level"] == "over" else "почти исчерпан"
        tips.append({"level": "danger" if a["level"] == "over" else "warning", "icon": "bell",
                     "text": f"Бюджет «{a['title']}» {word}: {a['pct']}% ({fmt(a['spent'])} из {fmt(a['limit'])})."})

    for g in Goal.objects.prefetch_related("contributions"):
        if g.is_done:
            continue
        if g.is_overdue:
            tips.append({"level": "warning", "icon": "flag",
                         "text": f"Срок цели «{g.name}» истёк, выполнено {g.percent}%."})
        elif g.monthly_needed:
            tips.append({"level": "info", "icon": "target",
                         "text": f"Чтобы успеть к цели «{g.name}», откладывайте ≈ "
                                 f"{g.monthly_needed:,.0f} {g.currency} в месяц.".replace(",", " ")})
            break

    soon = RecurringPayment.objects.filter(is_active=True, type="expense",
                                           next_date__range=(today, today + timedelta(days=7)))
    if soon:
        total = sum((conv.convert(p.amount, p.account.currency, conv.base) for p in soon.select_related("account")), ZERO)
        tips.append({"level": "info", "icon": "repeat",
                     "text": f"В ближайшие 7 дней запланировано платежей: {soon.count()} на {fmt(total)}."})
    if not tips:
        tips.append({"level": "success", "icon": "check",
                     "text": "Всё в порядке: тревожных сигналов по расходам и бюджету нет."})
    return tips
