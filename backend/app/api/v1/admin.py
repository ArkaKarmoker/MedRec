from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import asc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_admin_user, get_current_user, verify_csrf
from app.core.config import get_settings
from app.core.database import get_db
from app.models.chat import LLMProvider
from app.models.user import User
from app.schemas.chat import LLMProviderResponse, LLMProviderUpdateRequest

router = APIRouter(prefix="/providers", tags=["providers"])


def _has_key(provider_name: str) -> bool:
    s = get_settings()
    key_map = {
        "Gemini": bool(s.gemini_api_key.strip()),
        "Groq": bool(s.groq_api_key.strip()),
        "OpenRouter": bool(s.openrouter_api_key.strip()),
    }
    return key_map.get(provider_name, False)


@router.get("", response_model=list[LLMProviderResponse])
async def list_providers(
    _user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[LLMProviderResponse]:
    rows = (
        await db.execute(select(LLMProvider).order_by(asc(LLMProvider.priority), asc(LLMProvider.name)))
    ).scalars().all()
    return [
        LLMProviderResponse(
            id=p.id,
            name=p.name,
            is_active=p.is_active,
            priority=p.priority,
            default_model=p.default_model,
            has_api_key=_has_key(p.name),
        )
        for p in rows
    ]


@router.patch(
    "/{provider_id}",
    response_model=LLMProviderResponse,
    dependencies=[Depends(verify_csrf)],
)
async def update_provider(
    provider_id: int,
    payload: LLMProviderUpdateRequest,
    _admin: User = Depends(get_admin_user),
    db: AsyncSession = Depends(get_db),
) -> LLMProviderResponse:
    provider = (
        await db.execute(select(LLMProvider).where(LLMProvider.id == provider_id))
    ).scalar_one_or_none()
    if not provider:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Provider not found.")

    if payload.is_active is not None:
        provider.is_active = payload.is_active
    if payload.priority is not None:
        provider.priority = payload.priority
    if payload.default_model is not None:
        provider.default_model = payload.default_model.strip()

    await db.commit()
    await db.refresh(provider)
    return LLMProviderResponse(
        id=provider.id,
        name=provider.name,
        is_active=provider.is_active,
        priority=provider.priority,
        default_model=provider.default_model,
        has_api_key=_has_key(provider.name),
    )
