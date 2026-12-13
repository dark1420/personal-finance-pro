from django.contrib import messages
from django.contrib.auth import get_user_model, login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_not_required
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_POST

from . import throttle
from .forms import LoginForm, SetupForm, StyledPasswordChangeForm


def _has_users():
    return get_user_model().objects.exists()


def _next_url(request):
    nxt = request.POST.get("next") or request.GET.get("next") or ""
    if url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return nxt
    return "core:dashboard"


@login_not_required
@sensitive_post_parameters("password")
@csrf_protect
@never_cache
def login_view(request):
    if not _has_users():
        return redirect("users:setup")
    if request.user.is_authenticated:
        return redirect(_next_url(request))
    form = LoginForm(request, data=request.POST or None)
    locked = False
    if request.method == "POST":
        username = request.POST.get("username", "")
        if throttle.is_locked(request, username):
            locked = True
            form = LoginForm(request)
            form.initial["username"] = username
        elif form.is_valid():
            throttle.reset(request, username)
            login(request, form.get_user())
            if not form.cleaned_data.get("remember"):
                request.session.set_expiry(0)  # до закрытия браузера
            return redirect(_next_url(request))
        else:
            throttle.register_failure(request, username)
    return render(request, "users/login.html", {
        "form": form, "locked": locked, "lock_minutes": throttle.LOCK_SECONDS // 60,
        "next": request.GET.get("next", ""),
    })


@login_not_required
@sensitive_post_parameters("password1", "password2")
@csrf_protect
@never_cache
def setup_view(request):
    """Первый запуск: создание учётной записи. Доступно, только пока в базе нет ни одного пользователя."""
    if _has_users():
        return redirect("users:login")
    form = SetupForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user)
        messages.success(request, "Учётная запись создана. Добро пожаловать!")
        return redirect("core:dashboard")
    return render(request, "users/setup.html", {"form": form})


@require_POST
def logout_view(request):
    logout(request)
    return redirect("users:login")


@sensitive_post_parameters()
@never_cache
def password_change(request):
    form = StyledPasswordChangeForm(request.user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        update_session_auth_hash(request, user)  # остальные сессии станут недействительными
        messages.success(request, "Пароль изменён")
        return redirect("/settings/?tab=security")
    return render(request, "core/form_page.html", {"form": form, "title": "Смена пароля", "submit": "Сменить пароль"})
