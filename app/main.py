import logging
from contextlib import asynccontextmanager
import os
from fastapi import FastAPI, Depends
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session
from sqlalchemy import text

from app.core.config import settings
from app.core.cors import setup_cors
from app.core.database import get_db
from app.api.v1.router import api_router
from app.services.redis_broadcaster import broadcaster
from app.worker.scheduler import start_scheduler, shutdown_scheduler

# Setup logging
logging.basicConfig(
    level=logging.INFO if not settings.DEBUG else logging.DEBUG,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger("app.main")

@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Lifecycle context manager for FastAPI (startup and shutdown events).
    """
    logger.info("Initializing Portus FastAPI Server...")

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

from fastapi.exceptions import RequestValidationError, ResponseValidationError
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from starlette.exceptions import HTTPException as StarletteHTTPException

@app.exception_handler(Exception)
async def global_exception_handler(request, exc):
    logger.exception("Unhandled exception:")
    origin = request.headers.get("origin")
    headers = {}
    if origin in settings.cors_origins:
        headers["Access-Control-Allow-Origin"] = origin
        headers["Access-Control-Allow-Credentials"] = "true"
        headers["Access-Control-Allow-Methods"] = "*"
        headers["Access-Control-Allow-Headers"] = "*"
    
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal Server Error", "error": str(exc)},
        headers=headers
    )

@app.exception_handler(ResponseValidationError)
async def validation_exception_handler(request, exc: ResponseValidationError):
    logger.exception("ResponseValidationError:")
    origin = request.headers.get("origin")
    headers = {}
    if origin in settings.cors_origins:
        headers["Access-Control-Allow-Origin"] = origin
        headers["Access-Control-Allow-Credentials"] = "true"
        headers["Access-Control-Allow-Methods"] = "*"
        headers["Access-Control-Allow-Headers"] = "*"
    
    return JSONResponse(
        status_code=400, # Using 400 to bypass Nginx intercept
        content={"detail": "Response Validation Error", "error": exc.errors()},
        headers=headers
    )

# Setup CORS
setup_cors(app)

# Create uploads directory if it doesn't exist
os.makedirs("uploads", exist_ok=True)

# Include Routers
# The API is intentionally served under BOTH prefixes:
#   * /api/v1  — used by the dev clients (dashboard .env and mobile DEV_API).
#   * /        — used in production, where the reverse proxy maps
#                portusappapi.portus-logistics.de (and the WS subdomain) to the
#                app without a prefix.
# Removing either mount breaks one of the clients.
app.include_router(api_router, prefix=PROJECT_PREFIX + "/api/v1")
app.include_router(api_router, prefix=PROJECT_PREFIX)

# Mount static files for uploads. Clients build file URLs against `/api/uploads`
# (the production reverse proxy serves the app at the root without /api/v1), and
# the dev clients use `/api/v1/uploads`, so both prefixes are served.
app.mount(PROJECT_PREFIX + "/api/v1/uploads", StaticFiles(directory="uploads"), name="uploads")
app.mount(PROJECT_PREFIX + "/api/uploads", StaticFiles(directory="uploads"), name="uploads_root")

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
        "database": db_status
    }
    status_code = 200 if db_status == "connected" else 503
    return JSONResponse(status_code=status_code, content=payload)
