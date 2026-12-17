import pytest
from sqlalchemy.exc import IntegrityError

from app.models.fahrer import Fahrer

def test_get_fahrers_unauthorized(client):
    response = client.get("/api/v1/fahrer")
    assert response.status_code == 401

def test_create_fahrer(admin_client, db_session):
    response = admin_client.post("/api/v1/fahrer", json={
        "name": "Ivan",
        "lastname": "Petrov",
        "password": "driverpass",
        "lkw": "B-LKW-123",
        "chassi": "C-123"
    })
    
    assert response.status_code == 201
    data = response.json()
    assert data["name"] == "Ivan"
    assert "driver_uid" in data
    driver_id = data["id_fahrer"]

    # Verify in DB
    db_fahrer = db_session.query(Fahrer).filter(Fahrer.id_fahrer == driver_id).first()
    assert db_fahrer is not None
    assert db_fahrer.name == "Ivan"
    assert db_fahrer.driver_uid is not None
    assert len(db_fahrer.driver_uid) == 6
    assert db_fahrer.driver_uid.isdigit()

def test_driver_uid_is_unique(admin_client, db_session):
    uids = []
    for i in range(2):
        resp = admin_client.post("/api/v1/fahrer", json={
            "name": f"Driver{i}",
            "lastname": "Unique",
            "password": "driverpass",
        })
        assert resp.status_code == 201
        uids.append(resp.json()["driver_uid"])

    assert len(set(uids)) == 2
    for uid in uids:
        assert len(uid) == 6
        assert uid.isdigit()

    # Повтор того же driver_uid должен нарушать UNIQUE
    db_session.add(Fahrer(
        driver_uid=uids[0],
        password="x",
        name="Dup",
        lastname="Dup",
        lkw="",
        chassi="",
    ))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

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
        "password": "pwd"
    })
    driver_id = create_resp.json()["id_fahrer"]

    # Update it
    update_resp = admin_client.put(f"/api/v1/fahrer/{driver_id}", json={
        "name": "UpdatedName",
    })
    
    assert update_resp.status_code == 200
    assert update_resp.json()["name"] == "UpdatedName"

def test_delete_fahrer(admin_client, db_session):
    # Create one to delete
    create_resp = admin_client.post("/api/v1/fahrer", json={
        "name": "ToDelete",
        "lastname": "Driver",
        "password": "pwd"
    })
    driver_id = create_resp.json()["id_fahrer"]

    # Delete it
    delete_resp = admin_client.delete(f"/api/v1/fahrer/{driver_id}")
    assert delete_resp.status_code == 200

    # Ensure it's deleted
    db_fahrer = db_session.query(Fahrer).filter(Fahrer.id_fahrer == driver_id).first()
    assert db_fahrer is None
