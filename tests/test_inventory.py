import pytest
from app.models.inventory import InventoryUnit, InventoryCategory

@pytest.fixture
def inventory_setup(db_session):
    unit = InventoryUnit(code="KG", name="Kilogram", precision=3)
    category = InventoryCategory(name="Raw Materials")
    db_session.add(unit)
    db_session.add(category)
    db_session.commit()
    db_session.refresh(unit)
    db_session.refresh(category)
    return {"unit_id": unit.id, "category_id": category.id}

def test_create_item(admin_client, inventory_setup):
    response = admin_client.post("/api/v1/inventory/items", json={
        "name": "Steel Pipes",
        "category_id": inventory_setup["category_id"],
        "unit_id": inventory_setup["unit_id"],
        "sku": "SP-100",
        "min_quantity": "100.000",
        "current_quantity": "0.000"
    })
    
    assert response.status_code == 201
    assert response.json()["name"] == "Steel Pipes"
    assert response.json()["sku"] == "SP-100"

def test_get_items(admin_client, inventory_setup):
    admin_client.post("/api/v1/inventory/items", json={
        "name": "Test Item",
        "category_id": inventory_setup["category_id"],
        "unit_id": inventory_setup["unit_id"]
    })
    
    response = admin_client.get("/api/v1/inventory/items")
    assert response.status_code == 200
    data = response.json()
    assert "items" in data
    assert len(data["items"]) >= 1

def test_receive_item(admin_client, inventory_setup):
    create_resp = admin_client.post("/api/v1/inventory/items", json={
        "name": "To Receive",
        "category_id": inventory_setup["category_id"],
        "unit_id": inventory_setup["unit_id"]
    })
    item_id = create_resp.json()["id"]

    receive_resp = admin_client.post("/api/v1/inventory/receive", json={
        "item_id": item_id,
        "quantity": "50",
        "comment": "Initial delivery"
    })
    
    assert receive_resp.status_code == 200
    assert receive_resp.json()["quantity_after"] == "50.000"
