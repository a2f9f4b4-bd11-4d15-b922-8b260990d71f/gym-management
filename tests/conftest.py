import psycopg
import pytest
from fastapi.testclient import TestClient

from app import config, db
from app.migrate import migrate
from app.seed import SEED_PASSWORD
from app.services import auth
from tests import factories


def _split(url: str) -> tuple[str, str]:
    base, name = url.rsplit("/", 1)
    return base + "/postgres", name.split("?")[0]


@pytest.fixture(scope="session")
def database_url() -> str:
    """Fresh, fully migrated test database once per test run."""
    admin_url, name = _split(config.TEST_DATABASE_URL)
    if not name.endswith("_test"):
        raise pytest.UsageError(
            f'Refusing to drop and recreate database "{name}": TEST_DATABASE_URL must name a database ending in "_test".')
    with psycopg.connect(admin_url, autocommit=True) as admin:
        admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        admin.execute(f'CREATE DATABASE "{name}"')
    with db.connect(config.TEST_DATABASE_URL) as connection:
        migrate(connection)
        connection.commit()
    return config.TEST_DATABASE_URL


@pytest.fixture
def conn(database_url):
    """A connection whose whole test runs in one transaction that is rolled back."""
    with db.connect(database_url) as connection:
        connection.execute("SELECT 1")  # open the outer transaction so conn.transaction() uses savepoints
        yield connection
        connection.rollback()


@pytest.fixture
def committed_url(database_url):
    """For tests that need several connections to see committed data. Wipes all business data afterwards."""
    yield database_url
    with db.connect(database_url) as connection:
        connection.execute("TRUNCATE person, package, room, app_user RESTART IDENTITY CASCADE")
        connection.commit()


@pytest.fixture
def app(conn):
    from app.web.deps import get_conn
    from app.web.main import create_app

    application = create_app("postgresql://unused-in-tests")
    application.dependency_overrides[get_conn] = lambda: conn
    return application


def _signed_in(app, username: str, password: str) -> TestClient:
    client = TestClient(app)
    resp = client.post("/login", data={"username": username, "password": password}, follow_redirects=False)
    assert resp.status_code == 303, resp.text
    return client


@pytest.fixture
def login(app, conn):
    def _login(role: str = "manager") -> TestClient:
        staff_id = None
        if role == "trainer":
            staff_id = factories.trainer(conn, "HLV Đăng Nhập")
        elif role == "receptionist":
            staff_id = factories.staff(conn, "receptionist", "Lễ Tân Đăng Nhập")
        username = f"{role}{factories.unique()}"
        auth.create_user(conn, username=username, password="matkhau123", role=role, staff_person_id=staff_id)
        client = _signed_in(app, username, "matkhau123")
        client.staff_person_id = staff_id
        return client
    return _login


@pytest.fixture
def client_as(app):
    return lambda username: _signed_in(app, username, SEED_PASSWORD)
