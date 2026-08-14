import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import get_db, Base
import app.models as _models  # Ensures all models are loaded for Base.metadata
from app.main import app

# Disable Redis rate limiter in Auth to use in-process fallback
import app.api.v1.endpoints.auth as auth_mod
auth_mod._redis_disabled = True

# Mock the Redis broadcaster globally for all tests
from app.services.redis_broadcaster import broadcaster
async def mock_init(): pass
async def mock_close(): pass
async def mock_publish(*args, **kwargs): pass
def mock_publish_sync(*args, **kwargs): pass
broadcaster.init = mock_init
broadcaster.close = mock_close
broadcaster.publish = mock_publish
broadcaster.publish_sync = mock_publish_sync

SQLALCHEMY_DATABASE_URL = "sqlite:///:memory:"

# Create an in-memory SQLite engine
engine = create_engine(
    SQLALCHEMY_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# The WebSocket handler opens its own session via `SessionLocal()` (it can't
# use `Depends(get_db)` for the resolve step without holding a pool
# connection open for the whole socket lifetime), which bypasses the
# `app.dependency_overrides[get_db]` override below. Patch the name where
# it's actually used so the handler sees the same test database — StaticPool
# means every session shares the one in-memory connection, so data committed
# via `db_session` or `issue_token` is visible here too.
import app.api.v1.endpoints.websockets as _websockets_mod
_websockets_mod.SessionLocal = TestingSessionLocal

@pytest.fixture(scope="session", autouse=True)
def setup_test_db():
    """Create all tables in the SQLite database before running tests."""
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)

@pytest.fixture(scope="function")
def db_session():
    """Provides a transactional database session for each test."""
    connection = engine.connect()
    transaction = connection.begin()
    session = TestingSessionLocal(bind=connection)
    
    yield session
    
    session.close()
    transaction.rollback()
    connection.close()

class PrefixTestClient:
    def __init__(self, client):
        self._client = client
    def _p(self, url):
        return f"/portusAdminApi{url}" if str(url).startswith("/") else url
    def get(self, url, **kw): return self._client.get(self._p(url), **kw)
    def post(self, url, **kw): return self._client.post(self._p(url), **kw)
    def put(self, url, **kw): return self._client.put(self._p(url), **kw)
    def delete(self, url, **kw): return self._client.delete(self._p(url), **kw)
    def patch(self, url, **kw): return self._client.patch(self._p(url), **kw)
    def websocket_connect(self, url, **kw): return self._client.websocket_connect(self._p(url), **kw)
    @property
    def headers(self): return self._client.headers

@pytest.fixture(scope="function")
def client(db_session):
    """Provides a TestClient with the database dependency overridden."""
    def override_get_db():
        yield db_session
        
    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield PrefixTestClient(test_client)
    app.dependency_overrides.clear()

from app.models.user import User
from app.core.security import get_password_hash, issue_token

@pytest.fixture(scope="function")
def admin_user(db_session):
    """Creates and returns an admin user in the database."""
    user = User(
        username="testadmin",
        password=get_password_hash("secret123"),
        name="Admin",
        lastname="User",
        role="admin"
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user

@pytest.fixture(scope="function")
def admin_client(client, db_session, admin_user):
    """
    Provides a TestClient authenticated as the admin user.

    Reuses the `client` fixture's TestClient instead of opening a second one:
    entering a second `with TestClient(app)` re-runs the app's lifespan, and
    since the job scheduler is a module-level singleton, the second
    `scheduler.start()` raises SchedulerAlreadyRunningError. No test uses both
    `client` and `admin_client` together, so mutating headers here is safe.
    """
    token = issue_token(db_session, subject_type="user", subject_id=admin_user.id)
    client.headers.update({"Authorization": f"Bearer {token}"})
    yield client
