"""Уведомления Windows о платежах: сегодня, завтра и просроченные.

Работают только пока запущена программа (run.py). Включаются в настройках. За день показывается одно
общее уведомление. Текст передаётся в PowerShell через переменные окружения, а не в команде.
"""
import logging
import os
import subprocess
import sys
import threading
import time
from datetime import date, timedelta

from django.utils import timezone

from .models import AppSettings

logger = logging.getLogger(__name__)
CREATE_NO_WINDOW = 0x08000000

_PS_SCRIPT = (
    "Add-Type -AssemblyName System.Windows.Forms; Add-Type -AssemblyName System.Drawing; "
    "$n = New-Object System.Windows.Forms.NotifyIcon; "
    "$n.Icon = [System.Drawing.SystemIcons]::Information; "
    "$n.BalloonTipTitle = $env:PF_TITLE; $n.BalloonTipText = $env:PF_TEXT; "
    "$n.Visible = $true; $n.ShowBalloonTip(15000); Start-Sleep -Seconds 16; $n.Dispose()"
)


def _when(d: date, today: date) -> str:
    if d == today:
        return "сегодня"
    if d == today + timedelta(days=1):
        return "завтра"
    return f"просрочен с {d:%d.%m}"


def collect(today: date) -> list[str]:
    """Строки для уведомления: что нужно оплатить или вернуть сегодня, завтра или уже просрочено."""
    from apps.debts.models import Debt
    from apps.loans.models import Loan
    from apps.recurring.models import RecurringPayment

    limit = today + timedelta(days=1)
    lines = []
    for rp in RecurringPayment.objects.filter(is_active=True, next_date__lte=limit).exclude(type="income"):
        lines.append(f"{rp.title}: {_when(rp.next_date, today)}")
    for loan in Loan.objects.prefetch_related("payments"):
        nd = loan.next_due
        if nd and nd <= limit:
            lines.append(f"{loan.name}: платёж {_when(nd, today)}")
    for debt in Debt.objects.filter(due_date__isnull=False, due_date__lte=limit).prefetch_related("payments"):
        if debt.is_closed:
            continue
        who = "Верните долг" if debt.direction == Debt.I_OWE else "Вам должен"
        lines.append(f"{who}: {debt.person}, срок {_when(debt.due_date, today)}")
    return lines


def show_windows_notification(title: str, text: str) -> bool:
    """Показывает всплывающее уведомление Windows. Возвращает False, если это не Windows или PowerShell не запустился."""
    if sys.platform != "win32":
        return False
    env = {**os.environ, "PF_TITLE": title[:60], "PF_TEXT": text[:250]}
    try:
        subprocess.Popen(["powershell", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden",
                          "-Command", _PS_SCRIPT], env=env, creationflags=CREATE_NO_WINDOW,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except OSError:
        logger.warning("Не удалось запустить PowerShell для уведомления")
        return False


def notify_due(force: bool = False) -> int:
    """Показывает общее уведомление о платежах, если оно включено и сегодня ещё не показывалось.
    Возвращает число пунктов в уведомлении."""
    s = AppSettings.get()
    today = timezone.localdate()
    if not force and (not s.notify_enabled or s.last_notify_date == today):
        return 0
    lines = collect(today)
    if not lines:
        return 0
    text = "; ".join(lines[:4]) + (f" и ещё {len(lines) - 4}" if len(lines) > 4 else "")
    if show_windows_notification(f"Платежи: {len(lines)}", text) and not force:
        AppSettings.objects.filter(pk=s.pk).update(last_notify_date=today)
    return len(lines)


def start_background(interval: int = 1800):
    """Фоновый поток: раз в полчаса проверяет, не пора ли показать уведомление. Только для Windows."""
    if sys.platform != "win32":
        return None

    def loop():
        from django.db import close_old_connections
        time.sleep(20)
        while True:
            try:
                notify_due()
            except Exception:  # уведомления не должны ронять приложение
                logger.exception("notify failed")
            finally:
                close_old_connections()
            time.sleep(interval)

    t = threading.Thread(target=loop, daemon=True, name="pf-notify")
    t.start()
    return t
