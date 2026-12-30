import re
import uuid
from typing import Literal

from fastapi import Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import get_db
from app.core.redis import (
    acquire_concurrency_slot,
    check_rate_limit,
    release_concurrency_slot,
)
from app.core.security import (
    ACCESS_COOKIE_NAME,
    CSRF_COOKIE_NAME,
    REFRESH_COOKIE_NAME,
    create_access_token,
    create_refresh_token,
    decode_token,
    generate_csrf_token,
)
from app.models.user import User

_SAFE_IP_RE = re.compile(r"[^0-9a-fA-F:.]")
DEMO_QUOTA_EMAIL = "demo@medrecapp.com"


def get_client_ip(request: Request) -> str:
    """Extract real client IP safely behind Cloudflare/Vercel/Render reverse proxies."""
    settings = get_settings()
    raw_ip = ""
    if settings.trust_proxy_headers:
        cf_ip = request.headers.get("cf-connecting-ip", "").strip()
        real_ip = request.headers.get("x-real-ip", "").strip()
        xff = request.headers.get("x-forwarded-for", "").strip()
        if cf_ip:
            raw_ip = cf_ip
        elif real_ip:
            raw_ip = real_ip
        elif xff:
            raw_ip = xff.split(",")[0].strip()
    if not raw_ip and request.client and request.client.host:
        raw_ip = request.client.host
    cleaned = _SAFE_IP_RE.sub("", raw_ip)[:64]
    return cleaned or "unknown"


def set_auth_cookies(response: Response, user: User) -> str:
    settings = get_settings()
    access_token = create_access_token(
        str(user.id), user.email, user.token_version, is_admin=user.is_admin
    )
    refresh_token = create_refresh_token(str(user.id), user.token_version)
    csrf_token = generate_csrf_token()

    common_kwargs = {
        "secure": settings.cookie_secure,
        "samesite": settings.cookie_samesite,
        "path": "/",
    }
    response.set_cookie(
        key=ACCESS_COOKIE_NAME,
        value=access_token,
        httponly=True,
        max_age=settings.jwt_access_expire_minutes * 60,
        **common_kwargs,
    )
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=refresh_token,
        httponly=True,
        max_age=settings.jwt_refresh_expire_days * 86400,
        **common_kwargs,
    )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=csrf_token,
        httponly=False,  # Readable by frontend JS to send back in X-CSRF-Token header
        max_age=settings.jwt_refresh_expire_days * 86400,
        **common_kwargs,
    )
    return csrf_token


def clear_auth_cookies(response: Response) -> None:
    for cookie_name in (ACCESS_COOKIE_NAME, REFRESH_COOKIE_NAME, CSRF_COOKIE_NAME):
        response.delete_cookie(key=cookie_name, path="/")


def verify_csrf(request: Request) -> None:
    """Double-submit cookie CSRF validation for state-changing authenticated endpoints."""
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    # Bearer-token clients (Postman/mobile/API tests) bypass cookie CSRF
    auth_header = request.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        return
    cookie_csrf = request.cookies.get(CSRF_COOKIE_NAME)
    header_csrf = request.headers.get("x-csrf-token")
    if not cookie_csrf or not header_csrf or cookie_csrf != header_csrf:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid or missing CSRF token.",
        )


def _extract_access_token(request: Request) -> str | None:
    auth_header = request.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        return auth_header.split(" ", 1)[1].strip()
    return request.cookies.get(ACCESS_COOKIE_NAME)


async def get_current_user(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> User:
    token = _extract_access_token(request)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )
    payload = decode_token(token)
    if not payload or payload.get("type") != "access":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token.",
        )
    try:
        user_id = uuid.UUID(payload["sub"])
    except (KeyError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token subject.",
        ) from exc

    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found or inactive.",
        )
    if payload.get("ver") != user.token_version:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session has been revoked. Please log in again.",
        )
    return user


async def get_optional_user(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> User | None:
    """Return authenticated user if valid credentials exist, else None (for public+personalized pages)."""
    token = _extract_access_token(request)
    if not token:
        return None
    payload = decode_token(token)
    if not payload or payload.get("type") != "access":
        return None
    try:
        user_id = uuid.UUID(payload["sub"])
    except (KeyError, ValueError):
        return None
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if not user or not user.is_active or payload.get("ver") != user.token_version:
        return None
    return user


async def get_admin_user(user: User = Depends(get_current_user)) -> User:
    if not user.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin privileges required.",
        )
    return user


def rate_limit(scope: str, max_requests: int, window_seconds: int):
    async def _dependency(request: Request) -> None:
        client_ip = get_client_ip(request)
        key = f"rl:{scope}:{client_ip}"
        allowed, _remaining, retry_after = await check_rate_limit(
            key, max_requests, window_seconds
        )
        if not allowed:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Rate limit exceeded. Please wait a moment and try again.",
                headers={
                    "Retry-After": str(retry_after),
                    "X-RateLimit-Remaining": "0",
                },
            )

    return _dependency


def enforce_ai_quota(action: Literal["chat", "vision", "voice"]):
    """Per-user daily quota + stricter IP-scoped hourly quota for the public Demo account."""

    async def _dependency(
        request: Request,
        user: User = Depends(get_current_user),
    ) -> None:
        settings = get_settings()
        is_demo = user.email.lower() == DEMO_QUOTA_EMAIL
        if is_demo:
            client_ip = get_client_ip(request)
            limit_map = {
                "chat": settings.demo_chat_hourly_limit,
                "vision": settings.demo_vision_hourly_limit,
                "voice": settings.demo_voice_hourly_limit,
            }
            max_req = limit_map[action]
            window = 3600
            key = f"quota:demo:{action}:{client_ip}"
            msg = (
                f"Demo session {action} limit reached ({max_req}/hour). "
                "Create a free account for higher daily limits."
            )
        else:
            limit_map = {
                "chat": settings.user_chat_daily_limit,
                "vision": settings.user_vision_daily_limit,
                "voice": settings.user_voice_daily_limit,
            }
            max_req = limit_map[action]
            window = 86400
            key = f"quota:user:{action}:{user.id}"
            msg = f"Daily {action} limit reached ({max_req}/day). Please try again tomorrow."

        allowed, _remaining, retry_after = await check_rate_limit(key, max_req, window)
        if not allowed:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=msg,
                headers={
                    "Retry-After": str(retry_after),
                    "X-RateLimit-Remaining": "0",
                },
            )

    return _dependency


async def acquire_user_stream_slot(request: Request, user: User) -> str:
    """Limit simultaneous active AI streams per user/IP to prevent parallel tab flooding."""
    settings = get_settings()
    scope_id = (
        get_client_ip(request)
        if user.email.lower() == DEMO_QUOTA_EMAIL
        else str(user.id)
    )
    slot_key = f"stream:active:{scope_id}"
    acquired = await acquire_concurrency_slot(
        slot_key, max_concurrent=settings.max_concurrent_streams, ttl_seconds=120
    )
    if not acquired:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many active responses at once. Please wait for your current response to finish.",
            headers={"Retry-After": "5"},
        )
    return slot_key


async def release_user_stream_slot(slot_key: str) -> None:
    await release_concurrency_slot(slot_key)
