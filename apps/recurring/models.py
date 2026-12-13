from datetime import date, timedelta
from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models

from apps.core.dateutils import add_months


class RecurringPayment(models.Model):
    FREQUENCIES = [("daily", "Ежедневно"), ("weekly", "Еженедельно"), ("biweekly", "Раз в 2 недели"),
                   ("monthly", "Ежемесячно"), ("quarterly", "Ежеквартально"), ("yearly", "Ежегодно")]
    TYPES = [("income", "Доход"), ("expense", "Расход"), ("saving", "Накопление")]

    title = models.CharField("Название", max_length=150)
    amount = models.DecimalField("Сумма", max_digits=16, decimal_places=2,
                                 validators=[MinValueValidator(Decimal("0.01"))])
    type = models.CharField("Тип", max_length=7, choices=TYPES, default="expense")
    category = models.ForeignKey("categories.Category", on_delete=models.PROTECT, related_name="recurring",
                                 verbose_name="Категория")
    account = models.ForeignKey("accounts.Account", on_delete=models.PROTECT, related_name="recurring",
                                verbose_name="Счёт")
    payment_method = models.CharField("Способ оплаты", max_length=10,
                                      choices=[("cash", "Наличные"), ("card", "Карта"), ("bank", "Банковский перевод"),
                                               ("online", "Онлайн-платёж"), ("other", "Другое")], default="card")
    frequency = models.CharField("Периодичность", max_length=10, choices=FREQUENCIES, default="monthly")
    next_date = models.DateField("Дата следующей операции")
    anchor_day = models.PositiveSmallIntegerField(default=1)
    end_date = models.DateField("Действует до", null=True, blank=True)
    auto_post = models.BooleanField("Проводить автоматически", default=True,
                                    help_text="Если выключено — платёж только напоминает о себе, "
                                              "а провести его нужно кнопкой.")
    is_active = models.BooleanField("Активен", default=True)
    comment = models.CharField("Комментарий", max_length=200, blank=True)

    class Meta:
        ordering = ["next_date", "title"]
        verbose_name = "Повторяющийся платёж"
        verbose_name_plural = "Повторяющиеся платежи"

    def __str__(self):
        return self.title

    def following(self, d: date) -> date:
        """Дата, следующая за d согласно периодичности."""
        f = self.frequency
        if f == "daily":
            return d + timedelta(days=1)
        if f == "weekly":
            return d + timedelta(days=7)
        if f == "biweekly":
            return d + timedelta(days=14)
        step = {"monthly": 1, "quarterly": 3, "yearly": 12}[f]
        return add_months(d, step, day=self.anchor_day or d.day)

    @property
    def is_due(self):
        from django.utils import timezone
        return self.is_active and self.next_date <= timezone.localdate()

    def post_one(self):
        """Создаёт транзакцию на next_date и сдвигает next_date. Возвращает транзакцию."""
        from apps.transactions.models import Transaction
        tx = Transaction.objects.create(
            title=self.title, amount=self.amount, type=self.type, category=self.category,
            date=self.next_date, account=self.account, payment_method=self.payment_method,
            comment=self.comment, is_recurring=True, recurring_source=self)
        from apps.goals.services import sync_auto_save
        sync_auto_save(tx)
        self.next_date = self.following(self.next_date)
        if self.end_date and self.next_date > self.end_date:
            self.is_active = False
        self.save(update_fields=["next_date", "is_active"])
        return tx


def process_due(today: date) -> int:
    """Проводит все наступившие автоплатежи (с догоняющими периодами). Возвращает число созданных транзакций."""
    created = 0
    for rp in RecurringPayment.objects.filter(is_active=True, auto_post=True, next_date__lte=today):
        guard = 0
        while rp.is_active and rp.next_date <= today and guard < 400:
            if rp.end_date and rp.next_date > rp.end_date:
                rp.is_active = False
                rp.save(update_fields=["is_active"])
                break
            rp.post_one()
            created += 1
            guard += 1
    return created
