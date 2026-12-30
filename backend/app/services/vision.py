"""Gemini Flash Multimodal Vision Scanner for Medicine Strips & Prescriptions."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.observability import start_observation
from app.services.medicine_search import search_brands

logger = logging.getLogger(__name__)

VISION_PROMPT = """You are a pharmaceutical OCR assistant for Bangladesh (MedEx database).
Examine this image of a medicine strip, box, bottle, or prescription carefully.
Extract all visible medicine names, strengths, dosage forms, and manufacturers.
Return STRICT JSON:
{
  "image_type": "medicine_strip" | "prescription" | "medicine_box" | "other",
  "summary": "Brief 1-2 sentence description of what is visible in the image",
  "detected_medicines": [
    {
      "brand_or_generic": "Exact name printed/written (e.g. Sergel, Napa Extra, Esomeprazole)",
      "strength": "e.g. 20 mg or empty string",
      "dosage_form": "e.g. Tablet, Capsule, Syrup or empty string",
      "manufacturer": "e.g. Healthcare Pharmaceuticals or empty string"
    }
  ],
  "suggested_question": "A clear ready-to-ask question for MedRec chatbot about these medicine(s)"
}
If handwriting is unclear or no medicine is visible, return an empty detected_medicines list and explain clearly in summary."""


async def scan_medicine_image(
    db: AsyncSession,
    image_bytes: bytes,
    mime_type: str,
) -> dict[str, Any]:
    settings = get_settings()
    if not settings.gemini_api_key:
        raise RuntimeError("GEMINI_API_KEY is required for Vision scanning.")

    from google import genai
    from google.genai import types

    client = genai.Client(api_key=settings.gemini_api_key)

    def _call_vision() -> str:
        resp = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=[
                types.Part.from_bytes(data=image_bytes, mime_type=mime_type),
                VISION_PROMPT,
            ],
            config=types.GenerateContentConfig(
                temperature=0.1,
                max_output_tokens=1024,
                response_mime_type="application/json",
            ),
        )
        return resp.text or "{}"

    with start_observation(
        name="medrec_vision_scanner",
        as_type="generation",
        model="gemini-2.5-flash",
        input={"mime_type": mime_type, "bytes": len(image_bytes)},
    ) as obs:
        raw_json = await asyncio.to_thread(_call_vision)
        if obs is not None:
            obs.update(output=raw_json[:1500])
    try:
        parsed = json.loads(raw_json)
    except Exception:
        parsed = {
            "image_type": "other",
            "summary": "Could not cleanly parse medicine labels from this image.",
            "detected_medicines": [],
            "suggested_question": "",
        }

    detected = parsed.get("detected_medicines") or []
    matched_cards: list[dict[str, Any]] = []
    seen_ids: set[int] = set()

    for item in detected[:6]:
        name = str(item.get("brand_or_generic") or "").strip()
        strength = str(item.get("strength") or "").strip()
        if not name:
            continue
        q = f"{name} {strength}".strip()
        cards = await search_brands(db=db, query=q, limit=2)
        for c in cards:
            if c["id"] not in seen_ids:
                seen_ids.add(c["id"])
                matched_cards.append(c)

    return {
        "image_type": parsed.get("image_type", "other"),
        "summary": parsed.get("summary", ""),
        "detected_medicines": detected,
        "matched_cards": matched_cards,
        "suggested_question": parsed.get("suggested_question", ""),
    }
