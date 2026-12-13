#!/usr/bin/env python
"""Запуск Personal Finance Pro одной командой: python run.py

- перед обновлением базы делает её копию;
- применяет миграции;
- запускает сервер на http://127.0.0.1:8000 и открывает браузер;
- если приложение уже запущено, просто открывает его в браузере.

Параметры:
  --port=8001      другой порт
  --no-browser     не открывать браузер
  --lan            режим «с телефона»: доступ из домашней сети (см. start_phone.bat)
"""
import os
import socket
import sys
import threading
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

BASE = Path(__file__).resolve().parent
os.chdir(BASE)
sys.path.insert(0, str(BASE))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")


def _arg(args, name, default=None):
    for a in args:
        if a.startswith(f"--{name}="):
            return a.split("=", 1)[1]
    return default


def _port_busy(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def _is_our_app(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/auth/login/", timeout=3) as r:  # noqa: S310
            return "Personal Finance Pro" in r.read(20000).decode("utf-8", errors="ignore")
    except (urllib.error.URLError, OSError):
        return False


def _premigrate_backup(connection):
    """Если есть неприменённые миграции, сохраняет копию базы перед обновлением."""
    import sqlite3
    from datetime import datetime

    from django.db.migrations.executor import MigrationExecutor

    db = Path(str(connection.settings_dict["NAME"]))
    if not db.exists() or db.stat().st_size == 0:
        return
    executor = MigrationExecutor(connection)
    if not executor.migration_plan(executor.loader.graph.leaf_nodes()):
        return
    dest_dir = Path(os.environ.get("PF_BACKUP_DIR", BASE / "backups"))
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"pf_{datetime.now():%Y%m%d_%H%M%S}_premigrate.sqlite3"
    src, dst = sqlite3.connect(str(db)), sqlite3.connect(str(dest))
    try:
        src.backup(dst)
    finally:
        src.close()
        dst.close()
    print(f"  Перед обновлением базы сохранена копия: {dest.name}")


def main():
    args = sys.argv[1:]
    port = int(_arg(args, "port", "8000"))
    lan = "--lan" in args
    url = f"http://127.0.0.1:{port}/"

    if _port_busy(port):
        if _is_our_app(port):
            print(f"\n  Personal Finance Pro уже запущен: {url}")
            if "--no-browser" not in args:
                webbrowser.open(url)
            return
        print(f"\n  Порт {port} занят другой программой. Запустите с другим портом: python run.py --port={port + 1}")
        sys.exit(1)

    host = "127.0.0.1"
    if lan:
        from apps.core.lan import local_ips
        ips = local_ips()
        os.environ["PF_DEBUG"] = "0"  # в сети технические подробности ошибок не показываем
        os.environ["PF_ALLOWED_HOSTS"] = ",".join(ips)
        host = "0.0.0.0"  # noqa: S104

    from django.core.management import call_command
    import django
    django.setup()

    from django.db import connection
    _premigrate_backup(connection)
    call_command("migrate", verbosity=0, interactive=False)

    if lan:
        from django.contrib.auth import get_user_model
        if not get_user_model().objects.exists():
            print("\n  Сначала создайте учётную запись: запустите start.bat, откройте страницу и придумайте логин и пароль."
                  "\n  В режиме телефона создать учётную запись нельзя, чтобы к ней не получил доступ кто-то из сети.")
            sys.exit(1)

    from apps.core import notify
    notify.start_background()

    if "--no-browser" not in args:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    print(f"\n  Personal Finance Pro запущен: {url}")
    if lan:
        for ip in ips:
            print(f"  С телефона (та же Wi-Fi сеть): http://{ip}:{port}/")
        print("  Связь без шифрования: пользуйтесь только дома. Windows может спросить разрешение для сети: разрешите для «Частной сети».")
    print("  Остановить: Ctrl+C\n")
    call_command("runserver", f"{host}:{port}", use_reloader=False, insecure=lan)


if __name__ == "__main__":
    main()
