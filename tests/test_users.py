from app.models.user import User

def test_get_users_unauthorized(client):
    response = client.get("/api/v1/users")
    assert response.status_code == 401

def test_get_users_authorized(admin_client, admin_user):
    response = admin_client.get("/api/v1/users")
    assert response.status_code == 200
    data = response.json()
    assert len(data) >= 1
    assert data[0]["username"] == admin_user.username

def test_create_user(admin_client, db_session):
    response = admin_client.post("/api/v1/users", json={
        "username": "newuser",
        "password": "password123",
        "name": "New",
        "lastname": "User",
        "role": "dispo",
        "department_id": None,
        "vacation_days_per_year": 24,
        "modules": ["dispo", "tasks"]
    })
    
    assert response.status_code == 201
    data = response.json()
    assert data["username"] == "newuser"
    assert data["role"] == "dispo"
    assert "dispo" in data["modules"]

    # Verify in DB
    user_in_db = db_session.query(User).filter(User.username == "newuser").first()
    assert user_in_db is not None
    assert user_in_db.name == "New"


def test_create_user_default_mitarbeiter_role(admin_client, db_session):
    response = admin_client.post("/api/v1/users", json={
        "username": "worker_user",
        "password": "password123",
        "name": "Worker",
        "lastname": "Test",
        "role": "",  # Empty role sent from UI
    })
    assert response.status_code == 201
    data = response.json()
    assert data["role"] == "mitarbeiter"

    user_in_db = db_session.query(User).filter(User.username == "worker_user").first()
    assert user_in_db is not None
    assert user_in_db.role == "mitarbeiter"

def test_update_user(admin_client, db_session, admin_user):
    # Admin updates their own profile
    response = admin_client.put(f"/api/v1/users/{admin_user.id}", json={
        "name": "UpdatedName",
        "lastname": "UpdatedLastName"
    })
    
    assert response.status_code == 200
    data = response.json()
    assert data["name"] == "UpdatedName"

def test_delete_user(admin_client, db_session):
    # First create a user to delete
    response = admin_client.post("/api/v1/users", json={
        "username": "todelete",
        "password": "pwd",
        "name": "Delete",
        "lastname": "Me",
        "role": "lager"
    })
    user_id = response.json()["id"]

    # Now delete them
    delete_resp = admin_client.delete(f"/api/v1/users/{user_id}")
    assert delete_resp.status_code == 200

    # Verify deletion
    assert db_session.query(User).filter(User.id == user_id).first() is None
