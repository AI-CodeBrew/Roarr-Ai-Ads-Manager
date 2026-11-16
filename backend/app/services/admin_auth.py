"""Env-based platform admin login — separate from merchant user sessions."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time

from app.config import get_settings
from app.services.accounts import normalize_email


def admin_configured() -> bool:
    s = get_settings()
    return bool(s.platform_admin_email.strip() and s.platform_admin_password)


def verify_credentials(email: str, password: str) -> bool:
    s = get_settings()
    if not admin_configured():
        return False
    email_ok = hmac.compare_digest(normalize_email(email), normalize_email(s.platform_admin_email))
    password_ok = hmac.compare_digest(password, s.platform_admin_password)
    return email_ok and password_ok


def _signing_key() -> bytes:
    s = get_settings()
    # Derive a stable key from the admin password so rotating the password invalidates sessions.
    return hashlib.sha256(f"roarr-admin|{s.platform_admin_password}".encode()).digest()


def issue_admin_token() -> str:
    exp = int(time.time()) + get_settings().admin_session_ttl_days * 86400
    nonce = secrets.token_urlsafe(24)
    payload = f"{exp}.{nonce}"
    sig = hmac.new(_signing_key(), payload.encode(), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


def admin_token_valid(token: str | None) -> bool:
    if not token or not admin_configured():
        return False
    parts = token.split(".")
    if len(parts) != 3:
        return False
    exp_s, nonce, sig = parts
    payload = f"{exp_s}.{nonce}"
    expected = hmac.new(_signing_key(), payload.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return False
    try:
        exp = int(exp_s)
    except ValueError:
        return False
    return exp >= int(time.time())
