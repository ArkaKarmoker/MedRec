import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import select
from starlette.middleware.base import BaseHTTPMiddleware

from app.api.v1.router import api_router
from app.core.config import Settings, get_settings
from app.core.database import AsyncSessionLocal, engine
from app.core.observability import init_langfuse, shutdown_langfuse
from app.core.redis import close_redis, init_redis
from app.models.chat import LLMProvider
from app.services.demo_sandbox import demo_auto_reset_loop

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("medrec")


def validate_production_security(settings: Settings) -> None:
    """Fail fast in production if insecure default secrets are still configured."""
    if not settings.is_production:
        return
    secret = settings.jwt_secret_key.strip()
    if (
        len(secret) < 32
        or secret.startswith("dev-only-")
        or secret.startswith("change-this-")
    ):
        raise RuntimeError(
            "Refusing to start in production with an insecure JWT_SECRET_KEY. "
            "Set a random 32+ character JWT_SECRET_KEY environment variable."
        )
    if not settings.cookie_secure:
        logger.warning(
            "APP_ENV=production with COOKIE_SECURE=false. Enable COOKIE_SECURE=true over HTTPS."
        )


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Attach standard HTTP security headers to every API response."""

    def __init__(self, app, is_production: bool = False) -> None:
        super().__init__(app)
        self.is_production = is_production

    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Permissions-Policy", "camera=(), geolocation=(), microphone=(), payment=()"
        )
        if self.is_production:
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
            )
        return response


async def _ensure_seed_providers() -> None:
    defaults = [
        ("Gemini", True, 1, "gemini-2.5-flash"),
        ("Groq", True, 2, "openai/gpt-oss-120b"),
        ("OpenRouter", True, 3, "openrouter/free"),
    ]
    try:
        async with AsyncSessionLocal() as session:
            existing = {
                name
                for (name,) in (await session.execute(select(LLMProvider.name))).all()
            }
            for name, active, prio, model in defaults:
                if name not in existing:
                    session.add(
                        LLMProvider(
                            name=name,
                            is_active=active,
                            priority=prio,
                            default_model=model,
                        )
                    )
            await session.commit()
    except Exception as exc:
        logger.warning("Could not verify seed LLM providers on startup: %s", exc)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    validate_production_security(settings)
    await asyncio.gather(
        init_redis(),
        asyncio.to_thread(init_langfuse),
        _ensure_seed_providers(),
    )
    demo_stop = asyncio.Event()
    demo_task = (
        asyncio.create_task(demo_auto_reset_loop(demo_stop))
        if settings.demo_login_enabled
        else None
    )
    logger.info("MedRec FastAPI backend ready.")
    yield
    if demo_task is not None:
        demo_stop.set()
        demo_task.cancel()
        try:
            await demo_task
        except asyncio.CancelledError:
            pass
    await asyncio.to_thread(shutdown_langfuse)
    await close_redis()
    await engine.dispose()


def create_app() -> FastAPI:
    settings = get_settings()
    validate_production_security(settings)
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        lifespan=lifespan,
    )

    app.add_middleware(SecurityHeadersMiddleware, is_production=settings.is_production)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )

    app.include_router(api_router)

    frontend_target = settings.frontend_url.rstrip("/")

    @app.head("/", include_in_schema=False)
    async def root_head() -> Response:
        return Response(status_code=200)

    @app.get("/", response_model=None)
    async def root(request: Request) -> Response:
        # Redirect human browser visitors (e.g. from legacy CV links) to the Vercel frontend,
        # while keeping Render/UptimeRobot non-HTML health probes returning 200 OK JSON.
        accept = request.headers.get("accept", "").lower()
        if "text/html" in accept and frontend_target:
            return RedirectResponse(url=frontend_target, status_code=302)
        return JSONResponse(
            {
                "service": settings.app_name,
                "version": settings.app_version,
                "docs": "/docs",
                "frontend": frontend_target,
            }
        )

    @app.get("/app", include_in_schema=False)
    @app.get("/app/", include_in_schema=False)
    @app.get("/chat", include_in_schema=False)
    @app.get("/chat/", include_in_schema=False)
    async def legacy_app_redirect() -> RedirectResponse:
        return RedirectResponse(url=f"{frontend_target}/chat", status_code=302)

    @app.get("/accounts/login", include_in_schema=False)
    @app.get("/accounts/login/", include_in_schema=False)
    @app.get("/login", include_in_schema=False)
    async def legacy_login_redirect() -> RedirectResponse:
        return RedirectResponse(url=f"{frontend_target}/login", status_code=302)

    @app.get("/medicines", include_in_schema=False)
    @app.get("/medicines/", include_in_schema=False)
    async def legacy_medicines_redirect() -> RedirectResponse:
        return RedirectResponse(url=f"{frontend_target}/medicines", status_code=302)

    return app


app = create_app()
