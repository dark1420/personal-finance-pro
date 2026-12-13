import json
import sys
import urllib.error
import urllib.request
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_not_required
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import backup, insights, notify
from .constants import CURRENCY_CODES, CURRENCY_SYMBOLS
from .dateutils import add_months, month_end, month_start
from .forms import BackupSettingsForm, GeneralSettingsForm, PaydaySettingsForm
from .models import AppSettings, ExchangeRate
from .payday import cushion, payday_status
from .services import (ZERO, Converter, account_balances, avg_daily_expense, expense_by_category, monthly_series,
                       period_totals, savings_net, total_balance)
from .templatetags.finance import format_money


def _f(x):
    return float(round(x, 2))


def dashboard(request):
    from apps.budgets.services import month_status
    from apps.debts.models import Debt
    from apps.goals.models import Goal
    from apps.loans.models import Loan
    from apps.recurring.models import RecurringPayment
    from apps.transactions.models import Transaction

    conv = Converter()
    s = AppSettings.get()
    today = timezone.localdate()
    start, end = month_start(today), month_end(today)
    rows = account_balances(conv)
    total = total_balance(conv, rows)
    cur = period_totals(conv, start, today)
    pstart = add_months(start, -1)
    prev = period_totals(conv, pstart, month_end(pstart))
    series = monthly_series(conv, add_months(start, -11), end)
    cats = expense_by_category(conv, start, end)
    labels = [f"{r['month']:%m.%y}" for r in series]
    fmt = lambda v: format_money(v, conv.base)  # noqa: E731

    charts = {
        "flow": {"labels": labels, "income": [_f(r["income"]) for r in series],
                 "expense": [_f(r["expense"]) for r in series]},
        "cats": {"labels": [c["name"] for c in cats], "values": [_f(c["amount"]) for c in cats],
                 "colors": [c["color"] for c in cats]},
        "compare": {"labels": ["Доходы", "Расходы"],
                    "prev": [_f(prev["income"]), _f(prev["expense"])],
                    "cur": [_f(cur["income"]), _f(cur["expense"])]},
    }
    upcoming = list(RecurringPayment.objects.filter(is_active=True, next_date__lte=today + timedelta(days=30))
                    .select_related("category", "account").order_by("next_date")[:6])
    cards = {
        "total": total, "income": cur["income"], "expense": cur["expense"], "net": cur["net"],
        "avg_day": avg_daily_expense(conv, today), "savings": cur["savings_rate"],
        "saved": cur["saved"], "saved_total": savings_net(conv),
        "income_delta": _delta(cur["income"], prev["income"]), "expense_delta": _delta(cur["expense"], prev["expense"]),
    }
    loans = [l for l in Loan.objects.prefetch_related("payments") if not l.is_closed]
    debts = [d for d in Debt.objects.prefetch_related("payments") if not d.is_closed]
    debts_owe_me = [d for d in debts if d.direction == Debt.OWE_ME]
    debts_i_owe = [d for d in debts if d.direction == Debt.I_OWE]
    obligations = {
        "loans": loans, "loans_remaining": sum((l.remaining for l in loans), ZERO),
        "loans_next": min(loans, key=lambda l: l.next_due) if loans else None,
        "owe_me": debts_owe_me, "owe_me_sum": sum((d.remaining for d in debts_owe_me), ZERO),
        "i_owe": debts_i_owe, "i_owe_sum": sum((d.remaining for d in debts_i_owe), ZERO),
        "overdue": sum(1 for d in debts if d.is_overdue),
    } if (loans or debts) else None
    return render(request, "core/dashboard.html", {
        "cards": cards, "chart_payload": {"currency": CURRENCY_SYMBOLS[conv.base], "charts": charts},
        "has_data": Transaction.objects.exists(),
        "recent": Transaction.objects.select_related("category", "account")[:8],
        "upcoming": upcoming, "goals": Goal.objects.prefetch_related("contributions")[:4],
        "budget": month_status(today, conv), "tips": insights.build(today, conv, fmt) if s.show_tips else [],
        "accounts_count": len(rows), "month_start": start,
        "payday": payday_status(today, conv, s), "cushion": cushion(today, conv), "obligations": obligations,
    })


def _delta(cur, prev):
    if prev and prev != 0:
        return float((cur - prev) / abs(prev) * 100)
    return None


# ---------------------------- Настройки ----------------------------

