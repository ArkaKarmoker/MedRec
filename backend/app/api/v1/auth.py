from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    clear_auth_cookies,
    get_current_user,
    rate_limit,
    set_auth_cookies,
    verify_csrf,
)
from app.core.config import get_settings
from app.core.database import get_db
from app.core.email import send_otp_email
from app.core.security import (
    CSRF_COOKIE_NAME,
    REFRESH_COOKIE_NAME,
    create_token,
    decode_token,
    generate_otp,
    hash_otp,
    hash_password,
    verify_password,
)
from app.models.user import OTPCode, User
from app.schemas.auth import (
    AuthResponse,
    ChangePasswordRequest,
    ForgotPasswordRequest,
    LoginRequest,
    RegisterRequest,
    ResetPasswordRequest,
    UpdatePreferencesRequest,
    UserResponse,
    VerifyOTPRequest,
    VerifyOTPResponse,
)
from app.services.demo_sandbox import (
    DEMO_USER_EMAIL,
    ensure_demo_user,
    is_demo_user,
    reset_demo_sandbox,
)

router = APIRouter(prefix="/auth", tags=["auth"])

DEMO_PROTECTED_EMAILS = {DEMO_USER_EMAIL, "testuser@example.com"}


def _serialize_user(user: User) -> UserResponse:
    return UserResponse(
        id=user.id,
        email=user.email,
        first_name=user.first_name,
        last_name=user.last_name,
        avatar_url=user.avatar_url,
        theme_preference=user.theme_preference,  # type: ignore[arg-type]
        language_preference=user.language_preference,  # type: ignore[arg-type]
        improve_model_opt_in=user.improve_model_opt_in,
        is_admin=user.is_admin,
        has_password=bool(user.password_hash),
        created_at=user.created_at,
    )


