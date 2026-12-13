from django import forms
from django.utils import timezone

from apps.core.forms import BootstrapMixin, date_input

from .models import Debt, DebtPayment


class DebtForm(BootstrapMixin, forms.ModelForm):
    cols = {"direction": 12, "person": 6, "amount": 6, "date": 6, "due_date": 6, "note": 12}
    direction = forms.ChoiceField(label="Кто кому должен", choices=Debt.DIRECTIONS, widget=forms.RadioSelect)

    class Meta:
        model = Debt
        fields = ["direction", "person", "amount", "date", "due_date", "note"]
        widgets = {"date": date_input(), "due_date": date_input()}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["direction"].widget.attrs["class"] = "btn-check"
        self.fields["person"].label = "Имя"
        if not self.instance.pk:
            self.initial.setdefault("date", timezone.localdate())
            self.initial.setdefault("direction", Debt.OWE_ME)

    def clean_person(self):
        p = self.cleaned_data["person"].strip()
        if not p:
            raise forms.ValidationError("Введите имя.")
        return p

    def clean(self):
        data = super().clean()
        d, due = data.get("date"), data.get("due_date")
        if d and due and due < d:
            self.add_error("due_date", "Срок возврата раньше даты займа.")
        paid = self.instance.paid if self.instance.pk else 0
        if data.get("amount") and data["amount"] < paid:
            self.add_error("amount", "Сумма меньше уже возвращённой.")
        return data


class DebtPaymentForm(BootstrapMixin, forms.ModelForm):
    cols = {"amount": 6, "date": 6, "note": 12}

    class Meta:
        model = DebtPayment
        fields = ["amount", "date", "note"]
        widgets = {"date": date_input()}

    def __init__(self, *args, debt=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.debt = debt or self.instance.debt
        if not self.instance.pk:
            self.initial.setdefault("amount", self.debt.remaining)
            self.initial.setdefault("date", timezone.localdate())

    def clean_amount(self):
        a = self.cleaned_data["amount"]
        if a is not None and a > self.debt.remaining:
            raise forms.ValidationError(f"Осталось только {self.debt.remaining:,.2f}".replace(",", " "))
        return a

    def save(self, commit=True):
        self.instance.debt = self.debt
        return super().save(commit)
