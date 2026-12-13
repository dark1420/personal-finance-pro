"""Резервные копии SQLite (через штатный backup API — безопасно при работающем приложении),
полный экспорт/импорт данных в JSON."""
import io
import logging
import re
import shutil
import sqlite3
import tempfile
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.core import serializers
from django.core.management import call_command
from django.db import DatabaseError, connection, connections, transaction
from django.utils import timezone

logger = logging.getLogger(__name__)
NAME_RE = re.compile(r"^pf_[0-9]{8}_[0-9]{6}_[a-z0-9\-]+\.sqlite3$")


def backup_dir() -> Path:
    p = Path(settings.BACKUP_DIR)
    p.mkdir(parents=True, exist_ok=True)
    return p


def list_backups() -> list[dict]:
    out = []
    for f in sorted(backup_dir().glob("pf_*.sqlite3"), reverse=True):
        if NAME_RE.match(f.name):
            st = f.stat()
            kind = f.stem.rsplit("_", 1)[-1]
            out.append({"name": f.name, "size": st.st_size, "kind": kind,
                        "mtime": datetime.fromtimestamp(st.st_mtime, tz=timezone.get_current_timezone())})
    return out


def backup_path(name: str) -> Path:
    """Путь только к существующей копии из нашей папки (защита от path traversal)."""
    if not NAME_RE.match(name):
        raise ValueError("Некорректное имя копии")
    p = backup_dir() / name
    if not p.is_file():
        raise FileNotFoundError(name)
    return p


def create_backup(kind: str = "manual") -> Path:
    from .models import AppSettings
    connection.ensure_connection()
    stamp = f"{timezone.localtime():%Y%m%d_%H%M%S}"
    dest_path, i = backup_dir() / f"pf_{stamp}_{kind}.sqlite3", 1
    while dest_path.exists():  # две копии в одну секунду
        i += 1
        dest_path = backup_dir() / f"pf_{stamp}_{kind}-{i}.sqlite3"
    with connection.cursor() as cur:  # VACUUM INTO — консистентная копия без блокировки приложения
        cur.execute("VACUUM INTO %s", [str(dest_path)])
    s = AppSettings.get()
    AppSettings.objects.filter(pk=s.pk).update(last_backup_at=timezone.now())
    if kind == "auto":
        _prune(s.backup_keep)
    if kind in ("auto", "manual"):
        mirror_backup(dest_path, s)
    return dest_path


def extra_dir(s=None) -> Path | None:
    from .models import AppSettings
    s = s or AppSettings.get()
    raw = (s.backup_extra_dir or "").strip()
    return Path(raw) if raw else None


def mirror_backup(path: Path, s=None) -> str:
    """Копирует файл копии и папку с чеками в «папку вне проекта» (облако, флешка). Возвращает текст ошибки или ''."""
    from .models import AppSettings
    s = s or AppSettings.get()
    target = extra_dir(s)
    if target is None:
        return ""
    try:
        target.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target / path.name)
        receipts = Path(settings.MEDIA_ROOT) / "receipts"
        if receipts.is_dir():
            shutil.copytree(receipts, target / "receipts", dirs_exist_ok=True)
        for old in sorted(target.glob("pf_*_auto*.sqlite3"), reverse=True)[max(1, s.backup_keep):]:
            old.unlink(missing_ok=True)
        AppSettings.objects.filter(pk=s.pk).update(last_extra_backup_at=timezone.now(), extra_backup_error="")
        return ""
    except (OSError, shutil.Error) as e:
        msg = f"{e.__class__.__name__}: {e}"[:290]
        AppSettings.objects.filter(pk=s.pk).update(extra_backup_error=msg)
        logger.warning("Копия во внешнюю папку не создана: %s", msg)
        return msg


def _prune(keep: int):
    autos = [b for b in list_backups() if b["kind"].startswith("auto")]
    for b in autos[max(1, keep):]:
        try:
            (backup_dir() / b["name"]).unlink()
        except OSError:
            pass


def delete_backup(name: str):
    backup_path(name).unlink()


def validate_backup_file(path: Path):
    """Проверяет, что файл — корректная база SQLite этого приложения."""
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            if con.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError("База повреждена (integrity_check).")
            tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        finally:
            con.close()
    except sqlite3.DatabaseError as e:
        raise ValueError(f"Это не файл базы SQLite: {e}") from e
    need = {"transactions_transaction", "accounts_account", "categories_category"}
    if not need <= tables:
        raise ValueError("Файл не похож на резервную копию Personal Finance Pro.")


def _snapshot_users():
    from django.contrib.auth import get_user_model
    User = get_user_model()
    try:
        return list(User.objects.values())
    except DatabaseError:  # таблицы пользователей ещё нет
        return []


