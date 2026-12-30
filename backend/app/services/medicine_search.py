from __future__ import annotations

import hashlib
import logging
import math
import re
import uuid
from typing import Any

from sqlalchemy import asc, case, desc, func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.redis import cache_get_json, cache_set_json
from app.models.medicine import Brand, ClinicalChunk, Generic, Manufacturer
from app.models.review import MedicineReview
from app.models.user import User
from app.services.embeddings import embed_query

logger = logging.getLogger(__name__)

# Common Bangla / Banglish medical query mappings to strengthen lexical recall alongside multilingual embeddings
BANGLA_MEDICAL_HINTS: dict[str, str] = {
    "গ্যাস্ট্রিক": "gastric acidity omeprazole esomeprazole pantoprazole GERD peptic ulcer",
    "গ্যাস": "gastric acidity flatulence GERD antacid esomeprazole",
    "জ্বর": "fever pyrexia paracetamol acetaminophen antipyretic",
    "মাথাব্যথা": "headache migraine paracetamol analgesic",
    "ব্যথা": "pain analgesic paracetamol NSAID naproxen",
    "সর্দি": "common cold rhinitis antihistamine fexofenadine cetirizine",
    "কাশি": "cough antitussive expectorant dextromethorphan ambroxol",
    "ডায়রিয়া": "diarrhea ORS metronidazole azithromycin zinc",
    "পায়খানা": "diarrhea constipation gastrointestinal",
    "বমি": "vomiting nausea antiemetic ondansetron domperidone",
    "এলার্জি": "allergy antihistamine cetirizine fexofenadine rupatadine",
    "অ্যালার্জি": "allergy antihistamine cetirizine fexofenadine rupatadine",
    "প্রেসার": "hypertension blood pressure amlodipine losartan atenolol",
    "ডায়াবেটিস": "diabetes mellitus metformin glimepiride insulin",
    "ঘুম": "insomnia sleep sedative melatonin clonazepam",
    "ভিটামিন": "vitamin deficiency supplement calcium zinc",
    "গর্ভাবস্থা": "pregnancy lactation pregnant",
    "পার্শ্বপ্রতিক্রিয়া": "side effects adverse reactions",
    "ডোজ": "dosage administration dose",
    "gastric": "gastric acidity GERD peptic ulcer omeprazole esomeprazole",
    "jor": "fever pyrexia paracetamol",
    "matha betha": "headache migraine analgesic",
    "kashi": "cough antitussive expectorant",
    "sordi": "cold rhinitis antihistamine",
    "bomi": "vomiting nausea antiemetic",
}

STRENGTH_RE = re.compile(r"\b(\d+(?:\.\d+)?)\s*(mg|mcg|g|gm|ml|iu|%)\b", re.IGNORECASE)


def expand_query_hints(query: str) -> str:
    lowered = query.lower()
    extras: list[str] = []
    for key, expansion in BANGLA_MEDICAL_HINTS.items():
        if key in lowered or key in query:
            extras.append(expansion)
    if extras:
        return f"{query} {' '.join(extras)}"
    return query


def build_fts_or_query(query: str) -> str:
    """Build an OR-friendly websearch_to_tsquery string when Bangla/Banglish symptom hints match."""
    lowered = query.lower()
    matched_terms: list[str] = []
    for key, expansion in BANGLA_MEDICAL_HINTS.items():
        if key in lowered or key in query:
            matched_terms.extend(expansion.split())
    if matched_terms:
        dedup = list(dict.fromkeys(t for t in matched_terms if len(t) >= 3))[:10]
        return " OR ".join(dedup)
    return query


def _brand_row_to_card(
    row: Any,
    alternate_count: int = 0,
    average_rating: float | None = None,
    review_count: int = 0,
) -> dict[str, Any]:
    brand: Brand = row[0]
    generic_name: str = row[1]
    therapeutic_class: str = row[2] or ""
    manufacturer_name: str = row[3]
    return {
        "id": brand.id,
        "name": brand.name,
        "strength": brand.strength,
        "dosage_form": brand.dosage_form,
        "medicine_type": brand.medicine_type,
        "generic_id": brand.generic_id,
        "generic_name": generic_name,
        "therapeutic_class": therapeutic_class,
        "manufacturer_name": manufacturer_name,
        "unit_price_bdt": float(brand.unit_price_bdt) if brand.unit_price_bdt is not None else None,
        "unit_price_raw": brand.unit_price_raw,
        "strip_price_bdt": float(brand.strip_price_bdt) if brand.strip_price_bdt is not None else None,
        "strip_price_raw": brand.strip_price_raw,
        "pack_size_info": brand.pack_size_info,
        "pack_image_url": brand.pack_image_url,
        "medex_url": brand.medex_url,
        "alternate_count": alternate_count,
        "average_rating": round(float(average_rating), 1) if average_rating is not None else None,
        "review_count": int(review_count or 0),
    }


