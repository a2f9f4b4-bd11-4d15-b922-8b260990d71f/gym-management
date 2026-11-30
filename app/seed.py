"""Deterministic sample data, relative to `today`, so demos always look current.

Acceptance tests call seed(conn, date(2026, 11, 4)) and assert hand-computed numbers (see the plan, Task 7).
The caller owns the transaction (the CLI commits; tests roll back).
"""
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.services import auth, billing, maintenance, packages, people, scheduling

VN = ZoneInfo("Asia/Ho_Chi_Minh")
SEED_PASSWORD = "matkhau123"


def _at(day: date, hhmm: str) -> datetime:
    hour, minute = map(int, hhmm.split(":"))
    return datetime.combine(day, time(hour, minute), tzinfo=VN)


def seed(conn, today: date) -> dict[str, int]:
    conn.execute("SELECT set_config('app.today', %s, true)", (today.isoformat(),))
    ids: dict[str, int] = {}
    monday = today - timedelta(days=today.weekday())

    def weekday(n: int) -> date:
        return monday + timedelta(days=n)

    def ago(n: int) -> date:
        return today - timedelta(days=n)

    # Staff and logins
    ids["hoa"] = people.create_staff(conn, full_name="Đỗ Thị Hoa", phone="0900000001", staff_type="receptionist")
    ids["minh"] = people.create_staff(conn, full_name="Nguyễn Văn Minh", phone="0900000002",
                                      staff_type="trainer", specialty="Yoga")
    ids["lan"] = people.create_staff(conn, full_name="Trần Thị Lan", phone="0900000003",
                                     staff_type="trainer", specialty="Tăng cơ")
    ids["hung"] = people.create_staff(conn, full_name="Phạm Văn Hùng", phone="0900000004", staff_type="technician")
    auth.create_user(conn, username="quanly", password=SEED_PASSWORD, role="manager")
    auth.create_user(conn, username="letan", password=SEED_PASSWORD, role="receptionist", staff_person_id=ids["hoa"])
    auth.create_user(conn, username="hlv.minh", password=SEED_PASSWORD, role="trainer", staff_person_id=ids["minh"])
    auth.create_user(conn, username="hlv.lan", password=SEED_PASSWORD, role="trainer", staff_person_id=ids["lan"])

    # Packages
    ids["pkg_basic"] = packages.create_package(conn, name="Cơ bản 1 tháng", price=500000, cycle_months=1)
    ids["pkg_std"] = packages.create_package(conn, name="Tiêu chuẩn 3 tháng", price=1350000, cycle_months=3)
    ids["pkg_vip"] = packages.create_package(conn, name="VIP 12 tháng", price=4800000, cycle_months=12)

    # Members (Lan is staff and member: FR-03)
    for key, name, phone in [("an", "Lê Văn An", "0911000001"), ("binh", "Hoàng Thị Bình", "0911000002"),
                             ("cuong", "Vũ Văn Cường", "0911000003"), ("dung", "Đặng Thị Dung", "0911000004"),
                             ("em", "Bùi Văn Em", "0911000005"), ("giang", "Ngô Thị Giang", "0911000006")]:
        ids[key] = people.create_member(conn, full_name=name, phone=phone)
    people.make_member(conn, ids["lan"])

    def sell(member: str, pkg: str, start_days_ago: int, paid=None, method="cash", paid_days_ago=0) -> None:
        sub = packages.subscribe(conn, member_id=ids[member], package_id=ids[pkg], start_date=ago(start_days_ago))
        if paid:
            invoice_id = conn.execute("SELECT id FROM invoice WHERE subscription_id = %s AND period_index = 0",
                                      (sub,)).fetchone()["id"]
            billing.record_payment(conn, invoice_id=invoice_id, amount=paid, method=method,
                                   paid_at=_at(ago(paid_days_ago), "10:00"))

    sell("an", "pkg_basic", 10, 500000, "cash", 9)
    sell("binh", "pkg_basic", 40)                               # never paid -> in debt
    sell("dung", "pkg_std", 5, 600000, "transfer", 0)           # partial
    sell("lan", "pkg_vip", 30, 4800000, "card", 30)
    sell("em", "pkg_basic", 1, 500000, "cash", 0)
    sell("giang", "pkg_basic", 25, 500000, "cash", 25)          # current period ends in 5 days
    billing.run_billing(conn, today)

    # Rooms
    ids["room_yoga"] = scheduling.create_room(conn, name="Phòng Yoga", capacity=20)
    ids["room_weights"] = scheduling.create_room(conn, name="Phòng Tạ", capacity=30)
    ids["room_pt"] = scheduling.create_room(conn, name="Phòng PT", capacity=2)

    # This week's sessions
    def klass(key, name, trainer, room, day, start, end, cap):
        ids[key] = scheduling.create_class(conn, class_name=name, trainer_id=ids[trainer], room_id=ids[room],
                                           starts_at=_at(day, start), ends_at=_at(day, end), max_capacity=cap)

    klass("s1", "Yoga sáng", "minh", "room_yoga", weekday(0), "07:00", "08:00", 3)
    klass("s2", "Yoga tối", "minh", "room_yoga", weekday(1), "18:00", "19:00", 10)
    klass("s3", "Tăng cơ", "lan", "room_weights", weekday(1), "18:00", "19:30", 15)
    klass("s4", "Yoga tối", "minh", "room_yoga", weekday(3), "18:00", "19:00", 10)
    ids["p1"] = scheduling.book_pt(conn, member_id=ids["an"], trainer_id=ids["lan"], room_id=ids["room_pt"],
                                   starts_at=_at(weekday(0), "09:00"), ends_at=_at(weekday(0), "10:00"))
    for session, members in [("s1", ["an", "dung", "em"]), ("s2", ["an", "dung"]), ("s3", ["em"]),
                             ("s4", ["an", "dung", "em", "lan"])]:
        for member in members:
            scheduling.enroll(conn, session_id=ids[session], member_id=ids[member])

    # Maintenance
    ids["ticket_done"] = maintenance.create_ticket(
        conn, room_id=ids["room_yoga"], technician_id=ids["hung"], starts_at=_at(ago(15), "13:00"),
        ends_at=_at(ago(15), "17:00"), description="Thay gương")
    maintenance.complete_ticket(conn, ids["ticket_done"])
    ids["ticket_open"] = maintenance.create_ticket(
        conn, room_id=ids["room_weights"], technician_id=ids["hung"], starts_at=_at(weekday(4), "08:00"),
        ends_at=_at(weekday(4), "12:00"), description="Bảo dưỡng máy chạy bộ")
    return ids
