from django.apps import AppConfig
from django.db.backends.signals import connection_created
from django.db.models.signals import post_migrate


def _sqlite_unicode(sender, connection, **kwargs):
    """SQLite по умолчанию не умеет регистронезависимый поиск по кириллице — исправляем LOWER()."""
    if connection.vendor == "sqlite":
        connection.connection.create_function(
            "LOWER", 1, lambda s: s.lower() if isinstance(s, str) else s, deterministic=True)


def _ensure_defaults(sender, **kwargs):
    from .seed import ensure_defaults
    ensure_defaults()


class CoreConfig(AppConfig):
    name = "apps.core"
    label = "core"
    verbose_name = "Ядро"

    def ready(self):
        connection_created.connect(_sqlite_unicode)
        post_migrate.connect(_ensure_defaults, sender=self)
