"""Single shared-password authentication with stateless HMAC-signed session cookies.

The session token is ``<expiry-unix-ts>.<hex hmac>``; the HMAC key is derived from the password,
so changing ``APP_PASSWORD`` invalidates every existing session.
"""

import hashlib
import hmac
import time

from app.core.config import Settings

SESSION_COOKIE = "rc_session"


def _key(password: str) -> bytes:
    return hashlib.sha256(f"research-copilot-session:{password}".encode()).digest()


def _sign(password: str, expires: int) -> str:
    return hmac.new(_key(password), str(expires).encode(), hashlib.sha256).hexdigest()


def password_matches(settings: Settings, candidate: str) -> bool:
    if not settings.app_password:
        return False
    return hmac.compare_digest(candidate.encode(), settings.app_password.get_secret_value().encode())


def issue_token(settings: Settings, now: float | None = None) -> tuple[str, int]:
    """Return ``(token, max_age_seconds)``."""
    assert settings.app_password is not None
    max_age = settings.auth_session_days * 24 * 3600
    expires = int(now if now is not None else time.time()) + max_age
    return f"{expires}.{_sign(settings.app_password.get_secret_value(), expires)}", max_age


def token_valid(settings: Settings, token: str | None, now: float | None = None) -> bool:
    if not token or not settings.app_password:
        return False
    exp_str, _, sig = token.partition(".")
    if not exp_str.isdigit() or not sig:
        return False
    expires = int(exp_str)
    if expires < (now if now is not None else time.time()):
        return False
    return hmac.compare_digest(sig, _sign(settings.app_password.get_secret_value(), expires))
