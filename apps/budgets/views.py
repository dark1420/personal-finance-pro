from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.core.dateutils import add_months, month_start, parse_month
from apps.core.utils import delete_object, modal_form

from .forms import BudgetForm, CategoryLimitForm
from .models import Budget, CategoryLimit
from .services import month_status


def _month(request):
    return parse_month(request.GET.get("month"), timezone.localdate())


def budget_index(request):
    month = _month(request)
    status = month_status(month)
    return render(request, "budgets/index.html", {
        "month": month, "status": status, "prev_month": add_months(month, -1), "next_month": add_months(month, 1),
        "month_str": f"{month:%Y-%m}"})


def budget_set(request, month):
    m = parse_month(month, timezone.localdate())
    obj = Budget.objects.filter(month=m).first() or Budget(month=m)
    return modal_form(request, BudgetForm, instance=obj, title=f"Бюджет на {m:%m.%Y}",
                      success="Бюджет сохранён")


@require_POST
def budget_delete(request, month):
    m = parse_month(month, timezone.localdate())
    return delete_object(request, get_object_or_404(Budget, month=m), "Бюджет месяца удалён")


def limit_add(request, month):
    m = parse_month(month, timezone.localdate())
    budget = Budget.objects.filter(month=m).first()
    if budget is None:
        budget = Budget.objects.create(month=m, total_limit=0)
    return modal_form(request, CategoryLimitForm, title="Лимит по категории", success="Лимит добавлен",
                      form_kwargs={"budget": budget})


def limit_edit(request, pk):
    obj = get_object_or_404(CategoryLimit, pk=pk)
    return modal_form(request, CategoryLimitForm, instance=obj, title=f"Лимит: {obj.category.name}",
                      success="Лимит сохранён")


@require_POST
def limit_delete(request, pk):
    return delete_object(request, get_object_or_404(CategoryLimit, pk=pk), "Лимит удалён")
