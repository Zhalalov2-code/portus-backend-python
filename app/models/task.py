from sqlalchemy import Column, Integer, String, Text, DateTime, Enum, SmallInteger, ForeignKey
from datetime import datetime
from app.core.database import Base
class Task(Base):
    __tablename__ = "tasks"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    title = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    department_id = Column(Integer, ForeignKey("departments.id"), nullable=False, index=True)
    creator_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    assignee_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    urgency = Column(Enum('low','medium','high','urgent'), nullable=False, default='medium')
    importance = Column(Enum('low','medium','high','critical'), nullable=False, default='medium')
    status = Column(Enum('new','in_progress','clarification','done'), nullable=False, index=True, default='new')
    due_date = Column(DateTime, nullable=True, index=True)
    deadline_notified = Column(SmallInteger, nullable=False, default=0)
    overdue_notified = Column(SmallInteger, nullable=False, default=0)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

class TaskComment(Base):
    __tablename__ = "task_comments"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    task_id = Column(Integer, ForeignKey("tasks.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    text = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
