from sqlalchemy import Column, Integer, String, ForeignKey
from app.core.database import Base

class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    username = Column(String(255), unique=True, index=True, nullable=False)
    password = Column(String(300), nullable=False)
    name = Column(String(50), nullable=False)
    lastname = Column(String(50), nullable=False)
    role = Column(String(50), nullable=False)
    department_id = Column(Integer, ForeignKey("departments.id"), nullable=True)
    vacation_days_per_year = Column(Integer, nullable=False, default=28)

class UserModuleAccess(Base):
    __tablename__ = "user_module_access"

    user_id = Column(Integer, ForeignKey("users.id"), primary_key=True, nullable=False)
    module = Column(String(50), primary_key=True, nullable=False)
