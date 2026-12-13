from django.db.models import Count
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.core.dateutils import month_end, month_start
from apps.core.services import Converter, group_base
from apps.core.utils import delete_object, modal_form

from .forms import CategoryForm
from .models import Category


def category_list(request):
    today = timezone.localdate()
    conv = Converter()
    from apps.transactions.models import Transaction
    month_tx = Transaction.objects.filter(date__range=(month_start(today), month_end(today)))
    spent = group_base(month_tx, conv, "category")
    cats = Category.objects.annotate(n=Count("transactions"))
    groups = []
    labels = {"income": "Доходы", "expense": "Расходы", "saving": "Накопления"}
    for kind, _ in Category.TYPES:
        items = [{"c": c, "n": c.n, "month": spent.get(c.id, 0)} for c in cats if c.type == kind]
        groups.append({"kind": kind, "label": labels[kind], "items": items})
    return render(request, "categories/list.html", {"groups": groups})


def category_add(request):
    kind = request.GET.get("type", "expense")
    return modal_form(request, CategoryForm, title="Новая категория", initial={"type": kind, "icon": "tag"},
                      success="Категория добавлена")


def category_edit(request, pk):
    obj = get_object_or_404(Category, pk=pk)
    return modal_form(request, CategoryForm, instance=obj, title="Редактирование категории",
                      success="Категория сохранена")


@require_POST
def category_delete(request, pk):
    obj = get_object_or_404(Category, pk=pk)
    return delete_object(request, obj, "Категория удалена",
                         "Нельзя удалить категорию, у которой есть операции, платежи или бюджеты. "
                         "Скройте её через редактирование.")
