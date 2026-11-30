import time
from datetime import date, datetime, timedelta

import pytest

from app.services import billing, reports, scheduling
from tests import factories as f


@pytest.mark.slow
def test_calendar_and_reports_under_one_second_with_a_year_of_data(conn):
    f.set_today(conn, date(2026, 1, 1))
    trainers = [f.trainer(conn, f"HLV {i}") for i in range(2)]
    rooms = [f.room(conn, f"Phòng P{i}", capacity=30) for i in range(2)]
    pkg = f.package(conn)
    conn.execute(
        "WITH p AS (INSERT INTO person (full_name, phone)"
        "           SELECT 'Hội viên ' || g, '08' || lpad(g::text, 8, '0') FROM generate_series(1, 500) g"
        "           RETURNING id)"
        " INSERT INTO member (person_id) SELECT id FROM p")
    conn.execute("INSERT INTO subscription (member_id, package_id, start_date)"
                 " SELECT person_id, %s, '2026-01-01' FROM member", (pkg,))
    conn.execute(
        "INSERT INTO training_session (kind, class_name, trainer_id, room_id, starts_at, ends_at, max_capacity)"
        " SELECT 'class', 'Lớp ' || slot, (%(t)s::bigint[])[r + 1], (%(r)s::bigint[])[r + 1],"
        "        make_timestamptz(2026, 1, 1, 6 + slot * 2, 0, 0, 'Asia/Ho_Chi_Minh') + d * interval '1 day',"
        "        make_timestamptz(2026, 1, 1, 7 + slot * 2, 0, 0, 'Asia/Ho_Chi_Minh') + d * interval '1 day', 20"
        " FROM generate_series(0, 364) d, generate_series(0, 6) slot, generate_series(0, 1) r",
        {"t": trainers, "r": rooms})
    conn.execute(
        "INSERT INTO enrollment (session_id, member_id)"
        " SELECT s.id, m.ids[((s.rn * 5 + j) %% 250) + s.half * 250 + 1]"
        " FROM (SELECT id, CASE WHEN room_id = %(r0)s THEN 0 ELSE 1 END AS half,"
        "              row_number() OVER (PARTITION BY room_id ORDER BY starts_at) - 1 AS rn"
        "       FROM training_session) s,"
        "      generate_series(0, 4) j,"
        "      (SELECT array_agg(person_id ORDER BY person_id) AS ids FROM member) m",
        {"r0": rooms[0]})
    assert conn.execute("SELECT count(*) AS n FROM training_session").fetchone()["n"] == 5110
    assert conn.execute("SELECT count(*) AS n FROM enrollment WHERE status = 'active'").fetchone()["n"] == 25550
    for month in range(1, 13):
        billing.run_billing(conn, date(2026, month, 1))
    conn.execute(
        "INSERT INTO payment (invoice_id, amount, method, paid_at)"
        " SELECT i.id, i.amount, 'cash', (i.period_start + 2)::timestamp AT TIME ZONE 'Asia/Ho_Chi_Minh' + interval '10 hours'"
        " FROM invoice i JOIN subscription s ON s.id = i.subscription_id WHERE s.member_id % 10 <> 0")
    assert conn.execute("SELECT count(*) AS n FROM invoice").fetchone()["n"] >= 6000
    conn.execute("ANALYZE")
    f.set_today(conn, date(2026, 6, 15))
    week = datetime(2026, 3, 2, tzinfo=f.VN)
    year = (date(2026, 1, 1), date(2026, 12, 31))
    checks = {
        "week view": lambda: scheduling.list_sessions(conn, start=week, end=week + timedelta(days=7)),
        "trainer week": lambda: scheduling.list_sessions(conn, start=week, end=week + timedelta(days=7),
                                                         trainer_id=trainers[0]),
        "revenue": lambda: reports.revenue_by_package_month(conn, 2026),
        "fill rates": lambda: reports.class_fill_rates(conn, *year),
        "trainer hours": lambda: reports.trainer_hours(conn, *year),
        "busiest": lambda: reports.busiest_slots(conn, *year),
        "expiring": lambda: reports.expiring_soon(conn),
        "free rooms": lambda: reports.free_rooms(conn, week, week + timedelta(hours=1)),
        "debtors": lambda: billing.list_debtors(conn),
    }
    timings = {}
    for name, run in checks.items():
        started = time.perf_counter()
        result = run()
        timings[name] = time.perf_counter() - started
        if name == "revenue":
            assert {r["month"] for r in result} == {date(2026, m, 1) for m in range(1, 13)}
        if name == "debtors":
            assert result
    print("\nTimings (s):", {k: round(v, 3) for k, v in timings.items()})
    slow = {k: round(v, 2) for k, v in timings.items() if v >= 1.0}
    assert not slow, f"checks over 1 s: {slow}"
