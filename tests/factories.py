"""Small helpers that build test data through the real services. Extended task by task."""
import itertools
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

VN = ZoneInfo("Asia/Ho_Chi_Minh")
_seq = itertools.count(1)


def unique() -> int:
    return next(_seq)


def phone() -> str:
    return f"09{unique():08d}"


def at(day: date, hhmm: str) -> datetime:
    hour, minute = map(int, hhmm.split(":"))
    return datetime.combine(day, time(hour, minute), tzinfo=VN)


def set_today(conn, day: date) -> None:
    conn.execute("SELECT set_config('app.today', %s, true)", (day.isoformat(),))
