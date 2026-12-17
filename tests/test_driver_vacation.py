import pytest
from datetime import date, timedelta
from app.models.driver_vacation import DriverVacation
from app.models.user import User
from app.models.fahrer import Fahrer
from app.core.security import get_password_hash, issue_token

today = date.today()
tomorrow = today + timedelta(days=1)
next_week = today + timedelta(days=7)
next_week_end = today + timedelta(days=14)

@pytest.fixture
def driver_user(db_session):
    user = User(
        username="driver1",
        password=get_password_hash("test"),
        name="Driver",
        lastname="One",
        role="driver"
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    fahrer = Fahrer(
        id_fahrer=user.id,
        driver_uid="D001",
        password="test",
        name="Driver",
        lastname="One",
        lkw="LKW1",
        chassi="CHASSI1"
    )
    db_session.add(fahrer)
    db_session.commit()
    return user

@pytest.fixture
def teamlead_user(db_session):
    user = User(
        username="teamlead1",
        password=get_password_hash("test"),
        name="Team",
        lastname="Lead",
        role="teamleiter"
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user

@pytest.fixture
def boss_user(db_session):
    user = User(
        username="boss1",
        password=get_password_hash("test"),
        name="The",
        lastname="Boss",
        role="owner"
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user

@pytest.fixture
def driver_token(db_session, driver_user):
    return issue_token(db_session, subject_type="fahrer", subject_id=driver_user.id)

@pytest.fixture
def teamlead_token(db_session, teamlead_user):
    return issue_token(db_session, subject_type="user", subject_id=teamlead_user.id)

@pytest.fixture
def boss_token(db_session, boss_user):
    return issue_token(db_session, subject_type="user", subject_id=boss_user.id)

def test_create_and_get_my_vacations(client, driver_token):
    headers = {"Authorization": f"Bearer {driver_token}"}
    payload = {
        "start_date": next_week.isoformat(),
        "end_date": next_week_end.isoformat(),
        "count_day_vacation": 5,
        "driver_comment": "Vacation test"
    }
    response = client.post("/api/v1/driver-vacations", json=payload, headers=headers)
    assert response.status_code == 201
    vacation_id = response.json()["id"]
    assert response.json()["driver_uid"] == "D001"

    # Test get_my_vacations
    response = client.get("/api/v1/driver-vacations/my-vacations", headers=headers)
    assert response.status_code == 200
    data = response.json()
    assert len(data) == 1
    assert data[0]["id"] == vacation_id

def test_rbac_get_all_vacations(client, driver_token, teamlead_token, boss_token):
    # Driver should get 200 but only approved vacations
    resp = client.get("/api/v1/driver-vacations/all-driver-vacation", headers={"Authorization": f"Bearer {driver_token}"})
    assert resp.status_code == 200
    for vac in resp.json():
        assert vac["status"] == "approved"

    # Teamlead should get 200 (sees everything)
    resp = client.get("/api/v1/driver-vacations/all-driver-vacation", headers={"Authorization": f"Bearer {teamlead_token}"})
    assert resp.status_code == 200

    # Boss should get 200
    resp = client.get("/api/v1/driver-vacations/all-driver-vacation", headers={"Authorization": f"Bearer {boss_token}"})
    assert resp.status_code == 200

def test_teamlead_decide_rbac(client, driver_token, teamlead_token, boss_token):
    # Setup vacation
    payload = {"start_date": next_week.isoformat(), "end_date": next_week_end.isoformat(), "count_day_vacation": 5, "driver_comment": ""}
    resp = client.post("/api/v1/driver-vacations", json=payload, headers={"Authorization": f"Bearer {driver_token}"})
    vac_id = resp.json()["id"]

    decision = {"action": "approve", "comment": "ok"}
    # Driver tries
    resp = client.post(f"/api/v1/driver-vacations/{vac_id}/teamlead_decision", json=decision, headers={"Authorization": f"Bearer {driver_token}"})
    assert resp.status_code == 403

    # Teamlead can do teamlead decision
    resp = client.post(f"/api/v1/driver-vacations/{vac_id}/teamlead_decision", json=decision, headers={"Authorization": f"Bearer {teamlead_token}"})
    assert resp.status_code == 200
    assert resp.json()["status"] == "pending_boss"

def test_boss_decide_rbac(client, driver_token, teamlead_token, boss_token):
    payload = {"start_date": (next_week + timedelta(days=30)).isoformat(), "end_date": (next_week_end + timedelta(days=30)).isoformat(), "count_day_vacation": 5, "driver_comment": ""}
    resp = client.post("/api/v1/driver-vacations", json=payload, headers={"Authorization": f"Bearer {driver_token}"})
    vac_id = resp.json()["id"]

    client.post(f"/api/v1/driver-vacations/{vac_id}/teamlead_decision", json={"action": "approve", "comment": "ok"}, headers={"Authorization": f"Bearer {teamlead_token}"})

    decision = {"action": "approve", "comment": "ok"}
    
    # Teamlead tries to do boss decision
    resp = client.post(f"/api/v1/driver-vacations/{vac_id}/boss-decision", json=decision, headers={"Authorization": f"Bearer {teamlead_token}"})
    assert resp.status_code == 403

    # Driver tries to do boss decision
    resp = client.post(f"/api/v1/driver-vacations/{vac_id}/boss-decision", json=decision, headers={"Authorization": f"Bearer {driver_token}"})
    assert resp.status_code == 403

    # Boss does decision
    resp = client.post(f"/api/v1/driver-vacations/{vac_id}/boss-decision", json=decision, headers={"Authorization": f"Bearer {boss_token}"})
    assert resp.status_code == 200
    assert resp.json()["status"] == "approved"

def test_reject_by_teamlead_and_boss(client, driver_token, teamlead_token, boss_token):
    # Test Teamlead Reject
    payload = {"start_date": (next_week + timedelta(days=60)).isoformat(), "end_date": (next_week_end + timedelta(days=60)).isoformat(), "count_day_vacation": 5, "driver_comment": ""}
    resp = client.post("/api/v1/driver-vacations", json=payload, headers={"Authorization": f"Bearer {driver_token}"})
    vac_id_1 = resp.json()["id"]

    resp = client.post(f"/api/v1/driver-vacations/{vac_id_1}/reject_by_teamleader", headers={"Authorization": f"Bearer {driver_token}"})
    assert resp.status_code == 403

    resp = client.post(f"/api/v1/driver-vacations/{vac_id_1}/reject_by_teamleader", headers={"Authorization": f"Bearer {teamlead_token}"})
    assert resp.status_code == 200
    assert resp.json()["status"] == "rejected_by_teamlead"

    # Test Boss Reject
    payload2 = {"start_date": (next_week + timedelta(days=90)).isoformat(), "end_date": (next_week_end + timedelta(days=90)).isoformat(), "count_day_vacation": 5, "driver_comment": ""}
    resp = client.post("/api/v1/driver-vacations", json=payload2, headers={"Authorization": f"Bearer {driver_token}"})
    vac_id_2 = resp.json()["id"]

    client.post(f"/api/v1/driver-vacations/{vac_id_2}/teamlead_decision", json={"action": "approve", "comment": "ok"}, headers={"Authorization": f"Bearer {teamlead_token}"})

    resp = client.post(f"/api/v1/driver-vacations/{vac_id_2}/reject_by_boss", headers={"Authorization": f"Bearer {teamlead_token}"})
    assert resp.status_code == 403

    resp = client.post(f"/api/v1/driver-vacations/{vac_id_2}/reject_by_boss", headers={"Authorization": f"Bearer {boss_token}"})
    assert resp.status_code == 200
    assert resp.json()["status"] == "rejected_by_boss"

def test_cancel_vacation(client, driver_token, teamlead_token, boss_token):
    payload = {"start_date": (next_week + timedelta(days=120)).isoformat(), "end_date": (next_week_end + timedelta(days=120)).isoformat(), "count_day_vacation": 5, "driver_comment": ""}
    resp = client.post("/api/v1/driver-vacations", json=payload, headers={"Authorization": f"Bearer {driver_token}"})
    vac_id = resp.json()["id"]

    # Needs to be approved to cancel
    client.post(f"/api/v1/driver-vacations/{vac_id}/teamlead_decision", json={"action": "approve", "comment": ""}, headers={"Authorization": f"Bearer {teamlead_token}"})
    client.post(f"/api/v1/driver-vacations/{vac_id}/boss-decision", json={"action": "approve", "comment": ""}, headers={"Authorization": f"Bearer {boss_token}"})

    # Another user shouldn't be able to cancel it
    # We'll just test that the owner can cancel it
    resp = client.post(f"/api/v1/driver-vacations/{vac_id}/cancel", headers={"Authorization": f"Bearer {driver_token}"})
    assert resp.status_code == 200
    assert resp.json()["status"] == "cancelled"

def test_edit_vacation(client, driver_token):
    payload = {"start_date": (next_week + timedelta(days=150)).isoformat(), "end_date": (next_week_end + timedelta(days=150)).isoformat(), "count_day_vacation": 5, "driver_comment": ""}
    resp = client.post("/api/v1/driver-vacations", json=payload, headers={"Authorization": f"Bearer {driver_token}"})
    vac_id = resp.json()["id"]

    edit_payload = {"start_date": (next_week + timedelta(days=151)).isoformat(), "end_date": (next_week_end + timedelta(days=151)).isoformat(), "count_day_vacation": 5, "driver_comment": "edited"}
    resp = client.put(f"/api/v1/driver-vacations/{vac_id}", json=edit_payload, headers={"Authorization": f"Bearer {driver_token}"})
    assert resp.status_code == 200
    
    # Check if edited
    resp = client.get("/api/v1/driver-vacations/my-vacations", headers={"Authorization": f"Bearer {driver_token}"})
    vac = next(v for v in resp.json() if v["id"] == vac_id)
    assert vac["driver_comment"] == "edited"

# ==========================================
# ТЕСТЫ ДЛЯ УДАЛЕНИЯ (DELETE) ОТПУСКА ВОДИТЕЛЯ
# ==========================================
def test_delete_driver_vacation_as_driver(client, driver_token):
    """
    Проверяем, что сам водитель может удалить свой отпуск.
    """
    # 1. Сначала создаем отпуск
    start = next_week + timedelta(days=200)
    end = start + timedelta(days=9)
    create_response = client.post(
        "/api/v1/driver-vacations",
        headers={"Authorization": f"Bearer {driver_token}"},
        json={
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
            "count_day_vacation": 10,
            "driver_comment": "Test delete"
        }
    )
    assert create_response.status_code == 201
    vacation_id = create_response.json()["id"]

    # 2. Пытаемся удалить
    delete_response = client.delete(
        f"/api/v1/driver-vacations/{vacation_id}",
        headers={"Authorization": f"Bearer {driver_token}"}
    )
    assert delete_response.status_code == 200

def test_delete_driver_vacation_as_manager(client, driver_token, teamlead_token):
    """
    Проверяем, что менеджер (owner / teamleiter) может удалить отпуск водителя.
    """
    start = next_week + timedelta(days=220)
    end = start + timedelta(days=4)
    create_response = client.post(
        "/api/v1/driver-vacations",
        headers={"Authorization": f"Bearer {driver_token}"},
        json={
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
            "count_day_vacation": 5,
            "driver_comment": "Test delete by manager"
        }
    )
    assert create_response.status_code == 201
    vacation_id = create_response.json()["id"]
    
    response = client.delete(
        f"/api/v1/driver-vacations/{vacation_id}",
        headers={"Authorization": f"Bearer {teamlead_token}"}
    )
    assert response.status_code == 200

def test_delete_non_existent_vacation(client, driver_token):
    """
    Проверяем поведение при удалении несуществующего отпуска (404).
    """
    response = client.delete(
        "/api/v1/driver-vacations/999999",
        headers={"Authorization": f"Bearer {driver_token}"}
    )
    assert response.status_code == 404

# ==========================================
# ТЕСТЫ ДЛЯ ТИПОВ ОТСУТСТВИЙ (ABSENCE_TYPE)
# ==========================================
def test_create_vacation_with_absence_type(client, driver_token):
    """
    Проверяем создание отпуска с кастомным absence_type (например, schulung, stundenausgleich, krank).
    """
    headers = {"Authorization": f"Bearer {driver_token}"}
    payload = {
        "start_date": (next_week + timedelta(days=180)).isoformat(),
        "end_date": (next_week_end + timedelta(days=180)).isoformat(),
        "count_day_vacation": 5,
        "driver_comment": "Schulung Event",
        "absence_type": "schulung"
    }
    response = client.post("/api/v1/driver-vacations", json=payload, headers=headers)
    assert response.status_code == 201
    data = response.json()
    assert data["absence_type"] == "schulung"
    vac_id = data["id"]

    # Проверяем в my-vacations
    resp = client.get("/api/v1/driver-vacations/my-vacations", headers=headers)
    assert resp.status_code == 200
    my_vac = next(v for v in resp.json() if v["id"] == vac_id)
    assert my_vac["absence_type"] == "schulung"

def test_create_vacation_default_absence_type(client, driver_token):
    """
    Если absence_type не передан, по умолчанию должен устанавливаться 'urlaub'.
    """
    headers = {"Authorization": f"Bearer {driver_token}"}
    payload = {
        "start_date": (next_week + timedelta(days=210)).isoformat(),
        "end_date": (next_week_end + timedelta(days=210)).isoformat(),
        "count_day_vacation": 5,
        "driver_comment": "Default type test"
    }
    response = client.post("/api/v1/driver-vacations", json=payload, headers=headers)
    assert response.status_code == 201
    data = response.json()
    assert data["absence_type"] == "urlaub"

def test_edit_vacation_absence_type(client, driver_token):
    """
    Проверяем изменение absence_type при редактировании отпуска.
    """
    headers = {"Authorization": f"Bearer {driver_token}"}
    payload = {
        "start_date": (next_week + timedelta(days=240)).isoformat(),
        "end_date": (next_week_end + timedelta(days=240)).isoformat(),
        "count_day_vacation": 5,
        "driver_comment": "Initial Urlaub",
        "absence_type": "urlaub"
    }
    create_resp = client.post("/api/v1/driver-vacations", json=payload, headers=headers)
    assert create_resp.status_code == 201
    vac_id = create_resp.json()["id"]

    # Редактируем тип на stundenausgleich
    edit_payload = {
        "start_date": (next_week + timedelta(days=240)).isoformat(),
        "end_date": (next_week_end + timedelta(days=240)).isoformat(),
        "count_day_vacation": 5,
        "driver_comment": "Changed to SA",
        "absence_type": "stundenausgleich"
    }
    edit_resp = client.put(f"/api/v1/driver-vacations/{vac_id}", json=edit_payload, headers=headers)
    assert edit_resp.status_code == 200
    assert edit_resp.json()["absence_type"] == "stundenausgleich"

