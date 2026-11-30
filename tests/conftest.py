import psycopg
import pytest

from app import config, db
from app.migrate import migrate


def _split(url: str) -> tuple[str, str]:
    base, name = url.rsplit("/", 1)
    return base + "/postgres", name.split("?")[0]


@pytest.fixture(scope="session")
def database_url() -> str:
    """Fresh, fully migrated test database once per test run."""
    admin_url, name = _split(config.TEST_DATABASE_URL)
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
        connection.execute("TRUNCATE person, package, room RESTART IDENTITY CASCADE")
        connection.commit()
