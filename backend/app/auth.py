from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from typing import Any

from fastapi import Request

from app.config import Settings, get_settings

SESSION_COOKIE_NAME = "ig_session"
SESSION_TTL_SECONDS = 30 * 24 * 3600  # 30 days


def _signing_key(settings: Settings) -> bytes:
    raw = settings.auth_secret_key.strip()
    if raw:
        return raw.encode("utf-8")
    derived = f"{settings.auth_username}:{settings.auth_password}:investgenius-session-v1"
    return hashlib.sha256(derived.encode("utf-8")).digest()


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


def verify_credentials(username: str, password: str, settings: Settings | None = None) -> bool:
    cfg = settings or get_settings()
    if not cfg.auth_enabled:
        return True
    u_ok = hmac.compare_digest(username.strip(), cfg.auth_username.strip())
    p_ok = hmac.compare_digest(password, cfg.auth_password)
    return u_ok and p_ok


def create_session_token(username: str, settings: Settings | None = None) -> str:
    cfg = settings or get_settings()
    payload = {
        "sub": username.strip(),
        "role": "superuser",
        "exp": int(time.time()) + SESSION_TTL_SECONDS,
    }
    payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    sig = hmac.new(_signing_key(cfg), payload_b64.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{payload_b64}.{sig}"


def verify_session_token(token: str, settings: Settings | None = None) -> dict[str, Any] | None:
    cfg = settings or get_settings()
    if not token or "." not in token:
        return None
    try:
        payload_b64, sig = token.rsplit(".", 1)
        expected_sig = hmac.new(
            _signing_key(cfg), payload_b64.encode("ascii"), hashlib.sha256
        ).hexdigest()
        if not hmac.compare_digest(sig, expected_sig):
            return None
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
        if not isinstance(payload, dict):
            return None
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        if cfg.auth_enabled and payload.get("sub") != cfg.auth_username.strip():
            return None
        return payload
    except Exception:
        return None


def get_authenticated_user(request: Request, settings: Settings | None = None) -> str | None:
    cfg = settings or get_settings()
    if not cfg.auth_enabled:
        return None
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        auth_header = request.headers.get("authorization", "")
        if auth_header.lower().startswith("bearer "):
            token = auth_header[7:].strip()
    if not token:
        return None
    payload = verify_session_token(token, cfg)
    return str(payload["sub"]) if payload and payload.get("sub") else None


def is_superuser_request(request: Request, settings: Settings | None = None) -> bool:
    cfg = settings or get_settings()
    if not cfg.auth_enabled:
        return False
    return get_authenticated_user(request, cfg) is not None
