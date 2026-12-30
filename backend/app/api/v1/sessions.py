import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, rate_limit, verify_csrf
from app.core.config import get_settings
from app.core.database import get_db
from app.models.chat import ChatMessage, ChatSession, MessageFeedback
from app.models.user import User
from app.schemas.chat import (
    ChatMessageResponse,
    ChatSessionDetail,
    ChatSessionSummary,
    CreateSessionRequest,
    RenameSessionRequest,
    ShareLinkResponse,
)
from app.services.demo_sandbox import (
    count_demo_extra_sessions,
    is_demo_user,
    is_protected_demo_session,
)

router = APIRouter(prefix="/sessions", tags=["sessions"])


def _session_summary(s: ChatSession) -> ChatSessionSummary:
    return ChatSessionSummary(
        id=s.id,
        title=s.title,
        is_pinned=s.is_pinned,
        share_id=s.share_id,
        shared_at=s.shared_at,
        created_at=s.created_at,
        updated_at=s.updated_at,
    )


def _message_response(m: ChatMessage, feedback_map: dict[uuid.UUID, str]) -> ChatMessageResponse:
    fb = feedback_map.get(m.id)
    return ChatMessageResponse(
        id=m.id,
        session_id=m.session_id,
        parent_id=m.parent_id,
        branch_group_id=m.branch_group_id,
        version_index=m.version_index,
        role=m.role,  # type: ignore[arg-type]
        content=m.content,
        general_content=m.general_content,
        dual_response=m.dual_response,
        model_name=m.model_name,
        provider_name=m.provider_name,
        tool_calls=m.tool_calls or [],
        medicine_cards=m.medicine_cards or [],
        citations=m.citations or [],
        safety_flags=m.safety_flags or [],
        latency_ms=m.latency_ms,
        user_feedback=fb,  # type: ignore[arg-type]
        created_at=m.created_at,
    )


@router.get("", response_model=list[ChatSessionSummary])
async def list_sessions(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ChatSessionSummary]:
    rows = (
        await db.execute(
            select(ChatSession)
            .where(ChatSession.user_id == user.id)
            .order_by(desc(ChatSession.is_pinned), desc(ChatSession.updated_at))
        )
    ).scalars().all()
    return [_session_summary(s) for s in rows]


@router.post(
    "",
    response_model=ChatSessionSummary,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(verify_csrf)],
)
async def create_session(
    payload: CreateSessionRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ChatSessionSummary:
    if is_demo_user(user):
        settings = get_settings()
        extra_count = await count_demo_extra_sessions(db, user)
        if extra_count >= settings.demo_max_extra_sessions:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    f"Demo sandbox allows up to {settings.demo_max_extra_sessions} new chats at a time. "
                    "Delete one of your chats or create a free account."
                ),
            )
    session = ChatSession(user_id=user.id, title=payload.title.strip() or "New Chat")
    db.add(session)
    await db.commit()
    await db.refresh(session)
    return _session_summary(session)


@router.get("/shared-links", response_model=list[ShareLinkResponse])
async def list_shared_links(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ShareLinkResponse]:
    settings = get_settings()
    rows = (
        await db.execute(
            select(ChatSession)
            .where(ChatSession.user_id == user.id, ChatSession.share_id.is_not(None))
            .order_by(desc(ChatSession.shared_at))
        )
    ).scalars().all()
    return [
        ShareLinkResponse(
            session_id=s.id,
            title=s.title,
            share_id=s.share_id or "",
            share_url=f"{settings.frontend_url}/share/{s.share_id}",
            shared_at=s.shared_at,
        )
        for s in rows
    ]


