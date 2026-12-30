import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import desc, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    acquire_user_stream_slot,
    enforce_ai_quota,
    get_current_user,
    rate_limit,
    release_user_stream_slot,
    verify_csrf,
)
from app.core.config import get_settings
from app.core.database import AsyncSessionLocal, get_db
from app.core.observability import record_user_feedback_score
from app.models.chat import ChatMessage, ChatSession, MessageFeedback
from app.models.user import User
from app.schemas.chat import (
    ChatStreamRequest,
    EditMessageRequest,
    FeedbackRequest,
    RegenerateRequest,
)
from app.services.agent import format_sse, run_streaming_medical_agent
from app.services.demo_sandbox import (
    count_demo_extra_sessions,
    is_demo_user,
    is_protected_demo_session,
)
from app.services.llm_router import ALL_MODEL_OPTIONS

router = APIRouter(prefix="/chat", tags=["chat"])


@router.get("/models")
async def list_available_models(_user: User = Depends(get_current_user)) -> dict:
    return {"models": ALL_MODEL_OPTIONS}


def _auto_title(query: str) -> str:
    clean = " ".join(query.split()).strip()
    return clean[:48] + ("..." if len(clean) > 48 else "")


def _format_history_messages(msgs: list[ChatMessage]) -> list[dict[str, str]]:
    history: list[dict[str, str]] = []
    for m in msgs:
        content = m.content
        if m.role == "assistant" and m.medicine_cards:
            card_summary = ", ".join(
                f"{c.get('name', '')} ({c.get('generic_name', '')})"
                for c in m.medicine_cards[:3]
                if isinstance(c, dict) and c.get("name")
            )
            if card_summary:
                content = f"[Referenced Medicines: {card_summary}]\n{content}"
        history.append({"role": m.role, "content": content})
    return history


async def _load_ancestor_history(
    db: AsyncSession,
    session_id: uuid.UUID,
    leaf_parent_id: uuid.UUID | None,
    before_timestamp: datetime | None = None,
    max_turns: int = 10,
) -> list[dict[str, str]]:
    """Walk the exact conversation branch from leaf_parent_id back to root (ChatGPT/Claude tree memory).

    Falls back gracefully to chronological messages before `before_timestamp` for legacy unlinked rows.
    """
    if leaf_parent_id is None:
        if before_timestamp is None:
            return []
        prev_msgs = (
            await db.execute(
                select(ChatMessage)
                .where(
                    ChatMessage.session_id == session_id,
                    ChatMessage.created_at < before_timestamp,
                )
                .order_by(ChatMessage.created_at.desc())
                .limit(max_turns)
            )
        ).scalars().all()
        return _format_history_messages(list(reversed(prev_msgs)))

    all_msgs = (
        await db.execute(
            select(ChatMessage)
            .where(ChatMessage.session_id == session_id)
            .order_by(ChatMessage.created_at.asc())
        )
    ).scalars().all()
    by_id = {m.id: m for m in all_msgs}

    chain: list[ChatMessage] = []
    visited: set[uuid.UUID] = set()
    cur_id: uuid.UUID | None = leaf_parent_id
    while cur_id is not None and cur_id not in visited:
        msg = by_id.get(cur_id)
        if msg is None:
            break
        visited.add(cur_id)
        chain.append(msg)
        if msg.parent_id is not None:
            cur_id = msg.parent_id
        else:
            # Bridge legacy user messages whose parent_id was NULL before tree linking
            earlier = [m for m in all_msgs if m.created_at < msg.created_at and m.id not in visited]
            if earlier:
                cur_id = earlier[-1].id
            else:
                cur_id = None

    chain.reverse()
    return _format_history_messages(chain[-max_turns:])