async def _get_brand_rating_stats(
    db: AsyncSession, brand_ids: list[int]
) -> dict[int, tuple[float | None, int]]:
    if not brand_ids:
        return {}
    rows = (
        await db.execute(
            select(
                MedicineReview.brand_id,
                func.avg(MedicineReview.rating),
                func.count(MedicineReview.id),
            )
            .where(MedicineReview.brand_id.in_(set(brand_ids)))
            .group_by(MedicineReview.brand_id)
        )
    ).all()
    return {
        int(bid): (round(float(avg_r), 1) if avg_r is not None else None, int(cnt or 0))
        for bid, avg_r, cnt in rows
    }


async def _get_generic_brand_counts(db: AsyncSession, generic_ids: list[int]) -> dict[int, int]:
    if not generic_ids:
        return {}
    rows = (
        await db.execute(
            select(Brand.generic_id, func.count(Brand.id))
            .where(Brand.generic_id.in_(set(generic_ids)))
            .group_by(Brand.generic_id)
        )
    ).all()
    return {gid: int(cnt) for gid, cnt in rows}


async def get_brands_by_generic_id(
    db: AsyncSession,
    generic_id: int,
    sort_by: str = "price_asc",
    limit: int = 2,
) -> list[dict[str, Any]]:
    """Fetch verified brands strictly belonging to an exact generic_id (zero fuzzy cross-drug pollution)."""
    stmt = (
        select(Brand, Generic.name, Generic.therapeutic_class, Manufacturer.name)
        .join(Generic, Brand.generic_id == Generic.id)
        .join(Manufacturer, Brand.manufacturer_id == Manufacturer.id)
        .where(Brand.generic_id == generic_id)
    )
    if sort_by == "price_desc":
        stmt = stmt.order_by(desc(Brand.unit_price_bdt).nulls_last(), asc(Brand.name))
    else:
        # Prefer standard oral solid forms (Tablet/Capsule) with valid prices first when sorting cheapest
        oral_priority = case(
            (Brand.dosage_form.ilike("%capsule%"), 0),
            (Brand.dosage_form.ilike("%tablet%"), 0),
            else_=1,
        )
        stmt = stmt.order_by(oral_priority, asc(Brand.unit_price_bdt).nulls_last(), asc(Brand.name))

    rows = (await db.execute(stmt.limit(limit))).all()
    if not rows:
        return []
    counts = await _get_generic_brand_counts(db, [generic_id])
    ratings = await _get_brand_rating_stats(db, [r[0].id for r in rows])
    alt_cnt = max(0, counts.get(generic_id, 1) - 1)
    return [
        _brand_row_to_card(
            r,
            alternate_count=alt_cnt,
            average_rating=ratings.get(r[0].id, (None, 0))[0],
            review_count=ratings.get(r[0].id, (None, 0))[1],
        )
        for r in rows
    ]


async def search_brands(
    db: AsyncSession,
    query: str,
    dosage_form: str | None = None,
    manufacturer: str | None = None,
    sort_by: str = "relevance",
    limit: int = 8,
) -> list[dict[str, Any]]:
    """Hybrid brand + generic + manufacturer search using exact match, pg_trgm fuzzy, and brand FTS."""
    clean_q = " ".join(query.split()).strip()
    if not clean_q:
        return []

    cache_key = (
        "med:search:v2:"
        + hashlib.sha256(
            f"{clean_q.lower()}|{dosage_form}|{manufacturer}|{sort_by}|{limit}".encode()
        ).hexdigest()[:24]
    )
    cached = await cache_get_json(cache_key)
    if isinstance(cached, list):
        return cached

    # Extract optional strength hint (e.g. "Sergel 20 mg" -> name_part="Sergel", strength_part="20 mg")
    strength_match = STRENGTH_RE.search(clean_q)
    name_token = STRENGTH_RE.sub("", clean_q).strip() or clean_q
    strength_hint = f"{strength_match.group(1)} {strength_match.group(2)}" if strength_match else None

    brand_sim = func.similarity(Brand.name, name_token)
    gen_sim = func.similarity(Generic.name, name_token)
    exact_brand = func.lower(Brand.name) == name_token.lower()
    prefix_brand = Brand.name.ilike(f"{name_token}%")
    exact_generic = func.lower(Generic.name) == name_token.lower()
    prefix_generic = Generic.name.ilike(f"{name_token}%")
    fts_match = Brand.search_vector.op("@@")(func.plainto_tsquery("english", clean_q))

    score_expr = (
        func.coalesce(brand_sim, 0.0) * 3.0
        + func.coalesce(gen_sim, 0.0) * 2.2
        + case((exact_brand, 5.0), else_=0.0)
        + case((prefix_brand, 2.0), else_=0.0)
        + case((exact_generic, 4.0), else_=0.0)
        + case((prefix_generic, 1.5), else_=0.0)
    )

    stmt = (
        select(Brand, Generic.name, Generic.therapeutic_class, Manufacturer.name)
        .join(Generic, Brand.generic_id == Generic.id)
        .join(Manufacturer, Brand.manufacturer_id == Manufacturer.id)
        .where(
            or_(
                exact_brand,
                prefix_brand,
                exact_generic,
                prefix_generic,
                Brand.name.ilike(f"%{name_token}%"),
                Generic.name.ilike(f"%{name_token}%"),
                brand_sim > 0.36,
                gen_sim > 0.38,
                fts_match,
            )
        )
    )

    if strength_hint:
        stmt = stmt.where(
            or_(
                Brand.strength.ilike(f"%{strength_match.group(1)}%"),
                exact_brand,
                exact_generic,
            )
        )
    if dosage_form:
        stmt = stmt.where(Brand.dosage_form.ilike(f"%{dosage_form.strip()}%"))
    if manufacturer:
        stmt = stmt.where(Manufacturer.name.ilike(f"%{manufacturer.strip()}%"))

    if sort_by == "price_asc":
        stmt = stmt.order_by(asc(Brand.unit_price_bdt).nulls_last(), desc(score_expr))
    elif sort_by == "price_desc":
        stmt = stmt.order_by(desc(Brand.unit_price_bdt).nulls_last(), desc(score_expr))
    else:
        stmt = stmt.order_by(desc(score_expr), asc(Brand.unit_price_bdt).nulls_last())

    rows = (await db.execute(stmt.limit(limit))).all()
    # If exact or prefix matches exist, prune weak fuzzy tail matches (e.g. "Sera" when searching "Sergel")
    token_low = name_token.lower()
    strong_rows = [
        r
        for r in rows
        if r[0].name.lower().startswith(token_low)
        or r[1].lower().startswith(token_low)
        or token_low in r[0].name.lower()
        or token_low in r[1].lower()
    ]
    if strong_rows:
        rows = strong_rows

    counts = await _get_generic_brand_counts(db, [r[0].generic_id for r in rows])
    ratings = await _get_brand_rating_stats(db, [r[0].id for r in rows])
    cards = [
        _brand_row_to_card(
            r,
            alternate_count=max(0, counts.get(r[0].generic_id, 1) - 1),
            average_rating=ratings.get(r[0].id, (None, 0))[0],
            review_count=ratings.get(r[0].id, (None, 0))[1],
        )
        for r in rows
    ]

    await cache_set_json(cache_key, cards, ttl_seconds=120)
    return cards