@router.get("/export", dependencies=[Depends(rate_limit("session_export", 5, 300))])
async def export_user_data(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Real JSON data export of all user chat sessions and messages (replaces v1 stub)."""
    if is_demo_user(user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Data export is disabled in Demo mode. Create a free account to export your history.",
        )
    sessions = (
        await db.execute(
            select(ChatSession)
            .where(ChatSession.user_id == user.id)
            .order_by(desc(ChatSession.updated_at))
        )
    ).scalars().all()

    exported_sessions = []
    for s in sessions:
        msgs = (
            await db.execute(
                select(ChatMessage)
                .where(ChatMessage.session_id == s.id)
                .order_by(ChatMessage.created_at.asc())
            )
        ).scalars().all()
        exported_sessions.append(
            {
                "id": str(s.id),
                "title": s.title,
                "is_pinned": s.is_pinned,
                "created_at": s.created_at.isoformat(),
                "messages": [
                    {
                        "role": m.role,
                        "content": m.content,
                        "general_content": m.general_content,
                        "model_name": m.model_name,
                        "citations": m.citations,
                        "created_at": m.created_at.isoformat(),
                    }
                    for m in msgs
                ],
            }
        )

    return {
        "exported_at": datetime.now(UTC).isoformat(),
        "user": {
            "email": user.email,
            "first_name": user.first_name,
            "last_name": user.last_name,
        },
        "session_count": len(exported_sessions),
        "sessions": exported_sessions,
    }


@router.delete("/all", dependencies=[Depends(verify_csrf)])
async def delete_all_sessions(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    if is_demo_user(user):
        settings = get_settings()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                f"Bulk delete is disabled in Demo mode. Demo chats reset automatically every "
                f"{settings.demo_reset_interval_hours} hours."
            ),
        )
    sessions = (
        await db.execute(select(ChatSession).where(ChatSession.user_id == user.id))
    ).scalars().all()
    for s in sessions:
        await db.delete(s)
    await db.commit()
    return {"status": "ok", "message": "All chat sessions deleted."}


@router.get(
    "/public/{share_id}",
    response_model=ChatSessionDetail,
    dependencies=[Depends(rate_limit("share_public", 60, 60))],
)
async def get_public_shared_session(
    share_id: str,
    db: AsyncSession = Depends(get_db),
) -> ChatSessionDetail:
    """Public read-only endpoint for /share/[shareId] SSR pages (no auth required)."""
    session = (
        await db.execute(select(ChatSession).where(ChatSession.share_id == share_id))
    ).scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shared chat not found.")

    messages = (
        await db.execute(
            select(ChatMessage)
            .where(ChatMessage.session_id == session.id)
            .order_by(ChatMessage.created_at.asc())
        )
    ).scalars().all()
    return ChatSessionDetail(
        **_session_summary(session).model_dump(),
        messages=[_message_response(m, {}) for m in messages],
    )


@router.get("/{session_id}", response_model=ChatSessionDetail)
async def get_session(
    session_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ChatSessionDetail:
    session = (
        await db.execute(
            select(ChatSession).where(ChatSession.id == session_id, ChatSession.user_id == user.id)
        )
    ).scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found.")

    messages = (
        await db.execute(
            select(ChatMessage)
            .where(ChatMessage.session_id == session.id)
            .order_by(ChatMessage.created_at.asc())
        )
    ).scalars().all()

    msg_ids = [m.id for m in messages]
    feedback_map: dict[uuid.UUID, str] = {}
    if msg_ids:
        fb_rows = (
            await db.execute(
                select(MessageFeedback.message_id, MessageFeedback.rating).where(
                    MessageFeedback.user_id == user.id,
                    MessageFeedback.message_id.in_(msg_ids),
                )
            )
        ).all()
        feedback_map = {mid: rating for mid, rating in fb_rows}

    return ChatSessionDetail(
        **_session_summary(session).model_dump(),
        messages=[_message_response(m, feedback_map) for m in messages],
    )


@router.patch("/{session_id}/rename", response_model=ChatSessionSummary, dependencies=[Depends(verify_csrf)])
async def rename_session(
    session_id: uuid.UUID,
    payload: RenameSessionRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ChatSessionSummary:
    session = (
        await db.execute(
            select(ChatSession).where(ChatSession.id == session_id, ChatSession.user_id == user.id)
        )
    ).scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found.")
    if is_protected_demo_session(user, session):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Curated demo chats are read-only. Start a new consultation to create your own chat.",
        )

    session.title = payload.title.strip()
    await db.commit()
    await db.refresh(session)
    return _session_summary(session)


@router.post("/{session_id}/pin", response_model=ChatSessionSummary, dependencies=[Depends(verify_csrf)])
async def toggle_pin_session(
    session_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ChatSessionSummary:
    session = (
        await db.execute(
            select(ChatSession).where(ChatSession.id == session_id, ChatSession.user_id == user.id)
        )
    ).scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found.")
    if is_protected_demo_session(user, session):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Curated demo chats remain pinned in Demo mode.",
        )

    session.is_pinned = not session.is_pinned
    await db.commit()
    await db.refresh(session)
    return _session_summary(session)


@router.post("/{session_id}/share", response_model=ShareLinkResponse, dependencies=[Depends(verify_csrf)])
async def share_session(
    session_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ShareLinkResponse:
    if is_demo_user(user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Public share links are disabled in Demo mode. Create a free account to share consultations.",
        )
    settings = get_settings()
    session = (
        await db.execute(
            select(ChatSession).where(ChatSession.id == session_id, ChatSession.user_id == user.id)
        )
    ).scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found.")

    if not session.share_id:
        session.share_id = str(uuid.uuid4())
        session.shared_at = datetime.now(UTC)
        await db.commit()
        await db.refresh(session)

    return ShareLinkResponse(
        session_id=session.id,
        title=session.title,
        share_id=session.share_id,
        share_url=f"{settings.frontend_url}/share/{session.share_id}",
        shared_at=session.shared_at,
    )


@router.delete("/{session_id}/share", dependencies=[Depends(verify_csrf)])
async def revoke_share_session(
    session_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    session = (
        await db.execute(
            select(ChatSession).where(ChatSession.id == session_id, ChatSession.user_id == user.id)
        )
    ).scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found.")

    session.share_id = None
    session.shared_at = None
    await db.commit()
    return {"status": "ok", "message": "Share link revoked."}


@router.delete("/{session_id}", dependencies=[Depends(verify_csrf)])
async def delete_session(
    session_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    session = (
        await db.execute(
            select(ChatSession).where(ChatSession.id == session_id, ChatSession.user_id == user.id)
        )
    ).scalar_one_or_none()
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found.")
    if is_protected_demo_session(user, session):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Curated demo chats cannot be deleted. You can delete any new chats you create.",
        )

    await db.delete(session)
    await db.commit()
    return {"status": "ok", "message": "Session deleted."}
