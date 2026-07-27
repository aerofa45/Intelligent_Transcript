import uuid
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from redis.asyncio import Redis
from sqlalchemy import text

from app.api.router import api_router
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.metrics import HTTP_REQUESTS
from app.core.rate_limit import enforce_rate_limit
from app.db.session import engine

configure_logging()
log = structlog.get_logger()


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    app.state.redis = Redis.from_url(settings.redis_url, decode_responses=True)
    app.state.queue_redis = Redis.from_url(
        settings.celery_broker_url or settings.redis_url, decode_responses=True
    )
    await app.state.redis.ping()
    await app.state.queue_redis.ping()
    yield
    await app.state.redis.aclose()
    await app.state.queue_redis.aclose()


settings = get_settings()
app = FastAPI(title=settings.app_name, version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def middleware(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))
    try:
        if request.url.path.startswith("/api/"):
            await enforce_rate_limit(request)
        response = await call_next(request)
    except HTTPException as exc:
        response = JSONResponse(
            status_code=exc.status_code, content={"detail": exc.detail, "request_id": request_id}
        )
    except Exception:
        log.exception("request_failed", request_id=request_id, path=request.url.path)
        response = JSONResponse(
            status_code=500, content={"detail": "Internal server error", "request_id": request_id}
        )
    response.headers["X-Request-ID"] = request_id
    HTTP_REQUESTS.labels(request.method, request.url.path, response.status_code).inc()
    return response


app.include_router(api_router)


@app.get("/health/live")
async def live():
    return {"status": "ok"}


@app.get("/health/ready")
async def ready(request: Request):
    await request.app.state.redis.ping()
    await request.app.state.queue_redis.ping()
    async with engine.connect() as connection:
        await connection.execute(text("SELECT 1"))
    return {"status": "ready"}


@app.get("/metrics", include_in_schema=False)
async def metrics():
    return PlainTextResponse(generate_latest().decode(), media_type=CONTENT_TYPE_LATEST)


@app.get("/", include_in_schema=False)
async def web_app():
    return FileResponse("app/web/index.html")


@app.get("/app.js", include_in_schema=False)
async def web_script():
    return FileResponse("app/web/app.js", media_type="application/javascript")


@app.get("/styles.css", include_in_schema=False)
async def web_styles():
    return FileResponse("app/web/styles.css", media_type="text/css")