async def find_alternate_brands(
    db: AsyncSession,
    medicine_or_generic: str,
    dosage_form: str | None = None,
    strength: str | None = None,
    sort_by: str = "price_asc",
    limit: int = 12,
) -> dict[str, Any]:
    """Find all Bangladesh alternative brands sharing the same generic, sorted by price."""
    clean = " ".join(medicine_or_generic.split()).strip()
    if not clean:
        return {"generic_name": "", "total_found": 0, "items": []}

    # First try resolving directly to a generic
    gen_row = (
        await db.execute(
            select(Generic)
            .where(
                or_(
                    func.lower(Generic.name) == clean.lower(),
                    Generic.name.ilike(f"{clean}%"),
                    func.similarity(Generic.name, clean) > 0.45,
                )
            )
            .order_by(desc(func.similarity(Generic.name, clean)))
            .limit(1)
        )
    ).scalar_one_or_none()

    inferred_form = dosage_form
    inferred_strength = strength

    # Otherwise resolve via a brand name (e.g. "Sergel 20 mg" -> generic Esomeprazole)
    if gen_row is None:
        matched_brands = await search_brands(db, clean, limit=1)
        if not matched_brands:
            return {"generic_name": clean, "total_found": 0, "items": []}
        top = matched_brands[0]
        gen_row = (
            await db.execute(select(Generic).where(Generic.id == top["generic_id"]))
        ).scalar_one()
        if not inferred_strength and STRENGTH_RE.search(clean):
            inferred_strength = top["strength"]
        if not inferred_form and top["dosage_form"] and any(
            w in clean.lower() for w in ("tablet", "capsule", "syrup", "injection", "cream", "drop")
        ):
            inferred_form = top["dosage_form"]

    base_stmt = (
        select(Brand, Generic.name, Generic.therapeutic_class, Manufacturer.name)
        .join(Generic, Brand.generic_id == Generic.id)
        .join(Manufacturer, Brand.manufacturer_id == Manufacturer.id)
        .where(Brand.generic_id == gen_row.id)
    )
    if inferred_form:
        base_stmt = base_stmt.where(Brand.dosage_form.ilike(f"%{inferred_form.strip()}%"))
    if inferred_strength:
        base_stmt = base_stmt.where(Brand.strength.ilike(f"%{inferred_strength.strip()}%"))

    total_stmt = select(func.count()).select_from(base_stmt.subquery())
    total_found = int((await db.execute(total_stmt)).scalar_one())

    if sort_by == "price_desc":
        ordered = base_stmt.order_by(desc(Brand.unit_price_bdt).nulls_last(), asc(Brand.name))
    elif sort_by == "name":
        ordered = base_stmt.order_by(asc(Brand.name))
    else:
        ordered = base_stmt.order_by(asc(Brand.unit_price_bdt).nulls_last(), asc(Brand.name))

    rows = (await db.execute(ordered.limit(limit))).all()
    ratings = await _get_brand_rating_stats(db, [r[0].id for r in rows])
    items = [
        _brand_row_to_card(
            r,
            alternate_count=max(0, total_found - 1),
            average_rating=ratings.get(r[0].id, (None, 0))[0],
            review_count=ratings.get(r[0].id, (None, 0))[1],
        )
        for r in rows
    ]

    return {
        "generic_name": gen_row.name,
        "dosage_form": inferred_form,
        "strength": inferred_strength,
        "total_found": total_found,
        "items": items,
    }


