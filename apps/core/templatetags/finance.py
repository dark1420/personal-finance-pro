import os
from decimal import ROUND_HALF_UP, Decimal

from django import template
from django.utils.safestring import mark_safe

from apps.core.constants import CURRENCY_DECIMALS, CURRENCY_SYMBOLS

register = template.Library()
NBSP, THIN = " ", " "


def format_money(value, ccy="UZS", signed=False) -> str:
    try:
        d = Decimal(value if value is not None else 0)
    except Exception:
        return ""
    dec = CURRENCY_DECIMALS.get(ccy, 2)
    q = d.quantize(Decimal(1) if dec == 0 else Decimal("0.01"), rounding=ROUND_HALF_UP)
    body = f"{abs(q):,.{dec}f}".replace(",", THIN).replace(".", ",")
    sign = "-" if q < 0 else ("+" if signed and q > 0 else "")
    return f"{sign}{body}{NBSP}{CURRENCY_SYMBOLS.get(ccy, ccy)}"


@register.filter
def money(value, ccy="UZS"):
    return format_money(value, ccy)


@register.filter
def smoney(value, ccy="UZS"):
    """Со знаком + для положительных."""
    return format_money(value, ccy, signed=True)


@register.filter
def num(value, digits=0):
    try:
        d = Decimal(value or 0).quantize(Decimal(1) if int(digits) == 0 else Decimal("0.01"), rounding=ROUND_HALF_UP)
    except Exception:
        return ""
    return f"{d:,.{int(digits)}f}".replace(",", THIN).replace(".", ",")


@register.filter
def pct(value, digits=0):
    if value is None:
        return "—"
    return f"{num(value, digits)}%"


def _sign(tx) -> str:
    if tx.type == "income":
        return "+"
    if tx.type == "saving" and tx.category.is_return:
        return "+"
    return "−"


@register.filter
def tx_sign(tx):
    return _sign(tx)


@register.filter
def tx_class(tx):
    """CSS-класс цвета суммы: доход, расход или накопление."""
    return {"income": "text-income", "saving": "text-saving"}.get(tx.type, "text-expense")


@register.filter
def tx_money(tx):
    return f"{_sign(tx)}{format_money(tx.amount, tx.account.currency)}"


@register.simple_tag
def static_v(path):
    """Адрес статического файла с версией по дате изменения: после правки браузер берёт свежий файл."""
    from django.contrib.staticfiles import finders
    from django.templatetags.static import static
    found = finders.find(path)
    try:
        v = int(os.path.getmtime(found)) if found else 0
    except OSError:
        v = 0
    return f"{static(path)}?v={v}"


@register.filter
def get_item(d, key):
    try:
        return d.get(key)
    except AttributeError:
        return None


@register.simple_tag
def icon(name, cls="", size=18):
    return mark_safe(f'<i data-lucide="{name}" class="{cls}" style="width:{size}px;height:{size}px"></i>')


@register.filter
def abs_value(v):
    try:
        return abs(v)
    except TypeError:
        return v


@register.filter
def month_label(d):
    names = ["янв", "фев", "мар", "апр", "май", "июн", "июл", "авг", "сен", "окт", "ноя", "дек"]
    return f"{names[d.month - 1]} {d.year}"


@register.filter
def month_full(d):
    names = ["Январь", "Февраль", "Март", "Апрель", "Май", "Июнь", "Июль", "Август", "Сентябрь",
             "Октябрь", "Ноябрь", "Декабрь"]
    return f"{names[d.month - 1]} {d.year}"
