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


from app.services import packages as _packages  # noqa: E402


def package(conn, price=500000, cycle_months: int = 1, name: str | None = None) -> int:
    return _packages.create_package(conn, name=name or f"Gói {unique()}", price=price, cycle_months=cycle_months)


def subscription(conn, *, start: date, price=500000, cycle_months: int = 1, member: int | None = None) -> int:
    member_id = member if member is not None else globals()["member"](conn)
    return _packages.subscribe(conn, member_id=member_id, package_id=package(conn, price, cycle_months),
                               start_date=start)


from app.services import billing as _billing  # noqa: E402


def first_invoice(conn, subscription_id: int) -> int:
    return conn.execute("SELECT id FROM invoice WHERE subscription_id = %s ORDER BY period_index LIMIT 1",
                        (subscription_id,)).fetchone()["id"]


def pay_in_full(conn, invoice_id: int) -> None:
    remaining = _billing.get_invoice(conn, invoice_id)["remaining"]
    _billing.record_payment(conn, invoice_id=invoice_id, amount=remaining, method="cash")


def make_eligible(conn, member_id: int, today: date) -> int:
    sub = _packages.subscribe(conn, member_id=member_id, package_id=package(conn), start_date=today)
    pay_in_full(conn, first_invoice(conn, sub))
    return sub


def eligible_member(conn, today: date, name: str = "Hội viên Đủ ĐK") -> int:
    member_id = member(conn, name)
    make_eligible(conn, member_id, today)
    return member_id


from datetime import timedelta  # noqa: E402

from app.services import scheduling as _scheduling  # noqa: E402


def room(conn, name: str | None = None, capacity: int = 20) -> int:
    return _scheduling.create_room(conn, name=name or f"Phòng {unique()}", capacity=capacity)


def slot(day: date, start: str, end: str) -> tuple[datetime, datetime]:
    starts, ends = at(day, start), at(day, end)
    if ends <= starts:
        ends += timedelta(days=1)
    return starts, ends


def klass(conn, trainer: int, room: int, day: date, start: str, end: str,
          name: str = "Yoga tối", capacity: int = 10) -> int:
    starts, ends = slot(day, start, end)
    return _scheduling.create_class(conn, class_name=name, trainer_id=trainer, room_id=room,
                                    starts_at=starts, ends_at=ends, max_capacity=capacity)
