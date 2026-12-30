from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

import httpx
from sqlalchemy import asc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models.chat import LLMProvider

logger = logging.getLogger(__name__)

# Ordered model catalogs per provider (verified live against each provider API)
PROVIDER_MODELS: dict[str, list[str]] = {
    "Gemini": [
        "gemini-2.5-flash",
        "gemini-2.5-flash-lite",
        "gemini-2.5-pro",
    ],
    "Groq": [
        "openai/gpt-oss-120b",
        "qwen/qwen3.8-27b",
        "openai/gpt-oss-20b",
    ],
    "OpenRouter": [
        "openrouter/free",
    ],
}

ALL_MODEL_OPTIONS: list[dict[str, str]] = [
    {"id": "auto", "label": "Auto (Smart Fallback)", "provider": "Auto", "description": "Automatic failover across active providers"},
    {"id": "gemini-2.5-flash", "label": "Gemini 2.5 Flash", "provider": "Gemini", "description": "Fast & accurate clinical synthesis"},
    {"id": "gemini-2.5-pro", "label": "Gemini 2.5 Pro", "provider": "Gemini", "description": "Deep clinical reasoning"},
    {"id": "gemini-2.5-flash-lite", "label": "Gemini 2.5 Flash Lite", "provider": "Gemini", "description": "Ultra-fast lightweight"},
    {"id": "openai/gpt-oss-120b", "label": "GPT-OSS 120B", "provider": "Groq", "description": "Ultra-fast 120B Groq inference"},
    {"id": "qwen/qwen3.8-27b", "label": "Qwen 3.8 27B", "provider": "Groq", "description": "Strong multilingual & Bangla"},
    {"id": "openai/gpt-oss-20b", "label": "GPT-OSS 20B", "provider": "Groq", "description": "Instant low-latency"},
    {"id": "openrouter/free", "label": "OpenRouter Auto", "provider": "OpenRouter", "description": "Best available free model"},
]


@dataclass
class LLMSelection:
    provider: str
    model: str


async def resolve_candidate_models(
    db: AsyncSession, requested_model: str = "auto"
) -> list[LLMSelection]:
    """Build ordered list of (provider, model) candidates based on DB config & configured API keys."""
    settings = get_settings()
    has_key = {
        "Gemini": bool(settings.gemini_api_key.strip()),
        "Groq": bool(settings.groq_api_key.strip()),
        "OpenRouter": bool(settings.openrouter_api_key.strip()),
    }

    active_rows = (
        await db.execute(
            select(LLMProvider)
            .where(LLMProvider.is_active.is_(True))
            .order_by(asc(LLMProvider.priority), asc(LLMProvider.name))
        )
    ).scalars().all()

    active_providers = [p.name for p in active_rows if has_key.get(p.name, False)]
    if not active_providers:
        # Fallback to whichever keys exist in .env
        active_providers = [name for name, ok in has_key.items() if ok]

    candidates: list[LLMSelection] = []

    if requested_model and requested_model != "auto":
        # Put requested model first, followed by active fallback chain
        req_provider = None
        for pname, models in PROVIDER_MODELS.items():
            if requested_model in models:
                req_provider = pname
                break
        if req_provider is None:
            if requested_model.startswith("gemini"):
                req_provider = "Gemini"
            elif requested_model.startswith("openrouter/"):
                req_provider = "OpenRouter"
            else:
                req_provider = "Groq"
        if has_key.get(req_provider, False):
            candidates.append(LLMSelection(req_provider, requested_model))

    for pname in active_providers:
        # Use admin-configured default_model first if present
        row = next((r for r in active_rows if r.name == pname), None)
        ordered_models = list(PROVIDER_MODELS.get(pname, []))
        if row and row.default_model and row.default_model not in ordered_models:
            ordered_models.insert(0, row.default_model)
        elif row and row.default_model in ordered_models:
            ordered_models.remove(row.default_model)
            ordered_models.insert(0, row.default_model)

        for m in ordered_models:
            sel = LLMSelection(pname, m)
            if sel not in candidates:
                candidates.append(sel)

    return candidates


async def _stream_gemini(
    model: str,
    system_prompt: str,
    messages: list[dict[str, str]],
    temperature: float = 0.35,
    max_tokens: int = 2048,
) -> AsyncIterator[str]:
    settings = get_settings()
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=settings.gemini_api_key)
    contents = []
    for msg in messages:
        role = "model" if msg["role"] == "assistant" else "user"
        contents.append(types.Content(role=role, parts=[types.Part.from_text(text=msg["content"])]))

    config = types.GenerateContentConfig(
        system_instruction=system_prompt,
        temperature=temperature,
        max_output_tokens=max_tokens,
    )

    queue: asyncio.Queue[str | Exception | None] = asyncio.Queue()
    loop = asyncio.get_running_loop()

    def _producer() -> None:
        try:
            stream = client.models.generate_content_stream(
                model=model,
                contents=contents,
                config=config,
            )
            for chunk in stream:
                piece = getattr(chunk, "text", None)
                if piece:
                    loop.call_soon_threadsafe(queue.put_nowait, piece)
            loop.call_soon_threadsafe(queue.put_nowait, None)
        except Exception as exc:
            loop.call_soon_threadsafe(queue.put_nowait, exc)

    producer_task = asyncio.to_thread(_producer)
    bg = asyncio.create_task(producer_task)
    try:
        while True:
            item = await asyncio.wait_for(queue.get(), timeout=30.0)
            if item is None:
                break
            if isinstance(item, Exception):
                raise item
            yield item
    finally:
        if not bg.done():
            bg.cancel()