async def get_directory_filters(db: AsyncSession) -> dict[str, list[str]]:
    """Return distinct medicine types, dosage forms, and manufacturers for directory filtering."""
    cache_key = "med:directory:filters:v1"
    cached = await cache_get_json(cache_key)
    if isinstance(cached, dict) and "types" in cached:
        return cached

    types = [
        t
        for (t,) in (
            await db.execute(
                select(Brand.medicine_type)
                .where(Brand.medicine_type != "")
                .distinct()
                .order_by(asc(Brand.medicine_type))
            )
        ).all()
    ]
    dosage_forms = [
        df
        for (df,) in (
            await db.execute(
                select(Brand.dosage_form)
                .where(Brand.dosage_form != "")
                .distinct()
                .order_by(asc(Brand.dosage_form))
            )
        ).all()
    ]
    manufacturers = [
        m
        for (m,) in (
            await db.execute(
                select(Manufacturer.name)
                .join(Brand, Brand.manufacturer_id == Manufacturer.id)
                .group_by(Manufacturer.id, Manufacturer.name)
                .order_by(desc(func.count(Brand.id)), asc(Manufacturer.name))
                .limit(100)
            )
        ).all()
    ]
    result = {
        "types": types,
        "dosage_forms": dosage_forms,
        "manufacturers": manufacturers,
    }
    await cache_set_json(cache_key, result, ttl_seconds=3600)
    return result


async def list_brands_directory(
    db: AsyncSession,
    q: str = "",
    medicine_type: str | None = None,
    dosage_form: str | None = None,
    manufacturer: str | None = None,
    sort_by: str = "name",
    sort_dir: str = "asc",
    page: int = 1,
    page_size: int = 20,
) -> dict[str, Any]:
    """Paginated, filterable, sortable directory across all 25,481 MedEx medicines with live ratings."""
    clean_q = " ".join(q.split()).strip()
    has_type = bool(medicine_type and medicine_type != "All")
    has_form = bool(dosage_form and dosage_form != "All")
    has_mfr = bool(manufacturer and manufacturer != "All")

    # 1. Lightweight COUNT query (skips medicine_reviews aggregation/join completely)
    if not clean_q and not has_type and not has_form and not has_mfr:
        cached_total = await cache_get_json("medrec:directory:total_brands")
        if isinstance(cached_total, dict) and isinstance(cached_total.get("total"), int):
            total = cached_total["total"]
        else:
            total = int((await db.execute(select(func.count(Brand.id)))).scalar_one())
            await cache_set_json("medrec:directory:total_brands", {"total": total}, ttl_seconds=300)
    else:
        count_stmt = select(func.count(Brand.id))
        if clean_q:
            count_stmt = count_stmt.join(Generic, Brand.generic_id == Generic.id)
        if clean_q or has_mfr:
            count_stmt = count_stmt.join(Manufacturer, Brand.manufacturer_id == Manufacturer.id)
        if clean_q:
            count_stmt = count_stmt.where(
                or_(
                    Brand.name.ilike(f"%{clean_q}%"),
                    Generic.name.ilike(f"%{clean_q}%"),
                    Manufacturer.name.ilike(f"%{clean_q}%"),
                    func.similarity(Brand.name, clean_q) > 0.4,
                )
            )
        if has_type:
            count_stmt = count_stmt.where(Brand.medicine_type == medicine_type)
        if has_form:
            count_stmt = count_stmt.where(Brand.dosage_form == dosage_form)
        if has_mfr:
            count_stmt = count_stmt.where(Manufacturer.name == manufacturer)
        total = int((await db.execute(count_stmt)).scalar_one())

    total_pages = max(1, math.ceil(total / page_size)) if total else 1
    safe_page = min(max(1, page), total_pages)

    if total == 0:
        return {
            "page": 1,
            "page_size": page_size,
            "total": 0,
            "total_pages": 1,
            "items": [],
        }

    # 2. Fetch requested page with ratings aggregation & deterministic Brand.id tie-breaker
    rev_agg = (
        select(
            MedicineReview.brand_id.label("r_brand_id"),
            func.avg(MedicineReview.rating).label("avg_rating"),
            func.count(MedicineReview.id).label("rev_count"),
        )
        .group_by(MedicineReview.brand_id)
        .subquery()
    )

    base = (
        select(
            Brand,
            Generic.name,
            Generic.therapeutic_class,
            Manufacturer.name,
            rev_agg.c.avg_rating,
            func.coalesce(rev_agg.c.rev_count, 0).label("rev_count"),
        )
        .join(Generic, Brand.generic_id == Generic.id)
        .join(Manufacturer, Brand.manufacturer_id == Manufacturer.id)
        .outerjoin(rev_agg, rev_agg.c.r_brand_id == Brand.id)
    )

    if clean_q:
        base = base.where(
            or_(
                Brand.name.ilike(f"%{clean_q}%"),
                Generic.name.ilike(f"%{clean_q}%"),
                Manufacturer.name.ilike(f"%{clean_q}%"),
                func.similarity(Brand.name, clean_q) > 0.4,
            )
        )
    if has_type:
        base = base.where(Brand.medicine_type == medicine_type)
    if has_form:
        base = base.where(Brand.dosage_form == dosage_form)
    if has_mfr:
        base = base.where(Manufacturer.name == manufacturer)

    is_desc = sort_dir.lower() == "desc"
    direction = desc if is_desc else asc
    if sort_by == "generic_name":
        order_clauses = [direction(Generic.name), asc(Brand.name), asc(Brand.id)]
    elif sort_by == "manufacturer":
        order_clauses = [direction(Manufacturer.name), asc(Brand.name), asc(Brand.id)]
    elif sort_by == "dosage_form":
        order_clauses = [direction(Brand.dosage_form), asc(Brand.name), asc(Brand.id)]
    elif sort_by == "unit_price":
        order_clauses = [direction(Brand.unit_price_bdt).nulls_last(), asc(Brand.name), asc(Brand.id)]
    elif sort_by == "average_rating":
        order_clauses = [
            direction(rev_agg.c.avg_rating).nulls_last(),
            desc(func.coalesce(rev_agg.c.rev_count, 0)),
            asc(Brand.name),
            asc(Brand.id),
        ]
    elif sort_by == "review_count":
        order_clauses = [
            direction(func.coalesce(rev_agg.c.rev_count, 0)),
            desc(rev_agg.c.avg_rating).nulls_last(),
            asc(Brand.name),
            asc(Brand.id),
        ]
    else:
        order_clauses = [direction(Brand.name), asc(Brand.strength), asc(Brand.id)]

    offset = (safe_page - 1) * page_size
    rows = (await db.execute(base.order_by(*order_clauses).offset(offset).limit(page_size))).all()
    counts = await _get_generic_brand_counts(db, [r[0].generic_id for r in rows])
    items = [
        _brand_row_to_card(
            r,
            alternate_count=max(0, counts.get(r[0].generic_id, 1) - 1),
            average_rating=float(r[4]) if r[4] is not None else None,
            review_count=int(r[5] or 0),
        )
        for r in rows
    ]

    return {
        "page": safe_page,
        "page_size": page_size,
        "total": total,
        "total_pages": total_pages,
        "items": items,
    }


