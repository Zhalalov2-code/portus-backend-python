import pytest
from app.models.reference import Department

@pytest.fixture
def test_department(db_session):
    dept = Department(name="IT Department")
    db_session.add(dept)
    db_session.commit()
    db_session.refresh(dept)
    return dept

def test_create_task(admin_client, test_department):
    response = admin_client.post("/api/v1/tasks", json={
        "title": "Fix server",
        "description": "Server is down",
        "department_id": test_department.id,
        "urgency": "high",
        "importance": "critical",
        "status": "new"
    })
    
    assert response.status_code == 201
    data = response.json()
    assert data["title"] == "Fix server"
    assert data["department_id"] == test_department.id
    assert data["status"] == "new"

def test_get_tasks(admin_client, test_department):
    # Ensure there's a task
    admin_client.post("/api/v1/tasks", json={
        "title": "Task 1",
        "department_id": test_department.id
    })
    
    response = admin_client.get("/api/v1/tasks")
    assert response.status_code == 200
    assert isinstance(response.json(), list)
    assert len(response.json()) >= 1

def test_update_task(admin_client, test_department):
    create_resp = admin_client.post("/api/v1/tasks", json={
        "title": "To Update",
        "department_id": test_department.id
    })
    task_id = create_resp.json()["id"]

    update_resp = admin_client.put(f"/api/v1/tasks/{task_id}", json={
        "status": "done"
    })
    
    assert update_resp.status_code == 200
    assert update_resp.json()["status"] == "done"

def test_delete_task(admin_client, test_department):
    create_resp = admin_client.post("/api/v1/tasks", json={
        "title": "To Delete",
        "department_id": test_department.id
    })
    task_id = create_resp.json()["id"]

    delete_resp = admin_client.delete(f"/api/v1/tasks/{task_id}")
    assert delete_resp.status_code == 200

    # Ensure it's deleted
    get_resp = admin_client.get(f"/api/v1/tasks/{task_id}")
    assert get_resp.status_code == 404
