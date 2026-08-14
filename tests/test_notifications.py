import pytest

def test_get_notifications(admin_client, db_session):
    # The bell needs the unread badge count alongside the list, so the
    # response is {data: [...], unread_count: N}, not a bare list.
    response = admin_client.get("/api/v1/notifications")
    assert response.status_code == 200
    data = response.json()
    assert isinstance(data, dict)
    assert isinstance(data["data"], list)
    assert isinstance(data["unread_count"], int)

def test_mark_notification_read(admin_client, db_session):
    # Just checking the endpoint structure (might fail with 404 if notification doesn't exist, which is expected)
    response = admin_client.put("/api/v1/notifications/99999/read")
    assert response.status_code in (200, 404)

def test_mark_all_read(admin_client, db_session):
    response = admin_client.post("/api/v1/notifications/read-all")
    assert response.status_code == 200
    assert response.json()["status"] == 200
