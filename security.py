"""CSRF protection, login rate limiting and small input helpers."""
import hmac
import secrets
import time
from collections import defaultdict

from flask import abort, request, session

_failures = defaultdict(list)
WINDOW = 15 * 60


def csrf_token():
    if "_csrf" not in session:
        session["_csrf"] = secrets.token_urlsafe(32)
    return session["_csrf"]


def check_csrf():
    if request.method in ("POST", "PUT", "DELETE"):
        sent = request.form.get("_csrf") or request.headers.get("X-CSRF-Token") or ""
        if not hmac.compare_digest(sent.encode(), session.get("_csrf", "").encode()) or not sent:
            abort(400, "Your session expired. Reload the page and try again.")


def too_many_attempts(key, limit=5):
    now = time.time()
    _failures[key] = [t for t in _failures[key] if now - t < WINDOW]
    return len(_failures[key]) >= limit


def record_failure(key):
    _failures[key].append(time.time())


def clear_failures(key):
    _failures.pop(key, None)


def new_access_code():
    return "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(8))


def to_int(value, low=None, high=None):
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError):
        return None
    if (low is not None and number < low) or (high is not None and number > high):
        return None
    return number
