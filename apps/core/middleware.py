"""Раз в сутки при первом обращении: проводит автоплатежи и делает автоматическую резервную копию."""
import logging

from django.conf import settings
from django.utils import timezone

logger = logging.getLogger(__name__)
_last_run = {"date": None}


def run_daily_jobs(force=False):
    from apps.recurring.models import process_due
    from . import backup
    from .models import AppSettings

    today = timezone.localdate()
    s = AppSettings.get()
    created = 0
    if force or s.last_recurring_run != today:
        created = process_due(today)
        s.last_recurring_run = today
        s.save(update_fields=["last_recurring_run"])
        from django.core.management import call_command
        call_command("clearsessions")  # удаляет из базы просроченные сессии входа
    if s.auto_backup:
        last = s.last_backup_at
        if force or last is None or (timezone.now() - last).days >= max(1, s.backup_interval_days):
            backup.create_backup("auto")
    return created


class DailyJobsMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        today = timezone.localdate()
        if (not settings.TESTING and _last_run["date"] != today
                and not request.path.startswith(("/static", "/favicon"))):
            try:
                run_daily_jobs()
                _last_run["date"] = today
            except Exception:  # фоновые задачи не должны ломать страницы
                logger.exception("daily jobs failed")
        return self.get_response(request)
