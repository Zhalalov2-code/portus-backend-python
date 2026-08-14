import pytest
from app.models.fahrer import Fahrer

def test_get_fahrers_unauthorized(client):
    response = client.get("/api/v1/fahrer")
    assert response.status_code == 401

def test_create_fahrer(admin_client, db_session):
    response = admin_client.post("/api/v1/fahrer", json={
        "name": "Ivan",
        "lastname": "Petrov",
        "phone": "+49123456789",
        "password": "driverpass",
        "lkw": "B-LKW-123",
        "chassi": "C-123"
    })
    
    assert response.status_code == 201
    data = response.json()
    assert data["name"] == "Ivan"
    assert data["phone"] == "+49123456789"
    assert "driver_code" in data
    driver_id = data["id_fahrer"]

    # Verify in DB
    db_fahrer = db_session.query(Fahrer).filter(Fahrer.id_fahrer == driver_id).first()
    assert db_fahrer is not None
    assert db_fahrer.name == "Ivan"
    assert db_fahrer.driver_code is not None

def test_get_fahrers(admin_client, db_session):
    # Retrieve the list of fahrers
    response = admin_client.get("/api/v1/fahrer")
    assert response.status_code == 200
    assert isinstance(response.json(), list)

def test_update_fahrer(admin_client, db_session):
    # First create one
    create_resp = admin_client.post("/api/v1/fahrer", json={
        "name": "ToUpdate",
        "lastname": "Driver",
        "phone": "000000",
        "password": "pwd"
    })
    driver_id = create_resp.json()["id_fahrer"]

    # Update it
    update_resp = admin_client.put(f"/api/v1/fahrer/{driver_id}", json={
        "name": "UpdatedName",
        "phone": "111111"
    })
    
    assert update_resp.status_code == 200
    assert update_resp.json()["name"] == "UpdatedName"
    assert update_resp.json()["phone"] == "111111"

def test_delete_fahrer(admin_client, db_session):
    # Create one to delete
    create_resp = admin_client.post("/api/v1/fahrer", json={
        "name": "ToDelete",
        "lastname": "Driver",
        "phone": "000000",
        "password": "pwd"
    })
    driver_id = create_resp.json()["id_fahrer"]

    # Delete it
    delete_resp = admin_client.delete(f"/api/v1/fahrer/{driver_id}")
    assert delete_resp.status_code == 200

    # Ensure it's deleted
    db_fahrer = db_session.query(Fahrer).filter(Fahrer.id_fahrer == driver_id).first()
    assert db_fahrer is None
