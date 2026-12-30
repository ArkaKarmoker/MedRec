"""Groq Whisper (whisper-large-v3-turbo) Multilingual Bangla + English Speech-to-Text."""

from __future__ import annotations

import logging

import httpx

from app.core.config import get_settings
from app.core.observability import start_observation

logger = logging.getLogger(__name__)

MEDICAL_STT_PROMPT = (
    "MedRec Bangladesh medicine query. Common terms: Napa, Sergel, Seclo, Maxpro, Monas, "
    "Fexo, Azithromycin, Cefixime, Paracetamol, Esomeprazole, Omeprazole, Metformin, "
    "গ্যাস্ট্রিক, জ্বর, মাথাব্যথা, পার্শ্বপ্রতিক্রিয়া, ডোজ, দাম।"
)


async def transcribe_audio(
    audio_bytes: bytes,
    filename: str = "recording.webm",
    content_type: str = "audio/webm",
    language: str | None = None,
) -> dict[str, str]:
    settings = get_settings()
    if not settings.groq_api_key:
        raise RuntimeError("GROQ_API_KEY is required for Whisper voice transcription.")

    data: dict[str, str] = {
        "model": "whisper-large-v3-turbo",
        "prompt": MEDICAL_STT_PROMPT,
        "response_format": "verbose_json",
    }
    if language in ("en", "bn"):
        data["language"] = language

    files = {"file": (filename, audio_bytes, content_type)}
    with start_observation(
        name="medrec_whisper_stt",
        as_type="generation",
        model="whisper-large-v3-turbo",
        input={"filename": filename, "bytes": len(audio_bytes), "language": language or "auto"},
    ) as obs:
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                "https://api.groq.com/openai/v1/audio/transcriptions",
                headers={"Authorization": f"Bearer {settings.groq_api_key}"},
                data=data,
                files=files,
            )
            if resp.status_code != 200:
                logger.error("Groq Whisper error %s: %s", resp.status_code, resp.text[:300])
                if obs is not None:
                    obs.update(level="ERROR", status_message=f"HTTP {resp.status_code}")
                raise RuntimeError(f"Voice transcription failed (HTTP {resp.status_code}).")
            payload = resp.json()
        if obs is not None:
            obs.update(output={"text": (payload.get("text") or "").strip(), "language": payload.get("language")})

    return {
        "text": (payload.get("text") or "").strip(),
        "language": str(payload.get("language") or language or "auto"),
    }
