from decimal import Decimal

from django import forms
from django.utils import timezone

from apps.core.forms import BootstrapMixin, ColorPickerWidget, IconPickerWidget, date_input

from .models import Goal, GoalContribution


class GoalForm(BootstrapMixin, forms.ModelForm):
    cols = {"name": 12, "target_amount": 6, "currency": 6, "initial_amount": 6, "deadline": 6, "note": 12}
    initial_amount = forms.DecimalField(label="Уже накоплено", max_digits=16, decimal_places=2, required=False,
                                        min_value=Decimal(0))

    class Meta:
        model = Goal
        fields = ["name", "target_amount", "currency", "deadline", "icon", "color", "note"]
        widgets = {"deadline": date_input(), "icon": IconPickerWidget(), "color": ColorPickerWidget()}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from apps.core.models import AppSettings
        s = AppSettings.get()
        if s.simple_mode:  # цели в простом режиме считаются в основной валюте
            if not self.instance.pk:
                self.instance.currency = s.base_currency
            del self.fields["currency"]
        if self.instance.pk:
            del self.fields["initial_amount"]

    def save(self, commit=True):
        goal = super().save(commit)
        init = self.cleaned_data.get("initial_amount")
        if commit and init:
            GoalContribution.objects.create(goal=goal, amount=init, date=timezone.localdate(),
                                            note="Начальная сумма")
        return goal


class ContributionForm(BootstrapMixin, forms.ModelForm):
    cols = {"kind": 12, "amount": 6, "date": 6, "note": 12}
    kind = forms.ChoiceField(label="Операция", choices=[("deposit", "Пополнение"), ("withdraw", "Снятие")],
                             widget=forms.RadioSelect, initial="deposit")
    amount = forms.DecimalField(label="Сумма", max_digits=16, decimal_places=2, min_value=Decimal("0.01"))

    class Meta:
        model = GoalContribution
        fields = ["kind", "amount", "date", "note"]
        widgets = {"date": date_input()}

    def __init__(self, *args, goal=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.goal = goal or self.instance.goal
        self.fields["kind"].widget.attrs["class"] = "btn-check"
        if self.instance.pk:
            self.initial["kind"] = "withdraw" if self.instance.amount < 0 else "deposit"
            self.initial["amount"] = abs(self.instance.amount)
        else:
            self.initial.setdefault("date", timezone.localdate())

    def clean(self):
        data = super().clean()
        amount, kind = data.get("amount"), data.get("kind")
        if amount and kind == "withdraw":
            others = self.goal.current - (self.instance.amount if self.instance.pk else 0)
            if amount > others:
                self.add_error("amount", f"Нельзя снять больше, чем накоплено ({others:,.2f}).".replace(",", " "))
        return data

    def save(self, commit=True):
        self.instance.goal = self.goal
        amount = self.cleaned_data["amount"]
        self.instance.amount = -amount if self.cleaned_data["kind"] == "withdraw" else amount
        return super().save(commit)
