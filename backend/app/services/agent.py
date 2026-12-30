"""LangGraph Stateful Agentic Medical RAG Pipeline for MedRec v2.

Features:
  - Accurate whole-word greeting detection (fixes v1 'hi' inside 'Histacin'/'Antihistamine' bug)
  - Emergency red-flag clinical safety detection (English + Bangla/Banglish)
  - Multi-turn conversation memory + follow-up query contextualization
  - Structured tool orchestration (search_medicine, find_alternate_brands,
    check_drug_interactions, hybrid_search_clinical_chunks) executed concurrently
  - Real-time SSE token streaming with parallel Dual-Response (MedRec KB + General AI)
  - Rich Generative UI payloads (Medicine Cards, Alternate Brands, Citations, Safety Flags)
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import AsyncSessionLocal
from app.core.observability import (
    get_langfuse,
    propagate_trace_context,
    start_observation,
)
from app.services.llm_router import (
    LLMSelection,
    complete_json_fast,
    resolve_candidate_models,
    stream_with_fallback,
)
from app.services.medicine_search import (
    check_drug_interactions,
    find_alternate_brands,
    get_brands_by_generic_id,
    get_generic_monograph,
    hybrid_search_clinical_chunks,
    search_brands,
)

logger = logging.getLogger(__name__)

# Whole-word greeting matcher — NEVER hijacks "Histacin", "Antihistamine", "which", or "Thiamine"
GREETING_RE = re.compile(
    r"^\s*(hi+|hello+|hey+|assalamu\s*alaikum|salam|good\s*(morning|afternoon|evening)|হাই|হ্যালো|সালাম)\s*[!.,?👋]*\s*$",
    re.IGNORECASE,
)

EMERGENCY_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    (
        "EMERGENCY_CARDIAC_RESPIRATORY",
        re.compile(
            r"\b(chest\s*pain|can'?t\s*breathe|difficulty\s*breathing|shortness\s*of\s*breath|heart\s*attack|stroke|unconscious|seizure|anaphylaxis|severe\s*allergic)\b"
            r"|বুকে\s*ব্যথা|শ্বাসকষ্ট|অজ্ঞান|হার্ট\s*অ্যাটাক",
            re.IGNORECASE,
        ),
    ),
    (
        "EMERGENCY_OVERDOSE",
        re.compile(
            r"\b(took\s*too\s*many|overdosed?|swallowed\s*all|poisoning|suicide|self[- ]?harm)\b"
            r"|বেশি\s*খেয়ে\s*ফেলেছি|অতিরিক্ত\s*ডোজ|বিষ\s*খেয়ে",
            re.IGNORECASE,
        ),
    ),
]

BANGLA_SCRIPT_RE = re.compile(r"[\u0980-\u09FF]")

ALT_INTENT_RE = re.compile(
    r"\b(cheap|cheaper|cheapest|budget|alternate|alternative|alternatives|substitute|equivalent|compare\s*price|other\s*brands)\b"
    r"|কম\s*দাম|বিকল্প|অন্য\s*ব্র্যান্ড|দাম\s*তুলনা",
    re.IGNORECASE,
)
INTERACTION_INTENT_RE = re.compile(
    r"\b(interact|interaction|interactions|together|combine|mixing|safe\s*with|take\s+.*\s+with)\b"
    r"|একসাথে\s*খাওয়া|একসঙ্গে|ইন্টারঅ্যাকশন",
    re.IGNORECASE,
)
PRONOUN_FOLLOWUP_RE = re.compile(
    r"\b(it|its|this|that|these|those|them|they|etar|eta|ota|sheta|oitar)\b|এটার|এটা|ওটা|সেটা|এর\s",
    re.IGNORECASE,
)
DOSAGE_FORM_KEYWORDS = (
    "tablet", "capsule", "syrup", "suspension", "injection", "cream",
    "ointment", "gel", "drop", "drops", "inhaler", "suppository", "powder", "spray",
)


def detect_safety_flags(query: str) -> list[str]:
    flags: list[str] = []
    for code, pat in EMERGENCY_PATTERNS:
        if pat.search(query):
            flags.append(code)
    return flags


def is_pure_greeting(query: str) -> bool:
    return bool(GREETING_RE.match(query.strip()))


def detect_response_language(query: str, user_pref: str = "auto") -> str:
    if user_pref == "bn":
        return "Bangla (বাংলা)"
    if user_pref == "en":
        return "English"
    if BANGLA_SCRIPT_RE.search(query):
        return "Bangla (বাংলা)"
    # Detect Banglish markers
    banglish_markers = ("er ", "ki ", "koto", "dam ", "khawa", "osudh", "oshudh", "kheye", "jabe", "jonno", "kono")
    lowered = f" {query.lower()} "
    if sum(1 for m in banglish_markers if m in lowered) >= 2:
        return "Bangla/Banglish (clear, natural Bangla or Banglish matching the user's style, keeping medicine & generic names in English)"
    return "English"


class AgentState(TypedDict, total=False):
    query: str
    history: list[dict[str, str]]
    language_pref: str
    response_language: str
    is_greeting: bool
    safety_flags: list[str]
    rewritten_query: str
    plan: dict[str, Any]
    tool_calls: list[dict[str, Any]]
    medicine_cards: list[dict[str, Any]]
    alternate_brands: dict[str, Any] | None
    interaction_report: dict[str, Any] | None
    retrieved_chunks: list[dict[str, Any]]
    monographs: list[dict[str, Any]]
    citations: list[dict[str, Any]]
    followups: list[str]
    rag_system_prompt: str
    rag_user_prompt: str
    general_system_prompt: str


PLANNER_SYSTEM_PROMPT = """You are MedRec's medical query planner for Bangladesh's MedEx medicine database.
Given the recent conversation history and the user's latest query, output a STRICT JSON object with:
{
  "rewritten_query": "Self-contained English/medical search query resolving pronouns like 'it', 'its', 'etar' from conversation history",
  "medicine_entities": ["list of brand or generic medicine names mentioned or implied, e.g. Sergel, Paracetamol, Esomeprazole"],
  "needs_medicine_search": true/false,
  "needs_alternates": true/false,
  "needs_interactions": true/false,
  "needs_clinical_rag": true/false,
  "dosage_form_filter": null or "Tablet"/"Capsule"/"Syrup"/"Injection"/etc.,
  "manufacturer_filter": null or company name,
  "sort_by": "relevance" or "price_asc"
}
Rules:
- If the user asks follow-up like "What are its side effects?" or "Etar dam koto?" after discussing Sergel, put "Sergel" in medicine_entities and rewrite cleanly.
- If the user asks for cheaper/budget/alternative/substitute brands, set needs_alternates=true and sort_by="price_asc".
- If the user asks about taking 2+ medicines together or drug interactions, set needs_interactions=true and include all medicine names in medicine_entities.
- If the user asks about symptoms (e.g., gastric, fever, allergy, headache in English or Bangla), set needs_clinical_rag=true and translate symptom terms into medical English in rewritten_query.
- Always respond with valid JSON only."""


def _deterministic_plan(query: str, history: list[dict[str, str]]) -> dict[str, Any]:
    """Fast deterministic query planner (0ms) for direct drug, price, interaction, and symptom queries."""
    stop = {
        "what", "is", "are", "the", "of", "for", "can", "i", "take", "with", "and", "or",
        "side", "effect", "effects", "dosage", "dose", "doses", "price", "prices", "generic",
        "name", "names", "indication", "indications", "brand", "brands", "medicine", "medicines",
        "drug", "drugs", "interaction", "interactions", "cheapest", "cheaper", "cheap", "budget",
        "alternative", "alternatives", "alternate", "substitute", "equivalent", "safe", "safety",
        "during", "pregnancy", "pregnant", "breastfeeding", "lactation", "how", "much", "does",
        "cost", "strip", "unit", "pack", "tablet", "tablets", "capsule", "capsules", "syrup",
        "suspension", "injection", "cream", "ointment", "drop", "drops", "inhaler", "gel",
        "in", "bangladesh", "bd", "tell", "me", "about", "compare", "vs", "give", "show", "find",
        "its", "it", "this", "that", "these", "those", "them", "they", "common", "major", "minor",
        "precaution", "precautions", "warning", "warnings", "contraindication", "contraindications",
        "overdose", "storage", "use", "used", "uses", "good", "best", "better", "help", "treat",
        "treatment", "symptom", "symptoms", "check", "please", "pls", "together", "combine",
        "mixing", "before", "after", "food", "meal", "morning", "night", "daily", "adult",
        "child", "children", "baby", "kids", "clinical", "details", "info", "information",
        "monograph", "class", "company", "manufacturer", "mg", "mcg", "ml", "gm", "iu",
        # Common Banglish non-entity words
        "er", "ki", "koto", "dam", "khawa", "osudh", "oshudh", "kheye", "jabe", "jonno",
        "kono", "valo", "bhalo", "ar", "te", "kina", "kivabe", "keno", "eta", "etar", "ota",
        "khabar", "age", "pore", "kom", "damer", "bikolpo",
        # Common English symptom words (handled via semantic RAG, not brand search)
        "gastric", "acidity", "gas", "fever", "headache", "migraine", "pain", "cough", "cold",
        "allergy", "allergic", "diarrhea", "vomiting", "nausea", "diabetes", "pressure",
        "hypertension", "infection", "ulcer", "gerd", "stomach", "heartburn", "insomnia", "sleep",
        "vitamin", "deficiency",
    }

    entities: list[str] = []
    # Tokenize into word/punctuation chunks so adjacent brand tokens (e.g. "Napa Extra", "Sergel 20 mg")
    # stay grouped as a single entity, while stop words/conjunctions ("and", "with", "er", ",") split them.
    unit_tokens = {"mg", "mcg", "g", "gm", "ml", "iu", "%"}
    current_phrase: list[str] = []

    def _flush_phrase() -> None:
        if not current_phrase:
            return
        # Drop pure-numeric / unit-only accidental fragments
        if any(re.search(r"[A-Za-z]", t) and t.lower() not in unit_tokens for t in current_phrase):
            entities.append(" ".join(current_phrase))
        current_phrase.clear()

    for raw_tok in re.findall(r"[A-Za-z0-9]+(?:\.[0-9]+)?(?:-[A-Za-z0-9]+)?|[%+,;?!]", query):
        low = raw_tok.lower()
        if raw_tok in {",", ";", "?", "!", "+"}:
            _flush_phrase()
            continue
        if re.fullmatch(r"\d+(?:\.\d+)?", raw_tok) or low in unit_tokens:
            if current_phrase:
                current_phrase.append(raw_tok)
            continue
        if low in stop:
            _flush_phrase()
            continue
        if len(raw_tok) >= 2:
            current_phrase.append(raw_tok)
            if len(current_phrase) >= 4:
                _flush_phrase()
    _flush_phrase()

    # Deduplicate preserving order
    dedup_entities: list[str] = []
    seen_e: set[str] = set()
    for ent in entities:
        key = ent.lower()
        if key not in seen_e:
            seen_e.add(key)
            dedup_entities.append(ent)
    entities = dedup_entities

    # Detect dosage form filter if explicitly stated
    lowered = query.lower()
    dosage_form = next(
        (df.rstrip("s").capitalize() for df in DOSAGE_FORM_KEYWORDS if re.search(rf"\b{df}s?\b", lowered)),
        None,
    )

    # Follow-up resolution from last assistant/user turn (including [Referenced Medicines: ...])
    if not entities and history:
        for h in reversed(history[-4:]):
            ref_match = re.search(r"\[Referenced Medicines:\s*([^\]]+)\]", h.get("content", ""))
            if ref_match:
                first_med = ref_match.group(1).split(",")[0].split("(")[0].strip()
                if first_med:
                    entities = [first_med]
                    break
            prev_words = re.findall(r"[A-Za-z][A-Za-z0-9\-]{2,28}", h.get("content", ""))
            cand = [w for w in prev_words if w.lower() not in stop]
            if cand:
                entities = cand[:2]
                break

    needs_alt = bool(ALT_INTENT_RE.search(query))
    needs_int = bool(INTERACTION_INTENT_RE.search(query)) and len(entities) >= 2

    return {
        "rewritten_query": query if not entities else f"{query} {' '.join(entities[:3])}",
        "medicine_entities": entities[:4],
        "needs_medicine_search": bool(entities),
        "needs_alternates": needs_alt,
        "needs_interactions": needs_int,
        "needs_clinical_rag": True,
        "dosage_form_filter": dosage_form,
        "manufacturer_filter": None,
        "sort_by": "price_asc" if needs_alt else "relevance",
    }


def _can_use_fast_path(query: str, history: list[dict[str, str]], det_plan: dict[str, Any]) -> bool:
    """Bypass the extra Planner LLM HTTP call when intent & entities are already crystal clear."""
    has_pronoun = bool(PRONOUN_FOLLOWUP_RE.search(query))
    if history and has_pronoun:
        return False
    entities = det_plan.get("medicine_entities") or []
    # Direct brand/generic queries (1-3 clean entities) or direct Bangla/symptom queries with no pronoun ambiguity
    if 1 <= len(entities) <= 3:
        return True
    if not entities and not history and (BANGLA_SCRIPT_RE.search(query) or len(query.split()) <= 12):
        return True
    return False


def _build_followup_suggestions(
    query: str,
    response_language: str,
    medicine_cards: list[dict[str, Any]],
    alternate_brands: dict[str, Any] | None,
    interaction_report: dict[str, Any] | None,
) -> list[str]:
    """Generate 3 zero-latency, context-aware one-click follow-up suggestions."""
    is_bn = "Bangla" in response_language
    q_low = query.lower()
    suggestions: list[str] = []

    if medicine_cards:
        primary = medicine_cards[0]
        brand = primary.get("name", "").strip()
        strength = primary.get("strength", "").strip()
        generic = primary.get("generic_name", "").strip()
        label = f"{brand} {strength}".strip()

        if not alternate_brands and not ALT_INTENT_RE.search(query) and primary.get("alternate_count", 0) > 0:
            suggestions.append(
                f"{label} ({generic})-এর সবচেয়ে কম দামের বিকল্প ব্র্যান্ডগুলো দেখাও"
                if is_bn
                else f"Compare cheaper Bangladesh alternatives for {label} ({generic})"
            )
        if "side effect" not in q_low and "পার্শ্বপ্রতিক্রিয়া" not in query:
            suggestions.append(
                f"{label}-এর সাধারণ পার্শ্বপ্রতিক্রিয়া ও সতর্কতা কী কী?"
                if is_bn
                else f"What are the common side effects and precautions of {label}?"
            )
        if "pregnan" not in q_low and "গর্ভাবস্থা" not in query:
            suggestions.append(
                f"গর্ভাবস্থায় বা স্তন্যদানকালে {generic} সেবন কি নিরাপদ?"
                if is_bn
                else f"Is {generic} safe during pregnancy or breastfeeding?"
            )
        if "dosage" not in q_low and "dose" not in q_low and "ডোজ" not in query:
            suggestions.append(
                f"{label} খাওয়ার সঠিক নিয়ম ও ডোজ কত?"
                if is_bn
                else f"What is the recommended dosage and timing for {label}?"
            )
        if not interaction_report and "interact" not in q_low and "ইন্টারঅ্যাকশন" not in query:
            suggestions.append(
                f"{generic}-এর সাথে কোন কোন ওষুধ একসাথে খাওয়া উচিত নয়?"
                if is_bn
                else f"What major drug interactions should I avoid with {generic}?"
            )
    else:
        suggestions = (
            [
                "গ্যাস্ট্রিকের জন্য সবচেয়ে কম দামের Esomeprazole ব্র্যান্ড কী?",
                "Napa Extra এবং Sergel একসাথে খাওয়া কি নিরাপদ?",
                "এলার্জির সাধারণ ওষুধ ও পার্শ্বপ্রতিক্রিয়া সম্পর্কে জানাও",
            ]
            if is_bn
            else [
                "Find the cheapest Esomeprazole 20 mg alternatives in Bangladesh",
                "Check drug interactions between Aspirin and Clopidogrel",
                "What is the dosage and price of Napa Extra?",
            ]
        )

    return suggestions[:3]


def build_medrec_retrieval_graph(db: AsyncSession, candidates: list[LLMSelection]):
    """Build a compiled LangGraph StateGraph for planning, parallel tool execution, and prompt synthesis."""

    async def plan_node(state: AgentState) -> dict[str, Any]:
        query = state["query"]
        history = state.get("history", [])
        safety = detect_safety_flags(query)
        resp_lang = detect_response_language(query, state.get("language_pref", "auto"))

        if is_pure_greeting(query):
            return {
                "is_greeting": True,
                "safety_flags": safety,
                "response_language": resp_lang,
                "tool_calls": [],
                "medicine_cards": [],
                "citations": [],
                "followups": [],
            }

        det_plan = _deterministic_plan(query, history)
        if _can_use_fast_path(query, history, det_plan):
            plan = det_plan
        else:
            # Build compact history summary for planner on pronoun follow-ups or complex multi-turn queries
            hist_lines = []
            for h in history[-6:]:
                role = h.get("role", "user")
                snippet = h.get("content", "")[:260].replace("\n", " ")
                hist_lines.append(f"{role}: {snippet}")
            planner_input = (
                f"Recent conversation:\n{chr(10).join(hist_lines) if hist_lines else '(none)'}\n\n"
                f"Latest user query: {query}"
            )

            plan = await complete_json_fast(candidates, PLANNER_SYSTEM_PROMPT, planner_input)
            if not isinstance(plan, dict) or not plan.get("rewritten_query"):
                plan = det_plan
            else:
                # Ensure follow-up pronoun queries carry forward previously discussed medicine entities
                if not (plan.get("medicine_entities") or []) and history:
                    if det_plan.get("medicine_entities"):
                        plan["medicine_entities"] = det_plan["medicine_entities"]
                # Always reinforce deterministic intent detection for alternates/interactions
                if ALT_INTENT_RE.search(query):
                    plan["needs_alternates"] = True
                    plan["sort_by"] = "price_asc"
                if INTERACTION_INTENT_RE.search(query):
                    plan["needs_interactions"] = True

        return {
            "is_greeting": False,
            "safety_flags": safety,
            "response_language": resp_lang,
            "rewritten_query": str(plan.get("rewritten_query") or query),
            "plan": plan,
        }

    async def tools_node(state: AgentState) -> dict[str, Any]:
        if state.get("is_greeting"):
            return {}

        plan = state.get("plan") or {}
        rewritten = state.get("rewritten_query") or state["query"]
        entities: list[str] = [str(e).strip() for e in (plan.get("medicine_entities") or []) if str(e).strip()]
        dosage_form = plan.get("dosage_form_filter")
        manufacturer = plan.get("manufacturer_filter")
        sort_by = plan.get("sort_by") or "relevance"

        tool_calls: list[dict[str, Any]] = []
        medicine_cards: list[dict[str, Any]] = []
        seen_brand_ids: set[int] = set()
        generic_ids: list[int] = []
        alternate_brands_data: dict[str, Any] | None = None
        interaction_data: dict[str, Any] | None = None
        monographs: list[dict[str, Any]] = []
        citations: list[dict[str, Any]] = []
        seen_citation_urls: set[str] = set()

        # 1. Search medicines for each entity (each concurrent coroutine gets its own pooled AsyncSession)
        #    Always resolve named/follow-up entities so generic_ids constrain clinical RAG & cards stay on-topic.
        search_targets = entities[:3] if entities else [rewritten]
        if plan.get("needs_medicine_search", True) or entities:
            t0 = time.perf_counter()

            async def _search_one(target: str) -> list[dict[str, Any]]:
                async with AsyncSessionLocal() as task_db:
                    return await search_brands(
                        db=task_db,
                        query=target,
                        dosage_form=dosage_form,
                        manufacturer=manufacturer,
                        sort_by=sort_by,
                        limit=4 if len(search_targets) > 1 else 6,
                    )

            search_results = await asyncio.gather(
                *[_search_one(target) for target in search_targets],
                return_exceptions=True,
            )
            for _target, res in zip(search_targets, search_results, strict=True):
                if isinstance(res, list):
                    for card in res:
                        if card["id"] not in seen_brand_ids:
                            seen_brand_ids.add(card["id"])
                            medicine_cards.append(card)
                        if card["generic_id"] not in generic_ids:
                            generic_ids.append(card["generic_id"])
                elif isinstance(res, Exception):
                    logger.warning("search_brands failed for %r: %s", _target, res)
            tool_calls.append(
                {
                    "tool": "search_medicine",
                    "args": {"queries": search_targets, "dosage_form": dosage_form, "sort_by": sort_by},
                    "result_count": len(medicine_cards),
                    "duration_ms": int((time.perf_counter() - t0) * 1000),
                }
            )

        # 2. Alternate brands & Drug interactions & Hybrid Clinical RAG & Monographs in parallel
        #    Each branch opens its own short-lived AsyncSession from the warm pool to prevent asyncpg collisions.
        async def _run_alternates():
            if not plan.get("needs_alternates"):
                return None
            # Only run upfront when we actually have a named medicine/entity (otherwise wait for RAG generic resolution)
            target = entities[0] if entities else (medicine_cards[0]["generic_name"] if medicine_cards else None)
            if not target:
                return None
            t0 = time.perf_counter()
            async with AsyncSessionLocal() as task_db:
                res = await find_alternate_brands(
                    db=task_db,
                    medicine_or_generic=target,
                    dosage_form=dosage_form,
                    sort_by="price_asc",
                    limit=10,
                )
            return res, int((time.perf_counter() - t0) * 1000), target

        async def _run_interactions():
            if not plan.get("needs_interactions") or len(entities) < 2:
                return None
            t0 = time.perf_counter()
            async with AsyncSessionLocal() as task_db:
                res = await check_drug_interactions(task_db, entities[:5])
            return res, int((time.perf_counter() - t0) * 1000)

        async def _run_hybrid_rag():
            t0 = time.perf_counter()
            async with AsyncSessionLocal() as task_db:
                chunks = await hybrid_search_clinical_chunks(
                    db=task_db,
                    query=rewritten,
                    generic_ids=generic_ids[:3] if generic_ids else None,
                    top_k=6,
                )
            return chunks, int((time.perf_counter() - t0) * 1000)

        async def _run_monographs():
            targets = []
            seen_g = set()
            for c in medicine_cards[:3]:
                if c["generic_name"] not in seen_g:
                    seen_g.add(c["generic_name"])
                    targets.append(c["generic_name"])
            for e in entities[:2]:
                if e not in seen_g:
                    targets.append(e)
            if not targets:
                return []

            async def _fetch_one_monograph(target: str) -> dict[str, Any] | None:
                async with AsyncSessionLocal() as task_db:
                    return await get_generic_monograph(task_db, target)

            res = await asyncio.gather(
                *[_fetch_one_monograph(t) for t in targets[:3]],
                return_exceptions=True,
            )
            out = []
            added_ids = set()
            for m in res:
                if isinstance(m, dict) and m["id"] not in added_ids:
                    added_ids.add(m["id"])
                    out.append(m)
            return out

        alt_res, int_res, rag_res, mono_res = await asyncio.gather(
            _run_alternates(),
            _run_interactions(),
            _run_hybrid_rag(),
            _run_monographs(),
        )

        if alt_res is not None:
            alternate_brands_data, dur, target = alt_res
            tool_calls.append(
                {
                    "tool": "find_alternate_brands",
                    "args": {"medicine": target, "sort_by": "price_asc"},
                    "result_count": alternate_brands_data.get("total_found", 0),
                    "duration_ms": dur,
                }
            )

        if int_res is not None:
            interaction_data, dur = int_res
            tool_calls.append(
                {
                    "tool": "check_drug_interactions",
                    "args": {"medicines": entities[:5]},
                    "result_count": len(interaction_data.get("findings", [])),
                    "duration_ms": dur,
                }
            )

        retrieved_chunks, rag_dur = rag_res
        tool_calls.append(
            {
                "tool": "search_clinical_monograph",
                "args": {"query": rewritten},
                "result_count": len(retrieved_chunks),
                "duration_ms": rag_dur,
            }
        )

        monographs = mono_res if isinstance(mono_res, list) else []

        # If no brands were found directly (e.g., Bangla symptom query), fetch exact brands strictly by generic_id!
        if not medicine_cards and retrieved_chunks:
            top_gen_ids = list(dict.fromkeys(int(c["generic_id"]) for c in retrieved_chunks[:3]))

            async def _fallback_by_gid(gid: int) -> list[dict[str, Any]]:
                async with AsyncSessionLocal() as task_db:
                    return await get_brands_by_generic_id(
                        db=task_db, generic_id=gid, sort_by="price_asc", limit=2
                    )

            fallback_cards = await asyncio.gather(
                *[_fallback_by_gid(gid) for gid in top_gen_ids],
                return_exceptions=True,
            )
            for fc in fallback_cards:
                if isinstance(fc, list):
                    for card in fc:
                        if card["id"] not in seen_brand_ids:
                            seen_brand_ids.add(card["id"])
                            medicine_cards.append(card)

            # If user asked for cheaper alternatives on a symptom query, load the comparison table for top generic!
            if plan.get("needs_alternates") and alternate_brands_data is None and medicine_cards:
                t_alt = time.perf_counter()
                top_generic = medicine_cards[0]["generic_name"]
                async with AsyncSessionLocal() as task_db:
                    alternate_brands_data = await find_alternate_brands(
                        db=task_db,
                        medicine_or_generic=top_generic,
                        dosage_form=dosage_form,
                        sort_by="price_asc",
                        limit=10,
                    )
                tool_calls.append(
                    {
                        "tool": "find_alternate_brands",
                        "args": {"medicine": top_generic, "sort_by": "price_asc"},
                        "result_count": alternate_brands_data.get("total_found", 0),
                        "duration_ms": int((time.perf_counter() - t_alt) * 1000),
                    }
                )

        # Build verified MedEx citations
        for card in medicine_cards[:6]:
            url = card.get("medex_url", "")
            if url and url not in seen_citation_urls:
                seen_citation_urls.add(url)
                citations.append(
                    {
                        "title": f"{card['name']} {card['strength']} ({card['generic_name']})".strip(),
                        "generic_name": card["generic_name"],
                        "url": url,
                    }
                )

        followups = _build_followup_suggestions(
            query=state["query"],
            response_language=state.get("response_language", "English"),
            medicine_cards=medicine_cards[:6],
            alternate_brands=alternate_brands_data,
            interaction_report=interaction_data,
        )

        return {
            "tool_calls": tool_calls,
            "medicine_cards": medicine_cards[:6],
            "alternate_brands": alternate_brands_data,
            "interaction_report": interaction_data,
            "retrieved_chunks": retrieved_chunks,
            "monographs": monographs,
            "citations": citations,
            "followups": followups,
        }

    async def prompt_node(state: AgentState) -> dict[str, Any]:
        if state.get("is_greeting"):
            return {}

        resp_lang = state.get("response_language", "English")
        safety_flags = state.get("safety_flags", [])

        context_blocks: list[str] = []

        # Structured Brand & Price Context
        cards = state.get("medicine_cards") or []
        if cards:
            lines = ["### Matched Bangladesh Medicines (MedEx Verified Database)"]
            for c in cards:
                price_parts = []
                if c.get("unit_price_raw"):
                    price_parts.append(f"Unit: {c['unit_price_raw']}")
                if c.get("strip_price_raw"):
                    price_parts.append(f"Strip: {c['strip_price_raw']}")
                if c.get("pack_size_info"):
                    price_parts.append(f"Pack: {c['pack_size_info']}")
                price_str = " | ".join(price_parts) or "Price N/A"
                lines.append(
                    f"- **{c['name']}** {c['strength']} ({c['dosage_form']}) | "
                    f"Generic: **{c['generic_name']}** | Manufacturer: {c['manufacturer_name']} | "
                    f"{price_str} | Alternates: {c.get('alternate_count', 0)}"
                )
            context_blocks.append("\n".join(lines))

        # Alternate Brands Table Context
        alt = state.get("alternate_brands")
        if alt and alt.get("items"):
            lines = [
                f"### Cheapest Alternate Brands for {alt['generic_name']} (Total in DB: {alt['total_found']})"
            ]
            for item in alt["items"][:10]:
                lines.append(
                    f"- {item['name']} {item['strength']} ({item['dosage_form']}) by {item['manufacturer_name']} — "
                    f"Unit: {item['unit_price_raw'] or 'N/A'}, Strip: {item['strip_price_raw'] or 'N/A'}"
                )
            context_blocks.append("\n".join(lines))

        # Drug Interaction Findings
        inter = state.get("interaction_report")
        if inter:
            lines = ["### Drug Interaction Cross-Check (MedEx Monographs)"]
            if inter.get("findings"):
                for f in inter["findings"]:
                    lines.append(
                        f"- **{f['medicine_a']} ({f['generic_a']}) + {f['medicine_b']} ({f['generic_b']})** "
                        f"[{f['severity_hint']}]: {f['interaction_notes']}"
                    )
            else:
                lines.append("No direct pair mention found in MedEx interaction text. Individual notes:")
            for note in inter.get("general_monograph_notes", []):
                lines.append(f"- {note['generic_name']} interactions: {note['interaction']}")
            context_blocks.append("\n".join(lines))

        # Canonical Clinical Monographs
        for m in (state.get("monographs") or [])[:2]:
            sec_lines = [f"### Clinical Monograph: {m['name']} (Class: {m['therapeutic_class']})"]
            for label, key in (
                ("Indications", "indications"),
                ("Dosage & Administration", "dosage_administration"),
                ("Side Effects", "side_effects"),
                ("Drug Interactions", "interaction"),
                ("Contraindications", "contraindications"),
                ("Pregnancy & Lactation", "pregnancy_lactation"),
                ("Precautions & Warnings", "precautions_warnings"),
                ("Overdose Effects", "overdose_effects"),
            ):
                val = (m.get(key) or "").strip()
                if val:
                    sec_lines.append(f"**{label}:** {val[:900]}")
            context_blocks.append("\n".join(sec_lines))

        # Hybrid RAG Chunks
        chunks = state.get("retrieved_chunks") or []
        if chunks:
            lines = ["### Retrieved Clinical Knowledge Chunks"]
            for idx, ch in enumerate(chunks[:5], start=1):
                lines.append(f"[{idx}] {ch['content'][:800]}")
            context_blocks.append("\n".join(lines))

        full_context = "\n\n".join(context_blocks) if context_blocks else "No matching records found in the MedEx database."

        safety_instruction = ""
        if safety_flags:
            safety_instruction = (
                "\nCRITICAL EMERGENCY ALERT: The user's message contains potential emergency/red-flag signs "
                f"({', '.join(safety_flags)}). Start IMMEDIATELY with a clear urgent warning advising them "
                "to seek emergency medical care / call emergency services (999 in Bangladesh) right away."
            )

        rag_system_prompt = (
            "You are **MedRec**, a clinical-grade AI medicine information assistant grounded in the verified "
            "MedEx Bangladesh pharmaceutical database (25,481 products across 1,950 generics).\n"
            f"Respond in **{resp_lang}**.\n"
            "STRICT CLINICAL & EDITORIAL RULES (ChatGPT / Claude quality):\n"
            "1. Ground EVERY clinical fact, brand name, generic name, BDT price (৳), dosage, side effect, and interaction "
            "STRICTLY in the provided MedEx Verified Context below. Never invent prices, brands, or dosages.\n"
            "2. Open with a crisp 1–2 sentence **direct answer** addressing the user's question immediately (no filler greetings).\n"
            "3. When presenting prices, strengths, or comparing multiple brands/alternatives, use a clean **Markdown table**.\n"
            "4. Organize clinical details with scannable `###` subheadings and concise bold-led bullet points (e.g., **Common Side Effects**, **Dosage & Administration**, **Precautions**).\n"
            "5. If specific requested details are missing from the MedEx context, state that transparently instead of guessing.\n"
            "6. Never diagnose diseases or prescribe antibiotics — conclude with a brief single-line blockquote reminder to consult a registered doctor or pharmacist.\n"
            "7. Output clean GitHub-Flavored Markdown only (never raw HTML tags)."
            f"{safety_instruction}"
        )

        rag_user_prompt = (
            f"=== VERIFIED MEDEX CONTEXT ===\n{full_context}\n=== END CONTEXT ===\n\n"
            f"User Question: {state['query']}\n"
            f"(Resolved query context: {state.get('rewritten_query', state['query'])})\n\n"
            "Provide a clear, accurate, well-structured answer grounded strictly in the verified context above."
        )

        general_system_prompt = (
            "You are a helpful medical education AI providing a supplementary general-knowledge perspective "
            "alongside MedRec's verified MedEx database answer.\n"
            f"Respond in **{resp_lang}**.\n"
            "Keep it concise, educational, and well-structured in clean Markdown (no raw HTML). "
            "Include practical patient counseling tips (e.g., when to take with/without food, red flags to watch for, "
            "lifestyle considerations) without diagnosing or prescribing. Always recommend consulting a doctor."
            f"{safety_instruction}"
        )

        return {
            "rag_system_prompt": rag_system_prompt,
            "rag_user_prompt": rag_user_prompt,
            "general_system_prompt": general_system_prompt,
        }

    graph = StateGraph(AgentState)
    graph.add_node("plan", plan_node)
    graph.add_node("tools", tools_node)
    graph.add_node("prompt", prompt_node)

    graph.add_edge(START, "plan")
    graph.add_edge("plan", "tools")
    graph.add_edge("tools", "prompt")
    graph.add_edge("prompt", END)
    return graph.compile()


def format_sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False, default=str)}\n\n"


async def run_streaming_medical_agent(
    db: AsyncSession,
    query: str,
    history: list[dict[str, str]],
    requested_model: str = "auto",
    dual_response: bool = True,
    language_pref: str = "auto",
    user_id: str | None = None,
    session_id: str | None = None,
) -> AsyncIterator[tuple[str, dict[str, Any]]]:
    """Orchestrate LangGraph retrieval -> immediate Generative UI cards -> parallel SSE streaming.

    Instrumented with Langfuse v5 OpenTelemetry spans (agent, guardrail, retriever, generation).
    """
    t_start = time.perf_counter()
    candidates = await resolve_candidate_models(db, requested_model)
    if not candidates:
        yield "error", {"message": "No active LLM providers with configured API keys."}
        return

    tags = ["medrec-v2", "dual-response" if dual_response else "kb-only", f"lang:{language_pref}"]
    with (
        start_observation(
            name="medrec_medical_agent",
            as_type="agent",
            input={"query": query, "requested_model": requested_model, "dual_response": dual_response},
        ) as root_obs,
        propagate_trace_context(
            user_id=user_id,
            session_id=session_id,
            tags=tags,
            metadata={"requested_model": requested_model, "dual_response": dual_response},
        ),
    ):
        trace_id: str | None = getattr(root_obs, "trace_id", None) if root_obs is not None else None

        yield "status", {"stage": "planning", "message": "Understanding your medical query..."}

        compiled = build_medrec_retrieval_graph(db, candidates)
        with start_observation(
            name="medex_hybrid_retrieval",
            as_type="retriever",
            input={"query": query, "history_turns": len(history)},
        ) as ret_obs:
            state: AgentState = await compiled.ainvoke(
                {
                    "query": query,
                    "history": history,
                    "language_pref": language_pref,
                }
            )
            if ret_obs is not None:
                ret_obs.update(
                    output={
                        "rewritten_query": state.get("rewritten_query", query),
                        "is_greeting": state.get("is_greeting", False),
                        "medicine_cards_count": len(state.get("medicine_cards") or []),
                        "citations_count": len(state.get("citations") or []),
                        "tool_calls": state.get("tool_calls") or [],
                    }
                )

        safety_flags = state.get("safety_flags") or []
        if safety_flags:
            with start_observation(
                name="clinical_safety_guardrail",
                as_type="guardrail",
                input={"query": query},
                output={"triggered": True, "flags": safety_flags},
                level="WARNING",
            ):
                pass

        # Handle pure greetings cleanly without touching LLM quota or hijacking drug names
        if state.get("is_greeting"):
            resp_lang = state.get("response_language", "English")
            if "Bangla" in resp_lang:
                greeting = (
                    "হ্যালো! আমি **MedRec** — আপনার এআই মেডিসিন ইনফরমেশন অ্যাসিস্ট্যান্ট।\n\n"
                    "আপনি আমাকে বাংলাদেশের **২৫,৪৮১+ ওষুধের** যেকোনো তথ্য জিজ্ঞাসা করতে পারেন:\n"
                    "- ব্র্যান্ড ও জেনেরিক নাম, দাম (`৳`), এবং কম দামের বিকল্প\n"
                    "- ডোজ, পার্শ্বপ্রতিক্রিয়া, ও গর্ভাবস্থায় সতর্কতা\n"
                    "- একাধিক ওষুধের ড্রাগ ইন্টারঅ্যাকশন চেক\n"
                    "- ওষুধের স্ট্রিপ বা প্রেসক্রিপশনের ছবি আপলোড করে স্ক্যান করা\n\n"
                    "> ⚠️ *সতর্কতা: যেকোনো ওষুধ সেবনের আগে রেজিস্টার্ড চিকিৎসক বা ফার্মাসিস্টের পরামর্শ নিন।*"
                )
            else:
                greeting = (
                    "Hello! I'm **MedRec**, your AI medicine information assistant backed by **25,481+ verified Bangladesh MedEx medicines**.\n\n"
                    "You can ask me about:\n"
                    "- **Brand & Generic details**, BDT (`৳`) prices, and **cheaper Bangladesh alternatives**\n"
                    "- **Indications, dosage, side effects**, and pregnancy/lactation safety\n"
                    "- **Drug interaction checks** between multiple medicines\n"
                    "- **Medicine strip / prescription photo scanning** or **Bangla/English voice input**\n\n"
                    "> ⚠️ *Disclaimer: Always consult a licensed doctor or pharmacist before taking any medication.*"
                )
            if root_obs is not None:
                root_obs.update(output={"content": greeting, "provider": "System"})
            yield "rag_delta", {"delta": greeting}
            yield "complete", {
                "content": greeting,
                "general_content": None,
                "dual_response": False,
                "model_name": "MedRec Greeting",
                "provider_name": "System",
                "tool_calls": [],
                "medicine_cards": [],
                "citations": [],
                "safety_flags": safety_flags,
                "latency_ms": int((time.perf_counter() - t_start) * 1000),
                "trace_id": trace_id,
            }
            return

        tool_calls = state.get("tool_calls") or []
        medicine_cards = state.get("medicine_cards") or []
        alternate_brands = state.get("alternate_brands")
        interaction_report = state.get("interaction_report")
        citations = state.get("citations") or []
        followups = state.get("followups") or []

        # Immediately emit tool traces + Generative UI Medicine Cards BEFORE LLM finishes!
        yield "retrieval", {
            "tool_calls": tool_calls,
            "medicine_cards": medicine_cards,
            "alternate_brands": alternate_brands,
            "interaction_report": interaction_report,
            "citations": citations,
            "safety_flags": safety_flags,
            "followups": followups,
        }

        yield "status", {"stage": "generating", "message": "Synthesizing verified clinical response..."}

        # Build multi-turn message list for LLM memory
        recent_turns = history[-6:]
        rag_messages = [*recent_turns, {"role": "user", "content": state["rag_user_prompt"]}]
        general_messages = [*recent_turns, {"role": "user", "content": query}]

        rag_chunks: list[str] = []
        general_chunks: list[str] = []
        used_selection: LLMSelection | None = None
        general_selection: LLMSelection | None = None
        rag_ttft: datetime | None = None
        gen_ttft: datetime | None = None

        if not dual_response:
            with start_observation(
                name="medrec_rag_generation",
                as_type="generation",
                model=candidates[0].model,
                input={"system": state["rag_system_prompt"][:800], "query": query},
                model_parameters={"temperature": 0.25},
            ) as rag_gen_obs:
                try:
                    async for delta, sel in stream_with_fallback(
                        candidates=candidates,
                        system_prompt=state["rag_system_prompt"],
                        messages=rag_messages,
                        temperature=0.25,
                    ):
                        if rag_ttft is None:
                            rag_ttft = datetime.now(UTC)
                        used_selection = sel
                        rag_chunks.append(delta)
                        yield "rag_delta", {"delta": delta}
                    if rag_gen_obs is not None:
                        rag_gen_obs.update(
                            model=used_selection.model if used_selection else candidates[0].model,
                            output="".join(rag_chunks),
                            completion_start_time=rag_ttft,
                            metadata={"provider": used_selection.provider if used_selection else ""},
                        )
                except Exception as exc:
                    logger.error("RAG streaming failed: %s", exc)
                    if rag_gen_obs is not None:
                        rag_gen_obs.update(level="ERROR", status_message=str(exc))
                    yield "error", {"message": "AI service temporarily unavailable due to provider limits. Please try again."}
                    return
        else:
            # True parallel streaming of BOTH MedRec Knowledge Base + General AI via asyncio.Queue!
            merged_queue: asyncio.Queue[tuple[str, Any]] = asyncio.Queue()

            async def _pump_rag() -> None:
                nonlocal used_selection, rag_ttft
                with start_observation(
                    name="medrec_rag_generation",
                    as_type="generation",
                    model=candidates[0].model,
                    input={"system": state["rag_system_prompt"][:800], "query": query},
                    model_parameters={"temperature": 0.25},
                ) as rag_gen_obs:
                    try:
                        async for delta, sel in stream_with_fallback(
                            candidates=candidates,
                            system_prompt=state["rag_system_prompt"],
                            messages=rag_messages,
                            temperature=0.25,
                        ):
                            if rag_ttft is None:
                                rag_ttft = datetime.now(UTC)
                            used_selection = sel
                            rag_chunks.append(delta)
                            await merged_queue.put(("rag_delta", {"delta": delta}))
                        if rag_gen_obs is not None:
                            rag_gen_obs.update(
                                model=used_selection.model if used_selection else candidates[0].model,
                                output="".join(rag_chunks),
                                completion_start_time=rag_ttft,
                                metadata={"provider": used_selection.provider if used_selection else ""},
                            )
                    except Exception as exc:
                        if rag_gen_obs is not None:
                            rag_gen_obs.update(level="ERROR", status_message=str(exc))
                        await merged_queue.put(("rag_error", exc))
                    finally:
                        await merged_queue.put(("stream_done", "rag"))

            async def _pump_general() -> None:
                nonlocal general_selection, gen_ttft
                with start_observation(
                    name="medrec_general_generation",
                    as_type="generation",
                    model=candidates[0].model,
                    input={"query": query},
                    model_parameters={"temperature": 0.5},
                ) as gen_obs:
                    try:
                        async for delta, sel in stream_with_fallback(
                            candidates=candidates,
                            system_prompt=state["general_system_prompt"],
                            messages=general_messages,
                            temperature=0.5,
                            max_tokens=1024,
                        ):
                            if gen_ttft is None:
                                gen_ttft = datetime.now(UTC)
                            general_selection = sel
                            general_chunks.append(delta)
                            await merged_queue.put(("general_delta", {"delta": delta}))
                        if gen_obs is not None:
                            gen_obs.update(
                                model=general_selection.model if general_selection else candidates[0].model,
                                output="".join(general_chunks),
                                completion_start_time=gen_ttft,
                                metadata={"provider": general_selection.provider if general_selection else ""},
                            )
                    except Exception as exc:
                        logger.warning("General dual-response stream skipped: %s", exc)
                        if gen_obs is not None:
                            gen_obs.update(level="WARNING", status_message=str(exc))
                    finally:
                        await merged_queue.put(("stream_done", "general"))

            rag_task = asyncio.create_task(_pump_rag())
            gen_task = asyncio.create_task(_pump_general())
            finished = 0
            rag_failed_exc: Exception | None = None

            while finished < 2:
                ev_name, payload = await merged_queue.get()
                if ev_name == "stream_done":
                    finished += 1
                elif ev_name == "rag_error":
                    rag_failed_exc = payload
                else:
                    yield ev_name, payload

            await asyncio.gather(rag_task, gen_task, return_exceptions=True)

            if rag_failed_exc and not rag_chunks:
                yield "error", {"message": "AI service temporarily unavailable due to provider limits. Please try again."}
                return

        rag_text = "".join(rag_chunks).strip()
        general_text = "".join(general_chunks).strip() or None
        latency_ms = int((time.perf_counter() - t_start) * 1000)

        if root_obs is not None:
            root_obs.update(
                output={
                    "rag_answer": rag_text[:1500],
                    "has_general_answer": bool(general_text),
                    "medicine_cards": [c.get("name") for c in medicine_cards],
                    "citations": len(citations),
                },
                metadata={
                    "provider": used_selection.provider if used_selection else "",
                    "model": used_selection.model if used_selection else requested_model,
                    "latency_ms": latency_ms,
                },
            )
            lf = get_langfuse()
            if lf is not None:
                try:
                    lf.flush()
                except Exception:
                    pass

        yield "complete", {
            "content": rag_text,
            "general_content": general_text if dual_response else None,
            "dual_response": bool(dual_response and general_text),
            "model_name": used_selection.model if used_selection else requested_model,
            "provider_name": used_selection.provider if used_selection else "",
            "tool_calls": tool_calls,
            "medicine_cards": list(medicine_cards),
            "alternate_brands": alternate_brands,
            "interaction_report": interaction_report,
            "citations": citations,
            "safety_flags": safety_flags,
            "latency_ms": latency_ms,
            "trace_id": trace_id,
        }
