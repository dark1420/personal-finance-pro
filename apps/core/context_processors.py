from django.conf import settings
from django.urls import reverse
from django.utils import timezone

from .constants import CURRENCIES
from .models import AppSettings

# (ключ, адрес, иконка, название). Ключ «payments» объединяет регулярные платежи, кредиты и долги.
NAV_SIMPLE = [
    ("dashboard", "core:dashboard", "layout-dashboard", "Дашборд"),
    ("transactions", "transactions:list", "arrow-left-right", "Операции"),
    ("accounts", "accounts:list", "wallet", "Счета"),
    ("budgets", "budgets:index", "chart-pie", "Бюджет"),
    ("goals", "goals:list", "target", "Цели"),
    ("payments", "recurring:list", "repeat", "Платежи"),
    ("settings", "core:settings", "settings", "Настройки"),
]
NAV_FULL = [
    ("dashboard", "core:dashboard", "layout-dashboard", "Дашборд"),
    ("transactions", "transactions:list", "arrow-left-right", "Операции"),
    ("accounts", "accounts:list", "wallet", "Счета"),
    ("budgets", "budgets:index", "chart-pie", "Бюджет"),
    ("goals", "goals:list", "target", "Цели"),
    ("analytics", "analytics:index", "chart-column", "Аналитика"),
    ("payments", "recurring:list", "repeat", "Платежи"),
    ("categories", "categories:list", "tags", "Категории"),
    ("reports", "reports:index", "file-text", "Отчёты"),
    ("settings", "core:settings", "settings", "Настройки"),
]
PAYMENT_APPS = {"recurring", "loans", "debts"}


def app_context(request):
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return {}
    from apps.accounts.models import Account
    s = AppSettings.get()
    match = getattr(request, "resolver_match", None)
    app = (match.app_name if match else "") or ""
    active = ""
    if match:
        if match.url_name == "dashboard":
            active = "dashboard"
        elif match.url_name and match.url_name.startswith("settings"):
            active = "settings"
        else:
            active = "payments" if app in PAYMENT_APPS else app
    multi_account = Account.objects.filter(is_active=True).count() > 1
    items = NAV_SIMPLE if s.simple_mode else NAV_FULL
    nav = []
    for k, u, i, t in items:
        # в простом режиме «Счета» видны, когда счетов больше одного (или вы уже на этой странице)
        if k == "accounts" and s.simple_mode and not (multi_account or active == "accounts"):
            continue
        nav.append({"key": k, "url": reverse(u), "icon": i, "title": t, "active": k == active})
    alerts, payment_alerts = [], []
    if not request.path.startswith("/static"):
        from apps.budgets.services import alerts as budget_alerts
        from .notify import collect
        today = timezone.localdate()
        alerts = budget_alerts(today)
        payment_alerts = collect(today)
    return {
        "app_settings": s, "base_currency": s.base_currency, "date_format": s.date_format,
        "time_format": s.time_format, "nav": nav, "budget_alerts": alerts, "payment_alerts": payment_alerts,
        "currencies": CURRENCIES, "today": timezone.localdate(), "debug": settings.DEBUG,
        "simple_mode": s.simple_mode, "multi_account": multi_account,
        "show_accounts": (not s.simple_mode) or multi_account,
    }
