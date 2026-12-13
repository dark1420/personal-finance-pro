from django import forms
from django.utils.html import format_html, format_html_join

from .constants import COLOR_PALETTE, ICONS
from .models import AppSettings


class IconPickerWidget(forms.HiddenInput):
    """Сетка иконок Lucide; значение хранится в скрытом поле."""

    def render(self, name, value, attrs=None, renderer=None):
        hidden = super().render(name, value, attrs, renderer)
        buttons = format_html_join(
            "", '<button type="button" class="icon-opt{}" data-icon="{}" title="{}"><i data-lucide="{}"></i></button>',
            ((" active" if i == value else "", i, i, i) for i in ICONS))
        return format_html('<div class="icon-picker" data-icon-picker>{}<div class="icon-grid">{}</div></div>',
                           hidden, buttons)


class ColorPickerWidget(forms.TextInput):
    """Палитра готовых цветов + произвольный цвет."""
    input_type = "color"

    def render(self, name, value, attrs=None, renderer=None):
        attrs = {**(attrs or {}), "class": "form-control form-control-color"}
        inp = super().render(name, value or "#635BFF", attrs, renderer)
        sw = format_html_join("", '<button type="button" class="color-opt" data-color="{}" style="background:{}"></button>',
                              ((c, c) for c in COLOR_PALETTE))
        return format_html('<div class="color-picker" data-color-picker>{}<div class="color-swatches">{}</div></div>', inp, sw)


def _group_digits(text: str) -> str:
    """'31000000.5' -> '31 000 000.5' (для показа в поле суммы)."""
    from decimal import Decimal, InvalidOperation
    raw = str(text).replace(" ", "").replace(" ", "").replace(",", ".")
    try:
        d = Decimal(raw)
    except InvalidOperation:
        return str(text)
    if not d.is_finite():
        return str(text)
    sign, digits, exp = d.as_tuple()
    s = format(d, "f")
    int_part, _, frac = s.partition(".")
    frac = frac.rstrip("0")
    neg = "-" if int_part.startswith("-") else ""
    int_part = f"{int(int_part.lstrip('-') or 0):,}".replace(",", " ")
    return f"{neg}{int_part}.{frac}" if frac else f"{neg}{int_part}"


class MoneyInput(forms.TextInput):
    """Поле суммы: цифры разбиты на разряды (31 000 000), на сервере пробелы и запятая убираются."""

    def __init__(self, attrs=None):
        base = {"inputmode": "decimal", "autocomplete": "off", "data-money": "1"}
        super().__init__({**base, **(attrs or {})})

    def format_value(self, value):
        if value in (None, ""):
            return None
        return _group_digits(value)

    def value_from_datadict(self, data, files, name):
        v = data.get(name)
        if isinstance(v, str):
            v = "".join(v.split()).replace(",", ".")
        return v


class BootstrapMixin:
    """Bootstrap-классы для всех виджетов + раскладка по колонкам через `cols`."""
    cols: dict = {}

    def _style(self):
        for name, f in self.fields.items():
            if isinstance(f, forms.DecimalField) and not isinstance(f.widget, MoneyInput):
                keep = {k: v for k, v in f.widget.attrs.items() if k not in ("step", "min", "max", "type")}
                f.widget = MoneyInput(attrs=keep)
            w = f.widget
            if isinstance(w, (IconPickerWidget, ColorPickerWidget)):
                pass
            elif isinstance(w, forms.CheckboxInput):
                w.attrs["class"] = "form-check-input"
            elif isinstance(w, (forms.Select, forms.SelectMultiple)):
                w.attrs["class"] = (w.attrs.get("class", "") + " form-select").strip()
            else:
                w.attrs["class"] = (w.attrs.get("class", "") + " form-control").strip()
            f.col = self.cols.get(name, 12)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._style()


def date_input():
    return forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")


class GeneralSettingsForm(BootstrapMixin, forms.ModelForm):
    cols = {"base_currency": 6, "date_format": 6, "time_format": 6, "week_start": 6, "theme": 6,
            "warn_threshold": 6, "simple_mode": 12, "show_tips": 12}

    class Meta:
        model = AppSettings
        fields = ["base_currency", "date_format", "time_format", "week_start", "theme", "warn_threshold",
                  "simple_mode", "show_tips"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.simple_mode:  # в простом режиме валюту не спрашиваем (всё в основной валюте)
            del self.fields["base_currency"]

    def clean_warn_threshold(self):
        v = self.cleaned_data["warn_threshold"]
        if not 1 <= v <= 100:
            raise forms.ValidationError("От 1 до 100.")
        return v


class PaydaySettingsForm(BootstrapMixin, forms.ModelForm):
    cols = {"salary_day": 6, "advance_day": 6, "payday_exclude_goals": 12, "auto_save_percent": 6,
            "auto_save_goal": 6, "notify_enabled": 12}

    class Meta:
        model = AppSettings
        fields = ["salary_day", "advance_day", "payday_exclude_goals", "auto_save_percent", "auto_save_goal",
                  "notify_enabled"]
        widgets = {"salary_day": forms.NumberInput(attrs={"min": 1, "max": 31, "placeholder": "например, 5"}),
                   "advance_day": forms.NumberInput(attrs={"min": 1, "max": 31, "placeholder": "например, 20"}),
                   "auto_save_percent": forms.NumberInput(attrs={"min": 0, "max": 100})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["auto_save_goal"].empty_label = "Не выбрана"
        self.fields["auto_save_percent"].required = False

    def clean_auto_save_percent(self):
        return self.cleaned_data.get("auto_save_percent") or 0

    def clean(self):
        data = super().clean()
        if data.get("auto_save_percent") and not data.get("auto_save_goal"):
            self.add_error("auto_save_goal", "Выберите цель, куда откладывать.")
        if data.get("advance_day") and data.get("advance_day") == data.get("salary_day"):
            self.add_error("advance_day", "День аванса должен отличаться от дня зарплаты.")
        if data.get("advance_day") and not data.get("salary_day"):
            self.add_error("salary_day", "Укажите день зарплаты.")
        return data


class BackupSettingsForm(BootstrapMixin, forms.ModelForm):
    cols = {"auto_backup": 12, "backup_interval_days": 6, "backup_keep": 6, "backup_extra_dir": 12}

    class Meta:
        model = AppSettings
        fields = ["auto_backup", "backup_interval_days", "backup_keep", "backup_extra_dir"]

    def clean_backup_extra_dir(self):
        import tempfile
        from pathlib import Path

        from django.conf import settings
        raw = (self.cleaned_data.get("backup_extra_dir") or "").strip().strip('"')
        if not raw:
            return ""
        p = Path(raw)
        if not p.is_absolute():
            raise forms.ValidationError("Укажите полный путь, например D:\\OneDrive\\PF-backup.")
        try:
            same = p.resolve() == Path(settings.BACKUP_DIR).resolve()
        except OSError:
            same = False
        if same:
            raise forms.ValidationError("Это папка копий внутри проекта. Нужна другая папка, например в облаке.")
        try:
            p.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=p, prefix="pf_check_", delete=True):
                pass
        except OSError as e:
            raise forms.ValidationError(f"В эту папку нельзя записать: {e}") from e
        return str(p)

    def clean_backup_interval_days(self):
        v = self.cleaned_data["backup_interval_days"]
        if v < 1:
            raise forms.ValidationError("Минимум 1 день.")
        return v

    def clean_backup_keep(self):
        v = self.cleaned_data["backup_keep"]
        if v < 1:
            raise forms.ValidationError("Минимум 1 копия.")
        return v
