from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import models

from apps.core.constants import CURRENCIES


class Account(models.Model):
    CASH, CARD, BANK, SAVINGS, OTHER = "cash", "card", "bank", "savings", "other"
    TYPES = [(CASH, "Наличные"), (CARD, "Банковская карта"), (BANK, "Банковский счёт"),
             (SAVINGS, "Сберегательный счёт"), (OTHER, "Другой счёт")]
    TYPE_ICONS = {CASH: "banknote", CARD: "credit-card", BANK: "landmark", SAVINGS: "piggy-bank", OTHER: "wallet"}

    name = models.CharField("Название", max_length=80)
    type = models.CharField("Тип", max_length=8, choices=TYPES, default=CARD)
    currency = models.CharField("Валюта", max_length=3, choices=CURRENCIES, default="UZS")
    initial_balance = models.DecimalField("Начальный остаток", max_digits=16, decimal_places=2, default=Decimal(0))
    color = models.CharField("Цвет", max_length=7, default="#635BFF")
    is_active = models.BooleanField("Показывать в списках", default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-is_active", "name"]
        verbose_name = "Счёт"
        verbose_name_plural = "Счета"

    def __str__(self):
        return f"{self.name} ({self.currency})"

    @property
    def icon(self):
        return self.TYPE_ICONS.get(self.type, "wallet")


class Transfer(models.Model):
    """Перевод между собственными счетами. НЕ является доходом или расходом."""
    from_account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="transfers_out",
                                     verbose_name="Со счёта")
    to_account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="transfers_in",
                                   verbose_name="На счёт")
    amount = models.DecimalField("Сумма списания", max_digits=16, decimal_places=2)
    to_amount = models.DecimalField("Сумма зачисления", max_digits=16, decimal_places=2)
    date = models.DateField("Дата")
    note = models.CharField("Комментарий", max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-id"]
        verbose_name = "Перевод"
        verbose_name_plural = "Переводы"

    def clean(self):
        if self.from_account_id and self.from_account_id == self.to_account_id:
            raise ValidationError("Счета отправления и получения должны отличаться.")
        if self.amount is not None and self.amount <= 0:
            raise ValidationError("Сумма должна быть больше нуля.")