def serialize_review_item(
    review: MedicineReview, author: User, current_user_id: uuid.UUID | None = None
) -> dict[str, Any]:
    display_name = (
        " ".join(p for p in (author.first_name, author.last_name) if p).strip()
        or author.email.split("@")[0]
    )
    initial = (display_name[0] if display_name else "U").upper()
    return {
        "id": review.id,
        "brand_id": review.brand_id,
        "rating": float(review.rating),
        "comment": review.comment,
        "author": {
            "id": author.id,
            "display_name": display_name,
            "initial": initial,
        },
        "is_owner": bool(current_user_id and review.user_id == current_user_id),
        "created_at": review.created_at,
        "updated_at": review.updated_at,
    }


async def get_rating_summary(db: AsyncSession, brand_id: int) -> dict[str, Any]:
    rows = (
        await db.execute(
            select(MedicineReview.rating).where(MedicineReview.brand_id == brand_id)
        )
    ).scalars().all()
    if not rows:
        return {
            "average_rating": None,
            "review_count": 0,
            "distribution": {"5": 0, "4": 0, "3": 0, "2": 0, "1": 0},
        }
    vals = [float(r) for r in rows]
    dist = {"5": 0, "4": 0, "3": 0, "2": 0, "1": 0}
    for v in vals:
        bucket = str(max(1, min(5, math.ceil(v))))
        dist[bucket] += 1
    return {
        "average_rating": round(sum(vals) / len(vals), 1),
        "review_count": len(vals),
        "distribution": dist,
    }


