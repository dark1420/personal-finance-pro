from datetime import date
from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone

ZERO = Decimal(0)


class Debt(models.Model):
    """Долг между вами и знакомым. Ведётся отдельно и не меняет баланс счетов."""
    OWE_ME, I_OWE = "owe_me", "i_owe"
    DIRECTIONS = [(OWE_ME, "Мне должны"), (I_OWE, "Я должен")]

    person = models.CharField("Кто", max_length=100)
    direction = models.CharField("Направление", max_length=6, choices=DIRECTIONS, default=OWE_ME)
    amount = models.DecimalField("Сумма долга", max_digits=16, decimal_places=2,
                                 validators=[MinValueValidator(Decimal("0.01"))])
    date = models.DateField("Дата займа")
    due_date = models.DateField("Вернуть до", null=True, blank=True)
    note = models.CharField("Заметка", max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["due_date", "person"]
        verbose_name = "Долг"
        verbose_name_plural = "Долги"

    def __str__(self):
        return f"{self.person}: {self.amount}"

    @property
    def paid(self) -> Decimal:
        return sum((p.amount for p in self.payments.all()), ZERO)

    @property
    def remaining(self) -> Decimal:
        return max(ZERO, self.amount - self.paid)

    @property
    def is_closed(self) -> bool:
        return self.remaining <= 0

    @property
    def percent(self) -> int:
        return max(0, min(100, int(self.paid / self.amount * 100))) if self.amount else 0

    @property
    def is_overdue(self) -> bool:
        return bool(self.due_date and not self.is_closed and self.due_date < timezone.localdate())

    @property
    def days_left(self) -> int | None:
        if not self.due_date or self.is_closed:
            return None
        return (self.due_date - timezone.localdate()).days


class DebtPayment(models.Model):
    debt = models.ForeignKey(Debt, on_delete=models.CASCADE, related_name="payments")
    amount = models.DecimalField("Сумма", max_digits=16, decimal_places=2,
                                 validators=[MinValueValidator(Decimal("0.01"))])
    date = models.DateField("Дата")
    note = models.CharField("Комментарий", max_length=200, blank=True)

    class Meta:
        ordering = ["-date", "-id"]
        verbose_name = "Возврат долга"
        verbose_name_plural = "Возвраты долгов"
