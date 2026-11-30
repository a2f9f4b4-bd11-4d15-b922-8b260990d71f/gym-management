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


from app.services import people  # noqa: E402


def member(conn, name: str = "Hội viên Test") -> int:
    return people.create_member(conn, full_name=name, phone=phone())


def staff(conn, staff_type: str, name: str | None = None, specialty: str | None = None) -> int:
    return people.create_staff(conn, full_name=name or f"Nhân viên {unique()}", phone=phone(),
                               staff_type=staff_type, specialty=specialty)


def trainer(conn, name: str = "HLV Test") -> int:
    return staff(conn, "trainer", name, "Yoga")


def technician(conn, name: str = "KTV Test") -> int:
    return staff(conn, "technician", name)
