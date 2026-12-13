"""Список категорий для человека с зарплатой.

Только для уже существующей базы (в новой базе стандартные категории создаются в apps/core/seed.py):
добавляет недостающие, переименовывает «Кредиты» и скрывает категории, не нужные при зарплате.
Ничего не удаляет и не трогает операции.
"""
from django.db import migrations

NEW_INCOME = [("Аванс", "banknote", "#2E9E6B"), ("Премия", "award", "#1FAE9A"),
              ("Возврат долга", "hand-coins", "#4C8DF6")]
NEW_EXPENSE = [("Кафе и доставка", "utensils", "#F2994A"), ("Подписки", "repeat", "#7E57C2"),
               ("Красота и уход", "sparkles", "#EC6FA5"), ("Праздники и подарки", "gift", "#E91E63"),
               ("Помощь родным", "heart-handshake", "#FF7043"), ("Благотворительность", "heart", "#26A69A")]
HIDE_INCOME = ["Бизнес", "Фриланс", "Инвестиции"]
NEW_SAVING = [("Брату на накопление", "piggy-bank", "#FFB547", False), ("Другие накопления", "coins", "#F2994A", False),
              ("Возврат из накоплений", "hand-coins", "#2D9CDB", True)]


def forwards(apps, schema_editor):
    Category = apps.get_model("categories", "Category")
    if not Category.objects.exists():
        return
    # «Кредиты» -> «Кредиты и рассрочки» (если нового имени ещё нет)
    old = Category.objects.filter(name="Кредиты", type="expense").first()
    if old and not Category.objects.filter(name="Кредиты и рассрочки", type="expense").exists():
        old.name = "Кредиты и рассрочки"
        old.save(update_fields=["name"])
    for kind, items in (("income", NEW_INCOME), ("expense", NEW_EXPENSE)):
        base = Category.objects.filter(type=kind).order_by("-sort_order").values_list("sort_order", flat=True).first() or 0
        for i, (name, icon, color) in enumerate(items, start=1):
            Category.objects.get_or_create(
                name=name, type=kind,
                defaults={"icon": icon, "color": color, "is_default": True, "sort_order": base + i})
    for i, (name, icon, color, is_return) in enumerate(NEW_SAVING):
        Category.objects.get_or_create(
            name=name, type="saving",
            defaults={"icon": icon, "color": color, "is_default": True, "is_return": is_return, "sort_order": i})
    Category.objects.filter(type="income", name__in=HIDE_INCOME, is_default=True).update(is_active=False)


class Migration(migrations.Migration):
    dependencies = [("categories", "0002_category_is_return_alter_category_type")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
