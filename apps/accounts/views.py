from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_POST

from apps.core.services import Converter, account_balances, total_balance
from apps.core.utils import delete_object, modal_form

from .forms import AccountForm, TransferForm
from .models import Account, Transfer


def account_list(request):
    conv = Converter()
    rows = account_balances(conv)
    transfers = Transfer.objects.select_related("from_account", "to_account")[:30]
    return render(request, "accounts/list.html", {
        "rows": rows, "total": total_balance(conv, rows), "transfers": transfers,
        "has_two": Account.objects.count() >= 2})


def account_add(request):
    return modal_form(request, AccountForm, title="Новый счёт", success="Счёт создан",
                      initial={"currency": Converter().base, "color": "#635BFF"})


def account_edit(request, pk):
    obj = get_object_or_404(Account, pk=pk)
    return modal_form(request, AccountForm, instance=obj, title="Редактирование счёта", success="Счёт сохранён")


@require_POST
def account_delete(request, pk):
    obj = get_object_or_404(Account, pk=pk)
    return delete_object(request, obj, "Счёт удалён",
                         "Нельзя удалить счёт, по которому есть операции или переводы. "
                         "Отключите «Показывать в списках» в настройках счёта.")


def transfer_add(request):
    initial = {}
    if request.GET.get("from"):
        initial["from_account"] = request.GET["from"]
    from django.utils import timezone
    initial["date"] = timezone.localdate()
    return modal_form(request, TransferForm, title="Перевод между счетами", submit="Перевести",
                      success="Перевод выполнен", initial=initial)


def transfer_edit(request, pk):
    obj = get_object_or_404(Transfer, pk=pk)
    return modal_form(request, TransferForm, instance=obj, title="Редактирование перевода", success="Перевод сохранён")


@require_POST
def transfer_delete(request, pk):
    return delete_object(request, get_object_or_404(Transfer, pk=pk), "Перевод удалён")
