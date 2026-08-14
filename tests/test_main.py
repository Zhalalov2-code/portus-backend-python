# tests/test_main.py

def test_health_check(client):
    """Тест проверяет, что эндпоинт /health отдает 200 OK и статус healthy."""
    response = client.get("/health")
    
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert "app" in data
