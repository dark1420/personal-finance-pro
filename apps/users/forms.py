"""Формы входа, первичной настройки и смены пароля.

Пароли никогда не хранятся в открытом виде: Django сохраняет только хеш
(по умолчанию PBKDF2-SHA256 со случайной солью и большим числом итераций),
см. PASSWORD_HASHERS в config/settings.py.
"""
from django import forms
from django.contrib.auth.forms import AuthenticationForm, PasswordChangeForm, UserCreationForm


def _style(form):
    for name, f in form.fields.items():
        if isinstance(f.widget, forms.CheckboxInput):
            continue
        f.widget.attrs.setdefault("class", "form-control")


class LoginForm(AuthenticationForm):
    remember = forms.BooleanField(label="Запомнить меня", required=False, initial=True)

    error_messages = {
        "invalid_login": "Неверный логин или пароль.",
        "inactive": "Учётная запись отключена.",
    }

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields["username"].label = "Логин"
        self.fields["username"].widget.attrs.update(autocomplete="username", autofocus=True)
        self.fields["password"].widget.attrs.update(autocomplete="current-password")
        _style(self)


class SetupForm(UserCreationForm):
    """Создание первой (владельца) учётной записи."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields["username"].label = "Логин"
        self.fields["username"].widget.attrs.update(autocomplete="username", autofocus=True)
        _style(self)

    def save(self, commit=True):
        user = super().save(commit=False)  # set_password() уже вызван — в базе будет только хеш
        user.is_staff = user.is_superuser = True
        if commit:
            user.save()
        return user


class StyledPasswordChangeForm(PasswordChangeForm):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        _style(self)
