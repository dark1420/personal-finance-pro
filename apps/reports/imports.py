"""Импорт транзакций из CSV (того же формата, что и экспорт)."""
import csv
import io
from datetime import date
from decimal import Decimal, InvalidOperation

from django.db import transaction

from apps.accounts.models import Account
from apps.categories.models import Category
from apps.transactions.models import Transaction

from .exports import CSV_HEADERS, PM_RU

TYPE_BACK = {"доход": "income", "расход": "expense", "накопление": "saving", "income": "income",
             "expense": "expense", "saving": "saving"}
PM_BACK = {v.lower(): k for k, v in PM_RU.items()} | {k: k for k in PM_RU}


def import_csv(data: bytes) -> tuple[int, list[str]]:
    """Возвращает (число импортированных, список ошибок). Всё или ничего: при ошибках в строках — откат."""
    text = data.decode("utf-8-sig", errors="replace")
    dialect = ";" if text.split("\n", 1)[0].count(";") >= text.split("\n", 1)[0].count(",") else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=dialect)
    missing = [h for h in ("Дата", "Название", "Тип", "Категория", "Сумма", "Счёт") if h not in (reader.fieldnames or [])]
    if missing:
        return 0, [f"В файле нет обязательных колонок: {', '.join(missing)}. Ожидаемый формат: {'; '.join(CSV_HEADERS)}"]
    errors, objs = [], []
    accounts = {a.name.lower(): a for a in Account.objects.all()}
    cats = {(c.name.lower(), c.type): c for c in Category.objects.all()}
    for n, row in enumerate(reader, start=2):
        try:
            kind = TYPE_BACK[(row["Тип"] or "").strip().lower()]
            d = date.fromisoformat(row["Дата"].strip()) if "-" in row["Дата"] else \
                date(*map(int, reversed(row["Дата"].strip().split("."))))
            amount = Decimal(row["Сумма"].replace(" ", "").replace(",", "."))
            if amount <= 0:
                raise ValueError("сумма должна быть > 0")
            acc = accounts.get(row["Счёт"].strip().lower())
            if not acc:
                raise ValueError(f"нет счёта «{row['Счёт']}»")
            cat = cats.get((row["Категория"].strip().lower(), kind))
            if not cat:
                raise ValueError(f"нет категории «{row['Категория']}» ({kind})")
            objs.append(Transaction(
                title=row["Название"].strip()[:150] or "Без названия", amount=amount, type=kind, category=cat, date=d,
                account=acc, payment_method=PM_BACK.get((row.get("Способ оплаты") or "").strip().lower(), "other"),
                comment=row.get("Комментарий") or "",
                is_recurring=(row.get("Повторяющаяся") or "").strip().lower() in ("да", "yes", "true", "1")))
        except (KeyError, ValueError, InvalidOperation, TypeError) as e:
            errors.append(f"Строка {n}: {e}")
            if len(errors) >= 20:
                errors.append("…остальные ошибки пропущены")
                break
    if errors:
        return 0, errors
    with transaction.atomic():
        Transaction.objects.bulk_create(objs)
    return len(objs), []
