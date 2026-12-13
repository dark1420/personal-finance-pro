from decimal import Decimal

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.core.dateutils import month_end, month_start
from apps.core.services import ZERO, Converter, sum_base
from apps.core.utils import delete_object, modal_form

from .forms import RecurringForm
from .models import RecurringPayment, process_due

FACTOR = {"daily": 30.4375, "weekly": 4.348, "biweekly": 2.174, "monthly": 1, "quarterly": 1 / 3, "yearly": 1 / 12}


def recurring_list(request):
    from apps.transactions.models import Transaction
    conv = Converter()
    items = list(RecurringPayment.objects.select_related("category", "account"))
    today = timezone.localdate()
    ms, me = month_start(today), month_end(today)
    paid_ids = set(Transaction.objects.filter(recurring_source__isnull=False, date__range=(ms, me))
                   .values_list("recurring_source_id", flat=True))
    monthly_in = monthly_out = monthly_save = to_pay = ZERO
    to_pay_n = 0
    for p in items:
        # статус платежа в этом месяце: оплачен, ждёт оплаты, просрочен или ожидается позже
        if not p.is_active:
            p.status = "stopped"
        elif p.next_date <= today:
            p.status = "overdue" if p.next_date < ms or p.next_date < today else "due"
        elif p.next_date <= me:
            p.status = "soon"
        elif p.pk in paid_ids:
            p.status = "paid"
        else:
            p.status = "later"
        if p.is_active:
            v = conv.to_base(p.amount, p.account.currency) * Decimal(str(FACTOR[p.frequency]))
            if p.type == "income":
                monthly_in += v
            elif p.type == "saving":
                monthly_save += v
            else:
                monthly_out += v
            if p.type != "income" and p.status in ("overdue", "due", "soon"):
                to_pay += conv.to_base(p.amount, p.account.currency)
                to_pay_n += 1
    paid_sum = sum_base(Transaction.objects.filter(recurring_source__isnull=False, type__in=("expense", "saving"),
                                                    date__range=(ms, me)), conv)
    return render(request, "recurring/list.html", {
        "items": items, "today": today, "monthly_in": monthly_in, "monthly_out": monthly_out,
        "monthly_save": monthly_save, "to_pay": to_pay, "to_pay_n": to_pay_n, "paid_sum": paid_sum,
        "paid_n": len(paid_ids), "due_count": sum(1 for p in items if p.is_due)})


def recurring_add(request):
    return modal_form(request, RecurringForm, title="Новый повторяющийся платёж", success="Платёж добавлен",
                      size="lg", extra={"tx_form": True})


def recurring_edit(request, pk):
    return modal_form(request, RecurringForm, instance=get_object_or_404(RecurringPayment, pk=pk),
                      title="Редактирование платежа", success="Платёж сохранён", size="lg", extra={"tx_form": True})


@require_POST
def recurring_delete(request, pk):
    return delete_object(request, get_object_or_404(RecurringPayment, pk=pk), "Платёж удалён")


@require_POST
def recurring_post(request, pk):
    """Отметить платёж оплаченным: создаёт операцию на ближайшую дату и сдвигает расписание."""
    rp = get_object_or_404(RecurringPayment, pk=pk)
    if not rp.is_active:
        messages.error(request, "Платёж не активен.")
    else:
        tx = rp.post_one()
        messages.success(request, f"Отмечено: «{tx.title}» за {tx.date:%d.%m.%Y}. Операция добавлена.")
    return redirect("recurring:list")


@require_POST
def recurring_run(request):
    """Провести все наступившие автоплатежи сейчас."""
    n = process_due(timezone.localdate())
    messages.success(request, f"Проведено операций: {n}" if n else "Наступивших автоплатежей нет")
    return redirect("recurring:list")