@router.post(
    "/register",
    response_model=AuthResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit("auth_register", 15, 300))],
)
async def register(
    payload: RegisterRequest,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> AuthResponse:
    normalized_email = payload.email.lower().strip()
    existing = (
        await db.execute(select(User).where(User.email == normalized_email))
    ).scalar_one_or_none()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    # Make first registered user admin ONLY in non-production local development
    settings = get_settings()
    total_users = (await db.execute(select(User.id).limit(1))).first()
    user = User(
        email=normalized_email,
        password_hash=hash_password(payload.password),
        first_name=payload.first_name.strip(),
        last_name=payload.last_name.strip(),
        is_admin=(not settings.is_production and total_users is None),
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)

    csrf_token = set_auth_cookies(response, user)
    return AuthResponse(user=_serialize_user(user), csrf_token=csrf_token)


@router.post(
    "/login",
    response_model=AuthResponse,
    dependencies=[Depends(rate_limit("auth_login", 25, 300))],
)
async def login(
    payload: LoginRequest,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> AuthResponse:
    normalized_email = payload.email.lower().strip()
    user = (
        await db.execute(select(User).where(User.email == normalized_email))
    ).scalar_one_or_none()
    if not user or not user.password_hash or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is inactive.",
        )

    csrf_token = set_auth_cookies(response, user)
    return AuthResponse(user=_serialize_user(user), csrf_token=csrf_token)


@router.post(
    "/demo-login",
    response_model=AuthResponse,
    dependencies=[Depends(rate_limit("auth_demo_login", 30, 300))],
)
async def demo_login(
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> AuthResponse:
    """One-click sign-in for a dedicated non-admin Demo User account (auto-provisioned if missing)."""
    settings = get_settings()
    if not settings.demo_login_enabled:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Demo login is currently disabled.",
        )

    user = await ensure_demo_user(db)
    # Lazy auto-reset check (seeds curated chats on first run or resets if >= 6h elapsed)
    await reset_demo_sandbox(db, force=False)
    await db.refresh(user)

    csrf_token = set_auth_cookies(response, user)
    return AuthResponse(user=_serialize_user(user), csrf_token=csrf_token)


@router.post(
    "/refresh",
    response_model=AuthResponse,
    dependencies=[Depends(rate_limit("auth_refresh", 40, 300))],
)
async def refresh_session(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> AuthResponse:
    refresh_token = request.cookies.get(REFRESH_COOKIE_NAME)
    if not refresh_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing refresh token.")
    payload = decode_token(refresh_token)
    if not payload or payload.get("type") != "refresh":
        clear_auth_cookies(response)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token.")

    user = (
        await db.execute(select(User).where(User.id == payload["sub"]))
    ).scalar_one_or_none()
    if not user or not user.is_active or payload.get("ver") != user.token_version:
        clear_auth_cookies(response)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired.")

    csrf_token = set_auth_cookies(response, user)
    return AuthResponse(user=_serialize_user(user), csrf_token=csrf_token)


@router.get("/me", response_model=AuthResponse)
async def get_me(
    request: Request,
    response: Response,
    user: User = Depends(get_current_user),
) -> AuthResponse:
    csrf_token = request.cookies.get(CSRF_COOKIE_NAME)
    if not csrf_token:
        csrf_token = set_auth_cookies(response, user)
    return AuthResponse(user=_serialize_user(user), csrf_token=csrf_token)


@router.post("/logout", dependencies=[Depends(verify_csrf)])
async def logout(response: Response) -> dict[str, str]:
    clear_auth_cookies(response)
    return {"status": "ok", "message": "Logged out successfully."}


@router.post("/logout-all", dependencies=[Depends(verify_csrf)])
async def logout_all_devices(
    response: Response,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    """Increment token_version to immediately revoke all active JWT sessions on every device."""
    user.token_version += 1
    await db.commit()
    clear_auth_cookies(response)
    return {"status": "ok", "message": "Logged out from all devices."}


@router.patch("/preferences", response_model=UserResponse, dependencies=[Depends(verify_csrf)])
async def update_preferences(
    payload: UpdatePreferencesRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserResponse:
    if is_demo_user(user) and (
        payload.first_name is not None or payload.last_name is not None
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Profile name editing is disabled in Demo mode. Create a free account to customize your profile.",
        )
    if payload.theme_preference is not None:
        user.theme_preference = payload.theme_preference
    if payload.language_preference is not None:
        user.language_preference = payload.language_preference
    if payload.improve_model_opt_in is not None:
        user.improve_model_opt_in = payload.improve_model_opt_in
    if payload.first_name is not None:
        user.first_name = payload.first_name.strip()
    if payload.last_name is not None:
        user.last_name = payload.last_name.strip()

    await db.commit()
    await db.refresh(user)
    return _serialize_user(user)


@router.post(
    "/change-password",
    dependencies=[Depends(verify_csrf), Depends(rate_limit("auth_change_pw", 10, 300))],
)
async def change_password(
    payload: ChangePasswordRequest,
    response: Response,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    if user.email in DEMO_PROTECTED_EMAILS:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Password change is disabled for the Demo account.",
        )
    if user.password_hash and not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect.",
        )
    user.password_hash = hash_password(payload.new_password)
    user.token_version += 1
    await db.commit()
    await db.refresh(user)
    new_csrf = set_auth_cookies(response, user)
    return {"status": "ok", "message": "Password updated successfully.", "csrf_token": new_csrf}


@router.delete("/account", dependencies=[Depends(verify_csrf)])
async def delete_account(
    response: Response,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    if user.email in DEMO_PROTECTED_EMAILS:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Demo account cannot be deleted.",
        )
    await db.delete(user)
    await db.commit()
    clear_auth_cookies(response)
    return {"status": "ok", "message": "Account permanently deleted."}


# ==========================================
# OTP Password Reset Flow
# ==========================================

@router.post(
    "/forgot-password",
    dependencies=[Depends(rate_limit("auth_forgot", 10, 300))],
)
async def forgot_password(
    payload: ForgotPasswordRequest,
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    email = payload.email.lower().strip()
    if email in DEMO_PROTECTED_EMAILS:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Password reset is disabled for the Demo account.",
        )

    user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if user:
        otp = generate_otp()
        otp_hashed = hash_otp(otp)
        expires = datetime.now(UTC) + timedelta(minutes=5)

        existing_otp = (
            await db.execute(select(OTPCode).where(OTPCode.user_id == user.id))
        ).scalar_one_or_none()
        if existing_otp:
            existing_otp.otp_hash = otp_hashed
            existing_otp.attempts = 0
            existing_otp.expires_at = expires
        else:
            db.add(OTPCode(user_id=user.id, otp_hash=otp_hashed, expires_at=expires))
        await db.commit()
        await send_otp_email(email, otp)

    # Constant response prevents account enumeration
    return {
        "status": "ok",
        "message": "If an account with this email exists, a 6-digit verification code has been sent.",
    }


@router.post(
    "/verify-otp",
    response_model=VerifyOTPResponse,
    dependencies=[Depends(rate_limit("auth_verify_otp", 15, 300))],
)
async def verify_otp(
    payload: VerifyOTPRequest,
    db: AsyncSession = Depends(get_db),
) -> VerifyOTPResponse:
    email = payload.email.lower().strip()
    user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired OTP.")

    otp_row = (
        await db.execute(select(OTPCode).where(OTPCode.user_id == user.id))
    ).scalar_one_or_none()
    if not otp_row:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or expired OTP.")

    if otp_row.attempts >= 5:
        await db.delete(otp_row)
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many failed attempts. Please request a new code.",
        )

    if datetime.now(UTC) > otp_row.expires_at:
        await db.delete(otp_row)
        await db.commit()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="OTP has expired.")

    if otp_row.otp_hash != hash_otp(payload.otp):
        otp_row.attempts += 1
        await db.commit()
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid OTP code.")

    await db.delete(otp_row)
    await db.commit()

    reset_token = create_token(
        subject=str(user.id),
        token_type="password_reset",
        token_version=user.token_version,
        expires_delta=timedelta(minutes=10),
    )
    return VerifyOTPResponse(reset_token=reset_token, message="OTP verified successfully.")


@router.post(
    "/reset-password",
    dependencies=[Depends(rate_limit("auth_reset_pw", 10, 300))],
)
async def reset_password(
    payload: ResetPasswordRequest,
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    decoded = decode_token(payload.reset_token)
    if not decoded or decoded.get("type") != "password_reset":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired password reset token.",
        )

    user = (
        await db.execute(select(User).where(User.id == decoded["sub"]))
    ).scalar_one_or_none()
    if not user or decoded.get("ver") != user.token_version:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid reset request.")

    user.password_hash = hash_password(payload.new_password)
    user.token_version += 1
    await db.commit()
    return {"status": "ok", "message": "Password reset successfully. You can now sign in."}


# ==========================================
# Google OAuth2 (Reuses existing GOOGLE_CLIENT_ID / SECRET)
# ==========================================

@router.get("/providers-config")
async def auth_providers_config() -> dict[str, bool]:
    settings = get_settings()
    return {
        "demo_login_enabled": bool(settings.demo_login_enabled),
        "google_oauth_enabled": bool(
            settings.google_oauth_enabled
            and settings.google_client_id
            and settings.google_client_secret
        ),
    }


@router.get("/google/login")
async def google_login() -> RedirectResponse:
    settings = get_settings()
    if not settings.google_oauth_enabled or not settings.google_client_id or not settings.google_client_secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Google Sign-In is currently disabled.",
        )
    params = urlencode(
        {
            "client_id": settings.google_client_id,
            "redirect_uri": settings.google_redirect_uri,
            "response_type": "code",
            "scope": "openid email profile",
            "access_type": "online",
            "prompt": "select_account",
        }
    )
    return RedirectResponse(f"https://accounts.google.com/o/oauth2/v2/auth?{params}")


