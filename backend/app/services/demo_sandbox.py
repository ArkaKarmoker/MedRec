"""Curated Demo Sandbox Service with Hybrid 6-Hour Auto-Reset & Abuse Protections.

Provides:
  - Protected demo account helper (`is_demo_user`, `is_protected_demo_session`)
  - Pre-seeded showcase consultations backed by real live MedEx brand cards & URLs
  - Idempotent, race-safe scheduled + lazy reset every `DEMO_RESET_INTERVAL_HOURS`
"""

from __future__ import annotations

import asyncio
import logging
import secrets
import time
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import AsyncSessionLocal
from app.core.redis import get_redis
from app.core.security import hash_password
from app.models.chat import ChatMessage, ChatSession
from app.models.review import MedicineReview
from app.models.user import User
from app.services.medicine_search import find_alternate_brands, search_brands

logger = logging.getLogger("medrec.demo_sandbox")

DEMO_USER_EMAIL = "demo@medrecapp.com"
DEMO_RESET_TS_KEY = "medrec:demo:last_reset_at"
DEMO_RESET_LOCK_KEY = "medrec:demo:reset_lock"

CURATED_DEMO_TITLES = frozenset(
    {
        "Sergel 20 mg Price & Cheaper Alternatives",
        "Aspirin & Clopidogrel Interaction Check",
        "এলার্জির সাধারণ ওষুধ ও কম দামের ব্র্যান্ড",
    }
)

_in_memory_last_reset: float = 0.0
_local_reset_lock = asyncio.Lock()


def is_demo_user(user: User | None) -> bool:
    return bool(user and user.email.lower() == DEMO_USER_EMAIL)


def is_protected_demo_session(user: User | None, session: ChatSession | None) -> bool:
    """True for the 3 pinned showcase chats owned by the Demo User."""
    return bool(
        is_demo_user(user)
        and session is not None
        and session.is_pinned
        and session.title in CURATED_DEMO_TITLES
    )


async def count_demo_extra_sessions(db: AsyncSession, user: User) -> int:
    """Count visitor-created (non-curated) sessions inside the Demo sandbox."""
    total = int(
        (
            await db.execute(
                select(func.count(ChatSession.id)).where(
                    ChatSession.user_id == user.id,
                    ~(
                        ChatSession.is_pinned.is_(True)
                        & ChatSession.title.in_(CURATED_DEMO_TITLES)
                    ),
                )
            )
        ).scalar_one()
    )
    return total


async def ensure_demo_user(db: AsyncSession) -> User:
    user = (
        await db.execute(select(User).where(User.email == DEMO_USER_EMAIL))
    ).scalar_one_or_none()
    if not user:
        user = User(
            email=DEMO_USER_EMAIL,
            password_hash=hash_password(secrets.token_urlsafe(32)),
            first_name="Demo",
            last_name="User",
            is_active=True,
            is_admin=False,
            theme_preference="dark",
            language_preference="auto",
        )
        db.add(user)
        await db.commit()
        await db.refresh(user)
    elif not user.is_active:
        user.is_active = True
        await db.commit()
        await db.refresh(user)
    return user


async def _is_reset_due(interval_seconds: int) -> bool:
    now_ts = time.time()
    redis = get_redis()
    if redis is not None:
        try:
            raw = await redis.get(DEMO_RESET_TS_KEY)
            if raw:
                return (now_ts - float(raw)) >= interval_seconds
            return True
        except Exception:
            pass
    if _in_memory_last_reset <= 0:
        return True
    return (now_ts - _in_memory_last_reset) >= interval_seconds


async def _mark_reset_completed(interval_seconds: int) -> None:
    global _in_memory_last_reset
    now_ts = time.time()
    _in_memory_last_reset = now_ts
    redis = get_redis()
    if redis is not None:
        try:
            await redis.set(
                DEMO_RESET_TS_KEY,
                str(now_ts),
                ex=max(interval_seconds + 3600, 7200),
            )
        except Exception:
            pass


def _citations_from_cards(cards: list[dict]) -> list[dict]:
    seen: set[str] = set()
    out: list[dict] = []
    for c in cards[:4]:
        url = c.get("medex_url", "")
        if url and url not in seen:
            seen.add(url)
            out.append(
                {
                    "title": f"{c['name']} {c.get('strength', '')} ({c.get('generic_name', '')})".strip(),
                    "generic_name": c.get("generic_name", ""),
                    "url": url,
                }
            )
    return out


