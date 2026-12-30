import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from app.core.config import get_settings

_ph = PasswordHasher(
    time_cost=2,
    memory_cost=65536,
    parallelism=2,
)

ACCESS_COOKIE_NAME = "medrec_access_token"
REFRESH_COOKIE_NAME = "medrec_refresh_token"
CSRF_COOKIE_NAME = "medrec_csrf_token"


def hash_password(password: str) -> str:
    return _ph.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    if not password_hash:
        return False
    try:
        return _ph.verify(password_hash, password)
    except VerifyMismatchError:
        return False
    except Exception:
        return False


def create_token(
    subject: str,
    token_type: str,
    token_version: int,
    expires_delta: timedelta,
    extra: dict[str, Any] | None = None,
) -> str:
    settings = get_settings()
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "sub": subject,
        "type": token_type,
        "ver": token_version,
        "iat": int(now.timestamp()),
        "exp": int((now + expires_delta).timestamp()),
        "jti": secrets.token_urlsafe(16),
    }
    if extra:
        payload.update(extra)
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def create_access_token(user_id: str, email: str, token_version: int, is_admin: bool = False) -> str:
    settings = get_settings()
    return create_token(
        subject=user_id,
        token_type="access",
        token_version=token_version,
        expires_delta=timedelta(minutes=settings.jwt_access_expire_minutes),
        extra={"email": email, "is_admin": is_admin},
    )


def create_refresh_token(user_id: str, token_version: int) -> str:
    settings = get_settings()
    return create_token(
        subject=user_id,
        token_type="refresh",
        token_version=token_version,
        expires_delta=timedelta(days=settings.jwt_refresh_expire_days),
    )


def decode_token(token: str) -> dict[str, Any] | None:
    settings = get_settings()
    try:
        return jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
        )
    except jwt.PyJWTError:
        return None


def generate_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def generate_otp() -> str:
    return f"{secrets.randbelow(900000) + 100000}"


def hash_otp(otp: str) -> str:
    settings = get_settings()
    return hashlib.sha256(f"{otp}:{settings.jwt_secret_key}".encode()).hexdigest()
