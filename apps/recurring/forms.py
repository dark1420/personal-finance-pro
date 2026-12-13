import json

from django import forms
from django.utils import timezone

from apps.accounts.forms import OptionalAccountMixin
from apps.accounts.models import Account
from apps.categories.models import Category
from apps.core.forms import BootstrapMixin, date_input

from .models import RecurringPayment


class RecurringForm(OptionalAccountMixin, BootstrapMixin, forms.ModelForm):
    cols = {"type": 12, "title": 12, "amount": 6, "category": 6, "account": 6, "payment_method": 6,
            "frequency": 6, "next_date": 6, "end_date": 6, "auto_post": 12, "is_active": 12, "comment": 12}
    type = forms.ChoiceField(label="Тип", choices=RecurringPayment.TYPES, widget=forms.RadioSelect)

    class Meta:
        model = RecurringPayment
        fields = ["type", "title", "amount", "category", "account", "payment_method", "frequency", "next_date",
                  "end_date", "auto_post", "is_active", "comment"]
        widgets = {"next_date": date_input(), "end_date": date_input(),
                   "amount": forms.NumberInput(attrs={"step": "0.01", "min": "0.01"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        inst = self.instance
        cats = (Category.objects.filter(is_active=True) | Category.objects.filter(pk=inst.category_id)).distinct()
        accs = (Account.objects.filter(is_active=True) | Account.objects.filter(pk=inst.account_id)).distinct()
        self.fields["category"].queryset, self.fields["account"].queryset = cats, accs
        self.fields["category"].widget.attrs["data-types"] = json.dumps({c.id: c.type for c in cats})
        self.fields["account"].widget.attrs["data-currencies"] = json.dumps({a.id: a.currency for a in accs})
        self.fields["type"].widget.attrs["class"] = "btn-check"
        self.fields["category"].empty_label = "Выберите категорию"
        self.fields["account"].empty_label = "Выберите счёт"
        if not inst.pk:
            self.initial.setdefault("next_date", timezone.localdate())
            self.initial.setdefault("type", "expense")
            self.initial.setdefault("is_active", True)
        from apps.core.models import AppSettings
        if AppSettings.get().simple_mode:
            self.fields.pop("payment_method", None)
        self.setup_account_field()

    def clean_amount(self):
        a = self.cleaned_data["amount"]
        if a is None or a <= 0:
            raise forms.ValidationError("Сумма должна быть больше нуля.")
        return a

    def clean(self):
        data = super().clean()
        cat, kind = data.get("category"), data.get("type")
        if cat and kind and cat.type != kind:
            self.add_error("category", "Эта категория относится к другому типу операции.")
        nd, ed = data.get("next_date"), data.get("end_date")
        if nd and ed and ed < nd:
            self.add_error("end_date", "Дата окончания раньше даты следующей операции.")
        return data

    def save(self, commit=True):
        self.instance.anchor_day = self.cleaned_data["next_date"].day
        return super().save(commit)
