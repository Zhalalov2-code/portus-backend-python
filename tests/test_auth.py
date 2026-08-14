import pytest
from app.models.user import User
from app.models.fahrer import Fahrer
from app.core.security import get_password_hash

def test_user_login_success(client, db_session):
    # Create test user
    user = User(
        username="testadmin",
        password=get_password_hash("secret123"),
        name="Admin",
        lastname="Test",
        role="admin"
    )
    db_session.add(user)
    db_session.commit()

    # Attempt login
    response = client.post("/api/v1/auth/login/user", json={
        "username": "testadmin",
        "password": "secret123"
    })
    
    assert response.status_code == 200
    data = response.json()
    assert "token" in data
    assert data["type"] == "user"
    assert data["user"]["username"] == "testadmin"

def test_user_login_failure(client, db_session):
    response = client.post("/api/v1/auth/login/user", json={
        "username": "nonexistent",
        "password": "wrongpassword"
    })
    assert response.status_code == 401
    assert response.json()["detail"] == "Неверный логин или пароль"

def test_fahrer_login_success(client, db_session):
    # Create test driver
    fahrer = Fahrer(
        driver_code="DRV001",
        password=get_password_hash("driverpass"),
        name="Driver",
        lastname="Test",
        phone="123456789",
        lkw="",
        chassi="",
        terms=1
    )
    db_session.add(fahrer)
    db_session.commit()

    # Attempt login
    response = client.post("/api/v1/auth/login/fahrer", json={
        "driver_code": "DRV001",
        "password": "driverpass"
    })
    
    assert response.status_code == 200
    data = response.json()
    assert "token" in data
    assert data["type"] == "fahrer"
    assert data["fahrer"]["driver_code"] == "DRV001"
