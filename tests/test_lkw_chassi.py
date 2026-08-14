import pytest

def test_create_lkw(admin_client):
    response = admin_client.post("/api/v1/lkw", json={
        "lkw_nummer": "B-LKW-001",
        "adr": True,
        "a_schild": False,
        "service": 1
    })
    
    assert response.status_code == 201
    assert response.json()["lkw_nummer"] == "B-LKW-001"
    assert response.json()["adr"] is True

def test_get_lkws(admin_client):
    response = admin_client.get("/api/v1/lkw")
    assert response.status_code == 200
    assert isinstance(response.json(), list)

def test_create_chassi(admin_client):
    response = admin_client.post("/api/v1/chassi", json={
        "chassi_nummer": "C-999",
        "adr": False,
        "service": 0
    })
    
    assert response.status_code == 201
    assert response.json()["chassi_nummer"] == "C-999"

def test_get_chassis(admin_client):
    response = admin_client.get("/api/v1/chassi")
    assert response.status_code == 200
    assert isinstance(response.json(), list)
