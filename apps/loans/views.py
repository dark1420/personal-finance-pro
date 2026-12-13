from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.core.utils import delete_object, modal_form

from .forms import LoanForm, LoanPaymentForm
from .models import ZERO, Loan, LoanPayment


def loan_list(request):
    loans = list(Loan.objects.prefetch_related("payments"))
    active = sorted((l for l in loans if not l.is_closed), key=lambda l: l.next_due)
    closed = [l for l in loans if l.is_closed]
    return render(request, "loans/list.html", {
        "active": active, "closed": closed, "today": timezone.localdate(),
        "remaining": sum((l.remaining for l in active), ZERO),
        "monthly": sum((min(l.monthly_payment, l.remaining) for l in active), ZERO),
        "next_loan": active[0] if active else None})


def loan_detail(request, pk):
    loan = get_object_or_404(Loan.objects.prefetch_related("payments"), pk=pk)
    return render(request, "loans/detail.html", {"loan": loan, "payments": loan.payments.all()})


def loan_add(request):
    return modal_form(request, LoanForm, title="Новый кредит или рассрочка", success="Добавлено", size="lg")


def loan_edit(request, pk):
    return modal_form(request, LoanForm, instance=get_object_or_404(Loan, pk=pk), title="Редактирование",
                      success="Сохранено", size="lg")


@require_POST
def loan_delete(request, pk):
    return delete_object(request, get_object_or_404(Loan, pk=pk), "Удалено. Созданные расходы остались в операциях.")


def loan_pay(request, pk):
    loan = get_object_or_404(Loan.objects.prefetch_related("payments"), pk=pk)
    return modal_form(request, LoanPaymentForm, title=f"Платёж: {loan.name}", submit="Записать платёж",
                      success="Платёж записан", form_kwargs={"loan": loan})


@require_POST
def payment_delete(request, pk):
    pay = get_object_or_404(LoanPayment, pk=pk)
    tx = pay.transaction
    resp = delete_object(request, pay, "Платёж удалён вместе с расходом в операциях")
    if tx is not None and not LoanPayment.objects.filter(pk=pk).exists():
        tx.delete()
    return resp
