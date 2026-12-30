import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class ChatSessionSummary(BaseModel):
    id: uuid.UUID
    title: str
    is_pinned: bool
    share_id: str | None = None
    shared_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class ChatMessageResponse(BaseModel):
    id: uuid.UUID
    session_id: uuid.UUID
    parent_id: uuid.UUID | None = None
    branch_group_id: uuid.UUID | None = None
    version_index: int = 1
    role: Literal["user", "assistant"]
    content: str
    general_content: str | None = None
    dual_response: bool = False
    model_name: str = ""
    provider_name: str = ""
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    medicine_cards: list[dict[str, Any]] = Field(default_factory=list)
    citations: list[dict[str, Any]] = Field(default_factory=list)
    safety_flags: list[str] = Field(default_factory=list)
    latency_ms: int | None = None
    user_feedback: Literal["up", "down"] | None = None
    created_at: datetime


class ChatSessionDetail(ChatSessionSummary):
    messages: list[ChatMessageResponse]


class CreateSessionRequest(BaseModel):
    title: str = Field(default="New Chat", max_length=255)


class RenameSessionRequest(BaseModel):
    title: str = Field(min_length=1, max_length=255)


class ShareLinkResponse(BaseModel):
    session_id: uuid.UUID
    title: str
    share_id: str
    share_url: str
    shared_at: datetime | None = None


class ChatStreamRequest(BaseModel):
    query: str = Field(min_length=1, max_length=4000)
    session_id: uuid.UUID | None = None
    parent_id: uuid.UUID | None = None
    model: str = Field(default="auto", max_length=100)
    dual_response: bool = True
    language: Literal["auto", "en", "bn"] = "auto"


class EditMessageRequest(BaseModel):
    message_id: uuid.UUID
    content: str = Field(min_length=1, max_length=4000)
    model: str = Field(default="auto", max_length=100)
    dual_response: bool = True
    language: Literal["auto", "en", "bn"] = "auto"


class RegenerateRequest(BaseModel):
    message_id: uuid.UUID
    model: str = Field(default="auto", max_length=100)
    dual_response: bool = True
    language: Literal["auto", "en", "bn"] = "auto"


class FeedbackRequest(BaseModel):
    rating: Literal["up", "down"]
    comment: str = Field(default="", max_length=1000)


class LLMProviderResponse(BaseModel):
    id: int
    name: str
    is_active: bool
    priority: int
    default_model: str
    has_api_key: bool


class LLMProviderUpdateRequest(BaseModel):
    is_active: bool | None = None
    priority: int | None = Field(default=None, ge=0, le=100)
    default_model: str | None = Field(default=None, max_length=120)
