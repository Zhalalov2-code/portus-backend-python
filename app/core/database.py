from collections.abc import Generator
from typing import Any

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, declarative_base, sessionmaker

from app.core.config import settings

engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,
    pool_recycle=3600,
    pool_size=10,
    max_overflow=20,
    echo=settings.DEBUG,
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

def get_db() -> Generator:
    """
    Dependency for obtaining DB session per request
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def safe_commit(db: Session, obj: Any = None):
    """
    Safely commit database transactions with automatic rollback on exception.
    Optionally refreshes the provided object after successful commit.
    """
    try:
        db.commit()
        if obj is not None:
            db.refresh(obj)
    except Exception:
        db.rollback()
        raise
