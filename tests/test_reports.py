from datetime import date
from decimal import Decimal

import pytest

from app.seed import seed
from app.services import billing, reports
from tests.factories import at

TODAY = date(2026, 11, 4)
WEEK = (date(2026, 11, 2), date(2026, 11, 8))


@pytest.fixture
def sample(conn):
    return seed(conn, TODAY)


def test_seed_state(conn, sample):
    assert billing.count_invoices(conn) == 7
    [debtor] = billing.list_debtors(conn)
    assert (debtor["full_name"], debtor["amount_owed"], debtor["days_overdue"], debtor["overdue_invoices"]) == (
        "Hoàng Thị Bình", Decimal("1000000"), 33, 2)
    statuses = {r["full_name"]: r["status"] for r in billing.list_invoices(conn) if r["full_name"] != "Hoàng Thị Bình"}
    assert statuses == {"Lê Văn An": "paid", "Đặng Thị Dung": "partial", "Trần Thị Lan": "paid",
                        "Bùi Văn Em": "paid", "Ngô Thị Giang": "paid"}


def test_revenue_by_package_and_month(conn, sample):
    rows = reports.revenue_by_package_month(conn, 2026)
    assert {(r["month"], r["package_name"], r["revenue"]) for r in rows} == {
        (date(2026, 10, 1), "Cơ bản 1 tháng", Decimal("1000000")),
        (date(2026, 10, 1), "VIP 12 tháng", Decimal("4800000")),
        (date(2026, 11, 1), "Cơ bản 1 tháng", Decimal("500000")),
        (date(2026, 11, 1), "Tiêu chuẩn 3 tháng", Decimal("600000")),
    }
    assert reports.revenue_by_package_month(conn, 2025) == []


def test_class_fill_rates(conn, sample):
    rows = reports.class_fill_rates(conn, *WEEK)
    assert [(r["class_name"], r["sessions"], r["enrolled"], r["capacity"], r["fill_rate"]) for r in rows] == [
        ("Yoga sáng", 1, 3, 3, Decimal("100.0")),
        ("Yoga tối", 2, 6, 20, Decimal("30.0")),
        ("Tăng cơ", 1, 1, 15, Decimal("6.7")),
    ]


def test_trainer_hours(conn, sample):
    rows = reports.trainer_hours(conn, *WEEK)
    assert [(r["trainer_name"], r["class_hours"], r["pt_hours"], r["total_hours"]) for r in rows] == [
        ("Nguyễn Văn Minh", Decimal("3.0"), Decimal("0.0"), Decimal("3.0")),
        ("Trần Thị Lan", Decimal("1.5"), Decimal("1.0"), Decimal("2.5")),
    ]


def test_busiest_slots(conn, sample):
    rows = reports.busiest_slots(conn, *WEEK)
    assert [(r["weekday"], r["hour"], r["attendees"]) for r in rows] == [(4, 18, 4), (1, 7, 3), (2, 18, 3), (1, 9, 1)]


def test_expiring_soon(conn, sample):
    [row] = reports.expiring_soon(conn)
    assert (row["full_name"], row["period_end"], row["days_left"]) == ("Ngô Thị Giang", date(2026, 11, 9), 5)


def test_free_rooms_respects_sessions_and_maintenance(conn, sample):
    tue = [r["name"] for r in reports.free_rooms(conn, at(date(2026, 11, 3), "18:00"), at(date(2026, 11, 3), "19:00"))]
    fri = [r["name"] for r in reports.free_rooms(conn, at(date(2026, 11, 6), "09:00"), at(date(2026, 11, 6), "10:00"))]
    assert tue == ["Phòng PT"]
    assert fri == ["Phòng PT", "Phòng Yoga"]
