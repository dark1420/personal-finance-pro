from decimal import Decimal

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from .constants import CURRENCIES, DATE_FORMATS, THEMES, TIME_FORMATS, WEEK_START


class AppSettings(models.Model):
    """Единственная запись с настройками приложения."""
    base_currency = models.CharField("Основная валюта", max_length=3, choices=CURRENCIES, default="UZS")
    date_format = models.CharField("Формат даты", max_length=10, choices=DATE_FORMATS, default="d.m.Y")
    time_format = models.CharField("Формат времени", max_length=10, choices=TIME_FORMATS, default="H:i")
    week_start = models.PositiveSmallIntegerField("Первый день недели", choices=WEEK_START, default=0)
    theme = models.CharField("Тема", max_length=5, choices=THEMES, default="auto")
    warn_threshold = models.PositiveSmallIntegerField(
        "Предупреждать при использовании бюджета, %", default=80)
    auto_backup = models.BooleanField("Автоматическое резервное копирование", default=True)
    backup_interval_days = models.PositiveSmallIntegerField("Интервал копирования, дней", default=1)
    backup_keep = models.PositiveSmallIntegerField("Хранить автокопий, шт.", default=14)
    last_backup_at = models.DateTimeField(null=True, blank=True)
    last_recurring_run = models.DateField(null=True, blank=True)

    # --- Режим интерфейса ---
    simple_mode = models.BooleanField(
        "Простой режим", default=True,
        help_text="Прячет валюты и курсы, переводы между счетами, способ оплаты и лишние разделы.")
    show_tips = models.BooleanField("Показывать советы на дашборде", default=False)

    # --- Зарплата ---
    salary_day = models.PositiveSmallIntegerField(
        "День зарплаты", null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(31)],
        help_text="Число месяца. В коротких месяцах берётся последний день.")
    advance_day = models.PositiveSmallIntegerField(
        "День аванса", null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(31)],
        help_text="Если аванса нет, оставьте пустым.")
    payday_exclude_goals = models.BooleanField(
        "Не тратить деньги, отложенные в целях", default=True,
        help_text="Накопленное в целях вычитается из денег, доступных до зарплаты.")
    auto_save_percent = models.PositiveSmallIntegerField(
        "Откладывать с зарплаты, %", default=0, validators=[MaxValueValidator(100)],
        help_text="Процент от каждого дохода «Зарплата», «Аванс» и «Премия». 0 выключает.")
    auto_save_goal = models.ForeignKey("goals.Goal", null=True, blank=True, on_delete=models.SET_NULL,
                                       related_name="+", verbose_name="В какую цель откладывать")

    # --- Уведомления Windows ---
    notify_enabled = models.BooleanField("Уведомления Windows о платежах", default=False)
    last_notify_date = models.DateField(null=True, blank=True)

    # --- Копия вне папки проекта ---
    backup_extra_dir = models.CharField("Папка для копии вне проекта", max_length=300, blank=True,
                                        help_text="Например, папка OneDrive или флешка. Пусто, если не нужна.")
    last_extra_backup_at = models.DateTimeField(null=True, blank=True)
    extra_backup_error = models.CharField(max_length=300, blank=True)

    class Meta:
        verbose_name = "Настройки"

    @classmethod
    def get(cls) -> "AppSettings":
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class ExchangeRate(models.Model):
    """1 единица валюты = rate_uzs сум. Сум — опорная валюта (курс 1)."""
    code = models.CharField(max_length=3, unique=True)
    rate_uzs = models.DecimalField("Курс к UZS", max_digits=18, decimal_places=6, default=Decimal(1))
    updated_at = models.DateTimeField(auto_now=True)
    source = models.CharField("Источник", max_length=100, default="ручной ввод")
    is_placeholder = models.BooleanField(default=False)

    class Meta:
        ordering = ["code"]

    def __str__(self):
        return f"{self.code}: {self.rate_uzs}"
