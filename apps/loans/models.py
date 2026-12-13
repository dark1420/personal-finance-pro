import math
from datetime import date
from decimal import Decimal

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

from apps.core.dateutils import add_months

ZERO = Decimal(0)


class Loan(models.Model):
    """Кредит или рассрочка: ежемесячные платежи до полного погашения."""
    KINDS = [("credit", "Кредит"), ("installment", "Рассрочка"), ("other", "Другое")]

    name = models.CharField("Название", max_length=120, help_text="Например: кредит на машину, рассрочка на телефон")
    kind = models.CharField("Вид", max_length=12, choices=KINDS, default="credit")
    total_amount = models.DecimalField("Всего к выплате", max_digits=16, decimal_places=2,
                                       validators=[MinValueValidator(Decimal("0.01"))],
                                       help_text="Сумма всех платежей вместе с процентами")
    monthly_payment = models.DecimalField("Платёж в месяц", max_digits=16, decimal_places=2,
                                          validators=[MinValueValidator(Decimal("0.01"))])
    first_payment_date = models.DateField("Дата первого платежа",
                                          help_text="Следующие платежи приходятся на то же число каждого месяца")
    already_paid = models.DecimalField("Уже выплачено до начала учёта", max_digits=16, decimal_places=2,
                                       default=ZERO, validators=[MinValueValidator(ZERO)])
    note = models.CharField("Заметка", max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "Кредит или рассрочка"
        verbose_name_plural = "Кредиты и рассрочки"

    def __str__(self):
        return self.name

    # --- расчёты ---
    @property
    def paid(self) -> Decimal:
        return self.already_paid + sum((p.amount for p in self.payments.all()), ZERO)

    @property
    def remaining(self) -> Decimal:
        return max(ZERO, self.total_amount - self.paid)

    @property
    def percent(self) -> int:
        if not self.total_amount:
            return 0
        return max(0, min(100, int(self.paid / self.total_amount * 100)))

    @property
    def is_closed(self) -> bool:
        return self.remaining <= 0

    @property
    def periods_paid(self) -> int:
        """Сколько полных ежемесячных платежей уже закрыто."""
        return int(self.paid // self.monthly_payment) if self.monthly_payment else 0

    @property
    def payments_left(self) -> int:
        if self.is_closed or not self.monthly_payment:
            return 0
        return math.ceil(self.remaining / self.monthly_payment)

    @property
    def next_due(self) -> date | None:
        if self.is_closed:
            return None
        return add_months(self.first_payment_date, self.periods_paid)

    @property
    def next_amount(self) -> Decimal:
        """Сколько платить в ближайший раз (последний платёж может быть меньше)."""
        if self.is_closed:
            return ZERO
        in_period = self.paid - self.periods_paid * self.monthly_payment  # уже внесено сверх закрытых периодов
        return min(self.monthly_payment - in_period, self.remaining)

    @property
    def close_date(self) -> date | None:
        if self.is_closed:
            return None
        return add_months(self.first_payment_date, self.periods_paid + self.payments_left - 1)

    @property
    def is_overdue(self) -> bool:
        nd = self.next_due
        return bool(nd and nd < timezone.localdate())

    def dues_before(self, end: date) -> list[tuple[date, Decimal]]:
        """Платежи, которые наступят строго раньше даты end (включая просроченные)."""
        out, left = [], self.remaining
        d, i = self.next_due, 0
        first_amount = self.next_amount
        while d and d < end and left > 0 and i < 60:
            amt = min(first_amount if i == 0 else self.monthly_payment, left)
            out.append((d, amt))
            left -= amt
            i += 1
            d = add_months(self.first_payment_date, self.periods_paid + i)
        return out


class LoanPayment(models.Model):
    loan = models.ForeignKey(Loan, on_delete=models.CASCADE, related_name="payments")
    amount = models.DecimalField("Сумма", max_digits=16, decimal_places=2,
                                 validators=[MinValueValidator(Decimal("0.01"))])
    date = models.DateField("Дата платежа")
    note = models.CharField("Комментарий", max_length=200, blank=True)
    transaction = models.OneToOneField("transactions.Transaction", null=True, blank=True,
                                       on_delete=models.SET_NULL, related_name="loan_payment")

    class Meta:
        ordering = ["-date", "-id"]
        verbose_name = "Платёж по кредиту"
        verbose_name_plural = "Платежи по кредитам"
