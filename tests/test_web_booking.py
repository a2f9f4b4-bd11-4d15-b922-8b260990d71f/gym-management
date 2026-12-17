from datetime import date

from app.services import people, scheduling
from tests import factories as f

TODAY = date(2026, 11, 2)
DAY = date(2026, 11, 3)


def phone_of(conn, person_id):
    return people.get_person(conn, person_id)["phone"]


def pt_form(conn, member, trainer, room, start, end):
    return {"member_phone": phone_of(conn, member), "trainer_id": str(trainer), "room_id": str(room),
            "day": DAY.isoformat(), "start": start, "end": end}


def test_book_pt_and_trainer_conflict(login, conn):
    f.set_today(conn, TODAY)
    minh, pt_room = f.trainer(conn, "Nguyễn Văn Minh"), f.room(conn, "Phòng PT", 2)
    f.klass(conn, minh, f.room(conn), DAY, "18:00", "19:00", name="Yoga tối")
    an = f.eligible_member(conn, TODAY, "Lê Văn An")
    client = login("receptionist")
    assert "Đặt buổi PT" in client.get("/sessions/new-pt").text
    resp = client.post("/sessions/pt", data=pt_form(conn, an, minh, pt_room, "18:30", "19:30"))
    assert resp.status_code == 400
    assert "HLV Nguyễn Văn Minh đã có lịch 18:00–19:00 ngày 03/11/2026 (Yoga tối)." in resp.text
    ok = client.post("/sessions/pt", data=pt_form(conn, an, minh, pt_room, "19:00", "20:00"), follow_redirects=False)
    assert ok.status_code == 303
    assert "PT với Lê Văn An" in client.get(ok.headers["location"]).text


def test_pt_requires_a_known_member(login, conn):
    resp = login("receptionist").post("/sessions/pt", data={
        "member_phone": "0999999999", "trainer_id": str(f.trainer(conn)), "room_id": str(f.room(conn)),
        "day": DAY.isoformat(), "start": "07:00", "end": "08:00"})
    assert resp.status_code == 400 and "Không tìm thấy hội viên" in resp.text


def test_enroll_by_phone_until_full_and_unenroll(login, conn):
    f.set_today(conn, TODAY)
    session = f.klass(conn, f.trainer(conn), f.room(conn), DAY, "07:00", "08:00", name="Yoga sáng", capacity=1)
    a, b = f.eligible_member(conn, TODAY, "A"), f.eligible_member(conn, TODAY, "B")
    client = login("receptionist")
    page = client.get(f"/sessions/{session}")
    assert f'action="/sessions/{session}/enrollments"' in page.text
    page = client.post(f"/sessions/{session}/enrollments", data={"member_phone": phone_of(conn, a)}).text
    assert "Đã ghi danh" in page and "còn 0 chỗ" in page
    page = client.post(f"/sessions/{session}/enrollments", data={"member_phone": phone_of(conn, b)}).text
    assert "Lớp Yoga sáng đã đủ 1 người." in page
    [row] = [r for r in scheduling.session_roster(conn, session) if r["status"] == "active"]
    cancel_path = f"/enrollments/{row['enrollment_id']}/cancel"
    assert f'action="{cancel_path}"' in page
    page = client.post(cancel_path).text
    assert "Đã hủy ghi danh" in page and "còn 1 chỗ" in page
    assert f'action="{cancel_path}"' not in page


def test_enrollment_rejects_member_without_package(login, conn):
    f.set_today(conn, TODAY)
    session = f.klass(conn, f.trainer(conn), f.room(conn), DAY, "07:00", "08:00")
    nobody = f.member(conn, "Vũ Văn Cường")
    page = login("receptionist").post(f"/sessions/{session}/enrollments",
                                      data={"member_phone": phone_of(conn, nobody)}).text
    assert "Hội viên Vũ Văn Cường không có gói tập đang hiệu lực." in page
