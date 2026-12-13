from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models


class Budget(models.Model):
    """Бюджет на месяц (суммы — в основной валюте приложения)."""
    month = models.DateField("Месяц", unique=True, help_text="Первое число месяца")
    total_limit = models.DecimalField("Общий лимит расходов", max_digits=16, decimal_places=2,
                                      default=Decimal(0), validators=[MinValueValidator(Decimal(0))])

    class Meta:
        ordering = ["-month"]
        verbose_name = "Бюджет"
        verbose_name_plural = "Бюджеты"

    def __str__(self):
        return f"Бюджет {self.month:%m.%Y}"


class CategoryLimit(models.Model):
    budget = models.ForeignKey(Budget, on_delete=models.CASCADE, related_name="limits")
    category = models.ForeignKey("categories.Category", on_delete=models.CASCADE, related_name="budget_limits",
                                 verbose_name="Категория")
    limit = models.DecimalField("Лимит", max_digits=16, decimal_places=2,
                                validators=[MinValueValidator(Decimal("0.01"))])

    class Meta:
        ordering = ["category__name"]
        constraints = [models.UniqueConstraint(fields=["budget", "category"], name="uniq_budget_category")]
