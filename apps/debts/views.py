from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.core.utils import delete_object, modal_form

from .forms import DebtForm, DebtPaymentForm
from .models import ZERO, Debt, DebtPayment


def debt_list(request):
    debts = list(Debt.objects.prefetch_related("payments"))
    owe_me = [d for d in debts if d.direction == Debt.OWE_ME and not d.is_closed]
    i_owe = [d for d in debts if d.direction == Debt.I_OWE and not d.is_closed]
    closed = [d for d in debts if d.is_closed]
    return render(request, "debts/list.html", {
        "owe_me": owe_me, "i_owe": i_owe, "closed": closed, "today": timezone.localdate(),
        "owe_me_sum": sum((d.remaining for d in owe_me), ZERO),
        "i_owe_sum": sum((d.remaining for d in i_owe), ZERO)})


def debt_detail(request, pk):
    debt = get_object_or_404(Debt.objects.prefetch_related("payments"), pk=pk)
    return render(request, "debts/detail.html", {"debt": debt, "payments": debt.payments.all()})


def debt_add(request):
    direction = request.GET.get("direction")
    initial = {"direction": direction} if direction in (Debt.OWE_ME, Debt.I_OWE) else None
    return modal_form(request, DebtForm, title="Новый долг", success="Долг добавлен", initial=initial)


def debt_edit(request, pk):
    return modal_form(request, DebtForm, instance=get_object_or_404(Debt, pk=pk), title="Редактирование долга",
                      success="Долг сохранён")


@require_POST
def debt_delete(request, pk):
    return delete_object(request, get_object_or_404(Debt, pk=pk), "Долг удалён")


def debt_pay(request, pk):
    debt = get_object_or_404(Debt.objects.prefetch_related("payments"), pk=pk)
    title = "Мне вернули" if debt.direction == Debt.OWE_ME else "Я вернул"
    return modal_form(request, DebtPaymentForm, title=f"{title}: {debt.person}", submit="Записать",
                      success="Записано", form_kwargs={"debt": debt})


@require_POST
def payment_delete(request, pk):
    return delete_object(request, get_object_or_404(DebtPayment, pk=pk), "Запись удалена")