def settings_page(request):
    s = AppSettings.get()
    if request.method == "POST" and request.POST.get("form") == "general":
        form = GeneralSettingsForm(request.POST, instance=s)
        if form.is_valid():
            form.save()
            messages.success(request, "Настройки сохранены")
            return redirect("core:settings")
    else:
        form = GeneralSettingsForm(instance=s)
    bform = BackupSettingsForm(instance=s)
    pform = PaydaySettingsForm(instance=s)
    rates = list(ExchangeRate.objects.exclude(code="UZS").order_by("code"))
    return render(request, "core/settings.html", {
        "form": form, "bform": bform, "pform": pform, "rates": rates, "backups": backup.list_backups(),
        "rates_placeholder": any(r.is_placeholder for r in rates),
        "tab": request.GET.get("tab", "general"), "lan_urls": lan_urls(request),
        "is_windows": sys.platform == "win32",
    })


def lan_urls(request) -> list[str]:
    """Адреса, по которым открыть приложение с телефона. Работают, если запущено через start_phone.bat."""
    from .lan import local_ips
    port = request.get_port()
    return [f"http://{ip}:{port}/" for ip in local_ips()]


@require_POST
def settings_payday_config(request):
    form = PaydaySettingsForm(request.POST, instance=AppSettings.get())
    if form.is_valid():
        form.save()
        messages.success(request, "Настройки зарплаты сохранены")
    else:
        messages.error(request, "Проверьте значения: " + "; ".join(e for es in form.errors.values() for e in es))
    return redirect("/settings/?tab=salary")


@require_POST
def notify_test(request):
    if notify.show_windows_notification("Personal Finance Pro", "Проверка уведомлений: всё работает."):
        messages.success(request, "Тестовое уведомление отправлено. Оно появится в углу экрана на несколько секунд.")
    else:
        messages.error(request, "Уведомление не показано: нужна Windows и PowerShell.")
    return redirect("/settings/?tab=salary")


@login_not_required
def web_manifest(request):
    """Манифест, чтобы приложение можно было добавить на экран телефона как значок."""
    return JsonResponse({
        "name": "Personal Finance Pro", "short_name": "Финансы", "start_url": "/", "scope": "/",
        "display": "standalone", "background_color": "#0E1220", "theme_color": "#635BFF", "lang": "ru",
        "icons": [{"src": "/static/icons/icon-192.png", "sizes": "192x192", "type": "image/png"},
                  {"src": "/static/icons/icon-512.png", "sizes": "512x512", "type": "image/png"}],
    }, content_type="application/manifest+json")


@require_POST
def settings_backup_config(request):
    form = BackupSettingsForm(request.POST, instance=AppSettings.get())
    if form.is_valid():
        form.save()
        messages.success(request, "Настройки резервного копирования сохранены")
    else:
        messages.error(request, "Проверьте значения: " + "; ".join(e for es in form.errors.values() for e in es))
    return redirect("/settings/?tab=backup")


@require_POST
def theme_save(request):
    theme = request.POST.get("theme")
    if theme in ("light", "dark", "auto"):
        AppSettings.objects.filter(pk=1).update(theme=theme)
        return JsonResponse({"ok": True})
    return JsonResponse({"ok": False}, status=400)


@require_POST
def rates_save(request):
    changed = 0
    for r in ExchangeRate.objects.exclude(code="UZS"):
        raw = request.POST.get(f"rate_{r.code}", "").strip().replace(",", ".").replace(" ", "")
        if not raw:
            continue
        try:
            val = Decimal(raw)
        except InvalidOperation:
            messages.error(request, f"Курс {r.code}: «{raw}» — не число")
            return redirect("/settings/?tab=currency")
        if val <= 0:
            messages.error(request, f"Курс {r.code} должен быть больше нуля")
            return redirect("/settings/?tab=currency")
        if val != r.rate_uzs or r.is_placeholder:
            r.rate_uzs, r.is_placeholder, r.source = val, False, "ручной ввод"
            r.save()
            changed += 1
    messages.success(request, f"Курсов обновлено: {changed}" if changed else "Курсы не изменились")
    return redirect("/settings/?tab=currency")


