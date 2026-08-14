from datetime import datetime
from sqlalchemy import Column, Integer, String, DateTime, ForeignKey
from app.core.database import Base

class VehicleDocument(Base):
    __tablename__ = "vehicle_documents"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    vehicle_type = Column(String(50), nullable=False) # 'lkw', 'chassi'
    vehicle_nummer = Column(String(100), nullable=False, index=True)
    title = Column(String(200), nullable=False)
    file_name = Column(String(255), nullable=False)
    mime = Column(String(100), nullable=True)
    uploaded_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