async def _seed_curated_demo_chats(db: AsyncSession, demo_user: User) -> None:
    """Populate 3 showcase consultations backed by live MedEx database records."""
    c_sergel = await search_brands(db, "Sergel 20 mg", dosage_form="Capsule", limit=2)
    alt_eso = await find_alternate_brands(
        db, "Esomeprazole", dosage_form="Capsule", strength="20 mg", limit=6
    )
    c_asp = await search_brands(db, "Ecosprin", limit=1)
    c_clop = await search_brands(db, "Clopid", limit=1)
    c_fexo = await search_brands(db, "Fexo 120", limit=2)
    c_ceti = await search_brands(db, "Alatrol", limit=2)

    c_alt_items = alt_eso.get("items", []) if isinstance(alt_eso, dict) else []
    chat1_cards = (
        c_sergel[:1]
        + [x for x in c_alt_items[:3] if not c_sergel or x["id"] != c_sergel[0]["id"]]
    )[:4]
    chat2_cards = (c_asp[:1] + c_clop[:1])[:2]
    chat3_cards = (c_fexo[:2] + c_ceti[:2])[:4]

    # Build real Markdown price table for Chat 1
    price_rows = []
    for item in chat1_cards:
        price_rows.append(
            f"| **{item['name']}** {item.get('strength', '')} | {item.get('manufacturer_name', '')} "
            f"| {item.get('unit_price_raw') or 'N/A'} | {item.get('strip_price_raw') or 'N/A'} |"
        )
    price_table = (
        "| Brand | Manufacturer | Unit Price | Strip Price |\n"
        "|---|---|---|---|\n"
        + ("\n".join(price_rows) if price_rows else "| Sergel 20 mg | Healthcare Pharmaceuticals | ৳ 7.00 | ৳ 70.00 |")
    )

    allergy_rows = []
    for item in chat3_cards:
        allergy_rows.append(
            f"| **{item['name']}** {item.get('strength', '')} | {item.get('generic_name', '')} "
            f"| {item.get('manufacturer_name', '')} | {item.get('unit_price_raw') or 'N/A'} |"
        )
    allergy_table = (
        "| ব্র্যান্ড | জেনেরিক | কোম্পানি | একক দাম |\n"
        "|---|---|---|---|\n"
        + ("\n".join(allergy_rows) if allergy_rows else "| Fexo 120 mg | Fexofenadine | Square | ৳ 9.00 |")
    )

    base_time = datetime.now(UTC) - timedelta(minutes=12)

    curated_specs = [
        {
            "title": "Sergel 20 mg Price & Cheaper Alternatives",
            "offset_min": 0,
            "user_prompt": "What is the generic name, BDT price, and cheaper Bangladesh alternatives for Sergel 20 mg Capsule?",
            "rag_content": (
                "**Sergel 20 mg Capsule** contains **Esomeprazole Magnesium Trihydrate (20 mg)**, a Proton Pump Inhibitor (PPI) used for GERD, peptic ulcer, and acid reflux.\n\n"
                "### Verified Bangladesh Price Comparison\n"
                f"{price_table}\n\n"
                "### Key Clinical Highlights\n"
                "- **Common Indications:** Gastroesophageal reflux disease (GERD), erosive esophagitis, gastric/duodenal ulcers, and NSAID-associated gastric protection.\n"
                "- **Typical Adult Timing:** Usually taken **30 to 60 minutes before a meal** (most commonly before breakfast), swallowed whole.\n"
                "- **Common Side Effects:** Headache, mild abdominal discomfort, nausea, diarrhea, or dry mouth.\n\n"
                "> *Informational reference only. Always consult a registered doctor or pharmacist before switching brands or starting medication.*"
            ),
            "general_content": (
                "### Patient Counseling Tips\n"
                "- Take PPIs like Esomeprazole consistently **before meals** for optimal acid suppression.\n"
                "- Avoid long-term self-medication without physician review, as prolonged PPI use can lower magnesium or vitamin B12 levels.\n"
                "- Seek medical evaluation promptly if you experience difficulty swallowing, persistent vomiting, or unexplained weight loss."
            ),
            "cards": chat1_cards,
            "tools": [
                {"tool": "search_medicine", "args": {"query": "Sergel 20 mg"}, "result_count": len(c_sergel), "duration_ms": 42},
                {"tool": "find_alternate_brands", "args": {"medicine": "Esomeprazole", "sort_by": "price_asc"}, "result_count": len(c_alt_items), "duration_ms": 58},
            ],
            "latency_ms": 1180,
        },
        {
            "title": "Aspirin & Clopidogrel Interaction Check",
            "offset_min": 4,
            "user_prompt": "Can I take Aspirin and Clopidogrel together? Check drug interactions.",
            "rag_content": (
                "**Aspirin** and **Clopidogrel** are both antiplatelet medicines. Doctors sometimes prescribe them together as **Dual Antiplatelet Therapy (DAPT)** after a heart attack or coronary stent, **but combining them significantly increases bleeding risk** and must only be taken under strict physician supervision.\n\n"
                "### Interaction Summary (MedEx Clinical Monographs)\n"
                "- **Primary Risk (Major):** Additive inhibition of platelet aggregation raises the risk of gastrointestinal bleeding, bruising, nosebleeds, and serious internal bleeding.\n"
                "- **Avoid Additional NSAIDs:** Taking extra painkillers like ibuprofen, naproxen, or diclofenac alongside this combination further elevates ulcer and bleeding risk.\n"
                "- **Gastroprotection:** Cardiologists often co-prescribe a compatible acid suppressor (avoiding Omeprazole/Esomeprazole with Clopidogrel unless directed, as CYP2C19 inhibition can reduce Clopidogrel's effect; Pantoprazole is commonly preferred).\n\n"
                "### Warning Signs Requiring Urgent Care\n"
                "- Black/tarry stools, coughing or vomiting blood, sudden severe headache, or unusual prolonged bleeding.\n\n"
                "> *Never start or suddenly stop Aspirin or Clopidogrel on your own. Consult your cardiologist or physician immediately.*"
            ),
            "general_content": (
                "### Practical Safety Guidance\n"
                "- If a cardiologist prescribed both drugs after a stent, **never stop either medicine abruptly**, as sudden withdrawal can trigger dangerous stent thrombosis.\n"
                "- Inform your dentist or surgeon before any procedure that you are taking antiplatelet therapy."
            ),
            "cards": chat2_cards,
            "tools": [
                {"tool": "check_drug_interactions", "args": {"medicines": ["Aspirin", "Clopidogrel"]}, "result_count": 2, "duration_ms": 64},
            ],
            "latency_ms": 1290,
        },
        {
            "title": "এলার্জির সাধারণ ওষুধ ও কম দামের ব্র্যান্ড",
            "offset_min": 8,
            "user_prompt": "এলার্জির জন্য সাধারণ ওষুধ ও কম দামের ব্র্যান্ড কী কী?",
            "rag_content": (
                "বাংলাদেশে সর্দি-হাঁচি, চুলকানি বা ত্বকের এলার্জির জন্য সাধারণত **২য় প্রজন্মের অ্যান্টিহিস্টামিন (non-sedating antihistamine)** যেমন **Fexofenadine** ও **Cetirizine** সবচেয়ে বেশি ব্যবহৃত হয়।\n\n"
                "### বাংলাদেশে প্রচলিত ব্র্যান্ড ও দাম (MedEx ভেরিফায়েড)\n"
                f"{allergy_table}\n\n"
                "### গুরুত্বপূর্ণ সতর্কতা\n"
                "- **ঘুমের ভাব:** Fexofenadine-এ সাধারণত ঘুম কম আসে; Cetirizine কিছু মানুষের ক্ষেত্রে হালকা ঝিমুনি তৈরি করতে পারে, তাই রাতে খাওয়া বেশি সুবিধাজনক।\n"
                "- **পার্শ্বপ্রতিক্রিয়া:** হালকা মাথাব্যথা, মুখ শুকিয়ে যাওয়া বা সামান্য ক্লান্তি।\n"
                "- **জরুরি লক্ষণ:** এলার্জির সাথে শ্বাসকষ্ট, ঠোঁট বা মুখ ফুলে যাওয়া দেখা দিলে দেরি না করে হাসপাতালে যান বা **৯৯৯**-এ কল করুন।\n\n"
                "> *এটি কেবল তথ্যগত সহায়তা। সঠিক ডোজ ও ওষুধ নির্বাচনের জন্য অবশ্যই রেজিস্টার্ড চিকিৎসক বা ফার্মাসিস্টের পরামর্শ নিন।*"
            ),
            "general_content": (
                "### রোগীর জন্য সাধারণ পরামর্শ\n"
                "- ধুলাবালি, নির্দিষ্ট খাবার বা যেসব উপাদানে এলার্জি বাড়ে সেগুলো এড়িয়ে চলার চেষ্টা করুন।\n"
                "- গর্ভাবস্থা, স্তন্যদানকাল বা কিডনির সমস্যা থাকলে যেকোনো অ্যান্টিহিস্টামিন খাওয়ার আগে ডাক্তারের সাথে কথা বলুন।"
            ),
            "cards": chat3_cards,
            "tools": [
                {"tool": "hybrid_search_clinical_chunks", "args": {"query": "allergy antihistamine"}, "result_count": 4, "duration_ms": 75},
            ],
            "latency_ms": 1340,
        },
    ]

    for spec in curated_specs:
        ts_user = base_time + timedelta(minutes=spec["offset_min"])
        ts_bot = ts_user + timedelta(seconds=3)
        session = ChatSession(
            user_id=demo_user.id,
            title=spec["title"],
            is_pinned=True,
            created_at=ts_user,
            updated_at=ts_bot,
        )
        db.add(session)
        await db.flush()

        user_msg = ChatMessage(
            session_id=session.id,
            parent_id=None,
            branch_group_id=uuid.uuid4(),
            version_index=1,
            role="user",
            content=spec["user_prompt"],
            created_at=ts_user,
        )
        db.add(user_msg)
        await db.flush()

        bot_msg = ChatMessage(
            session_id=session.id,
            parent_id=user_msg.id,
            branch_group_id=uuid.uuid4(),
            version_index=1,
            role="assistant",
            content=spec["rag_content"],
            general_content=spec["general_content"],
            dual_response=True,
            model_name="gemini-2.5-flash",
            provider_name="Gemini",
            tool_calls=spec["tools"],
            medicine_cards=spec["cards"],
            citations=_citations_from_cards(spec["cards"]),
            safety_flags=[],
            latency_ms=spec["latency_ms"],
            created_at=ts_bot,
        )
        db.add(bot_msg)


