import threading
import time
from datetime import date, timedelta

import psycopg
import pytest

from app import db
from app.errors import BusinessError
from app.services import maintenance, people, scheduling
from tests import factories as f

DAY = date(2026, 11, 3)


def test_back_to_back_sessions_are_allowed(conn):
    t, r = f.trainer(conn), f.room(conn)
    f.klass(conn, t, r, DAY, "18:00", "19:00")
    f.klass(conn, t, r, DAY, "19:00", "20:00")


def test_trainer_double_booking_is_rejected_with_details(conn):
    t = f.trainer(conn, "Nguyễn Văn Minh")
    f.klass(conn, t, f.room(conn), DAY, "18:00", "19:00", name="Yoga tối")
    with pytest.raises(BusinessError) as err:
        f.klass(conn, t, f.room(conn), DAY, "18:30", "19:30", name="Pilates")
    assert str(err.value) == "HLV Nguyễn Văn Minh đã có lịch 18:00–19:00 ngày 03/11/2026 (Yoga tối)."


def test_room_double_booking_is_rejected_with_details(conn):
    r = f.room(conn, "Phòng Yoga")
    f.klass(conn, f.trainer(conn), r, DAY, "18:00", "19:00", name="Yoga tối")
    with pytest.raises(BusinessError) as err:
        f.klass(conn, f.trainer(conn, "Trần Thị Lan"), r, DAY, "17:30", "18:30", name="Kickboxing")
    assert str(err.value) == "Phòng Yoga đã có lịch 18:00–19:00 ngày 03/11/2026 (Yoga tối)."


def test_cancelled_session_frees_the_slot(conn):
    t, r = f.trainer(conn), f.room(conn)
    old = f.klass(conn, t, r, DAY, "18:00", "19:00")
    scheduling.cancel_session(conn, old)
    f.klass(conn, t, r, DAY, "18:00", "19:00")
    assert scheduling.get_session(conn, old)["status"] == "cancelled"
    with pytest.raises(BusinessError, match="đã được hủy"):
        scheduling.cancel_session(conn, old)


@pytest.mark.parametrize("end,ok", [("18:29", False), ("18:30", True), ("20:00", True), ("20:01", False)])
def test_duration_must_be_30_to_120_minutes(conn, end, ok):
    t, r = f.trainer(conn), f.room(conn)
    if ok:
        f.klass(conn, t, r, DAY, "18:00", end)
    else:
        with pytest.raises(BusinessError, match="30 đến 120 phút"):
            f.klass(conn, t, r, DAY, "18:00", end)


def test_class_size_cannot_exceed_room_capacity(conn):
    r = f.room(conn, "Phòng Nhỏ", capacity=20)
    with pytest.raises(BusinessError, match=r"^Sĩ số tối đa 25 vượt sức chứa của Phòng Nhỏ \(20 người\)\.$"):
        f.klass(conn, f.trainer(conn), r, DAY, "18:00", "19:00", capacity=25)


def test_only_trainers_can_teach(conn):
    with pytest.raises(BusinessError, match="không phải huấn luyện viên"):
        f.klass(conn, f.staff(conn, "receptionist"), f.room(conn), DAY, "18:00", "19:00")


def test_scheduled_sessions_are_immutable_and_cancel_is_final(conn):
    sid = f.klass(conn, f.trainer(conn), f.room(conn), DAY, "18:00", "19:00")
    with pytest.raises(psycopg.errors.RaiseException, match="hãy hủy và tạo buổi mới"):
        with conn.transaction():
            conn.execute("UPDATE training_session SET starts_at = starts_at + interval '1 hour' WHERE id = %s", (sid,))
    scheduling.cancel_session(conn, sid)
    with pytest.raises(psycopg.errors.RaiseException, match="không thể khôi phục"):
        with conn.transaction():
            conn.execute("UPDATE training_session SET status = 'scheduled' WHERE id = %s", (sid,))
    with pytest.raises(psycopg.errors.RaiseException):
        with conn.transaction():
            conn.execute("DELETE FROM training_session WHERE id = %s", (sid,))


def test_rules_hold_for_hand_written_sql(conn):
    t, r = f.trainer(conn, "Nguyễn Văn Minh"), f.room(conn)
    f.klass(conn, t, r, DAY, "18:00", "19:00")
    with pytest.raises(psycopg.errors.RaiseException, match="HLV Nguyễn Văn Minh đã có lịch"):
        with conn.transaction():
            conn.execute(
                "INSERT INTO training_session (kind, class_name, trainer_id, room_id, starts_at, ends_at, max_capacity)"
                " VALUES ('class', 'Lậu', %s, %s, %s, %s, 5)", (t, f.room(conn), f.at(DAY, "18:15"), f.at(DAY, "18:45")))


def test_exclusion_constraint_backstops_the_trigger(conn):
    t = f.trainer(conn)
    f.klass(conn, t, f.room(conn), DAY, "18:00", "19:00")
    conn.execute("ALTER TABLE training_session DISABLE TRIGGER session_before_insert")   # rolled back after test
    with pytest.raises(BusinessError, match="vừa được xếp trùng giờ"):
        f.klass(conn, t, f.room(conn), DAY, "18:30", "19:30")


