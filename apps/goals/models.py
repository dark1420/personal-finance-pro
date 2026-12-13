import math
from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone

from apps.core.constants import CURRENCIES
from apps.core.dateutils import add_months


class Goal(models.Model):
    name = models.CharField("Название", max_length=120)
    target_amount = models.DecimalField("Целевая сумма", max_digits=16, decimal_places=2,
                                        validators=[MinValueValidator(Decimal("0.01"))])
    currency = models.CharField("Валюта", max_length=3, choices=CURRENCIES, default="UZS")
    deadline = models.DateField("Дата достижения", null=True, blank=True)
    icon = models.CharField("Иконка", max_length=40, default="target")
    color = models.CharField("Цвет", max_length=7, default="#635BFF")
    note = models.CharField("Заметка", max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["deadline", "name"]
        verbose_name = "Цель"
        verbose_name_plural = "Цели"

    def __str__(self):
        return self.name

    @property
    def current(self) -> Decimal:
        return sum((c.amount for c in self.contributions.all()), Decimal(0))

    @property
    def percent(self) -> int:
        if not self.target_amount:
            return 0
        return max(0, min(100, int(self.current / self.target_amount * 100)))

    @property
    def remaining(self) -> Decimal:
        return max(Decimal(0), self.target_amount - self.current)

    @property
    def is_done(self) -> bool:
        return self.current >= self.target_amount

    @property
    def months_left(self):
        if not self.deadline:
            return None
        today = timezone.localdate()
        if self.deadline <= today:
            return 0
        return max(1, math.ceil((self.deadline - today).days / 30.4375))

    @property
    def monthly_needed(self):
        """Сколько нужно откладывать в месяц, чтобы успеть к дедлайну."""
        ml = self.months_left
        if ml is None or self.is_done:
            return None
        if ml == 0:
            return self.remaining
        return (self.remaining / ml).quantize(Decimal("0.01"))

    @property
    def is_overdue(self):
        return bool(self.deadline and self.deadline < timezone.localdate() and not self.is_done)


class GoalContribution(models.Model):
    goal = models.ForeignKey(Goal, on_delete=models.CASCADE, related_name="contributions")
    amount = models.DecimalField("Сумма", max_digits=16, decimal_places=2,
                                 help_text="Положительная — пополнение, отрицательная — снятие")
    date = models.DateField("Дата")
    note = models.CharField("Комментарий", max_length=200, blank=True)
    source_tx = models.ForeignKey("transactions.Transaction", null=True, blank=True, on_delete=models.CASCADE,
                                  related_name="goal_contributions",
                                  help_text="Операция, из-за которой деньги отложены автоматически")

    class Meta:
        ordering = ["-date", "-id"]
