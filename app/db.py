import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app import config


def _kwargs(autocommit: bool) -> dict:
    return {"row_factory": dict_row, "autocommit": autocommit, "options": f"-c timezone={config.TZ}"}


def connect(url: str | None = None, *, autocommit: bool = False) -> psycopg.Connection:
    return psycopg.connect(url or config.DATABASE_URL, **_kwargs(autocommit))


_pools: dict[str, ConnectionPool] = {}


def get_pool(url: str) -> ConnectionPool:
    """Autocommit pool: each `with conn.transaction()` in a service is a real, committed transaction."""
    if url not in _pools:
        _pools[url] = ConnectionPool(url, kwargs=_kwargs(autocommit=True), min_size=1, max_size=10, open=True)
    return _pools[url]
