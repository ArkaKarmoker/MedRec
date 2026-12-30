from fastapi import APIRouter, Depends
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.observability import is_langfuse_enabled
from app.core.redis import get_redis
from app.models.medicine import Brand, ClinicalChunk, Generic, Manufacturer

router = APIRouter(prefix="/health", tags=["health"])


@router.get("")
async def health_check(db: AsyncSession = Depends(get_db)) -> dict:
    db_ok = False
    catalog_stats = {}
    try:
        await db.execute(text("SELECT 1"))
        db_ok = True
        brands = (await db.execute(select(func.count(Brand.id)))).scalar_one()
        generics = (await db.execute(select(func.count(Generic.id)))).scalar_one()
        mfrs = (await db.execute(select(func.count(Manufacturer.id)))).scalar_one()
        chunks = (await db.execute(select(func.count(ClinicalChunk.id)))).scalar_one()
        embedded = (
            await db.execute(
                select(func.count(ClinicalChunk.id)).where(ClinicalChunk.embedding.is_not(None))
            )
        ).scalar_one()
        catalog_stats = {
            "brands": int(brands),
            "generics": int(generics),
            "manufacturers": int(mfrs),
            "clinical_chunks": int(chunks),
            "embedded_chunks": int(embedded),
        }
    except Exception:
        db_ok = False

    redis_ok = False
    redis = get_redis()
    if redis is not None:
        try:
            await redis.ping()
            redis_ok = True
        except Exception:
            redis_ok = False

    return {
        "status": "ok" if db_ok else "degraded",
        "database": "connected" if db_ok else "error",
        "redis": "connected" if redis_ok else "unavailable",
        "langfuse": "connected" if is_langfuse_enabled() else "disabled",
        "catalog": catalog_stats,
    }
