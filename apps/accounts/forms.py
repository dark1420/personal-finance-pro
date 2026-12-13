import json
from decimal import ROUND_HALF_UP, Decimal

from django import forms

from apps.core.forms import BootstrapMixin, ColorPickerWidget, date_input
from apps.core.services import Converter

from .models import Account, Transfer


def ensure_default_account() -> Account:
    """Первый активный счёт; если счетов нет — создаёт «Основной счёт» в основной валюте."""
    from apps.core.models import AppSettings
    acc = Account.objects.filter(is_active=True).order_by("pk").first()
    if acc is None:
        acc = Account.objects.create(name="Основной счёт", type=Account.CARD, currency=AppSettings.get().base_currency)
    return acc


class OptionalAccountMixin:
    """Поле «Счёт» нужно только когда счетов больше одного. Иначе оно скрыто, а счёт подставляется сам."""

    def setup_account_field(self):
        from apps.core.models import AppSettings
        f = self.fields["account"]
        accounts = list(f.queryset)
        if len(accounts) > 1:
            return
        base = AppSettings.get().base_currency
        cur = {a.pk: a.currency for a in accounts} or {"": base}
        f.required = False
        f.widget = forms.HiddenInput(attrs={"data-currencies": json.dumps(cur)})
        if accounts and not self.is_bound:
            self.initial["account"] = accounts[0].pk

    def clean_account(self):
        return self.cleaned_data.get("account") or ensure_default_account()


class AccountForm(BootstrapMixin, forms.ModelForm):
    cols = {"name": 12, "type": 6, "currency": 6, "initial_balance": 6, "color": 6, "is_active": 12}

    class Meta:
        model = Account
        fields = ["name", "type", "currency", "initial_balance", "color", "is_active"]
        widgets = {"color": ColorPickerWidget()}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from apps.core.models import AppSettings
        s = AppSettings.get()
        if s.simple_mode:
            if not self.instance.pk:
                self.instance.currency = s.base_currency
            del self.fields["currency"]
        elif self.instance.pk and (self.instance.transactions.exists() or self.instance.transfers_out.exists()
                                 or self.instance.transfers_in.exists()):
            self.fields["currency"].disabled = True
            self.fields["currency"].help_text = "Валюту нельзя менять: по счёту уже есть операции."


class TransferForm(BootstrapMixin, forms.ModelForm):
    cols = {"from_account": 6, "to_account": 6, "amount": 6, "to_amount": 6, "date": 6, "note": 6}
    to_amount = forms.DecimalField(label="Сумма зачисления", max_digits=16, decimal_places=2, required=False,
                                   help_text="Если валюты счетов разные — оставьте пустым, посчитаем по курсу.")

    class Meta:
        model = Transfer
        fields = ["from_account", "to_account", "amount", "to_amount", "date", "note"]
        widgets = {"date": date_input()}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["from_account"].queryset = Account.objects.filter(is_active=True) | \
            Account.objects.filter(pk=getattr(self.instance, "from_account_id", None))
        self.fields["to_account"].queryset = Account.objects.filter(is_active=True) | \
            Account.objects.filter(pk=getattr(self.instance, "to_account_id", None))
        self.fields["amount"].help_text = "В валюте счёта-отправителя."

    def clean(self):
        data = super().clean()
        a, b, amount = data.get("from_account"), data.get("to_account"), data.get("amount")
        if a and b and a == b:
            self.add_error("to_account", "Выберите другой счёт — перевод на тот же счёт невозможен.")
        if amount is not None and amount <= 0:
            self.add_error("amount", "Сумма должна быть больше нуля.")
        if a and b and amount and amount > 0 and a != b:
            to_amount = data.get("to_amount")
            if a.currency == b.currency:
                data["to_amount"] = amount
            elif not to_amount:
                data["to_amount"] = Converter().convert(amount, a.currency, b.currency).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP)
            elif to_amount <= 0:
                self.add_error("to_amount", "Сумма должна быть больше нуля.")
        return data

    def save(self, commit=True):
        self.instance.to_amount = self.cleaned_data["to_amount"]
        return super().save(commit)
