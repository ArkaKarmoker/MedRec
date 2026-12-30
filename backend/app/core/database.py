from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.core.config import get_settings


class Base(DeclarativeBase):
    pass


def _build_engine() -> AsyncEngine:
    settings = get_settings()
    connect_args: dict = {
        "timeout": 20,
        "command_timeout": 30,
    }
    engine_kwargs: dict = {
        "echo": False,
        "pool_pre_ping": True,
        "pool_timeout": 30,
    }

    if settings.database_use_pgbouncer:
        # Supabase PgBouncer / Supavisor requires disabling asyncpg prepared statement cache,
        # while keeping a modest warm pool so persistent FastAPI reuses TLS connections.
        connect_args["statement_cache_size"] = 0
        connect_args["prepared_statement_cache_size"] = 0
        engine_kwargs["pool_size"] = min(settings.db_pool_size, 5)
        engine_kwargs["max_overflow"] = min(settings.db_max_overflow, 5)
        engine_kwargs["pool_recycle"] = 300
    else:
        engine_kwargs["pool_size"] = settings.db_pool_size
        engine_kwargs["max_overflow"] = settings.db_max_overflow
        engine_kwargs["pool_recycle"] = 1800

    return create_async_engine(
        settings.database_url,
        connect_args=connect_args,
        **engine_kwargs,
    )


engine: AsyncEngine = _build_engine()
AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


async def get_db() -> AsyncIterator[AsyncSession]:
    async with AsyncSessionLocal() as session:
        yield session