def test_times_are_vietnam_local_regardless_of_connection_timezone(conn):
    t = f.trainer(conn, "Nguyễn Văn Minh")
    sid = f.klass(conn, t, f.room(conn), DAY, "18:00", "19:00")
    conn.execute("SET LOCAL timezone = 'UTC'")
    assert scheduling.get_session(conn, sid)["starts_at"].astimezone(f.VN).strftime("%H:%M") == "18:00"
    with pytest.raises(BusinessError, match="18:00–19:00 ngày 03/11/2026"):
        f.klass(conn, t, f.room(conn), DAY, "18:15", "18:45")


def test_sessions_crossing_midnight_still_conflict(conn):
    t = f.trainer(conn)
    f.klass(conn, t, f.room(conn), DAY, "23:30", "00:30")
    with pytest.raises(BusinessError, match="23:30–00:30 ngày 03/11/2026"):
        f.klass(conn, t, f.room(conn), DAY + timedelta(days=1), "00:00", "01:00")


def test_list_sessions_filters_by_week_trainer_and_room(conn):
    t1, t2, r = f.trainer(conn), f.trainer(conn), f.room(conn)
    a = f.klass(conn, t1, r, DAY, "07:00", "08:00", name="A")
    b = f.klass(conn, t2, r, DAY, "09:00", "10:00", name="B")
    f.klass(conn, t1, r, DAY + timedelta(days=7), "07:00", "08:00", name="Tuần sau")
    week = dict(start=f.at(date(2026, 11, 2), "00:00"), end=f.at(date(2026, 11, 9), "00:00"))
    assert [s["id"] for s in scheduling.list_sessions(conn, **week)] == [a, b]
    assert [s["id"] for s in scheduling.list_sessions(conn, **week, trainer_id=t2)] == [b]
    assert [s["title"] for s in scheduling.list_sessions(conn, **week, room_id=r)] == ["A", "B"]


def test_trainer_type_change_blocked_by_upcoming_classes(conn):
    f.set_today(conn, DAY)
    t, r = f.trainer(conn, "Lê Văn Hùng"), f.room(conn)
    f.klass(conn, t, r, DAY - timedelta(days=1), "18:00", "19:00", name="Hôm qua")   # past: does not block
    cancelled = f.klass(conn, t, r, DAY + timedelta(days=2), "18:00", "19:00", name="Đã hủy")
    scheduling.cancel_session(conn, cancelled)                                      # cancelled: does not block
    f.klass(conn, t, r, DAY, "07:00", "08:00", name="Sáng nay")
    f.klass(conn, t, r, DAY + timedelta(days=1), "18:00", "19:00", name="Ngày mai")
    with pytest.raises(BusinessError, match=r"^Không thể đổi loại nhân viên của Lê Văn Hùng: "
                                            r"còn 2 buổi dạy sắp tới\.$"):
        people.update_staff(conn, t, staff_type="technician")
    f.set_today(conn, DAY + timedelta(days=2))
    people.update_staff(conn, t, staff_type="technician")                           # nothing upcoming any more
    assert people.get_person(conn, t)["staff_type"] == "technician"


def test_technician_type_change_blocked_by_open_ticket(conn):
    tech = f.technician(conn, "Võ Văn Kỹ")
    ticket = maintenance.create_ticket(conn, room_id=f.room(conn), technician_id=tech, starts_at=f.at(DAY, "08:00"),
                                       ends_at=f.at(DAY, "12:00"), description="Sửa điều hòa")
    with pytest.raises(BusinessError, match=r"^Không thể đổi loại nhân viên của Võ Văn Kỹ: "
                                            r"1 phiếu bảo trì đang mở\.$"):
        people.update_staff(conn, tech, staff_type="receptionist")
    with pytest.raises(psycopg.errors.RaiseException, match="phiếu bảo trì đang mở"):
        with conn.transaction():
            conn.execute("UPDATE staff SET staff_type = 'trainer' WHERE person_id = %s", (tech,))
    maintenance.complete_ticket(conn, ticket)
    people.update_staff(conn, tech, staff_type="receptionist")
    assert people.get_person(conn, tech)["staff_type"] == "receptionist"


def test_room_capacity_change_waits_for_concurrent_session_insert(committed_url):
    day = date(2030, 5, 6)
    with db.connect(committed_url) as setup:
        f.set_today(setup, date(2026, 11, 4))
        trainer, room = f.trainer(setup), f.room(setup, capacity=20)
        setup.commit()
    first, second = db.connect(committed_url), db.connect(committed_url)
    try:
        first.execute(
            "INSERT INTO training_session (kind, class_name, trainer_id, room_id, starts_at, ends_at, max_capacity)"
            " VALUES ('class', 'Lớn', %s, %s, %s, %s, 20)", (trainer, room, f.at(day, "18:00"), f.at(day, "19:00")))
        outcome = {}

        def shrink():
            try:
                second.execute("UPDATE room SET capacity = 10 WHERE id = %s", (room,))
                second.commit()
                outcome["result"] = "committed"
            except psycopg.Error as exc:
                second.rollback()
                outcome["result"] = exc

        worker = threading.Thread(target=shrink)
        worker.start()
        time.sleep(0.5)
        assert worker.is_alive(), "capacity change must wait for the session insert"
        first.commit()
        worker.join(timeout=10)
        assert isinstance(outcome["result"], psycopg.errors.RaiseException)
        assert "Không thể giảm sức chứa" in str(outcome["result"])
    finally:
        first.close()
        second.close()
