"""Langfuse v5 OpenTelemetry Observability & Feedback Scoring for MedRec v2."""

from __future__ import annotations

import logging
from contextlib import nullcontext
from typing import Any

from app.core.config import get_settings

logger = logging.getLogger(__name__)

_langfuse_client: Any | None = None
_langfuse_enabled: bool = False


def init_langfuse() -> bool:
    """Initialize Langfuse singleton client if credentials are configured."""
    global _langfuse_client, _langfuse_enabled
    if _langfuse_enabled and _langfuse_client is not None:
        return True
    settings = get_settings()
    if not settings.langfuse_public_key or not settings.langfuse_secret_key:
        logger.info("Langfuse keys not set — observability disabled.")
        _langfuse_client = None
        _langfuse_enabled = False
        return False

    try:
        from langfuse import Langfuse

        client = Langfuse(
            public_key=settings.langfuse_public_key.strip(),
            secret_key=settings.langfuse_secret_key.strip(),
            base_url=settings.effective_langfuse_url,
            environment=settings.app_env,
            release=settings.app_version,
        )
        ok = bool(client.auth_check())
        if ok:
            _langfuse_client = client
            _langfuse_enabled = True
            logger.info("Connected to Langfuse successfully (%s).", settings.effective_langfuse_url)
            return True
        logger.warning("Langfuse auth_check failed — disabling tracing.")
        _langfuse_client = None
        _langfuse_enabled = False
        return False
    except Exception as exc:
        logger.warning("Langfuse init skipped (%s).", exc)
        _langfuse_client = None
        _langfuse_enabled = False
        return False


def shutdown_langfuse() -> None:
    if _langfuse_client is not None:
        try:
            _langfuse_client.flush()
        except Exception:
            pass


def get_langfuse() -> Any | None:
    return _langfuse_client if _langfuse_enabled else None


def is_langfuse_enabled() -> bool:
    return _langfuse_enabled and _langfuse_client is not None


def start_observation(
    name: str,
    as_type: str = "span",
    **kwargs: Any,
):
    """Context manager that starts a Langfuse OTel observation or no-ops cleanly when disabled."""
    client = get_langfuse()
    if client is None:
        return nullcontext(None)
    return client.start_as_current_observation(name=name, as_type=as_type, **kwargs)


def propagate_trace_context(
    user_id: str | None = None,
    session_id: str | None = None,
    tags: list[str] | None = None,
    metadata: dict[str, Any] | None = None,
):
    """Propagate user_id, session_id, tags across nested Langfuse observations."""
    if not is_langfuse_enabled():
        return nullcontext(None)
    from langfuse import propagate_attributes

    clean_meta = {str(k): str(v) for k, v in (metadata or {}).items()} if metadata else None
    return propagate_attributes(
        user_id=user_id,
        session_id=session_id,
        tags=tags,
        metadata=clean_meta,
    )


def record_user_feedback_score(
    trace_id: str | None,
    session_id: str | None,
    rating: str,
    comment: str = "",
) -> bool:
    """Send thumbs-up (1.0) / thumbs-down (0.0) user feedback directly to Langfuse Scores."""
    client = get_langfuse()
    if client is None or (not trace_id and not session_id):
        return False
    try:
        client.create_score(
            name="user_feedback",
            value=1.0 if rating == "up" else 0.0,
            trace_id=trace_id,
            session_id=None if trace_id else session_id,
            data_type="NUMERIC",
            comment=comment or f"User clicked thumbs {rating}",
        )
        client.flush()
        return True
    except Exception as exc:
        logger.warning("Failed to send Langfuse feedback score: %s", exc)
        return False
