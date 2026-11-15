from fastapi import APIRouter
from fastapi.responses import JSONResponse
from redis.asyncio import Redis
from sqlalchemy import text

from app.api.deps import DB
from app.core.config import get_settings

router = APIRouter(tags=["health"])


@router.get("/health")
async def health() -> dict:
    """Liveness: the process is up."""
    return {"status": "ok"}


@router.get("/ready")
async def ready(db: DB) -> JSONResponse:
    """Readiness: database (with pgvector) and Redis are reachable."""
    checks: dict[str, str] = {}
    try:
        ext = await db.scalar(text("SELECT extversion FROM pg_extension WHERE extname = 'vector'"))
        checks["database"] = "ok"
        checks["pgvector"] = f"ok ({ext})" if ext else "missing"
    except Exception as exc:
        checks["database"] = f"error: {exc.__class__.__name__}"
    try:
        redis = Redis.from_url(get_settings().redis_url, socket_connect_timeout=2)
        await redis.ping()
        await redis.aclose()
        checks["redis"] = "ok"
    except Exception as exc:
        checks["redis"] = f"error: {exc.__class__.__name__}"
    ok = all(v.startswith("ok") for v in checks.values())
    return JSONResponse(status_code=200 if ok else 503, content={"status": "ready" if ok else "degraded", **checks})
