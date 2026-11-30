from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

VN = ZoneInfo("Asia/Ho_Chi_Minh")


def _bounds(start: date, end: date) -> dict:
    """Inclusive date range -> [start 00:00, end+1 00:00) in Vietnam time."""
    return {"start": datetime.combine(start, time(), tzinfo=VN),
            "end": datetime.combine(end + timedelta(days=1), time(), tzinfo=VN)}


def revenue_by_package_month(conn, year: int) -> list[dict]:
    return conn.execute(
        "SELECT date_trunc('month', p.paid_at AT TIME ZONE 'Asia/Ho_Chi_Minh')::date AS month,"
        "       pk.name AS package_name, sum(p.amount) AS revenue"
        " FROM payment p JOIN invoice i ON i.id = p.invoice_id"
        " JOIN subscription s ON s.id = i.subscription_id JOIN package pk ON pk.id = s.package_id"
        " WHERE p.paid_at >= %(start)s AND p.paid_at < %(end)s"
        " GROUP BY 1, 2 ORDER BY 1, 2",
        {"start": datetime(year, 1, 1, tzinfo=VN), "end": datetime(year + 1, 1, 1, tzinfo=VN)}).fetchall()


def class_fill_rates(conn, start: date, end: date) -> list[dict]:
    return conn.execute(
        "SELECT s.class_name, count(*)::int AS sessions, sum(e.n)::int AS enrolled,"
        "       sum(s.max_capacity)::int AS capacity,"
        "       round(100.0 * sum(e.n) / sum(s.max_capacity), 1) AS fill_rate"
        " FROM training_session s"
        " CROSS JOIN LATERAL (SELECT count(*) AS n FROM enrollment"
        "                     WHERE session_id = s.id AND status = 'active') e"
        " WHERE s.kind = 'class' AND s.status = 'scheduled' AND s.starts_at >= %(start)s AND s.starts_at < %(end)s"
        " GROUP BY s.class_name ORDER BY fill_rate DESC, s.class_name", _bounds(start, end)).fetchall()


def trainer_hours(conn, start: date, end: date) -> list[dict]:
    return conn.execute(
        "SELECT s.trainer_id, pe.full_name AS trainer_name,"
        "  round(COALESCE(sum(extract(epoch FROM s.ends_at - s.starts_at)) FILTER (WHERE s.kind = 'class'), 0) / 3600, 1)"
        "    AS class_hours,"
        "  round(COALESCE(sum(extract(epoch FROM s.ends_at - s.starts_at)) FILTER (WHERE s.kind = 'pt'), 0) / 3600, 1)"
        "    AS pt_hours,"
        "  round(sum(extract(epoch FROM s.ends_at - s.starts_at)) / 3600, 1) AS total_hours"
        " FROM training_session s JOIN person pe ON pe.id = s.trainer_id"
        " WHERE s.status = 'scheduled' AND s.starts_at >= %(start)s AND s.starts_at < %(end)s"
        " GROUP BY s.trainer_id, pe.full_name ORDER BY total_hours DESC, pe.full_name", _bounds(start, end)).fetchall()


def busiest_slots(conn, start: date, end: date, limit: int = 5) -> list[dict]:
    params = _bounds(start, end) | {"limit": limit}
    return conn.execute(
        "SELECT extract(isodow FROM s.starts_at AT TIME ZONE 'Asia/Ho_Chi_Minh')::int AS weekday,"
        "       extract(hour FROM s.starts_at AT TIME ZONE 'Asia/Ho_Chi_Minh')::int AS hour,"
        "       count(*)::int AS attendees"
        " FROM training_session s JOIN enrollment e ON e.session_id = s.id AND e.status = 'active'"
        " WHERE s.status = 'scheduled' AND s.starts_at >= %(start)s AND s.starts_at < %(end)s"
        " GROUP BY 1, 2 ORDER BY attendees DESC, weekday, hour LIMIT %(limit)s", params).fetchall()


def expiring_soon(conn, days: int = 7) -> list[dict]:
    return conn.execute(
        "SELECT sc.id AS subscription_id, sc.member_id, pe.full_name, pe.phone, sc.package_name,"
        "       sc.current_period_end AS period_end, sc.current_period_end - app_today() AS days_left"
        " FROM subscription_current sc JOIN person pe ON pe.id = sc.member_id"
        " WHERE sc.status = 'active' AND sc.current_period_end BETWEEN app_today() AND app_today() + %s::int"
        " ORDER BY sc.current_period_end, pe.full_name", (days,)).fetchall()


def free_rooms(conn, starts_at: datetime, ends_at: datetime) -> list[dict]:
    return conn.execute(
        "SELECT r.id, r.name, r.capacity FROM room r"
        " WHERE NOT EXISTS (SELECT 1 FROM training_session s WHERE s.room_id = r.id AND s.status = 'scheduled'"
        "                   AND s.period && tstzrange(%(s)s, %(e)s, '[)'))"
        "   AND NOT EXISTS (SELECT 1 FROM maintenance_ticket m WHERE m.room_id = r.id AND m.status = 'in_progress'"
        "                   AND m.period && tstzrange(%(s)s, %(e)s, '[)'))"
        " ORDER BY r.name", {"s": starts_at, "e": ends_at}).fetchall()
