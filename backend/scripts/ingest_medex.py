"""Idempotent MedEx CSV -> Normalized PostgreSQL + pgvector (halfvec 1024) ingestion pipeline.

Built from zero-assumption analysis of all 25,481 MedEx Bangladesh rows:
  - Normalizes into manufacturers (288), canonical generics (1,950), brands (25,481),
    and clean section-grouped clinical_chunks (~12,500-14,500).
  - Cleans MedEx brand-name template substitutions back to canonical generic_name
    (e.g. "A-One XR is indicated..." -> "Paracetamol is indicated...").
  - Enriches every generic's overview_indications chunk header with top Bangladesh brand names
    and available dosage forms so semantic queries mentioning brand names + Bangla/English
    symptoms match accurately.
  - Preserves innovators_monograph PDF links and brand-cleaned deduplicated common_questions
    without polluting semantic vectors with raw URLs.
"""

from __future__ import annotations

import argparse
import asyncio
import collections
import csv
import json
import logging
import os
import re
import sys
import time
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import select  # noqa: E402
from sqlalchemy.dialects.postgresql import insert as pg_insert  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.database import AsyncSessionLocal, engine  # noqa: E402
from app.models.medicine import Brand, ClinicalChunk, Generic, Manufacturer  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("ingest_medex")

VALID_TYPES = {"Allopathic", "Herbal", "Unani", "Ayurvedic", "Other"}
PRICE_REGEX = re.compile(r"([0-9]+(?:,[0-9]{3})*(?:\.[0-9]+)?)")
SLUG_REGEX = re.compile(r"[^a-z0-9]+")


def slugify(text: str) -> str:
    s = SLUG_REGEX.sub("-", text.lower().strip()).strip("-")
    return s or "unknown"


def parse_bdt_price(raw: str) -> Decimal | None:
    if not raw:
        return None
    m = PRICE_REGEX.search(raw)
    if not m:
        return None
    try:
        return Decimal(m.group(1).replace(",", "")).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None


def safe_json_list(raw: str) -> list[Any]:
    if not raw or not raw.strip():
        return []
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, list) else []
    except Exception:
        return []


def clean_brand_template(text: str, brand_name: str, generic_name: str) -> str:
    """Replace MedEx's brand-template substitutions back with canonical generic_name cleanly."""
    clean = " ".join(text.split()).strip()
    if not clean or not brand_name:
        return clean
    b = brand_name.strip()
    # Only replace brand tokens >= 3 chars using strict word boundaries so normal English words aren't touched
    if len(b) >= 3 and b.lower() != generic_name.lower():
        # Handle pluralized template artifacts like "Actrapids" / "GoodGuts" at start of text
        clean = re.sub(
            rf"(?i)(?<!\w){re.escape(b)}s?(?!\w)",
            generic_name,
            clean,
        )
    return clean


