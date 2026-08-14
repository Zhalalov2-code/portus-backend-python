import pytest
from starlette.websockets import WebSocketDisconnect
from app.core.security import issue_token

def test_websocket_unauthorized(client):
    # No token: the server rejects the handshake itself (never accepts the
    # socket), so entering the context manager raises immediately rather than
    # succeeding and then disconnecting on the first read.
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws"):
            pass

def test_websocket_authorized(client, db_session, admin_user):
    token = issue_token(db_session, subject_type="user", subject_id=admin_user.id)
    
    # Connect with token in query params or headers, depending on implementation
    # Example using query param (assuming standard practice):
    with client.websocket_connect(f"/ws?token={token}") as websocket:
        # Just verifying the connection opens successfully
        assert websocket is not None
