import logging
from contextlib import asynccontextmanager
import os


from fastapi import Depends, FastAPI
from fastapi.responses import JSONResponse, FileResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.v1.endpoints.files import serve_upload
from app.api.v1.router import api_router
from app.core.config import settings
from app.core.cors import setup_cors
from app.core.database import get_db
from app.services import storage
from app.services.redis_broadcaster import broadcaster
from app.worker.scheduler import shutdown_scheduler, start_scheduler

# Setup logging
logging.basicConfig(
    level=logging.INFO if not settings.DEBUG else logging.DEBUG,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("app.main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Lifecycle context manager for FastAPI (startup and shutdown events).
    """
    logger.info("Initializing Portus FastAPI Server...")

    # Uploads live in B2 and there is no disk fallback, so a missing key means
    # every upload and every file link is broken. Logged loudly rather than
    # raised: the rest of the API (dispo, tasks, users) works fine without it,
    # and crash-looping the whole backend over a storage typo is worse.
    absent = storage.missing_settings()
    if absent:
        logger.error(
            "Хранилище B2 не настроено — загрузка и отдача файлов работать не будут. "
            "Не заданы: %s", ", ".join(absent)
        )

    # Публичная база ссылок и требование токена противоречат друг другу: токен
    # проверяется, но редирект ведёт на вечную неподписанную ссылку, которая
    # работает у любого, кто её получил. Молчать об этом нельзя — со стороны
    # конфигурация выглядит защищённой.
    if settings.B2_PUBLIC_BASE_URL and settings.UPLOADS_REQUIRE_AUTH:
        logger.error(
            "B2_PUBLIC_BASE_URL задан вместе с UPLOADS_REQUIRE_AUTH — проверка токена "
            "бессмысленна: выдаются вечные публичные ссылки. Оставьте что-то одно."
        )

    await broadcaster.init()
    start_scheduler()
    yield
    shutdown_scheduler()
    logger.info("Shutting down Portus FastAPI Server...")


PROJECT_PREFIX = "/portusAdminApi"

app = FastAPI(
    title=settings.APP_NAME,
    version="1.0.0",
    description="Portus Transportation Management System — Modern FastAPI Backend",
    docs_url=f"{PROJECT_PREFIX}/docs",
    redoc_url=f"{PROJECT_PREFIX}/redoc",
    openapi_url=f"{PROJECT_PREFIX}/openapi.json",
    lifespan=lifespan,
)

# Setup CORS
setup_cors(app)

# Include Routers
# The API is intentionally served under BOTH prefixes:
#   * /api/v1  — used by the dev clients (dashboard .env and mobile DEV_API).
#   * /        — used in production, where the reverse proxy maps
#                portusappapi.portus-logistics.de (and the WS subdomain) to the
#                app without a prefix.
# Removing either mount breaks one of the clients.
app.include_router(api_router, prefix=PROJECT_PREFIX + "/api/v1")
app.include_router(api_router, prefix=PROJECT_PREFIX)

# Serve uploads. Clients build file URLs against `/api/uploads` (the production
# reverse proxy serves the app at the root without /api/v1), and the dev clients
# use `/api/v1/uploads`, so both prefixes are served.
# These are routes rather than StaticFiles mounts because the files live in B2:
# the handler redirects to the bucket instead of reading from disk.
for _uploads_prefix in (
    PROJECT_PREFIX + "/api/v1/uploads",
    PROJECT_PREFIX + "/api/uploads",
):
    app.add_api_route(
        _uploads_prefix + "/{kind}/{filename}",
        serve_upload,
        methods=["GET"],
        tags=["Files"],
        include_in_schema=False,
    )

# Local download directory is used only when B2 is unset (dev/fallback).
# Files are served exclusively through authenticated serve_upload — never via
# a public StaticFiles mount.
os.makedirs('app/api/downloads', exist_ok=True)

@app.get(PROJECT_PREFIX + '/api/v1/version.json', tags=['App Version'])
def get_version_json():
    path = 'app/api/v1/version.json'
    if os.path.exists(path):
        return FileResponse(path)
    return JSONResponse(status_code=404, content={"error": "Version file not found"})

@app.get(PROJECT_PREFIX + "/", tags=["Health"])
@app.get(PROJECT_PREFIX + "/health", tags=["Health"])
def health_check(db: Session = Depends(get_db)):
    """
    Health check endpoint. Tests database connection and reports 503 when the
    database is unreachable, so load balancers/orchestrators can take the
    instance out of rotation.
    """
    try:
        db.execute(text("SELECT 1"))
        db_status = "connected"
    except Exception:
        logger.exception("Health check DB connectivity test failed")
        db_status = "error"

    payload = {
        "status": "healthy" if db_status == "connected" else "unhealthy",
        "app": settings.APP_NAME,
        "environment": settings.APP_ENV,
        "database": db_status,
    }
    status_code = 200 if db_status == "connected" else 503
    return JSONResponse(status_code=status_code, content=payload)
