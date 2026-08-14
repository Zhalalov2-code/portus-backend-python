import pytest

def test_create_dispo_order(admin_client):
    response = admin_client.post("/api/v1/dispo/orders", json={
        "kunde": "Test Client",
        "status": "in_bearbeitung",
        "anzahl": "10",
        "preis": "100.50",
        "dienstleistung": "Transport"
    })
    
    assert response.status_code == 201
    data = response.json()
    assert data["kunde"] == "Test Client"
    assert data["status"] == "in_bearbeitung"
    # anzahl is Numeric(12,3): the API echoes it back at full DB precision.
    assert data["anzahl"] == "10.000"

def test_get_dispo_orders(admin_client):
    admin_client.post("/api/v1/dispo/orders", json={
        "kunde": "Another Client",
        "anzahl": "5",
        "preis": "20.0"
    })
    
    response = admin_client.get("/api/v1/dispo/orders")
    assert response.status_code == 200
    data = response.json()
    assert isinstance(data, list)
    assert len(data) >= 1

def test_update_dispo_order(admin_client):
    create_resp = admin_client.post("/api/v1/dispo/orders", json={
        "kunde": "Client to update",
        "anzahl": "1",
        "preis": "0"
    })
    order_id = create_resp.json()["id"]

    # status is a fixed DB ENUM: 'erledigt' ("done"), not the free-text
    # 'abgeschlossen' — anything outside the enum is rejected at insert time.
    update_resp = admin_client.put(f"/api/v1/dispo/orders/{order_id}", json={
        "status": "erledigt",
        "preis": "500"
    })

    assert update_resp.status_code == 200
    assert update_resp.json()["status"] == "erledigt"
    # preis is Numeric(12,2): the API echoes it back at full DB precision.
    assert update_resp.json()["preis"] == "500.00"

def test_delete_dispo_order(admin_client):
    create_resp = admin_client.post("/api/v1/dispo/orders", json={
        "kunde": "Client to delete",
        "anzahl": "1",
        "preis": "0"
    })
    order_id = create_resp.json()["id"]

    delete_resp = admin_client.delete(f"/api/v1/dispo/orders/{order_id}")
    assert delete_resp.status_code == 200