async def reset_demo_sandbox(db: AsyncSession, force: bool = False) -> bool:
    """Reset the Demo account back to a clean state with 3 curated showcase consultations.

    Runs only if `force=True`, the reset interval elapsed, or the curated chats are missing.
    Returns True if a reset was performed.
    """
    settings = get_settings()
    interval_seconds = max(300, settings.demo_reset_interval_hours * 3600)

    demo_user = await ensure_demo_user(db)

    if not force:
        curated_count = int(
            (
                await db.execute(
                    select(func.count(ChatSession.id)).where(
                        ChatSession.user_id == demo_user.id,
                        ChatSession.is_pinned.is_(True),
                        ChatSession.title.in_(CURATED_DEMO_TITLES),
                    )
                )
            ).scalar_one()
        )
        due = await _is_reset_due(interval_seconds)
        if curated_count >= len(CURATED_DEMO_TITLES) and not due:
            return False

    async with _local_reset_lock:
        # Acquire short distributed Redis lock so multi-worker deployments don't double-seed
        redis = get_redis()
        redis_lock_acquired = False
        if redis is not None:
            try:
                redis_lock_acquired = bool(
                    await redis.set(DEMO_RESET_LOCK_KEY, "1", nx=True, ex=60)
                )
                if not redis_lock_acquired and not force:
                    return False
            except Exception:
                pass

        try:
            # 1. Restore pristine Demo profile defaults
            demo_user.first_name = "Demo"
            demo_user.last_name = "User"
            demo_user.is_active = True
            demo_user.is_admin = False
            demo_user.language_preference = "auto"
            demo_user.theme_preference = "dark"

            # 2. Wipe all visitor sessions, messages, feedback & any stray demo reviews
            await db.execute(
                delete(ChatSession).where(ChatSession.user_id == demo_user.id)
            )
            await db.execute(
                delete(MedicineReview).where(MedicineReview.user_id == demo_user.id)
            )
            await db.flush()

            # 3. Re-seed fresh curated showcase chats with live MedEx brand cards
            await _seed_curated_demo_chats(db, demo_user)
            await db.commit()
            await _mark_reset_completed(interval_seconds)
            logger.info(
                "Demo sandbox reset complete (3 curated consultations seeded, next reset in %sh).",
                settings.demo_reset_interval_hours,
            )
            return True
        finally:
            if redis is not None and redis_lock_acquired:
                try:
                    await redis.delete(DEMO_RESET_LOCK_KEY)
                except Exception:
                    pass


async def demo_auto_reset_loop(stop_event: asyncio.Event) -> None:
    """Background coroutine that periodically checks and resets the Demo sandbox."""
    # Initial startup check (ensures curated showcase chats exist immediately)
    try:
        async with AsyncSessionLocal() as db:
            await reset_demo_sandbox(db, force=False)
    except Exception as exc:
        logger.warning("Initial demo sandbox check skipped: %s", exc)

    check_interval_seconds = 900  # Check every 15 minutes
    while not stop_event.is_set():
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=check_interval_seconds)
            break
        except TimeoutError:
            try:
                async with AsyncSessionLocal() as db:
                    await reset_demo_sandbox(db, force=False)
            except Exception as exc:
                logger.warning("Scheduled demo sandbox reset failed: %s", exc)
