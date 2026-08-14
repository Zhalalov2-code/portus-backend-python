from sqlalchemy import Column, Integer, String, DateTime, Text, ForeignKey, Numeric
from datetime import datetime
from app.core.database import Base

class MessageLkw(Base):
    __tablename__ = "message_lkw"

    id_message = Column(Integer, primary_key=True, index=True, autoincrement=True)
    id_lkw = Column(Integer, ForeignKey("lkw.id_lkw"), nullable=False, index=True)
    type_sender = Column(String(255), nullable=False)
    text = Column(Text, nullable=False)
    created_at = Column("created_ad", DateTime, default=datetime.utcnow)

class MessageChassi(Base):
    __tablename__ = "message_chassi"

    id_message = Column(Integer, primary_key=True, index=True, autoincrement=True)
    id_chassi = Column(Integer, ForeignKey("chassi.id_chassi"), nullable=False, index=True)
    type_sender = Column(String(255), nullable=False)
    text = Column(Text, nullable=True)
    created_at = Column("created_ad", DateTime, default=datetime.utcnow)
    action_type = Column(String(20), nullable=False)
    latitude = Column(Numeric(10, 8), nullable=False)
    longitude = Column(Numeric(11, 8), nullable=False)
    address = Column(Text, nullable=True)


class FilesLkw(Base):
    """Photo/attachment attached to a truck message (legacy PHP table)."""
    __tablename__ = "files_lkw"

    id_files = Column(Integer, primary_key=True, index=True, autoincrement=True)
    id_message = Column(Integer, ForeignKey("message_lkw.id_message"), nullable=False, index=True)
    file_name = Column(Text, nullable=False)
    created_at = Column("created_ad", DateTime, default=datetime.utcnow)


class FilesChassi(Base):
    """Photo/attachment attached to a trailer message (legacy PHP table)."""
    __tablename__ = "files_chassi"

    id_files = Column(Integer, primary_key=True, index=True, autoincrement=True)
    id_message = Column(Integer, ForeignKey("message_chassi.id_message"), nullable=False, index=True)
    file_name = Column(String(255), nullable=False)
    created_at = Column("created_ad", DateTime, default=datetime.utcnow)