async def get_brand_detail(
    db: AsyncSession, brand_id: int, current_user_id: uuid.UUID | None = None
) -> dict[str, Any] | None:
    row = (
        await db.execute(
            select(Brand, Generic, Manufacturer)
            .join(Generic, Brand.generic_id == Generic.id)
            .join(Manufacturer, Brand.manufacturer_id == Manufacturer.id)
            .where(Brand.id == brand_id)
        )
    ).first()
    if not row:
        return None

    brand: Brand = row[0]
    generic: Generic = row[1]
    manufacturer: Manufacturer = row[2]

    counts = await _get_generic_brand_counts(db, [generic.id])
    alt_cnt = max(0, counts.get(generic.id, 1) - 1)
    summary = await get_rating_summary(db, brand.id)

    my_review_data = None
    if current_user_id:
        mine = (
            await db.execute(
                select(MedicineReview, User)
                .join(User, MedicineReview.user_id == User.id)
                .where(
                    MedicineReview.brand_id == brand.id,
                    MedicineReview.user_id == current_user_id,
                )
            )
        ).first()
        if mine:
            my_review_data = serialize_review_item(mine[0], mine[1], current_user_id)

    alt_stmt = (
        select(Brand, Generic.name, Generic.therapeutic_class, Manufacturer.name)
        .join(Generic, Brand.generic_id == Generic.id)
        .join(Manufacturer, Brand.manufacturer_id == Manufacturer.id)
        .where(Brand.generic_id == generic.id, Brand.id != brand.id)
    )
    if brand.dosage_form:
        alt_stmt = alt_stmt.where(Brand.dosage_form == brand.dosage_form)
    alt_rows = (
        await db.execute(
            alt_stmt.order_by(asc(Brand.unit_price_bdt).nulls_last(), asc(Brand.name)).limit(10)
        )
    ).all()
    alt_ratings = await _get_brand_rating_stats(db, [r[0].id for r in alt_rows])
    alt_cards = [
        _brand_row_to_card(
            r,
            alternate_count=alt_cnt,
            average_rating=alt_ratings.get(r[0].id, (None, 0))[0],
            review_count=alt_ratings.get(r[0].id, (None, 0))[1],
        )
        for r in alt_rows
    ]

    return {
        "id": brand.id,
        "name": brand.name,
        "strength": brand.strength,
        "dosage_form": brand.dosage_form,
        "medicine_type": brand.medicine_type,
        "generic_id": generic.id,
        "generic_name": generic.name,
        "generic_slug": generic.slug,
        "therapeutic_class": generic.therapeutic_class,
        "manufacturer_name": manufacturer.name,
        "unit_price_bdt": float(brand.unit_price_bdt) if brand.unit_price_bdt is not None else None,
        "unit_price_raw": brand.unit_price_raw,
        "strip_price_bdt": float(brand.strip_price_bdt) if brand.strip_price_bdt is not None else None,
        "strip_price_raw": brand.strip_price_raw,
        "pack_size_info": brand.pack_size_info,
        "pack_image_url": brand.pack_image_url,
        "medex_url": brand.medex_url,
        "alternate_count": alt_cnt,
        "description": generic.description,
        "indications": generic.indications,
        "pharmacology": generic.pharmacology,
        "dosage_administration": generic.dosage_administration,
        "side_effects": generic.side_effects,
        "interaction": generic.interaction,
        "contraindications": generic.contraindications,
        "pregnancy_lactation": generic.pregnancy_lactation,
        "precautions_warnings": generic.precautions_warnings,
        "special_populations": generic.special_populations,
        "overdose_effects": generic.overdose_effects,
        "storage_conditions": generic.storage_conditions,
        "chemical_structure": generic.chemical_structure,
        "reconstitution": generic.reconstitution,
        "common_questions": generic.common_questions or [],
        "innovators_monograph": generic.innovators_monograph or [],
        "rating_summary": summary,
        "my_review": my_review_data,
        "alternate_brands": alt_cards,
    }


async def get_generic_monograph(db: AsyncSession, query_or_slug: str) -> dict[str, Any] | None:
    clean = " ".join(query_or_slug.split()).strip()
    if not clean:
        return None

    generic = (
        await db.execute(
            select(Generic)
            .where(
                or_(
                    Generic.slug == clean.lower(),
                    func.lower(Generic.name) == clean.lower(),
                    Generic.name.ilike(f"{clean}%"),
                    func.similarity(Generic.name, clean) > 0.4,
                )
            )
            .order_by(desc(func.similarity(Generic.name, clean)))
            .limit(1)
        )
    ).scalar_one_or_none()

    if generic is None:
        brands = await search_brands(db, clean, limit=1)
        if not brands:
            return None
        generic = (
            await db.execute(select(Generic).where(Generic.id == brands[0]["generic_id"]))
        ).scalar_one_or_none()
        if generic is None:
            return None

    stats = (
        await db.execute(
            select(
                func.count(Brand.id),
                func.min(Brand.unit_price_bdt),
                func.max(Brand.unit_price_bdt),
            ).where(Brand.generic_id == generic.id)
        )
    ).one()

    return {
        "id": generic.id,
        "name": generic.name,
        "slug": generic.slug,
        "therapeutic_class": generic.therapeutic_class,
        "indications": generic.indications,
        "pharmacology": generic.pharmacology,
        "dosage_administration": generic.dosage_administration,
        "side_effects": generic.side_effects,
        "interaction": generic.interaction,
        "contraindications": generic.contraindications,
        "pregnancy_lactation": generic.pregnancy_lactation,
        "precautions_warnings": generic.precautions_warnings,
        "special_populations": generic.special_populations,
        "overdose_effects": generic.overdose_effects,
        "storage_conditions": generic.storage_conditions,
        "common_questions": generic.common_questions or [],
        "brand_count": int(stats[0] or 0),
        "min_unit_price_bdt": stats[1],
        "max_unit_price_bdt": stats[2],
    }


