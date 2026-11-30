from datetime import date

import pytest

from app.errors import BusinessError, business_rules
from app.migrate import migrate
from tests.factories import set_today


def test_migrate_is_idempotent(conn):
    assert migrate(conn) == []


def test_app_today_can_be_pinned_per_transaction(conn):
    assert isinstance(conn.execute("SELECT app_today() AS d").fetchone()["d"], date)
    set_today(conn, date(2026, 11, 4))
    assert conn.execute("SELECT app_today() AS d").fetchone()["d"] == date(2026, 11, 4)


def test_formatting_functions(conn):
    row = conn.execute(
        "SELECT fmt_vnd(1500000) AS money,"
        " fmt_slot(tstzrange('2026-11-03 18:00+07', '2026-11-03 19:00+07')) AS slot,"
        " fmt_span(tstzrange('2026-11-06 08:00+07', '2026-11-06 12:00+07')) AS span"
    ).fetchone()
    assert row == {
        "money": "1.500.000 ₫",
        "slot": "18:00–19:00 ngày 03/11/2026",
        "span": "từ 08:00 06/11/2026 đến 12:00 06/11/2026",
    }


def test_trigger_messages_become_business_errors(conn):
    with pytest.raises(BusinessError, match="^Lỗi thử nghiệm$"):
        with business_rules(), conn.transaction():
            conn.execute("DO $$ BEGIN RAISE EXCEPTION 'Lỗi thử nghiệm'; END $$")
    # the connection is still usable after the savepoint rollback
    assert conn.execute("SELECT 1 AS one").fetchone()["one"] == 1
