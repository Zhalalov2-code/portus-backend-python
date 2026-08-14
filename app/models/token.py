from datetime import datetime
from sqlalchemy import Column, Integer, String, DateTime
from app.core.database import Base

class AuthToken(Base):
    __tablename__ = "auth_tokens"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    subject_type = Column(String(50), nullable=False, index=True)  # 'user' or 'fahrer'
    subject_id = Column(Integer, nullable=False, index=True)
    token = Column(String(255), unique=True, index=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    expires_at = Column(DateTime, nullable=False, index=True)
    last_used_at = Column(DateTime, nullable=True)
