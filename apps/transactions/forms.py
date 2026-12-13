import json
import os
from collections import Counter

from django import forms
from django.core.files.uploadedfile import UploadedFile
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html, format_html_join

from apps.accounts.forms import OptionalAccountMixin
from apps.accounts.models import Account
from apps.categories.models import Category
from apps.core.forms import BootstrapMixin, _group_digits, date_input
from apps.core.models import AppSettings
from apps.recurring.models import RecurringPayment

from .models import Transaction

RECEIPT_EXT = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".heic", ".pdf"}
RECEIPT_MAX_MB = 8


class TitleInput(forms.TextInput):
    """Название с подсказками из прошлых операций (выпадающий список браузера)."""
    titles: list = []

    def render(self, name, value, attrs=None, renderer=None):
        html = super().render(name, value, {**(attrs or {}), "list": "titleSuggest", "autocomplete": "off"}, renderer)
        if not self.titles:
            return html
        options = format_html_join("", '<option value="{}">', ((t,) for t in self.titles))
        return format_html('{}<datalist id="titleSuggest">{}</datalist>', html, options)


def _plain_number(value) -> str:
    """Decimal('15000.00') -> '15000', Decimal('1500.50') -> '1500.5'. Нули в целой части не трогаем."""
    s = f"{value:f}"
    return s.rstrip("0").rstrip(".") if "." in s else s


def _quick_entry_data():
    """Подсказки названий и частые траты по последним операциям."""
    rows = list(Transaction.objects.filter(category__is_active=True).order_by("-date", "-id")
                .values("title", "type", "category_id", "amount")[:400])
    latest, counts = {}, Counter()
    for r in rows:
        key = r["title"].strip()
        if key:
            counts[key] += 1
            latest.setdefault(key, r)
    top = [k for k, _ in counts.most_common(60)]
    suggest = {k: {"t": latest[k]["type"], "c": latest[k]["category_id"], "a": _plain_number(latest[k]["amount"])}
               for k in top}
    chips = [{"title": k, "type": latest[k]["type"], "category": latest[k]["category_id"], "amount": suggest[k]["a"],
              "amount_text": _group_digits(suggest[k]["a"])} for k in top if counts[k] >= 2][:6]
    return top, suggest, chips


def _last_categories():
    out = {}
    for kind in ("income", "expense", "saving"):
        cid = (Transaction.objects.filter(type=kind, category__is_active=True).order_by("-id")
               .values_list("category_id", flat=True).first())
        if cid:
            out[kind] = cid
    return out


