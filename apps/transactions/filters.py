"""Фильтрация транзакций по GET-параметрам — используется и списком, и экспортом."""
from datetime import date
from decimal import Decimal, InvalidOperation

from django.db.models import Q
from django.db.models.functions import Lower

from .models import Transaction

SORTS = {
    "date": ("-date", "-id"), "-date": ("date", "id"),
    "amount": ("-amount", "-id"), "-amount": ("amount", "id"),
    "title": ("title",), "-title": ("-title",),
}


def _date(v):
    try:
        return date.fromisoformat(v)
    except (TypeError, ValueError):
        return None


def _dec(v):
    try:
        return Decimal(str(v).replace(",", ".").replace(" ", "")) if v not in (None, "") else None
    except InvalidOperation:
        return None


def filter_transactions(params, qs=None):
    qs = qs if qs is not None else Transaction.objects.all()
    qs = qs.select_related("category", "account")
    q = (params.get("q") or "").strip()
    if q:
        ql = q.lower()
        qs = qs.annotate(_t=Lower("title"), _c=Lower("comment")).filter(Q(_t__contains=ql) | Q(_c__contains=ql))
    if params.get("type") in ("income", "expense", "saving"):
        qs = qs.filter(type=params["type"])
    cats = [c for c in params.getlist("category") if c.isdigit()] if hasattr(params, "getlist") else []
    if cats:
        qs = qs.filter(category_id__in=cats)
    if params.get("account", "").isdigit():
        qs = qs.filter(account_id=params["account"])
    if (d := _date(params.get("date_from"))):
        qs = qs.filter(date__gte=d)
    if (d := _date(params.get("date_to"))):
        qs = qs.filter(date__lte=d)
    if (a := _dec(params.get("min_amount"))) is not None:
        qs = qs.filter(amount__gte=a)
    if (a := _dec(params.get("max_amount"))) is not None:
        qs = qs.filter(amount__lte=a)
    return qs.order_by(*SORTS.get(params.get("sort"), SORTS["date"]))
