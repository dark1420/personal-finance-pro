"""Автоматическое откладывание части дохода в выбранную цель."""
from decimal import ROUND_HALF_UP, Decimal

from apps.core.constants import AUTOSAVE_INCOME
from apps.core.models import AppSettings
from apps.core.services import Converter

from .models import GoalContribution


def sync_auto_save(tx, create_if_missing: bool = True):
    """Создаёт, обновляет или удаляет пополнение цели, связанное с доходом «Зарплата», «Аванс» или «Премия».

    Откладывается процент от суммы дохода (настройки → «Зарплата»). Запись привязана к операции:
    при удалении операции пополнение цели удаляется вместе с ней.
    """
    s = AppSettings.get()
    existing = GoalContribution.objects.filter(source_tx=tx).first()
    eligible = bool(tx.type == "income" and s.auto_save_percent and s.auto_save_goal_id
                    and tx.category.name in AUTOSAVE_INCOME)
    if not eligible:
        if existing:
            existing.delete()
        return None
    if existing is None and not create_if_missing:
        return None
    goal = s.auto_save_goal
    part = tx.amount * Decimal(s.auto_save_percent) / Decimal(100)
    amount = Converter().convert(part, tx.account.currency, goal.currency).quantize(Decimal("0.01"), ROUND_HALF_UP)
    if amount <= 0:
        return None
    obj, _ = GoalContribution.objects.update_or_create(
        source_tx=tx,
        defaults={"goal": goal, "amount": amount, "date": tx.date,
                  "note": f"Автоматически {s.auto_save_percent}% от «{tx.title}»"[:200]})
    return obj
