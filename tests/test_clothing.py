import pytest

from app.core.security import get_password_hash, issue_token
from app.models.fahrer import Fahrer
from app.models.user import User, UserModuleAccess


@pytest.fixture
def sample_fahrer(db_session):
    fahrer = Fahrer(
        driver_code="DRV001",
        password="x",
        name="Max",
        lastname="Muster",
        lkw="",
        chassi="",
    )
    db_session.add(fahrer)
    db_session.commit()
    db_session.refresh(fahrer)
    return fahrer


@pytest.fixture
def lager_client(client, db_session):
    """Staff with lager module, but not admin."""
    user = User(
        username="lageruser",
        password=get_password_hash("secret123"),
        name="Lager",
        lastname="User",
        role="user",
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    db_session.add(UserModuleAccess(user_id=user.id, module="lager"))
    db_session.commit()
    token = issue_token(db_session, subject_type="user", subject_id=user.id)
    client.headers.update({"Authorization": f"Bearer {token}"})
    yield client


def _create_item(api, **overrides):
    payload = {"clothing_type": "jacke", "size": "L", **overrides}
    resp = api.post("/api/v1/clothing/items", json=payload)
    assert resp.status_code == 201, resp.text
    return resp.json()


# ---------------------------------------------------------------------------
# Items CRUD
# ---------------------------------------------------------------------------


def test_create_clothing_item(admin_client):
    response = admin_client.post(
        "/api/v1/clothing/items",
        json={
            "clothing_type": "jacke",
            "size": "L",
            "name": "Winter",
            "min_quantity": 2,
        },
    )
    assert response.status_code == 201
    data = response.json()
    assert data["clothing_type"] == "jacke"
    assert data["size"] == "L"
    assert data["name"] == "Winter"
    assert data["current_quantity"] == 0
    assert data["stock_status"] == "out"


def test_create_rejects_invalid_type(admin_client):
    response = admin_client.post(
        "/api/v1/clothing/items",
        json={"clothing_type": "hose", "size": "M"},
    )
    assert response.status_code == 422


def test_create_rejects_duplicate_type_size_name(admin_client):
    _create_item(admin_client, clothing_type="weste", size="M", name="Warn")
    dup = admin_client.post(
        "/api/v1/clothing/items",
        json={"clothing_type": "weste", "size": "M", "name": "Warn"},
    )
    assert dup.status_code == 400


def test_list_items_page(admin_client):
    _create_item(admin_client, clothing_type="weste", size="L")
    response = admin_client.get("/api/v1/clothing/items")
    assert response.status_code == 200
    data = response.json()
    assert "items" in data
    assert "total" in data
    assert data["total"] >= 1


def test_list_filters_by_type_and_status(admin_client):
    item = _create_item(admin_client, clothing_type="handschuhe", size="S", min_quantity=5)
    admin_client.post(
        "/api/v1/clothing/receive",
        json={"item_id": item["id"], "quantity": 3},
    )

    by_type = admin_client.get("/api/v1/clothing/items", params={"clothing_type": "handschuhe"})
    assert by_type.status_code == 200
    assert all(i["clothing_type"] == "handschuhe" for i in by_type.json()["items"])

    low = admin_client.get("/api/v1/clothing/items", params={"stock_status": "low"})
    assert low.status_code == 200
    assert any(i["id"] == item["id"] for i in low.json()["items"])


def test_update_item_name_and_min(admin_client):
    item = _create_item(admin_client, clothing_type="jacke", size="XL")
    updated = admin_client.put(
        f"/api/v1/clothing/items/{item['id']}",
        json={"name": "Sommer", "min_quantity": 4},
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "Sommer"
    assert updated.json()["min_quantity"] == 4


def test_update_blocks_type_change_after_transactions(admin_client):
    item = _create_item(admin_client, clothing_type="stiefel", size="42")
    admin_client.post(
        "/api/v1/clothing/receive",
        json={"item_id": item["id"], "quantity": 1},
    )
    blocked = admin_client.put(
        f"/api/v1/clothing/items/{item['id']}",
        json={"clothing_type": "jacke"},
    )
    assert blocked.status_code == 400


def test_delete_soft_deactivates(admin_client):
    item = _create_item(admin_client, clothing_type="jacke", size="S")
    deleted = admin_client.delete(f"/api/v1/clothing/items/{item['id']}")
    assert deleted.status_code == 200

    listed = admin_client.get("/api/v1/clothing/items", params={"active": 1})
    assert all(i["id"] != item["id"] for i in listed.json()["items"])

    inactive = admin_client.get("/api/v1/clothing/items", params={"active": 0})
    assert any(i["id"] == item["id"] and i["is_active"] == 0 for i in inactive.json()["items"])


def test_lager_user_cannot_delete(lager_client):
    item = _create_item(lager_client, clothing_type="jacke", size="M")
    resp = lager_client.delete(f"/api/v1/clothing/items/{item['id']}")
    assert resp.status_code == 403


# ---------------------------------------------------------------------------
# Movements
# ---------------------------------------------------------------------------


def test_receive_issue_return_flow(admin_client, sample_fahrer):
    item = _create_item(admin_client, clothing_type="handschuhe", size="M")
    item_id = item["id"]

    receive = admin_client.post(
        "/api/v1/clothing/receive",
        json={"item_id": item_id, "quantity": 10, "comment": "Lieferung"},
    )
    assert receive.status_code == 200
    assert receive.json()["quantity_after"] == 10
    assert "transaction_id" in receive.json()

    issue = admin_client.post(
        "/api/v1/clothing/issue",
        json={
            "item_id": item_id,
            "fahrer_id": sample_fahrer.id_fahrer,
            "quantity": 2,
        },
    )
    assert issue.status_code == 200
    assert issue.json()["quantity_after"] == 8

    ret = admin_client.post(
        "/api/v1/clothing/return",
        json={
            "item_id": item_id,
            "fahrer_id": sample_fahrer.id_fahrer,
            "quantity": 1,
        },
    )
    assert ret.status_code == 200
    assert ret.json()["quantity_after"] == 9

    journal = admin_client.get(
        "/api/v1/clothing/transactions",
        params={"fahrer_id": sample_fahrer.id_fahrer},
    )
    assert journal.status_code == 200
    rows = journal.json()
    assert len(rows) >= 2
    assert any(r["transaction_type"] == "ISSUE" for r in rows)
    assert any(r["fahrer_lastname"] == "Muster" for r in rows)


def test_issue_rejects_overdraw(admin_client, sample_fahrer):
    item = _create_item(admin_client, clothing_type="stiefel", size="42")
    admin_client.post(
        "/api/v1/clothing/receive",
        json={"item_id": item["id"], "quantity": 1},
    )
    over = admin_client.post(
        "/api/v1/clothing/issue",
        json={
            "item_id": item["id"],
            "fahrer_id": sample_fahrer.id_fahrer,
            "quantity": 5,
        },
    )
    assert over.status_code == 400


def test_issue_rejects_unknown_fahrer(admin_client):
    item = _create_item(admin_client, clothing_type="jacke", size="L")
    admin_client.post(
        "/api/v1/clothing/receive",
        json={"item_id": item["id"], "quantity": 5},
    )
    missing = admin_client.post(
        "/api/v1/clothing/issue",
        json={"item_id": item["id"], "fahrer_id": 999999, "quantity": 1},
    )
    assert missing.status_code == 404


def test_adjust_plus_and_minus(admin_client):
    item = _create_item(admin_client, clothing_type="weste", size="L")
    plus = admin_client.post(
        "/api/v1/clothing/adjust",
        json={
            "item_id": item["id"],
            "type": "ADJUSTMENT_PLUS",
            "quantity": 5,
            "comment": "Inventur +",
        },
    )
    assert plus.status_code == 200
    assert plus.json()["quantity_after"] == 5

    minus = admin_client.post(
        "/api/v1/clothing/adjust",
        json={
            "item_id": item["id"],
            "type": "ADJUSTMENT_MINUS",
            "quantity": 2,
            "comment": "Inventur −",
        },
    )
    assert minus.status_code == 200
    assert minus.json()["quantity_after"] == 3


def test_adjust_requires_comment(admin_client):
    item = _create_item(admin_client, clothing_type="jacke", size="M")
    resp = admin_client.post(
        "/api/v1/clothing/adjust",
        json={
            "item_id": item["id"],
            "type": "ADJUSTMENT_PLUS",
            "quantity": 1,
            "comment": "   ",
        },
    )
    assert resp.status_code == 422


def test_delete_transaction_rolls_back_stock(admin_client, sample_fahrer):
    item = _create_item(admin_client, clothing_type="handschuhe", size="L")
    admin_client.post(
        "/api/v1/clothing/receive",
        json={"item_id": item["id"], "quantity": 10},
    )
    issue = admin_client.post(
        "/api/v1/clothing/issue",
        json={
            "item_id": item["id"],
            "fahrer_id": sample_fahrer.id_fahrer,
            "quantity": 3,
        },
    )
    tx_id = issue.json()["transaction_id"]

    deleted = admin_client.delete(f"/api/v1/clothing/transactions/{tx_id}")
    assert deleted.status_code == 200

    listed = admin_client.get("/api/v1/clothing/items", params={"search": "handschuhe"})
    restored = next(i for i in listed.json()["items"] if i["id"] == item["id"])
    assert restored["current_quantity"] == 10


def test_unauthenticated_rejected(client):
    resp = client.get("/api/v1/clothing/items")
    assert resp.status_code in (401, 403)