async def check_drug_interactions(db: AsyncSession, medicine_names: list[str]) -> dict[str, Any]:
    """Resolve brand/generic names and cross-reference MedEx interaction & contraindication monographs."""
    resolved: list[dict[str, Any]] = []
    seen_generics: set[int] = set()

    for raw_name in medicine_names:
        clean = raw_name.strip()
        if not clean:
            continue
        monograph = await get_generic_monograph(db, clean)
        if monograph and monograph["id"] not in seen_generics:
            seen_generics.add(monograph["id"])
            # Fetch a representative MedEx URL
            url_row = (
                await db.execute(
                    select(Brand.medex_url).where(Brand.generic_id == monograph["id"]).limit(1)
                )
            ).scalar_one_or_none()
            resolved.append(
                {
                    "input": clean,
                    "generic_id": monograph["id"],
                    "generic_name": monograph["name"],
                    "therapeutic_class": monograph["therapeutic_class"],
                    "interaction": monograph["interaction"],
                    "contraindications": monograph["contraindications"],
                    "precautions_warnings": monograph["precautions_warnings"],
                    "medex_url": url_row or "",
                }
            )

    findings: list[dict[str, Any]] = []
    for i in range(len(resolved)):
        for j in range(i + 1, len(resolved)):
            a = resolved[i]
            b = resolved[j]

            a_tokens = [
                t.lower()
                for t in re.split(r"[\s,+&/()-]+", a["generic_name"])
                if len(t) >= 4
            ]
            b_tokens = [
                t.lower()
                for t in re.split(r"[\s,+&/()-]+", b["generic_name"])
                if len(t) >= 4
            ]
            # Also match therapeutic class keywords (e.g. NSAID, anticoagulants, beta-blocker)
            a_class_tokens = [
                t.lower()
                for t in re.split(r"[\s,+&/()-]+", a["therapeutic_class"])
                if len(t) >= 5 and t.lower() not in {"other", "drugs", "agents", "preparations"}
            ]
            b_class_tokens = [
                t.lower()
                for t in re.split(r"[\s,+&/()-]+", b["therapeutic_class"])
                if len(t) >= 5 and t.lower() not in {"other", "drugs", "agents", "preparations"}
            ]

            a_corpus = f"{a['interaction']} {a['contraindications']} {a['precautions_warnings']}".lower()
            b_corpus = f"{b['interaction']} {b['contraindications']} {b['precautions_warnings']}".lower()

            matched_notes: list[str] = []
            severity = "none_explicit"

            if any(tok in a_corpus for tok in b_tokens) or any(tok in a_corpus for tok in b_class_tokens[:3]):
                matched_notes.append(f"From {a['generic_name']} monograph: {a['interaction'][:500]}")
                severity = "potential_interaction"
            if any(tok in b_corpus for tok in a_tokens) or any(tok in b_corpus for tok in a_class_tokens[:3]):
                matched_notes.append(f"From {b['generic_name']} monograph: {b['interaction'][:500]}")
                severity = "potential_interaction"

            if any(
                kw in " ".join(matched_notes).lower()
                for kw in ("contraindicated", "avoid", "severe", "bleeding", "toxic", "fatal", "serotonin")
            ):
                severity = "high_caution"

            if matched_notes:
                findings.append(
                    {
                        "medicine_a": a["input"],
                        "generic_a": a["generic_name"],
                        "medicine_b": b["input"],
                        "generic_b": b["generic_name"],
                        "severity_hint": severity,
                        "interaction_notes": "\n".join(matched_notes),
                        "medex_url": a["medex_url"] or b["medex_url"],
                    }
                )

    return {
        "resolved_medicines": [
            {
                "input": r["input"],
                "generic_name": r["generic_name"],
                "therapeutic_class": r["therapeutic_class"],
            }
            for r in resolved
        ],
        "findings": findings,
        "general_monograph_notes": [
            {
                "generic_name": r["generic_name"],
                "interaction": r["interaction"][:600] if r["interaction"] else "No interaction listed in MedEx.",
                "medex_url": r["medex_url"],
            }
            for r in resolved
        ],
    }