@router.post(
    "/stream",
    dependencies=[
        Depends(verify_csrf),
        Depends(rate_limit("chat_stream", 30, 60)),
        Depends(enforce_ai_quota("chat")),
    ],
)
async def stream_chat(
    payload: ChatStreamRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> StreamingResponse:
    """Real-time SSE streaming chat endpoint with LangGraph agentic RAG & branch-aware memory."""
    query = payload.query.strip()
    if not query:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Query cannot be empty.")

    # Resolve or create session
    if payload.session_id:
        session = (
            await db.execute(
                select(ChatSession).where(
                    ChatSession.id == payload.session_id, ChatSession.user_id == user.id
                )
            )
        ).scalar_one_or_none()
        if not session:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Chat session not found.")
        if is_protected_demo_session(user, session):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Curated demo chats are read-only. Click 'New Consultation' to ask your own questions.",
            )
    else:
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
        session = ChatSession(user_id=user.id, title=_auto_title(query))
        db.add(session)
        await db.flush()

    # Determine parent message on the active conversation branch
    effective_parent_id: uuid.UUID | None = None
    if payload.parent_id:
        parent_row = (
            await db.execute(
                select(ChatMessage).where(
                    ChatMessage.id == payload.parent_id,
                    ChatMessage.session_id == session.id,
                )
            )
        ).scalar_one_or_none()
        if parent_row:
            effective_parent_id = parent_row.id
    elif payload.session_id:
        latest_msg = (
            await db.execute(
                select(ChatMessage)
                .where(ChatMessage.session_id == session.id)
                .order_by(ChatMessage.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if latest_msg:
            effective_parent_id = latest_msg.id

    history = await _load_ancestor_history(db, session.id, effective_parent_id)

    # Persist user message linked to its parent in the conversation tree
    user_branch_group_id = uuid.uuid4()
    user_msg = ChatMessage(
        session_id=session.id,
        parent_id=effective_parent_id,
        branch_group_id=user_branch_group_id,
        version_index=1,
        role="user",
        content=query,
    )
    db.add(user_msg)
    if session.title == "New Chat":
        session.title = _auto_title(query)
    session.updated_at = datetime.now(UTC)
    await db.commit()
    await db.refresh(user_msg)
    await db.refresh(session)

    session_id = session.id
    session_title = session.title
    user_msg_id = user_msg.id
    user_parent_id = user_msg.parent_id
    user_id_str = str(user.id)
    lang_pref = payload.language if payload.language != "auto" else user.language_preference
    slot_key = await acquire_user_stream_slot(request, user)

    async def event_generator():
        try:
            yield format_sse(
                "session",
                {
                    "session_id": str(session_id),
                    "title": session_title,
                    "user_message_id": str(user_msg_id),
                    "user_parent_id": str(user_parent_id) if user_parent_id else None,
                    "user_branch_group_id": str(user_branch_group_id),
                    "user_version_index": 1,
                },
            )

            async with AsyncSessionLocal() as stream_db:
                branch_group_id = uuid.uuid4()
                async for ev_type, ev_data in run_streaming_medical_agent(
                    db=stream_db,
                    query=query,
                    history=history,
                    requested_model=payload.model,
                    dual_response=payload.dual_response,
                    language_pref=lang_pref,
                    user_id=user_id_str,
                    session_id=str(session_id),
                ):
                    if ev_type == "complete":
                        assistant_msg = ChatMessage(
                            session_id=session_id,
                            parent_id=user_msg_id,
                            branch_group_id=branch_group_id,
                            version_index=1,
                            role="assistant",
                            content=ev_data["content"],
                            general_content=ev_data.get("general_content"),
                            dual_response=ev_data.get("dual_response", False),
                            model_name=ev_data.get("model_name", ""),
                            provider_name=ev_data.get("provider_name", ""),
                            tool_calls=ev_data.get("tool_calls", []),
                            medicine_cards=ev_data.get("medicine_cards", []),
                            citations=ev_data.get("citations", []),
                            safety_flags=ev_data.get("safety_flags", []),
                            latency_ms=ev_data.get("latency_ms"),
                            trace_id=ev_data.get("trace_id"),
                        )
                        stream_db.add(assistant_msg)
                        sess_row = (
                            await stream_db.execute(select(ChatSession).where(ChatSession.id == session_id))
                        ).scalar_one_or_none()
                        if sess_row:
                            sess_row.updated_at = datetime.now(UTC)
                        await stream_db.commit()
                        await stream_db.refresh(assistant_msg)

                        yield format_sse(
                            "done",
                            {
                                "message_id": str(assistant_msg.id),
                                "parent_id": str(user_msg_id),
                                "branch_group_id": str(branch_group_id),
                                "version_index": 1,
                                "model_name": assistant_msg.model_name,
                                "provider_name": assistant_msg.provider_name,
                                "latency_ms": assistant_msg.latency_ms,
                                "dual_response": assistant_msg.dual_response,
                            },
                        )
                    else:
                        yield format_sse(ev_type, ev_data)
        finally:
            await release_user_stream_slot(slot_key)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post(
    "/edit",
    dependencies=[
        Depends(verify_csrf),
        Depends(rate_limit("chat_edit", 20, 60)),
        Depends(enforce_ai_quota("chat")),
    ],
)
async def edit_user_message(
    payload: EditMessageRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> StreamingResponse:
    """Edit a user prompt by creating a sibling branch (ChatGPT / Claude conversation tree) and streaming a fresh reply."""
    new_query = payload.content.strip()
    if not new_query:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Edited message cannot be empty.")

    target = (
        await db.execute(
            select(ChatMessage)
            .join(ChatSession, ChatMessage.session_id == ChatSession.id)
            .where(
                ChatMessage.id == payload.message_id,
                ChatSession.user_id == user.id,
                ChatMessage.role == "user",
            )
        )
    ).scalar_one_or_none()
    if not target:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User message not found.")

    session = (
        await db.execute(select(ChatSession).where(ChatSession.id == target.session_id))
    ).scalar_one()
    if is_protected_demo_session(user, session):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Curated demo chats are read-only. Start a new consultation to edit and branch prompts.",
        )

    # Ensure original message has a branch_group_id so v1 and v2 are grouped as siblings
    user_branch_group_id = target.branch_group_id or target.id
    if target.branch_group_id is None:
        target.branch_group_id = user_branch_group_id
        await db.flush()

    max_ver = (
        await db.execute(
            select(func.coalesce(func.max(ChatMessage.version_index), 1)).where(
                ChatMessage.branch_group_id == user_branch_group_id
            )
        )
    ).scalar_one()
    next_user_ver = int(max_ver) + 1

    # Load history strictly BEFORE the edited turn along its ancestor path
    history = await _load_ancestor_history(
        db,
        session_id=target.session_id,
        leaf_parent_id=target.parent_id,
        before_timestamp=target.created_at if target.parent_id is None else None,
    )

    edited_user_msg = ChatMessage(
        session_id=target.session_id,
        parent_id=target.parent_id,
        branch_group_id=user_branch_group_id,
        version_index=next_user_ver,
        role="user",
        content=new_query,
    )
    db.add(edited_user_msg)
    session.updated_at = datetime.now(UTC)
    await db.commit()
    await db.refresh(edited_user_msg)

    session_id = target.session_id
    session_title = session.title
    edited_user_id = edited_user_msg.id
    edited_parent_id = edited_user_msg.parent_id
    user_id_str = str(user.id)
    lang_pref = payload.language if payload.language != "auto" else user.language_preference
    slot_key = await acquire_user_stream_slot(request, user)

    async def event_generator():
        try:
            yield format_sse(
                "session",
                {
                    "session_id": str(session_id),
                    "title": session_title,
                    "user_message_id": str(edited_user_id),
                    "user_parent_id": str(edited_parent_id) if edited_parent_id else None,
                    "user_branch_group_id": str(user_branch_group_id),
                    "user_version_index": next_user_ver,
                },
            )

            async with AsyncSessionLocal() as stream_db:
                assistant_branch_group_id = uuid.uuid4()
                async for ev_type, ev_data in run_streaming_medical_agent(
                    db=stream_db,
                    query=new_query,
                    history=history,
                    requested_model=payload.model,
                    dual_response=payload.dual_response,
                    language_pref=lang_pref,
                    user_id=user_id_str,
                    session_id=str(session_id),
                ):
                    if ev_type == "complete":
                        assistant_msg = ChatMessage(
                            session_id=session_id,
                            parent_id=edited_user_id,
                            branch_group_id=assistant_branch_group_id,
                            version_index=1,
                            role="assistant",
                            content=ev_data["content"],
                            general_content=ev_data.get("general_content"),
                            dual_response=ev_data.get("dual_response", False),
                            model_name=ev_data.get("model_name", ""),
                            provider_name=ev_data.get("provider_name", ""),
                            tool_calls=ev_data.get("tool_calls", []),
                            medicine_cards=ev_data.get("medicine_cards", []),
                            citations=ev_data.get("citations", []),
                            safety_flags=ev_data.get("safety_flags", []),
                            latency_ms=ev_data.get("latency_ms"),
                            trace_id=ev_data.get("trace_id"),
                        )
                        stream_db.add(assistant_msg)
                        sess_row = (
                            await stream_db.execute(select(ChatSession).where(ChatSession.id == session_id))
                        ).scalar_one_or_none()
                        if sess_row:
                            sess_row.updated_at = datetime.now(UTC)
                        await stream_db.commit()
                        await stream_db.refresh(assistant_msg)

                        yield format_sse(
                            "done",
                            {
                                "message_id": str(assistant_msg.id),
                                "parent_id": str(edited_user_id),
                                "branch_group_id": str(assistant_branch_group_id),
                                "version_index": 1,
                                "model_name": assistant_msg.model_name,
                                "provider_name": assistant_msg.provider_name,
                                "latency_ms": assistant_msg.latency_ms,
                                "dual_response": assistant_msg.dual_response,
                            },
                        )
                    else:
                        yield format_sse(ev_type, ev_data)
        finally:
            await release_user_stream_slot(slot_key)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post(
    "/regenerate",
    dependencies=[
        Depends(verify_csrf),
        Depends(rate_limit("chat_regen", 20, 60)),
        Depends(enforce_ai_quota("chat")),
    ],
)
async def regenerate_message(
    payload: RegenerateRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> StreamingResponse:
    """Regenerate an assistant message and persist a sibling version in Postgres (ChatGPT/Claude style)."""
    target = (
        await db.execute(
            select(ChatMessage)
            .join(ChatSession, ChatMessage.session_id == ChatSession.id)
            .where(
                ChatMessage.id == payload.message_id,
                ChatSession.user_id == user.id,
                ChatMessage.role == "assistant",
            )
        )
    ).scalar_one_or_none()
    if not target:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assistant message not found.")

    target_session = (
        await db.execute(select(ChatSession).where(ChatSession.id == target.session_id))
    ).scalar_one_or_none()
    if is_protected_demo_session(user, target_session):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Curated demo chats are read-only. Start a new consultation to test response regeneration.",
        )

    # Find originating user message
    user_msg = None
    if target.parent_id:
        user_msg = (
            await db.execute(select(ChatMessage).where(ChatMessage.id == target.parent_id))
        ).scalar_one_or_none()
    if user_msg is None:
        user_msg = (
            await db.execute(
                select(ChatMessage)
                .where(
                    ChatMessage.session_id == target.session_id,
                    ChatMessage.role == "user",
                    ChatMessage.created_at <= target.created_at,
                )
                .order_by(desc(ChatMessage.created_at))
                .limit(1)
            )
        ).scalar_one_or_none()
    if not user_msg:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot find original prompt.")

    branch_group_id = target.branch_group_id or target.id
    if target.branch_group_id is None:
        target.branch_group_id = branch_group_id
        await db.commit()

    max_ver = (
        await db.execute(
            select(func.coalesce(func.max(ChatMessage.version_index), 1)).where(
                ChatMessage.branch_group_id == branch_group_id
            )
        )
    ).scalar_one()
    next_ver = int(max_ver) + 1

    # Walk exact ancestor branch strictly BEFORE user_msg (including [Referenced Medicines: ...] memory)
    history = await _load_ancestor_history(
        db,
        session_id=target.session_id,
        leaf_parent_id=user_msg.parent_id,
        before_timestamp=user_msg.created_at if user_msg.parent_id is None else None,
    )

    session_id = target.session_id
    user_msg_id = user_msg.id
    user_id_str = str(user.id)
    query = user_msg.content
    lang_pref = payload.language if payload.language != "auto" else user.language_preference
    slot_key = await acquire_user_stream_slot(request, user)

    async def event_generator():
        try:
            async with AsyncSessionLocal() as stream_db:
                async for ev_type, ev_data in run_streaming_medical_agent(
                    db=stream_db,
                    query=query,
                    history=history,
                    requested_model=payload.model,
                    dual_response=payload.dual_response,
                    language_pref=lang_pref,
                    user_id=user_id_str,
                    session_id=str(session_id),
                ):
                    if ev_type == "complete":
                        new_msg = ChatMessage(
                            session_id=session_id,
                            parent_id=user_msg_id,
                            branch_group_id=branch_group_id,
                            version_index=next_ver,
                            role="assistant",
                            content=ev_data["content"],
                            general_content=ev_data.get("general_content"),
                            dual_response=ev_data.get("dual_response", False),
                            model_name=ev_data.get("model_name", ""),
                            provider_name=ev_data.get("provider_name", ""),
                            tool_calls=ev_data.get("tool_calls", []),
                            medicine_cards=ev_data.get("medicine_cards", []),
                            citations=ev_data.get("citations", []),
                            safety_flags=ev_data.get("safety_flags", []),
                            latency_ms=ev_data.get("latency_ms"),
                            trace_id=ev_data.get("trace_id"),
                        )
                        stream_db.add(new_msg)
                        sess_row = (
                            await stream_db.execute(select(ChatSession).where(ChatSession.id == session_id))
                        ).scalar_one_or_none()
                        if sess_row:
                            sess_row.updated_at = datetime.now(UTC)
                        await stream_db.commit()
                        await stream_db.refresh(new_msg)
                        yield format_sse(
                            "done",
                            {
                                "message_id": str(new_msg.id),
                                "parent_id": str(user_msg_id),
                                "branch_group_id": str(branch_group_id),
                                "version_index": next_ver,
                                "model_name": new_msg.model_name,
                                "provider_name": new_msg.provider_name,
                                "latency_ms": new_msg.latency_ms,
                                "dual_response": new_msg.dual_response,
                            },
                        )
                    else:
                        yield format_sse(ev_type, ev_data)
        finally:
            await release_user_stream_slot(slot_key)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"},
    )


@router.post(
    "/messages/{message_id}/feedback",
    dependencies=[Depends(verify_csrf)],
)
async def submit_feedback(
    message_id: uuid.UUID,
    payload: FeedbackRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Persist thumbs-up / thumbs-down feedback in Postgres (replaces v1 fake toast)."""
    msg = (
        await db.execute(
            select(ChatMessage)
            .join(ChatSession, ChatMessage.session_id == ChatSession.id)
            .where(ChatMessage.id == message_id, ChatSession.user_id == user.id)
        )
    ).scalar_one_or_none()
    if not msg:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Message not found.")

    stmt = pg_insert(MessageFeedback).values(
        message_id=message_id,
        user_id=user.id,
        rating=payload.rating,
        comment=payload.comment.strip(),
    )
    stmt = stmt.on_conflict_do_update(
        constraint="message_feedback_msg_user_uidx",
        set_={"rating": stmt.excluded.rating, "comment": stmt.excluded.comment},
    )
    await db.execute(stmt)
    await db.commit()

    # Forward user feedback score directly to Langfuse observability dashboard
    record_user_feedback_score(
        trace_id=msg.trace_id,
        session_id=str(msg.session_id),
        rating=payload.rating,
        comment=payload.comment.strip(),
    )
    return {"status": "ok", "message_id": str(message_id), "rating": payload.rating}