def _snapshot_sessions():
    from django.contrib.sessions.models import Session
    try:
        return list(Session.objects.values())
    except DatabaseError:
        return []


def _restore_sessions(rows):
    """Текущие сессии входа тоже остаются: после восстановления копии выходить из системы не нужно."""
    from django.contrib.sessions.models import Session
    if not rows:
        return
    with transaction.atomic():
        Session.objects.all().delete()
        Session.objects.bulk_create([Session(**r) for r in rows])


def _restore_users(rows):
    """Учётные записи не берутся из копии: остаются текущие логин и хеш пароля."""
    from django.contrib.auth import get_user_model
    if not rows:
        return
    User = get_user_model()
    with transaction.atomic():
        User.objects.all().delete()
        User.objects.bulk_create([User(**r) for r in rows])


def restore_from_path(path: Path):
    validate_backup_file(path)
    create_backup("prerestore")  # страховочная копия текущего состояния
    users, sessions = _snapshot_users(), _snapshot_sessions()
    db_name = str(connection.settings_dict["NAME"])
    connections.close_all()
    src, dest = sqlite3.connect(str(path)), sqlite3.connect(db_name, timeout=20)
    try:
        src.backup(dest)  # копирует страницы копии в файл рабочей базы
    finally:
        src.close()
        dest.close()
    call_command("migrate", verbosity=0, interactive=False)  # если копия старее по схеме
    _restore_users(users)
    _restore_sessions(sessions)


def restore_uploaded(fileobj):
    with tempfile.NamedTemporaryFile(suffix=".sqlite3", delete=False) as tmp:
        for chunk in fileobj.chunks():
            tmp.write(chunk)
    p = Path(tmp.name)
    try:
        restore_from_path(p)
    finally:
        p.unlink(missing_ok=True)


# ---------- JSON экспорт / импорт ----------

def _models_in_order():
    from apps.accounts.models import Account, Transfer
    from apps.budgets.models import Budget, CategoryLimit
    from apps.categories.models import Category
    from apps.debts.models import Debt, DebtPayment
    from apps.goals.models import Goal, GoalContribution
    from apps.loans.models import Loan, LoanPayment
    from apps.recurring.models import RecurringPayment
    from apps.transactions.models import Transaction
    from .models import AppSettings, ExchangeRate
    return [AppSettings, ExchangeRate, Category, Account, RecurringPayment, Transaction, Transfer,
            Budget, CategoryLimit, Goal, GoalContribution, Loan, LoanPayment, Debt, DebtPayment]


def export_json() -> str:
    objs = []
    for m in _models_in_order():
        objs.extend(m.objects.all().order_by("pk"))
    return serializers.serialize("json", objs, indent=1)


def wipe_all_data(keep_defaults=True, keep_settings=None):
    """Стирает данные. Настройки и курсы валют по умолчанию сохраняются (кроме полной замены при импорте)."""
    from apps.core.seed import ensure_defaults
    from .models import AppSettings, ExchangeRate
    from apps.transactions.models import keep_receipt_files
    keep_settings = keep_defaults if keep_settings is None else keep_settings
    with keep_receipt_files():
        for m in reversed(_models_in_order()):
            if keep_settings and m in (AppSettings, ExchangeRate):
                continue
            m.objects.all().delete()
    if keep_defaults:
        ensure_defaults()


def _prepare_json(text: str) -> str:
    """Проверяет структуру файла и отбрасывает поля, которых больше нет в программе (экспорт старой версии).
    Неизвестные модели не пропускаются: файл с чужими данными не должен стереть базу."""
    import json
    data = json.loads(text)
    if not isinstance(data, list):
        raise ValueError("Ожидался список объектов экспорта.")
    models = {m._meta.label_lower: m for m in _models_in_order()}
    for o in data:
        label = str(o.get("model", "")).lower() if isinstance(o, dict) else ""
        if label not in models:
            raise ValueError(f"Неожиданная модель в файле: {o.get('model') if isinstance(o, dict) else o!r}")
        known = {f.name for f in models[label]._meta.concrete_fields}
        o["fields"] = {k: v for k, v in (o.get("fields") or {}).items() if k in known}
    return json.dumps(data)


def import_json(text: str) -> int:
    """Полная замена данных содержимым JSON-экспорта. Атомарно: при ошибке данные не меняются."""
    objs = list(serializers.deserialize("json", io.StringIO(_prepare_json(text))))
    if not objs:
        raise ValueError("В файле нет данных. Ничего не изменено.")
    allowed = set(_models_in_order())
    for o in objs:
        if o.object.__class__ not in allowed:
            raise ValueError(f"Неожиданная модель в файле: {o.object.__class__.__name__}")
    with transaction.atomic():
        wipe_all_data(keep_defaults=False)
        for o in objs:
            o.save()
        from apps.core.seed import ensure_defaults
        ensure_defaults()
    return len(objs)