async def _stream_openai_compat(
    base_url: str,
    api_key: str,
    model: str,
    system_prompt: str,
    messages: list[dict[str, str]],
    extra_headers: dict[str, str] | None = None,
    temperature: float = 0.35,
    max_tokens: int = 2048,
) -> AsyncIterator[str]:
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    if extra_headers:
        headers.update(extra_headers)

    payload: dict[str, Any] = {
        "model": model,
        "messages": [{"role": "system", "content": system_prompt}, *messages],
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": True,
    }

    timeout = httpx.Timeout(connect=10.0, read=35.0, write=15.0, pool=10.0)
    async with httpx.AsyncClient(timeout=timeout) as client:
        async with client.stream("POST", base_url, headers=headers, json=payload) as resp:
            if resp.status_code != 200:
                body = await resp.aread()
                raise RuntimeError(f"HTTP {resp.status_code}: {body.decode(errors='ignore')[:300]}")
            async for line in resp.aiter_lines():
                if not line or not line.startswith("data:"):
                    continue
                data_str = line[5:].strip()
                if data_str == "[DONE]":
                    break
                try:
                    parsed = json.loads(data_str)
                    delta = parsed["choices"][0].get("delta", {}).get("content")
                    if delta:
                        yield delta
                except Exception:
                    continue


async def stream_with_fallback(
    candidates: list[LLMSelection],
    system_prompt: str,
    messages: list[dict[str, str]],
    temperature: float = 0.35,
    max_tokens: int = 2048,
) -> AsyncIterator[tuple[str, LLMSelection]]:
    """Stream text deltas from the first working candidate provider/model.

    Yields (delta_text, active_selection). Falls back seamlessly if a provider fails before emitting tokens.
    """
    settings = get_settings()
    last_error: Exception | None = None

    for sel in candidates:
        emitted_any = False
        try:
            if sel.provider == "Gemini":
                gen = _stream_gemini(sel.model, system_prompt, messages, temperature, max_tokens)
            elif sel.provider == "Groq":
                gen = _stream_openai_compat(
                    base_url="https://api.groq.com/openai/v1/chat/completions",
                    api_key=settings.groq_api_key,
                    model=sel.model,
                    system_prompt=system_prompt,
                    messages=messages,
                    temperature=temperature,
                    max_tokens=max_tokens,
                )
            elif sel.provider == "OpenRouter":
                gen = _stream_openai_compat(
                    base_url="https://openrouter.ai/api/v1/chat/completions",
                    api_key=settings.openrouter_api_key,
                    model=sel.model,
                    system_prompt=system_prompt,
                    messages=messages,
                    extra_headers={
                        "HTTP-Referer": settings.frontend_url,
                        "X-Title": "MedRec v2",
                    },
                    temperature=temperature,
                    max_tokens=max_tokens,
                )
            else:
                continue

            async for delta in gen:
                emitted_any = True
                yield delta, sel

            if emitted_any:
                return
        except Exception as exc:
            last_error = exc
            logger.warning("LLM %s/%s failed: %s", sel.provider, sel.model, exc)
            if emitted_any:
                # Partial output already streamed; stop retrying to avoid duplicate content
                return
            continue

    raise RuntimeError(f"All LLM providers failed. Last error: {last_error}")


async def complete_json_fast(
    candidates: list[LLMSelection],
    system_prompt: str,
    user_prompt: str,
    max_tokens: int = 400,
) -> dict[str, Any] | None:
    """Fast non-streaming structured JSON completion for query planning & rewriting."""
    settings = get_settings()
    for sel in candidates[:3]:
        try:
            if sel.provider == "Groq" and settings.groq_api_key:
                async with httpx.AsyncClient(timeout=10.0) as client:
                    resp = await client.post(
                        "https://api.groq.com/openai/v1/chat/completions",
                        headers={
                            "Authorization": f"Bearer {settings.groq_api_key}",
                            "Content-Type": "application/json",
                        },
                        json={
                            "model": sel.model,
                            "messages": [
                                {"role": "system", "content": system_prompt},
                                {"role": "user", "content": user_prompt},
                            ],
                            "temperature": 0.0,
                            "max_tokens": max_tokens,
                            "response_format": {"type": "json_object"},
                        },
                    )
                    if resp.status_code == 200:
                        raw = resp.json()["choices"][0]["message"]["content"]
                        return json.loads(raw)
            elif sel.provider == "Gemini" and settings.gemini_api_key:
                from google import genai
                from google.genai import types

                client = genai.Client(api_key=settings.gemini_api_key)
                resp = await asyncio.to_thread(
                    client.models.generate_content,
                    model=sel.model,
                    contents=user_prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=system_prompt,
                        temperature=0.0,
                        max_output_tokens=max_tokens,
                        response_mime_type="application/json",
                    ),
                )
                if resp.text:
                    return json.loads(resp.text)
        except Exception as exc:
            logger.debug("Fast JSON planner failed on %s/%s: %s", sel.provider, sel.model, exc)
            continue
    return None
