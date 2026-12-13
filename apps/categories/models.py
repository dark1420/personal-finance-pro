from django.db import models


class Category(models.Model):
    INCOME, EXPENSE, SAVING = "income", "expense", "saving"
    TYPES = [(INCOME, "Доход"), (EXPENSE, "Расход"), (SAVING, "Накопление")]

    name = models.CharField("Название", max_length=80)
    type = models.CharField("Тип", max_length=7, choices=TYPES, default=EXPENSE)
    icon = models.CharField("Иконка", max_length=40, default="tag")
    color = models.CharField("Цвет", max_length=7, default="#635BFF")
    is_return = models.BooleanField(
        "Возврат из накоплений", default=False,
        help_text="Только для накоплений: деньги возвращаются на счёт. Иначе деньги уходят со счёта в накопления.")
    is_default = models.BooleanField(default=False)
    is_active = models.BooleanField("Показывать в списках", default=True)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["type", "sort_order", "name"]
        verbose_name = "Категория"
        verbose_name_plural = "Категории"
        constraints = [models.UniqueConstraint(fields=["name", "type"], name="uniq_category_name_type")]

    def __str__(self):
        return self.name
