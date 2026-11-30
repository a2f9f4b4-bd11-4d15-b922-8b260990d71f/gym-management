import threading
import time
from datetime import date
from types import SimpleNamespace

import psycopg
import pytest

from app import db
from app.errors import BusinessError
from app.services import billing, packages, people, scheduling
from tests import factories as f

TODAY = date(2026, 11, 2)
DAY = date(2026, 11, 3)


@pytest.fixture
def setup(conn):
    f.set_today(conn, TODAY)
    trainer = f.trainer(conn, "Nguyễn Văn Minh")
    room = f.room(conn, "Phòng Yoga", capacity=20)
    yoga = f.klass(conn, trainer, room, DAY, "18:00", "19:00", name="Yoga tối", capacity=2)
    return SimpleNamespace(trainer=trainer, room=room, yoga=yoga, pt_room=f.room(conn, "Phòng PT", capacity=2))


def pt(conn, member, trainer, room, start, end, day=DAY):
    starts, ends = f.slot(day, start, end)
    return scheduling.book_pt(conn, member_id=member, trainer_id=trainer, room_id=room, starts_at=starts, ends_at=ends)


def test_enroll_until_full_then_reject(conn, setup):
    a, b, c = (f.eligible_member(conn, TODAY, n) for n in ("A", "B", "C"))
    scheduling.enroll(conn, session_id=setup.yoga, member_id=a)
    assert scheduling.get_session(conn, setup.yoga)["seats_left"] == 1
    scheduling.enroll(conn, session_id=setup.yoga, member_id=b)
    with pytest.raises(BusinessError, match=r"^Lớp Yoga tối đã đủ 2 người\.$"):
        scheduling.enroll(conn, session_id=setup.yoga, member_id=c)


def test_cancelling_an_enrollment_frees_the_seat(conn, setup):
    a, b, c = (f.eligible_member(conn, TODAY, n) for n in ("A", "B", "C"))
    first = scheduling.enroll(conn, session_id=setup.yoga, member_id=a)
    scheduling.enroll(conn, session_id=setup.yoga, member_id=b)
    scheduling.cancel_enrollment(conn, first)
    scheduling.enroll(conn, session_id=setup.yoga, member_id=c)
    roster = scheduling.session_roster(conn, setup.yoga)
    assert [(r["full_name"], r["status"]) for r in roster] == [("B", "active"), ("C", "active"), ("A", "cancelled")]
    with pytest.raises(BusinessError, match="đã được hủy"):
        scheduling.cancel_enrollment(conn, first)


def test_duplicate_enrollment_is_rejected(conn, setup):
    a = f.eligible_member(conn, TODAY, "Lê Văn An")
    scheduling.enroll(conn, session_id=setup.yoga, member_id=a)
    with pytest.raises(BusinessError, match="Hội viên Lê Văn An đã ghi danh buổi này"):
        scheduling.enroll(conn, session_id=setup.yoga, member_id=a)


def test_members_without_an_active_package_are_rejected(conn, setup):
    nobody = f.member(conn, "Vũ Văn Cường")
    with pytest.raises(BusinessError, match="Hội viên Vũ Văn Cường không có gói tập đang hiệu lực"):
        scheduling.enroll(conn, session_id=setup.yoga, member_id=nobody)
    paused = f.eligible_member(conn, TODAY, "Tạm Dừng")
    packages.pause_subscription(conn, packages.list_subscriptions(conn, paused)[0]["id"])
    with pytest.raises(BusinessError, match="không có gói tập đang hiệu lực"):
        scheduling.enroll(conn, session_id=setup.yoga, member_id=paused)
    future = f.member(conn, "Tương Lai")
    f.subscription(conn, start=date(2026, 12, 1), member=future)
    with pytest.raises(BusinessError, match="không có gói tập đang hiệu lực"):
        scheduling.enroll(conn, session_id=setup.yoga, member_id=future)


def test_member_in_debt_is_rejected(conn, setup):
    m = f.member(conn, "Hoàng Thị Bình")
    f.subscription(conn, start=date(2026, 10, 1), member=m)       # due 08/10, never paid
    billing.run_billing(conn, TODAY)                              # November invoice, not yet due
    with pytest.raises(BusinessError, match=r"Hội viên Hoàng Thị Bình đang nợ phí 500\.000 ₫ \(quá hạn 25 ngày\)"):
        scheduling.enroll(conn, session_id=setup.yoga, member_id=m)


def test_member_cannot_be_in_two_overlapping_sessions(conn, setup):
    m = f.eligible_member(conn, TODAY, "Lê Văn An")
    scheduling.enroll(conn, session_id=setup.yoga, member_id=m)
    with pytest.raises(BusinessError, match=r"^Hội viên Lê Văn An đã có lịch 18:00–19:00 ngày 03/11/2026 \(Yoga tối\)\.$"):
        pt(conn, m, f.trainer(conn), setup.pt_room, "18:30", "19:30")


def test_pt_booking_checks_the_trainer_and_creates_the_enrollment(conn, setup):
    m = f.eligible_member(conn, TODAY, "Lê Văn An")
    with pytest.raises(BusinessError, match=r"^HLV Nguyễn Văn Minh đã có lịch 18:00–19:00 ngày 03/11/2026 \(Yoga tối\)\.$"):
        pt(conn, m, setup.trainer, setup.pt_room, "18:30", "19:30")
    sid = pt(conn, m, setup.trainer, setup.pt_room, "19:00", "20:00")
    session = scheduling.get_session(conn, sid)
    assert (session["kind"], session["title"], session["enrolled_count"]) == ("pt", "PT với Lê Văn An", 1)
    assert [r["member_id"] for r in scheduling.session_roster(conn, sid)] == [m]
    assert [s["id"] for s in scheduling.member_sessions(conn, m, f.at(TODAY, "00:00"))] == [sid]