@require_POST
def rates_fetch(request):
    """Необязательное обновление курсов с официального API ЦБ Узбекистана (cbu.uz). Только по нажатию кнопки."""
    url = "https://cbu.uz/ru/arkhiv-kursov-valyut/json/"
    try:
        with urllib.request.urlopen(url, timeout=6) as resp:  # noqa: S310
            data = json.loads(resp.read().decode("utf-8"))
        wanted = {row["Ccy"]: row for row in data if row.get("Ccy") in CURRENCY_CODES}
        n = 0
        for code, row in wanted.items():
            nominal = Decimal(str(row.get("Nominal") or 1))
            rate = Decimal(str(row["Rate"]).replace(",", ".")) / nominal
            ExchangeRate.objects.filter(code=code).update(
                rate_uzs=rate, is_placeholder=False, source=f"cbu.uz от {row.get('Date', '')}")
            n += 1
        messages.success(request, f"Курсы обновлены с cbu.uz ({n} валюты)")
    except (urllib.error.URLError, OSError, ValueError, KeyError, InvalidOperation, json.JSONDecodeError) as e:
        messages.error(request, f"Не удалось получить курсы (нет интернета или сервис недоступен). "
                                f"Введите курсы вручную. Причина: {e}")
    return redirect("/settings/?tab=currency")


# ---------------------------- Резервные копии ----------------------------

@require_POST
def backup_create(request):
    p = backup.create_backup("manual")
    s = AppSettings.get()
    messages.success(request, f"Резервная копия создана: {p.name}")
    if backup.extra_dir(s):
        if s.extra_backup_error:
            messages.error(request, f"Копия во внешнюю папку не создана: {s.extra_backup_error}")
        else:
            messages.success(request, f"Копия также сохранена в: {backup.extra_dir(s)}")
    return redirect("/settings/?tab=backup")


@require_POST
def backup_restore(request, name):
    try:
        backup.restore_from_path(backup.backup_path(name))
        messages.success(request, f"База восстановлена из копии {name}. Перед этим сохранена страховочная копия.")
    except (ValueError, FileNotFoundError) as e:
        messages.error(request, f"Не удалось восстановить: {e}")
    return redirect("/settings/?tab=backup")


@require_POST
def backup_upload(request):
    f = request.FILES.get("file")
    if not f:
        messages.error(request, "Выберите файл резервной копии (.sqlite3)")
    else:
        try:
            backup.restore_uploaded(f)
            messages.success(request, "База восстановлена из загруженного файла")
        except ValueError as e:
            messages.error(request, f"Не удалось восстановить: {e}")
    return redirect("/settings/?tab=backup")


@require_POST
def backup_delete(request, name):
    try:
        backup.delete_backup(name)
        messages.success(request, "Копия удалена")
    except (ValueError, FileNotFoundError):
        messages.error(request, "Копия не найдена")
    return redirect("/settings/?tab=backup")


def backup_download(request, name):
    try:
        p = backup.backup_path(name)
    except (ValueError, FileNotFoundError):
        raise Http404
    return FileResponse(open(p, "rb"), as_attachment=True, filename=name)


# ---------------------------- Данные ----------------------------

def data_export(request):
    resp = HttpResponse(backup.export_json(), content_type="application/json; charset=utf-8")
    resp["Content-Disposition"] = f'attachment; filename="personal_finance_{timezone.localdate()}.json"'
    return resp


@require_POST
def data_import(request):
    f = request.FILES.get("file")
    if not f:
        messages.error(request, "Выберите JSON-файл экспорта")
        return redirect("/settings/?tab=data")
    backup.create_backup("preimport")
    try:
        n = backup.import_json(f.read().decode("utf-8"))
        messages.success(request, f"Данные заменены содержимым файла ({n} записей). Старые данные сохранены в копии.")
    except Exception as e:  # битый JSON/неверная структура — данные не тронуты (атомарно)
        messages.error(request, f"Импорт не выполнен, данные не изменены: {e}")
    return redirect("/settings/?tab=data")


@require_POST
def csv_import(request):
    from apps.reports.imports import import_csv
    f = request.FILES.get("file")
    if not f:
        messages.error(request, "Выберите CSV-файл")
        return redirect("/settings/?tab=data")
    n, errors = import_csv(f.read())
    if errors:
        messages.error(request, "Импорт отменён: " + " | ".join(errors[:6]))
    else:
        messages.success(request, f"Импортировано транзакций: {n}")
    return redirect("/settings/?tab=data")


@require_POST
def data_wipe(request):
    if request.POST.get("confirm") != "УДАЛИТЬ":
        messages.error(request, "Для удаления введите слово УДАЛИТЬ")
        return redirect("/settings/?tab=data")
    backup.create_backup("prewipe")
    backup.wipe_all_data()
    messages.success(request, "Все данные удалены (копия сохранена). Стандартные категории восстановлены.")
    return redirect("core:dashboard")
