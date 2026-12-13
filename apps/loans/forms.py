from decimal import Decimal

from django import forms
from django.utils import timezone

from apps.core.forms import BootstrapMixin, date_input

from .models import Loan, LoanPayment


class LoanForm(BootstrapMixin, forms.ModelForm):
    cols = {"name": 12, "kind": 6, "total_amount": 6, "monthly_payment": 6, "first_payment_date": 6,
            "already_paid": 6, "note": 12}

    class Meta:
        model = Loan
        fields = ["name", "kind", "total_amount", "monthly_payment", "first_payment_date", "already_paid", "note"]
        widgets = {"first_payment_date": date_input()}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.instance.pk:
            self.initial.setdefault("first_payment_date", timezone.localdate())
            self.initial.setdefault("already_paid", Decimal(0))

    def clean_name(self):
        n = self.cleaned_data["name"].strip()
        if not n:
            raise forms.ValidationError("Введите название.")
        return n

    def clean(self):
        data = super().clean()
        total, monthly, done = data.get("total_amount"), data.get("monthly_payment"), data.get("already_paid")
        if total and monthly and monthly > total:
            self.add_error("monthly_payment", "Платёж в месяц больше всей суммы.")
        if total and done and done > total:
            self.add_error("already_paid", "Выплачено больше, чем всего к выплате.")
        return data


class LoanPaymentForm(BootstrapMixin, forms.ModelForm):
    cols = {"amount": 6, "date": 6, "note": 12, "record_expense": 12}
    record_expense = forms.BooleanField(
        label="Записать платёж как расход в операциях", required=False, initial=True,
        help_text="Тогда баланс уменьшится. Выключите, если платёж уже записан как операция.")

    class Meta:
        model = LoanPayment
        fields = ["amount", "date", "note"]
        widgets = {"date": date_input()}

    def __init__(self, *args, loan=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.loan = loan or self.instance.loan
        if not self.instance.pk:
            self.initial.setdefault("amount", self.loan.next_amount)
            self.initial.setdefault("date", timezone.localdate())

    def clean_amount(self):
        a = self.cleaned_data["amount"]
        if a is not None and a > self.loan.remaining:
            raise forms.ValidationError(f"Осталось выплатить только {self.loan.remaining:,.2f}".replace(",", " "))
        return a

    def save(self, commit=True):
        self.instance.loan = self.loan
        pay = super().save(commit)
        if commit and self.cleaned_data.get("record_expense"):
            pay.transaction = _expense_for(pay)
            pay.save(update_fields=["transaction"])
        return pay


def _expense_for(pay):
    """Создаёт расход в операциях для платежа по кредиту и возвращает его."""
    from apps.accounts.forms import ensure_default_account
    from apps.categories.models import Category
    from apps.core.models import AppSettings
    from apps.transactions.models import Transaction

    cat = (Category.objects.filter(type="expense", name="Кредиты и рассрочки").first()
           or Category.objects.filter(type="expense", is_active=True).order_by("sort_order").first())
    from apps.accounts.models import Account
    acc = (Account.objects.filter(is_active=True, currency=AppSettings.get().base_currency).order_by("pk").first()
           or ensure_default_account())
    return Transaction.objects.create(
        title=f"{pay.loan.name}: платёж", amount=pay.amount, type="expense", category=cat, date=pay.date,
        account=acc, payment_method="bank", comment=pay.note[:200])