def test_pt_is_refused_for_debt_or_no_package(conn, setup):
    debtor = f.member(conn, "Hoàng Thị Bình")
    f.subscription(conn, start=date(2026, 10, 1), member=debtor)
    with pytest.raises(BusinessError, match="đang nợ phí"):
        pt(conn, debtor, setup.trainer, setup.pt_room, "09:00", "10:00")
    with pytest.raises(BusinessError, match="không có gói tập đang hiệu lực"):
        pt(conn, f.member(conn, "Vũ Văn Cường"), setup.trainer, setup.pt_room, "09:00", "10:00")
    day_sessions = scheduling.list_sessions(conn, start=f.at(DAY, "00:00"), end=f.at(DAY, "23:59"))
    assert [s["kind"] for s in day_sessions] == ["class"]        # rejected PT bookings left nothing behind


def test_cancelling_a_session_releases_its_members(conn, setup):
    m = f.eligible_member(conn, TODAY)
    scheduling.enroll(conn, session_id=setup.yoga, member_id=m)
    scheduling.cancel_session(conn, setup.yoga)
    assert [r["status"] for r in scheduling.session_roster(conn, setup.yoga)] == ["cancelled"]
    pt(conn, m, f.trainer(conn), setup.pt_room, "18:00", "19:00")      # slot is free for the member again


def test_pt_enrollment_cannot_be_cancelled_alone_and_pt_is_private(conn, setup):
    m = f.eligible_member(conn, TODAY)
    sid = pt(conn, m, setup.trainer, setup.pt_room, "07:00", "08:00")
    [row] = scheduling.session_roster(conn, sid)
    with pytest.raises(BusinessError, match="hãy hủy buổi PT"):
        scheduling.cancel_enrollment(conn, row["enrollment_id"])
    with pytest.raises(BusinessError, match="buổi PT của hội viên khác"):
        scheduling.enroll(conn, session_id=sid, member_id=f.eligible_member(conn, TODAY, "Khác"))


def test_cannot_enroll_into_a_cancelled_session(conn, setup):
    scheduling.cancel_session(conn, setup.yoga)
    with pytest.raises(BusinessError, match="đã bị hủy"):
        scheduling.enroll(conn, session_id=setup.yoga, member_id=f.eligible_member(conn, TODAY))


def test_trainer_who_is_also_a_member_cannot_double_book_themselves(conn, setup):
    lan = f.trainer(conn, "Trần Thị Lan")
    people.make_member(conn, lan)
    f.make_eligible(conn, lan, TODAY)
    f.klass(conn, lan, f.room(conn), DAY, "18:30", "20:00", name="Tăng cơ")
    with pytest.raises(BusinessError, match=r"^Hội viên Trần Thị Lan đang dạy buổi 18:30–20:00 ngày 03/11/2026 \(Tăng cơ\)\.$"):
        scheduling.enroll(conn, session_id=setup.yoga, member_id=lan)
    morning = f.klass(conn, setup.trainer, setup.room, DAY, "07:00", "08:00", name="Yoga sáng")
    scheduling.enroll(conn, session_id=morning, member_id=lan)
    with pytest.raises(BusinessError, match=r"^HLV Trần Thị Lan đã ghi danh tập buổi 07:00–08:00 ngày 03/11/2026 \(Yoga sáng\)\.$"):
        f.klass(conn, lan, f.room(conn), DAY, "07:30", "08:30", name="Tăng cơ sáng")


def test_trainer_cannot_enroll_in_the_class_they_teach(conn, setup):
    people.make_member(conn, setup.trainer)
    f.make_eligible(conn, setup.trainer, TODAY)
    with pytest.raises(BusinessError, match=r"^Hội viên Nguyễn Văn Minh đang dạy buổi 18:00–19:00 ngày 03/11/2026 \(Yoga tối\)\.$"):
        scheduling.enroll(conn, session_id=setup.yoga, member_id=setup.trainer)


def test_trainer_cannot_book_pt_with_themselves(conn, setup):
    people.make_member(conn, setup.trainer)
    f.make_eligible(conn, setup.trainer, TODAY)
    with pytest.raises(BusinessError, match=r"^HLV không thể đặt buổi PT với chính mình\.$"):
        pt(conn, setup.trainer, setup.trainer, setup.pt_room, "07:00", "08:00")


def test_last_seat_race_admits_only_one(committed_url):
    with db.connect(committed_url) as s:
        f.set_today(s, TODAY)
        session = f.klass(s, f.trainer(s), f.room(s), DAY, "18:00", "19:00", capacity=1)
        a, b = f.eligible_member(s, TODAY, "A"), f.eligible_member(s, TODAY, "B")
        s.commit()
    insert = "INSERT INTO enrollment (session_id, member_id) VALUES (%s, %s)"
    first, second = db.connect(committed_url), db.connect(committed_url)
    try:
        f.set_today(first, TODAY)
        f.set_today(second, TODAY)
        first.execute(insert, (session, a))           # holds the session row lock
        outcome = {}

        def enroll_second():
            try:
                second.execute(insert, (session, b))
                second.commit()
                outcome["result"] = "committed"
            except psycopg.Error as exc:
                second.rollback()
                outcome["result"] = exc

        worker = threading.Thread(target=enroll_second)
        worker.start()
        time.sleep(0.5)
        assert worker.is_alive()
        first.commit()
        worker.join(timeout=10)
        assert isinstance(outcome["result"], psycopg.errors.RaiseException)
        assert "đã đủ 1 người" in str(outcome["result"])
    finally:
        first.close()
        second.close()
