from django import forms

from apps.categories.models import Category
from apps.core.forms import BootstrapMixin

from .models import Budget, CategoryLimit


class BudgetForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = Budget
        fields = ["total_limit"]
        widgets = {"total_limit": forms.NumberInput(attrs={"step": "1000", "min": "0"})}
        labels = {"total_limit": "Общий лимит расходов на месяц"}


class CategoryLimitForm(BootstrapMixin, forms.ModelForm):
    class Meta:
        model = CategoryLimit
        fields = ["category", "limit"]
        widgets = {"limit": forms.NumberInput(attrs={"step": "1000", "min": "0.01"})}

    def __init__(self, *args, budget=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.budget = budget or self.instance.budget
        used = self.budget.limits.exclude(pk=self.instance.pk).values_list("category_id", flat=True)
        self.fields["category"].queryset = Category.objects.filter(type="expense", is_active=True).exclude(id__in=used)
        if self.instance.pk:
            self.fields["category"].disabled = True

    def save(self, commit=True):
        self.instance.budget = self.budget
        return super().save(commit)
