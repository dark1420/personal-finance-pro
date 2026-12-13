"""Данные, которые должны существовать всегда: настройки, курсы, стандартные категории."""
from decimal import Decimal

from .constants import (DEFAULT_RATES_UZS, EXPENSE_CATEGORIES, HIDDEN_BY_DEFAULT, INCOME_CATEGORIES,
                        SAVING_CATEGORIES)


def ensure_defaults():
    from apps.categories.models import Category
    from .models import AppSettings, ExchangeRate

    AppSettings.get()
    for code, rate in DEFAULT_RATES_UZS.items():
        ExchangeRate.objects.get_or_create(
            code=code,
            defaults={"rate_uzs": Decimal(rate), "is_placeholder": code != "UZS",
                      "source": "базовая валюта" if code == "UZS" else "начальное значение (не актуальный курс)"})
    if not Category.objects.exists():
        for kind, items in (("income", INCOME_CATEGORIES), ("expense", EXPENSE_CATEGORIES)):
            for i, (name, icon, color) in enumerate(items):
                Category.objects.create(name=name, type=kind, icon=icon, color=color, is_default=True,
                                        is_active=(name, kind) not in HIDDEN_BY_DEFAULT, sort_order=i)
        for i, (name, icon, color, is_return) in enumerate(SAVING_CATEGORIES):
            Category.objects.create(name=name, type="saving", icon=icon, color=color, is_default=True,
                                    is_return=is_return, sort_order=i)
