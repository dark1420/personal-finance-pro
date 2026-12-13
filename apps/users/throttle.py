"""Защита от перебора паролей: после N неудачных попыток вход временно блокируется."""
import hashlib

from django.core.cache import cache

MAX_ATTEMPTS = 5
LOCK_SECONDS = 5 * 60


def _key(request, username):
    ip = request.META.get("REMOTE_ADDR", "")
    raw = f"{ip}|{(username or '').strip().lower()}".encode()
    return "pf-login-fail:" + hashlib.sha256(raw).hexdigest()


def is_locked(request, username):
    return cache.get(_key(request, username), 0) >= MAX_ATTEMPTS


def register_failure(request, username):
    k = _key(request, username)
    n = cache.get(k, 0) + 1
    cache.set(k, n, LOCK_SECONDS)
    return n


def reset(request, username):
    cache.delete(_key(request, username))