class TransactionForm(OptionalAccountMixin, BootstrapMixin, forms.ModelForm):
    cols = {"type": 12, "title": 12, "amount": 6, "date": 6, "category": 6, "account": 6,
            "payment_method": 6, "comment": 12, "receipt": 12, "receipt_clear": 12}
    type = forms.ChoiceField(label="Тип", choices=Transaction.TYPES, widget=forms.RadioSelect)
    receipt = forms.FileField(label="Фото или файл чека", required=False,
                              widget=forms.FileInput(attrs={"accept": "image/*,.pdf"}))
    repeat = forms.BooleanField(label="Повторяющаяся операция", required=False)
    frequency = forms.ChoiceField(label="Периодичность", choices=RecurringPayment.FREQUENCIES, required=False,
                                  initial="monthly")
    field_order = ["type", "title", "amount", "date", "category", "account", "payment_method", "comment",
                   "receipt", "receipt_clear", "repeat", "frequency"]

    class Meta:
        model = Transaction
        fields = ["type", "title", "amount", "date", "category", "account", "payment_method", "comment", "receipt"]
        widgets = {"title": TitleInput(), "date": date_input(), "comment": forms.Textarea(attrs={"rows": 2}),
                   "amount": forms.NumberInput(attrs={"step": "0.01", "min": "0.01", "inputmode": "decimal"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        inst = self.instance
        self._old_receipt = inst.receipt.name if inst.pk and inst.receipt else ""
        self.quick_chips = []
        if AppSettings.get().simple_mode:
            self.fields.pop("payment_method", None)  # в простом режиме способ оплаты не спрашиваем
        cats = Category.objects.filter(is_active=True) | Category.objects.filter(pk=inst.category_id)
        accs = Account.objects.filter(is_active=True) | Account.objects.filter(pk=inst.account_id)
        self.fields["category"].queryset = cats.distinct()
        self.fields["account"].queryset = accs.distinct()
        # данные для JS: тип каждой категории, последняя использованная категория и валюта каждого счёта
        self.fields["category"].widget.attrs["data-types"] = json.dumps(
            {c.id: c.type for c in self.fields["category"].queryset})
        self.fields["category"].widget.attrs["data-last"] = json.dumps(_last_categories())
        self.fields["account"].widget.attrs["data-currencies"] = json.dumps(
            {a.id: a.currency for a in self.fields["account"].queryset})
        self.fields["type"].widget.attrs["class"] = "btn-check"
        self.fields["category"].empty_label = "Выберите категорию"
        self.fields["account"].empty_label = "Выберите счёт"
        if inst.pk:
            del self.fields["repeat"], self.fields["frequency"]
            if inst.receipt:
                self.fields["receipt"].help_text = format_html(
                    'Сейчас прикреплён: <a href="{}" target="_blank">{}</a>. Новый файл заменит его.',
                    reverse("transactions:receipt", args=[inst.pk]), os.path.basename(inst.receipt.name))
                self.fields["receipt_clear"] = forms.BooleanField(
                    label="Удалить прикреплённый чек", required=False)
                self.fields["receipt_clear"].col = 12
                self.fields["receipt_clear"].widget.attrs["class"] = "form-check-input"
        else:
            self.fields["frequency"].widget.attrs["class"] = "form-select"
            self.fields["repeat"].widget.attrs["class"] = "form-check-input"
            self.fields["repeat"].col = self.fields["frequency"].col = 6
            self.initial.setdefault("date", timezone.localdate())
            self.initial.setdefault("type", "expense")
            self.initial.setdefault("payment_method", "card")
            first = self.fields["account"].queryset.first()
            if first:
                self.initial.setdefault("account", first.pk)
            titles, suggest, self.quick_chips = _quick_entry_data()
            self.fields["title"].widget.titles = titles
            self.fields["title"].widget.attrs["data-suggest"] = json.dumps(suggest, ensure_ascii=False)
        self.fields["receipt"].col = 12
        self.setup_account_field()

    def clean_title(self):
        t = self.cleaned_data["title"].strip()
        if not t:
            raise forms.ValidationError("Введите название.")
        return t

    def clean_amount(self):
        a = self.cleaned_data["amount"]
        if a is None or a <= 0:
            raise forms.ValidationError("Сумма должна быть больше нуля.")
        return a

    def clean_receipt(self):
        f = self.cleaned_data.get("receipt")
        if isinstance(f, UploadedFile):
            ext = os.path.splitext(f.name)[1].lower()
            if ext not in RECEIPT_EXT:
                raise forms.ValidationError("Подходят фото (JPG, PNG, WEBP) и PDF.")
            if f.size > RECEIPT_MAX_MB * 1024 * 1024:
                raise forms.ValidationError(f"Файл больше {RECEIPT_MAX_MB} МБ.")
        return f

    def clean(self):
        data = super().clean()
        cat, kind = data.get("category"), data.get("type")
        if cat and kind and cat.type != kind:
            self.add_error("category", "Эта категория относится к другому типу операции.")
        return data

    def save(self, commit=True):
        creating = self.instance.pk is None
        repeat = creating and self.cleaned_data.get("repeat")
        self.instance.is_recurring = bool(repeat) or self.instance.is_recurring
        uploaded = isinstance(self.cleaned_data.get("receipt"), UploadedFile)
        if self.cleaned_data.get("receipt_clear") and not uploaded:
            self.instance.receipt = ""
        tx = super().save(commit)
        if commit:
            if self._old_receipt and tx.receipt.name != self._old_receipt:
                tx.receipt.storage.delete(self._old_receipt)  # заменённый или удалённый чек не копим на диске
            from apps.goals.services import sync_auto_save
            sync_auto_save(tx, create_if_missing=creating)
        if repeat and commit:
            rp = RecurringPayment(
                title=tx.title, amount=tx.amount, type=tx.type, category=tx.category, account=tx.account,
                payment_method=tx.payment_method, frequency=self.cleaned_data.get("frequency") or "monthly",
                next_date=tx.date, anchor_day=tx.date.day, comment=tx.comment[:200], auto_post=True)
            rp.next_date = rp.following(tx.date)
            rp.save()
            tx.recurring_source = rp
            tx.save(update_fields=["recurring_source"])
        return tx
