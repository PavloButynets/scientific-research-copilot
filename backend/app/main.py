"""FastAPI application factory."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.health import router as health_router
from app.api.v1.router import api_router
from app.core.auth import SESSION_COOKIE, token_valid
from app.core.config import get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging, get_logger
from app.db.session import dispose_engine
from app.models.document import EMBEDDING_DIM
from app.schemas.common import ErrorResponse


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    s = get_settings()
    log = get_logger("app")
    if s.embedding_dim != EMBEDDING_DIM:
        raise RuntimeError(f"EMBEDDING_DIM={s.embedding_dim} does not match schema dimension {EMBEDDING_DIM}")
    log.info(
        "startup", environment=s.environment, llm_configured=s.llm_configured, embedding_provider=s.embedding_provider
    )
    yield
    await dispose_engine()


def create_app() -> FastAPI:
    s = get_settings()
    configure_logging(s.log_level, s.log_json)
    app = FastAPI(
        title=s.app_name,
        version="0.1.0",
        description=(
            "Scientific publication search, document processing, evidence-grounded RAG and "
            "budget-constrained context optimization (SA-BCRAG) research API."
        ),
        lifespan=lifespan,
        responses={
            400: {"model": ErrorResponse},
            404: {"model": ErrorResponse},
            422: {"model": ErrorResponse},
            502: {"model": ErrorResponse},
        },
    )
    public_paths = {"/health", "/ready", *(f"{s.api_prefix}/auth/{p}" for p in ("status", "login", "logout"))}

    # Registered before CORS so CORS stays the outer layer and 401 responses still carry CORS headers.
    @app.middleware("http")
    async def require_session(request, call_next):
        settings = get_settings()
        if (
            settings.auth_enabled
            and request.method != "OPTIONS"
            and request.url.path not in public_paths
            and not token_valid(settings, request.cookies.get(SESSION_COOKIE))
        ):
            return JSONResponse(
                status_code=401,
                content={"error": {"code": "unauthorized", "message": "Authentication required", "details": None}},
            )
        return await call_next(request)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=s.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "Accept"],
        max_age=600,
    )

    @app.middleware("http")
    async def security_headers(request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        return response

    register_exception_handlers(app)
    app.include_router(health_router)
    app.include_router(api_router, prefix=s.api_prefix)
    return app


app = create_app()
