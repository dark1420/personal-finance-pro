from django.core.management.base import BaseCommand

from apps.core import demo
from apps.transactions.models import Transaction


class Command(BaseCommand):
    help = "Загружает демонстрационные данные (по умолчанию — только если база пуста)."

    def add_arguments(self, parser):
        parser.add_argument("--force", action="store_true", help="Стереть данные и загрузить демо заново")

    def handle(self, *args, **opts):
        if Transaction.objects.exists() and not opts["force"]:
            self.stdout.write("В базе уже есть данные — демо не загружено (используйте --force).")
            return
        n = demo.reset_and_load()
        self.stdout.write(self.style.SUCCESS(f"Демо-данные загружены: {n} транзакций."))
