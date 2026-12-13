import mimetypes
import os

from django.core.paginator import Paginator
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, render
from django.views.decorators.http import require_POST

from apps.accounts.models import Account
from apps.categories.models import Category
from apps.core.services import ZERO, Converter, group_base, sum_base
from apps.core.utils import delete_object, modal_form

from .filters import filter_transactions
from .forms import TransactionForm
from .models import Transaction


def transaction_list(request):
    qs = filter_transactions(request.GET)
    conv = Converter()
    by_type = group_base(qs, conv, "type")
    income, expense = by_type.get("income", ZERO), by_type.get("expense", ZERO)
    saved = (sum_base(qs.filter(type="saving", category__is_return=False), conv)
             - sum_base(qs.filter(type="saving", category__is_return=True), conv))
    page = Paginator(qs, 25).get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)
    sort_params = request.GET.copy()
    sort_params.pop("sort", None)
    sort_params.pop("page", None)
    sort = request.GET.get("sort", "date")
    return render(request, "transactions/list.html", {
        "page": page, "total_count": page.paginator.count,
        "income": income, "expense": expense, "net": income - expense, "saved": saved,
        "categories": Category.objects.all(), "accounts": Account.objects.all(),
        "selected_cats": request.GET.getlist("category"), "f": request.GET,
        "qs_no_page": params.urlencode(), "qs_no_sort": sort_params.urlencode(), "sort": sort,
        "has_filters": any(request.GET.get(k) for k in
                           ("q", "type", "category", "account", "date_from", "date_to", "min_amount", "max_amount")),
    })


def transaction_add(request):
    initial = {k: request.GET[k] for k in ("type", "amount", "title", "category", "account") if request.GET.get(k)}
    return modal_form(request, TransactionForm, title="Новая операция", initial=initial,
                      success="Операция добавлена", size="lg", extra={"tx_form": True})


def transaction_edit(request, pk):
    obj = get_object_or_404(Transaction, pk=pk)
    return modal_form(request, TransactionForm, instance=obj, title="Редактирование операции",
                      success="Операция сохранена", size="lg", extra={"tx_form": True})


@require_POST
def transaction_delete(request, pk):
    return delete_object(request, get_object_or_404(Transaction, pk=pk), "Операция удалена")


def transaction_receipt(request, pk):
    """Отдаёт прикреплённый чек (фото или PDF). Файлы лежат вне статики и открываются только после входа."""
    tx = get_object_or_404(Transaction, pk=pk)
    if not tx.receipt:
        raise Http404
    try:
        fh = tx.receipt.open("rb")
    except FileNotFoundError:
        raise Http404 from None
    name = os.path.basename(tx.receipt.name)
    resp = FileResponse(fh, content_type=mimetypes.guess_type(name)[0] or "application/octet-stream")
    resp["Content-Disposition"] = f'inline; filename="{name}"'
    resp["X-Content-Type-Options"] = "nosniff"
    return resp
