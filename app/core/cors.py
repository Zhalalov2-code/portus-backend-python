from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings


def setup_cors(app: FastAPI) -> None:
    """
    Sets up CORS middleware according to allowed origins config.
    In development, allow common local origins to avoid CORS issues.
    """
    origins = settings.cors_origins

    # В режиме разработки добавляем типичные локальные адреса
    if settings.APP_ENV == "development":
        dev_origins = [
            "http://localhost:3000",
            "http://localhost:3001",
            "http://127.0.0.1:3000",
            "http://127.0.0.1:3001",
            "http://localhost:5173",
        ]
        origins = list(set(origins + dev_origins))
    
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS"],
        allow_headers=["*"],
        expose_headers=["Content-Disposition"],
        max_age=86400,
    )

