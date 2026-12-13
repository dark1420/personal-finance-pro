from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from decimal import Decimal
from django.db import models
from django.db.models.signals import post_delete
from django.dispatch import receiver


class Transaction(models.Model):
    INCOME, EXPENSE, SAVING = "income", "expense", "saving"
    TYPES = [(INCOME, "Доход"), (EXPENSE, "Расход"), (SAVING, "Накопление")]
    PAYMENT_METHODS = [("cash", "Наличные"), ("card", "Карта"), ("bank", "Банковский перевод"),
                       ("online", "Онлайн-платёж"), ("other", "Другое")]

    title = models.CharField("Название", max_length=150)
    amount = models.DecimalField("Сумма", max_digits=16, decimal_places=2,
                                 validators=[MinValueValidator(Decimal("0.01"))])
    type = models.CharField("Тип", max_length=7, choices=TYPES, default=EXPENSE)
    category = models.ForeignKey("categories.Category", on_delete=models.PROTECT, related_name="transactions",
                                 verbose_name="Категория")
    date = models.DateField("Дата")
    account = models.ForeignKey("accounts.Account", on_delete=models.PROTECT, related_name="transactions",
                                verbose_name="Счёт")
    payment_method = models.CharField("Способ оплаты", max_length=10, choices=PAYMENT_METHODS, default="card")
    comment = models.TextField("Комментарий", blank=True)
    receipt = models.FileField("Фото или файл чека", upload_to="receipts/%Y/%m/", blank=True)
    is_recurring = models.BooleanField("Повторяющаяся операция", default=False)
    recurring_source = models.ForeignKey("recurring.RecurringPayment", null=True, blank=True,
                                         on_delete=models.SET_NULL, related_name="transactions")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-id"]
        verbose_name = "Транзакция"
        verbose_name_plural = "Транзакции"
        indexes = [models.Index(fields=["date"]), models.Index(fields=["type", "date"])]

    def __str__(self):
        return f"{self.title} {self.amount}"

    def clean(self):
        if self.category_id and self.type and self.category.type != self.type:
            raise ValidationError({"category": "Тип категории не совпадает с типом операции."})

    @property
    def signed_amount(self):
        """Влияние на баланс счёта: доход и возврат из накоплений плюс, остальное минус."""
        if self.type == self.INCOME or (self.type == self.SAVING and self.category.is_return):
            return self.amount
        return -self.amount


# Файл чека удаляется вместе с операцией. При полной замене данных (импорт, удаление всего) файлы не трогаем.
_keep_files = {"depth": 0}


class keep_receipt_files:
    """Контекст: удаление записей не удаляет файлы чеков."""

    def __enter__(self):
        _keep_files["depth"] += 1

    def __exit__(self, *exc):
        _keep_files["depth"] -= 1


@receiver(post_delete, sender=Transaction)
def _delete_receipt_file(sender, instance, **kwargs):
    if instance.receipt and not _keep_files["depth"]:
        instance.receipt.storage.delete(instance.receipt.name)