@router.get("/google/callback")
async def google_callback(
    code: str | None = None,
    error: str | None = None,
    db: AsyncSession = Depends(get_db),
) -> RedirectResponse:
    settings = get_settings()
    if not settings.google_oauth_enabled:
        return RedirectResponse(f"{settings.frontend_url}/login?error=google_auth_disabled")
    if error or not code:
        return RedirectResponse(f"{settings.frontend_url}/login?error=google_auth_cancelled")

    async with httpx.AsyncClient(timeout=12.0) as client:
        token_resp = await client.post(
            "https://oauth2.googleapis.com/token",
            data={
                "code": code,
                "client_id": settings.google_client_id,
                "client_secret": settings.google_client_secret,
                "redirect_uri": settings.google_redirect_uri,
                "grant_type": "authorization_code",
            },
        )
        if token_resp.status_code != 200:
            return RedirectResponse(f"{settings.frontend_url}/login?error=google_token_failed")
        access_token = token_resp.json().get("access_token")

        userinfo_resp = await client.get(
            "https://www.googleapis.com/oauth2/v3/userinfo",
            headers={"Authorization": f"Bearer {access_token}"},
        )
        if userinfo_resp.status_code != 200:
            return RedirectResponse(f"{settings.frontend_url}/login?error=google_profile_failed")
        info = userinfo_resp.json()

    email = (info.get("email") or "").lower().strip()
    sub = info.get("sub")
    if not email:
        return RedirectResponse(f"{settings.frontend_url}/login?error=google_no_email")

    user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if not user:
        user = User(
            email=email,
            google_sub=sub,
            first_name=info.get("given_name") or "",
            last_name=info.get("family_name") or "",
            avatar_url=info.get("picture") or "",
        )
        db.add(user)
        await db.commit()
        await db.refresh(user)
    else:
        if sub and not user.google_sub:
            user.google_sub = sub
        if info.get("picture") and not user.avatar_url:
            user.avatar_url = info["picture"]
        await db.commit()

    redirect = RedirectResponse(f"{settings.frontend_url}/chat")
    set_auth_cookies(redirect, user)
    return redirect
