from datetime import date
from decimal import Decimal

import psycopg
import pytest

from app.errors import BusinessError
from app.services import packages
from tests import factories as f


def test_package_rules(conn):
    with pytest.raises(BusinessError, match="Giá gói phải lớn hơn 0"):
        packages.create_package(conn, name="X", price=0, cycle_months=1)
    with pytest.raises(BusinessError, match="Chu kỳ thanh toán"):
        packages.create_package(conn, name="X", price=100, cycle_months=2)
    pid = packages.create_package(conn, name="Cơ bản", price=500000, cycle_months=1)
    with pytest.raises(psycopg.errors.RaiseException, match="chu kỳ"):
        with conn.transaction():
            conn.execute("UPDATE package SET cycle_months = 3 WHERE id = %s", (pid,))


def test_subscribing_creates_exactly_the_first_invoice(conn):
    sub = f.subscription(conn, start=date(2026, 11, 4), price=500000)
    rows = conn.execute(
        "SELECT period_index, period_start, period_end, due_date, amount FROM invoice WHERE subscription_id = %s",
        (sub,)).fetchall()
    assert rows == [{"period_index": 0, "period_start": date(2026, 11, 4), "period_end": date(2026, 12, 3),
                     "due_date": date(2026, 11, 11), "amount": Decimal("500000")}]


def test_month_end_start_gives_contiguous_periods(conn):
    starts = [conn.execute("SELECT period_start_for('2026-01-31', 1, %s::int) AS d", (k,)).fetchone()["d"]
              for k in range(4)]
    assert starts == [date(2026, 1, 31), date(2026, 2, 28), date(2026, 3, 31), date(2026, 4, 30)]

    def index(start, cycle, as_of):
        return conn.execute("SELECT period_index_at(%s::date, %s::int, %s::date) AS k",
                            (start, cycle, as_of)).fetchone()["k"]

    assert index("2026-01-31", 1, "2026-02-27") == 0
    assert index("2026-01-31", 1, "2026-02-28") == 1
    assert index("2026-01-31", 1, "2026-03-30") == 1
    assert index("2026-01-31", 1, "2026-03-31") == 2
    assert index("2026-01-31", 3, "2026-04-29") == 0
    assert index("2026-01-31", 3, "2026-04-30") == 1
    assert index("2026-01-31", 12, "2026-01-01") == 0   # before start -> first period


def test_one_active_subscription_per_member(conn):
    m = f.member(conn)
    pkg = f.package(conn)
    first = packages.subscribe(conn, member_id=m, package_id=pkg, start_date=date(2026, 11, 1))
    with pytest.raises(BusinessError, match="đã có một gói đang hiệu lực"):
        packages.subscribe(conn, member_id=m, package_id=pkg, start_date=date(2026, 11, 1))
    packages.end_subscription(conn, first)
    packages.subscribe(conn, member_id=m, package_id=pkg, start_date=date(2026, 11, 2))


def test_pause_resume_end_transitions(conn):
    f.set_today(conn, date(2026, 11, 4))
    sub = f.subscription(conn, start=date(2026, 11, 1))
    packages.pause_subscription(conn, sub)
    assert packages.get_subscription(conn, sub)["status"] == "paused"
    with pytest.raises(BusinessError, match="Chỉ tạm dừng"):
        packages.pause_subscription(conn, sub)
    packages.resume_subscription(conn, sub)
    packages.end_subscription(conn, sub)
    ended = packages.get_subscription(conn, sub)
    assert (ended["status"], ended["ended_on"]) == ("ended", date(2026, 11, 4))
    with pytest.raises(BusinessError):
        packages.resume_subscription(conn, sub)
    with pytest.raises(psycopg.errors.RaiseException, match="không thể mở lại"):
        with conn.transaction():
            conn.execute("UPDATE subscription SET status = 'active', ended_on = NULL WHERE id = %s", (sub,))


def test_cannot_resume_while_another_package_is_active(conn):
    m = f.member(conn)
    old = f.subscription(conn, start=date(2026, 10, 1), member=m)
    packages.pause_subscription(conn, old)
    f.subscription(conn, start=date(2026, 11, 1), member=m)
    with pytest.raises(BusinessError, match="đã có một gói đang hiệu lực"):
        packages.resume_subscription(conn, old)


def test_inactive_package_cannot_be_sold(conn):
    pkg = f.package(conn)
    packages.update_package(conn, pkg, name="Cũ", price=500000, is_active=False)
    with pytest.raises(BusinessError, match="ngừng bán"):
        packages.subscribe(conn, member_id=f.member(conn), package_id=pkg, start_date=date(2026, 11, 1))


def test_invoice_amount_is_frozen_at_creation(conn):
    m = f.member(conn)
    pkg = f.package(conn, price=500000)
    sub = packages.subscribe(conn, member_id=m, package_id=pkg, start_date=date(2026, 11, 1))
    packages.update_package(conn, pkg, name="Cơ bản", price=600000, is_active=True)
    assert conn.execute("SELECT amount FROM invoice WHERE subscription_id = %s", (sub,)).fetchone()["amount"] == 500000
    with pytest.raises(psycopg.errors.RaiseException, match="Không được sửa hóa đơn"):
        with conn.transaction():
            conn.execute("UPDATE invoice SET amount = 1 WHERE subscription_id = %s", (sub,))
    # a hand-written INSERT cannot choose its own amount or dates
    conn.execute("INSERT INTO invoice (subscription_id, period_index, period_start, period_end, amount, due_date)"
                 " VALUES (%s, 1, '2000-01-01', '2000-01-02', 1, '2000-01-03')", (sub,))
    row = conn.execute("SELECT period_start, amount, due_date FROM invoice WHERE subscription_id = %s"
                       " AND period_index = 1", (sub,)).fetchone()
    assert row == {"period_start": date(2026, 12, 1), "amount": Decimal("600000"), "due_date": date(2026, 12, 8)}


def test_oversized_amount_is_a_business_error(conn):
    with pytest.raises(BusinessError, match=r"^Số tiền quá lớn\.$"):
        packages.create_package(conn, name="Gói khổng lồ", price=10**13, cycle_months=1)
