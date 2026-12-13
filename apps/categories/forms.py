from django import forms

from apps.core.forms import BootstrapMixin, ColorPickerWidget, IconPickerWidget

from .models import Category


class CategoryForm(BootstrapMixin, forms.ModelForm):
    cols = {"name": 8, "type": 4, "is_return": 12, "is_active": 12}

    class Meta:
        model = Category
        fields = ["name", "type", "icon", "color", "is_return", "is_active"]
        widgets = {"icon": IconPickerWidget(), "color": ColorPickerWidget()}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk and self.instance.transactions.exists():
            self.fields["type"].disabled = True
            self.fields["type"].help_text = "Тип нельзя изменить: есть операции."

    def clean_name(self):
        return self.cleaned_data["name"].strip()

    def clean_is_return(self):
        v = self.cleaned_data.get("is_return")
        kind = self.data.get("type") or (self.instance.type if self.instance.pk else None)
        if v and kind != "saving":
            raise forms.ValidationError("Возврат бывает только у накоплений.")
        return v

    def clean(self):
        data = super().clean()
        name, kind = data.get("name"), data.get("type") or (self.instance.type if self.instance.pk else None)
        if name and kind:
            qs = Category.objects.filter(name__iexact=name, type=kind).exclude(pk=self.instance.pk)
            if qs.exists():
                self.add_error("name", "Такая категория уже есть.")
        return data