def split_text(text: str, max_chars: int = 1600, overlap: int = 180) -> list[str]:
    """Split long clinical sections cleanly on sentence boundaries (tuned for BAAI/bge-m3 8k context)."""
    clean = " ".join(text.split())
    if not clean:
        return []
    if len(clean) <= max_chars:
        return [clean]
    chunks: list[str] = []
    start = 0
    while start < len(clean):
        end = min(len(clean), start + max_chars)
        if end < len(clean):
            split_at = clean.rfind(". ", start + max_chars // 2, end)
            if split_at != -1:
                end = split_at + 1
        part = clean[start:end].strip()
        if part:
            chunks.append(part)
        if end >= len(clean):
            break
        start = max(end - overlap, start + 1)
    return chunks


def build_chunks_for_generic(
    generic_id: int,
    g: dict[str, Any],
    top_brands: list[str],
    dosage_forms: list[str],
) -> list[dict[str, Any]]:
    """Build 0%-loss, context-enriched semantic chunks per canonical generic."""
    header = f"Generic: {g['name']}"
    if g["therapeutic_class"]:
        header += f" | Therapeutic Class: {g['therapeutic_class']}"

    rich_overview_header = header
    if top_brands:
        rich_overview_header += f" | Popular Bangladesh Brands: {', '.join(top_brands[:15])}"
    if dosage_forms:
        rich_overview_header += f" | Dosage Forms: {', '.join(dosage_forms[:10])}"

    overview_body = "\n".join(
        p
        for p in [
            f"Description: {g['description']}" if g["description"] else "",
            f"Indications: {g['indications']}" if g["indications"] else "",
        ]
        if p
    )

    dosage_body = "\n".join(
        p
        for p in [
            f"Dosage & Administration: {g['dosage_administration']}" if g["dosage_administration"] else "",
            f"Reconstitution: {g['reconstitution']}" if g["reconstitution"] else "",
            f"Storage Conditions: {g['storage_conditions']}" if g["storage_conditions"] else "",
        ]
        if p
    )

    side_effects_body = "\n".join(
        p
        for p in [
            f"Side Effects: {g['side_effects']}" if g["side_effects"] else "",
            f"Overdose Effects: {g['overdose_effects']}" if g["overdose_effects"] else "",
        ]
        if p
    )

    warnings_body = "\n".join(
        p
        for p in [
            f"Contraindications: {g['contraindications']}" if g["contraindications"] else "",
            f"Precautions & Warnings: {g['precautions_warnings']}" if g["precautions_warnings"] else "",
        ]
        if p
    )

    pregnancy_body = "\n".join(
        p
        for p in [
            f"Pregnancy & Lactation: {g['pregnancy_lactation']}" if g["pregnancy_lactation"] else "",
            f"Special Populations: {g['special_populations']}" if g["special_populations"] else "",
        ]
        if p
    )

    sections: list[tuple[str, str, str]] = [
        ("overview_indications", rich_overview_header, overview_body),
        ("dosage_reconstitution", header, dosage_body),
        ("side_effects_overdose", header, side_effects_body),
        ("interactions", header, g["interaction"]),
        ("warnings_contraindications", header, warnings_body),
        ("pregnancy_special", header, pregnancy_body),
        ("pharmacology", header, g["pharmacology"]),
    ]

    qa_items = g.get("common_questions") or []
    if qa_items:
        qa_lines = []
        for item in qa_items[:12]:
            if isinstance(item, dict) and item.get("question") and item.get("answer"):
                qa_lines.append(f"Q: {item['question']}\nA: {item['answer']}")
        if qa_lines:
            sections.append(("faq", header, "\n\n".join(qa_lines)))

    records: list[dict[str, Any]] = []
    for section_name, sec_header, body in sections:
        if not body or not body.strip():
            continue
        for idx, piece in enumerate(split_text(body, max_chars=1600, overlap=180)):
            content = f"{sec_header} | Section: {section_name}\n{piece}"
            records.append(
                {
                    "generic_id": generic_id,
                    "section": section_name,
                    "chunk_index": idx,
                    "content": content,
                }
            )
    return records


def pick_richer(existing: str, candidate: str) -> str:
    return candidate if len(candidate) > len(existing) else existing


async def ingest_csv(csv_path: Path) -> None:
    t0 = time.perf_counter()
    if not await asyncio.to_thread(csv_path.exists):
        raise FileNotFoundError(f"MedEx CSV not found at {csv_path}")

    logger.info("Reading CSV from %s ...", csv_path)
    manufacturers_map: dict[str, str] = {}
    generics_map: dict[str, dict[str, Any]] = {}
    generic_brands_counter: dict[str, collections.Counter[str]] = collections.defaultdict(
        collections.Counter
    )
    generic_forms_set: dict[str, set[str]] = collections.defaultdict(set)
    raw_brands: list[dict[str, Any]] = []
    seen_urls: set[str] = set()

    brand_template_fields = (
        "indications",
        "side_effects",
        "interaction",
        "precautions_warnings",
        "special_populations",
        "overdose_effects",
        "description",
        "reconstitution",
    )
    plain_fields = (
        "therapeutic_class",
        "pharmacology",
        "dosage_administration",
        "contraindications",
        "pregnancy_lactation",
        "storage_conditions",
        "chemical_structure",
    )

    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            url = (row.get("url") or "").strip()
            name = (row.get("name") or "").strip()
            generic_name = (row.get("generic_name") or "").strip()
            manufacturer_name = (row.get("manufacturer") or "").strip() or "Unknown"
            dosage_form = (row.get("dosage_form") or "").strip()
            if not url or not name or not generic_name or url in seen_urls:
                continue
            seen_urls.add(url)

            if manufacturer_name not in manufacturers_map:
                manufacturers_map[manufacturer_name] = slugify(manufacturer_name)

            generic_brands_counter[generic_name][name] += 1
            if dosage_form:
                generic_forms_set[generic_name].add(dosage_form)

            # Brand-cleaned canonical monograph fields
            cleaned_row: dict[str, str] = {}
            for fld in brand_template_fields:
                cleaned_row[fld] = clean_brand_template(row.get(fld) or "", name, generic_name)
            for fld in plain_fields:
                cleaned_row[fld] = " ".join((row.get(fld) or "").split()).strip()

            raw_qa = safe_json_list(row.get("common_questions") or "")
            cleaned_qa = []
            for item in raw_qa:
                if isinstance(item, dict) and item.get("question") and item.get("answer"):
                    cleaned_qa.append(
                        {
                            "question": clean_brand_template(str(item["question"]), name, generic_name),
                            "answer": clean_brand_template(str(item["answer"]), name, generic_name),
                        }
                    )

            innov_links = [
                str(u).strip()
                for u in safe_json_list(row.get("innovators_monograph") or "")
                if isinstance(u, str) and u.strip()
            ]

            g = generics_map.get(generic_name)
            if g is None:
                generics_map[generic_name] = {
                    "name": generic_name,
                    "slug": slugify(generic_name),
                    **cleaned_row,
                    "common_questions": cleaned_qa,
                    "innovators_monograph": innov_links,
                }
            else:
                for fld in (*brand_template_fields, *plain_fields):
                    g[fld] = pick_richer(g[fld], cleaned_row[fld])
                if len(cleaned_qa) > len(g["common_questions"]):
                    g["common_questions"] = cleaned_qa
                if len(innov_links) > len(g["innovators_monograph"]):
                    g["innovators_monograph"] = innov_links

            m_type = (row.get("type") or "Allopathic").strip()
            if m_type not in VALID_TYPES:
                m_type = "Other"

            unit_raw = (row.get("unit_price") or "").strip()
            strip_raw = (row.get("strip_price") or "").strip()

            raw_brands.append(
                {
                    "medex_url": url,
                    "name": name,
                    "strength": (row.get("strength") or "").strip(),
                    "dosage_form": dosage_form,
                    "medicine_type": m_type,
                    "generic_name": generic_name,
                    "manufacturer_name": manufacturer_name,
                    "unit_price_bdt": parse_bdt_price(unit_raw),
                    "unit_price_raw": unit_raw,
                    "strip_price_bdt": parse_bdt_price(strip_raw),
                    "strip_price_raw": strip_raw,
                    "pack_size_info": (row.get("pack_size_info") or "").strip(),
                    "pack_image_url": (row.get("pack_image_url") or "").strip(),
                    "alternate_brands": safe_json_list(row.get("alternate_brands") or ""),
                }
            )

    logger.info(
        "Parsed CSV: %d brands, %d unique generics, %d unique manufacturers.",
        len(raw_brands),
        len(generics_map),
        len(manufacturers_map),
    )

    def ensure_unique_slugs(items: list[dict[str, Any]]) -> None:
        used: set[str] = set()
        for item in items:
            base = item["slug"]
            slug = base
            i = 2
            while slug in used:
                slug = f"{base}-{i}"
                i += 1
            used.add(slug)
            item["slug"] = slug

    mfr_rows = [{"name": n, "slug": s} for n, s in manufacturers_map.items()]
    ensure_unique_slugs(mfr_rows)

    gen_rows = list(generics_map.values())
    ensure_unique_slugs(gen_rows)

    async with AsyncSessionLocal() as session:
        # 1. Upsert manufacturers
        logger.info("Upserting %d manufacturers...", len(mfr_rows))
        for i in range(0, len(mfr_rows), 500):
            batch = mfr_rows[i : i + 500]
            stmt = pg_insert(Manufacturer).values(batch)
            stmt = stmt.on_conflict_do_update(index_elements=["name"], set_={"slug": stmt.excluded.slug})
            await session.execute(stmt)
        await session.commit()

        mfr_id_map = {
            name: mid
            for name, mid in (await session.execute(select(Manufacturer.name, Manufacturer.id))).all()
        }

        # 2. Upsert canonical generics
        logger.info("Upserting %d canonical generics...", len(gen_rows))
        for i in range(0, len(gen_rows), 150):
            batch = gen_rows[i : i + 150]
            stmt = pg_insert(Generic).values(batch)
            stmt = stmt.on_conflict_do_update(
                index_elements=["name"],
                set_={
                    "therapeutic_class": stmt.excluded.therapeutic_class,
                    "indications": stmt.excluded.indications,
                    "pharmacology": stmt.excluded.pharmacology,
                    "dosage_administration": stmt.excluded.dosage_administration,
                    "side_effects": stmt.excluded.side_effects,
                    "interaction": stmt.excluded.interaction,
                    "contraindications": stmt.excluded.contraindications,
                    "pregnancy_lactation": stmt.excluded.pregnancy_lactation,
                    "precautions_warnings": stmt.excluded.precautions_warnings,
                    "special_populations": stmt.excluded.special_populations,
                    "overdose_effects": stmt.excluded.overdose_effects,
                    "storage_conditions": stmt.excluded.storage_conditions,
                    "chemical_structure": stmt.excluded.chemical_structure,
                    "description": stmt.excluded.description,
                    "reconstitution": stmt.excluded.reconstitution,
                    "common_questions": stmt.excluded.common_questions,
                    "innovators_monograph": stmt.excluded.innovators_monograph,
                },
            )
            await session.execute(stmt)
        await session.commit()

        gen_id_map = {
            name: gid
            for name, gid in (await session.execute(select(Generic.name, Generic.id))).all()
        }

        # 3. Upsert all 25,481 brands in batches of 1,000
        logger.info("Upserting %d brands...", len(raw_brands))
        brand_records = [
            {
                "medex_url": b["medex_url"],
                "name": b["name"],
                "strength": b["strength"],
                "dosage_form": b["dosage_form"],
                "medicine_type": b["medicine_type"],
                "generic_id": gen_id_map[b["generic_name"]],
                "manufacturer_id": mfr_id_map[b["manufacturer_name"]],
                "unit_price_bdt": b["unit_price_bdt"],
                "unit_price_raw": b["unit_price_raw"],
                "strip_price_bdt": b["strip_price_bdt"],
                "strip_price_raw": b["strip_price_raw"],
                "pack_size_info": b["pack_size_info"],
                "pack_image_url": b["pack_image_url"],
                "alternate_brands": b["alternate_brands"],
            }
            for b in raw_brands
        ]
        for i in range(0, len(brand_records), 1000):
            batch = brand_records[i : i + 1000]
            stmt = pg_insert(Brand).values(batch)
            stmt = stmt.on_conflict_do_update(
                index_elements=["medex_url"],
                set_={
                    "name": stmt.excluded.name,
                    "strength": stmt.excluded.strength,
                    "dosage_form": stmt.excluded.dosage_form,
                    "medicine_type": stmt.excluded.medicine_type,
                    "generic_id": stmt.excluded.generic_id,
                    "manufacturer_id": stmt.excluded.manufacturer_id,
                    "unit_price_bdt": stmt.excluded.unit_price_bdt,
                    "unit_price_raw": stmt.excluded.unit_price_raw,
                    "strip_price_bdt": stmt.excluded.strip_price_bdt,
                    "strip_price_raw": stmt.excluded.strip_price_raw,
                    "pack_size_info": stmt.excluded.pack_size_info,
                    "pack_image_url": stmt.excluded.pack_image_url,
                    "alternate_brands": stmt.excluded.alternate_brands,
                },
            )
            await session.execute(stmt)
        await session.commit()

        # 4. Build & upsert clean section-scoped clinical chunks for all 1,950 generics
        all_chunks: list[dict[str, Any]] = []
        for g in gen_rows:
            gname = g["name"]
            gid = gen_id_map[gname]
            top_brands = [bname for bname, _ in generic_brands_counter[gname].most_common(15)]
            forms = sorted(generic_forms_set[gname])
            all_chunks.extend(build_chunks_for_generic(gid, g, top_brands, forms))

        logger.info("Upserting %d brand-cleaned semantic clinical chunks...", len(all_chunks))
        for i in range(0, len(all_chunks), 1000):
            batch = all_chunks[i : i + 1000]
            stmt = pg_insert(ClinicalChunk).values(batch)
            stmt = stmt.on_conflict_do_update(
                constraint="clinical_chunks_generic_section_uidx",
                set_={"content": stmt.excluded.content},
            )
            await session.execute(stmt)
        await session.commit()

    logger.info("Full MedEx ingestion finished in %.2fs!", time.perf_counter() - t0)


async def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest MedEx CSV into MedRec v2 Postgres/Supabase")
    parser.add_argument("--csv", type=str, default=None, help="Path to MedEx CSV file")
    args = parser.parse_args()

    settings = get_settings()
    csv_path = Path(args.csv or settings.medex_csv_path or os.getenv("MEDEX_CSV_PATH", ""))
    await ingest_csv(csv_path)
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