async def hybrid_search_clinical_chunks(
    db: AsyncSession,
    query: str,
    generic_ids: list[int] | None = None,
    top_k: int = 6,
) -> list[dict[str, Any]]:
    """Reciprocal Rank Fusion (RRF) combining Postgres FTS + pgvector HNSW + generic boost."""
    expanded_q = expand_query_hints(query)
    fts_q = build_fts_or_query(query)
    rrf_scores: dict[int, float] = {}
    chunk_data: dict[int, dict[str, Any]] = {}
    k_const = 60.0

    # 1. Lexical Full-Text Search (tsvector + ts_rank_cd) — separate filtered/unfiltered SQL for optimal index plans
    if generic_ids:
        fts_sql = text(
            """
            SELECT c.id, c.generic_id, g.name AS generic_name, c.section, c.content,
                   ts_rank_cd(c.search_vector, websearch_to_tsquery('english', :q)) AS rank
            FROM clinical_chunks c
            JOIN generics g ON g.id = c.generic_id
            WHERE c.search_vector @@ websearch_to_tsquery('english', :q)
              AND c.generic_id = ANY(:gids)
            ORDER BY rank DESC
            LIMIT :lim
            """
        )
        fts_params: dict[str, Any] = {"q": fts_q, "gids": generic_ids, "lim": top_k * 2}
    else:
        fts_sql = text(
            """
            SELECT c.id, c.generic_id, g.name AS generic_name, c.section, c.content,
                   ts_rank_cd(c.search_vector, websearch_to_tsquery('english', :q)) AS rank
            FROM clinical_chunks c
            JOIN generics g ON g.id = c.generic_id
            WHERE c.search_vector @@ websearch_to_tsquery('english', :q)
              AND c.section IN ('overview_indications', 'dosage_administration', 'side_effects', 'pregnancy_special')
            ORDER BY rank DESC
            LIMIT :lim
            """
        )
        fts_params = {"q": fts_q, "lim": top_k * 2}

    try:
        fts_rows = (await db.execute(fts_sql, fts_params)).mappings().all()
    except Exception:
        await db.rollback()
        # Fallback to plainto_tsquery if special chars break websearch_to_tsquery
        fts_fallback = text(
            """
            SELECT c.id, c.generic_id, g.name AS generic_name, c.section, c.content,
                   ts_rank_cd(c.search_vector, plainto_tsquery('english', :q)) AS rank
            FROM clinical_chunks c
            JOIN generics g ON g.id = c.generic_id
            WHERE c.search_vector @@ plainto_tsquery('english', :q)
            ORDER BY rank DESC
            LIMIT :lim
            """
        )
        fts_rows = (await db.execute(fts_fallback, {"q": query, "lim": top_k * 2})).mappings().all()

    for rank_idx, row in enumerate(fts_rows, start=1):
        cid = int(row["id"])
        rrf_scores[cid] = rrf_scores.get(cid, 0.0) + (1.0 / (k_const + rank_idx))
        chunk_data[cid] = dict(row)

    # 2. Vector Semantic Search (pgvector HNSW halfvec cosine distance) — uses expanded clinical hints for Bangla!
    query_vec = await embed_query(expanded_q)
    if query_vec is not None:
        vec_literal = "[" + ",".join(f"{x:.6f}" for x in query_vec) + "]"
        if generic_ids:
            vec_sql = text(
                """
                SELECT c.id, c.generic_id, g.name AS generic_name, c.section, c.content,
                       1 - (c.embedding <=> CAST(:qvec AS halfvec)) AS cosine_sim
                FROM clinical_chunks c
                JOIN generics g ON g.id = c.generic_id
                WHERE c.embedding IS NOT NULL
                  AND c.generic_id = ANY(:gids)
                ORDER BY c.embedding <=> CAST(:qvec AS halfvec)
                LIMIT :lim
                """
            )
            vec_params: dict[str, Any] = {"qvec": vec_literal, "gids": generic_ids, "lim": top_k * 2}
        else:
            vec_sql = text(
                """
                SELECT c.id, c.generic_id, g.name AS generic_name, c.section, c.content,
                       1 - (c.embedding <=> CAST(:qvec AS halfvec)) AS cosine_sim
                FROM clinical_chunks c
                JOIN generics g ON g.id = c.generic_id
                WHERE c.embedding IS NOT NULL
                ORDER BY c.embedding <=> CAST(:qvec AS halfvec)
                LIMIT :lim
                """
            )
            vec_params = {"qvec": vec_literal, "lim": top_k * 2}

        try:
            vec_rows = (await db.execute(vec_sql, vec_params)).mappings().all()
            for rank_idx, row in enumerate(vec_rows, start=1):
                if float(row["cosine_sim"]) < 0.35:
                    continue
                cid = int(row["id"])
                rrf_scores[cid] = rrf_scores.get(cid, 0.0) + (1.15 / (k_const + rank_idx))
                chunk_data[cid] = dict(row)
        except Exception as exc:
            await db.rollback()
            logger.warning("pgvector search skipped: %s", exc)

    # 3. Direct generic boost if specific brands/generics were already matched via pg_trgm
    if generic_ids:
        direct_rows = (
            await db.execute(
                select(ClinicalChunk.id, ClinicalChunk.generic_id, Generic.name, ClinicalChunk.section, ClinicalChunk.content)
                .join(Generic, Generic.id == ClinicalChunk.generic_id)
                .where(ClinicalChunk.generic_id.in_(generic_ids[:3]))
                .limit(top_k * 2)
            )
        ).all()
        for rank_idx, row in enumerate(direct_rows, start=1):
            cid = int(row[0])
            rrf_scores[cid] = rrf_scores.get(cid, 0.0) + (1.3 / (k_const + rank_idx))
            if cid not in chunk_data:
                chunk_data[cid] = {
                    "id": cid,
                    "generic_id": row[1],
                    "generic_name": row[2],
                    "section": row[3],
                    "content": row[4],
                }

    ranked_ids = sorted(rrf_scores.keys(), key=lambda cid: rrf_scores[cid], reverse=True)[:top_k]
    results = []
    for cid in ranked_ids:
        item = chunk_data[cid]
        item["rrf_score"] = round(rrf_scores[cid], 5)
        results.append(item)
    return results
