from datetime import date

from app.services import maintenance, scheduling
from tests import factories as f

DAY = "2026-11-03"


def class_form(trainer, room, start="18:00", end="19:00", name="Yoga tối", capacity="10", day=DAY):
    return {
        "class_name": name, "trainer_id": str(trainer), "room_id": str(room), "day": day,
        "start": start, "end": end, "max_capacity": capacity,
    }


def test_manager_creates_room_and_class(login, conn):
    client = login("manager")
    resp = client.post("/rooms", data={"name": "Phòng Yoga", "capacity": "20"}, follow_redirects=False)
    assert resp.status_code == 303
    [room] = scheduling.list_rooms(conn)
    trainer = f.trainer(conn, "Nguyễn Văn Minh")
    assert "Nguyễn Văn Minh" in client.get("/sessions/new-class").text
    resp = client.post("/sessions/classes", data=class_form(trainer, room["id"]), follow_redirects=False)
    assert resp.status_code == 303
    page = client.get(resp.headers["location"]).text
    assert "Yoga tối" in page and "18:00–19:00" in page and "03/11/2026" in page and "còn 10 chỗ" in page


def test_conflicts_are_explained_and_cancel_frees_the_slot(login, conn):
    trainer, room = f.trainer(conn, "Nguyễn Văn Minh"), f.room(conn, "Phòng Yoga")
    client = login("manager")
    first = client.post("/sessions/classes", data=class_form(trainer, room), follow_redirects=False)
    assert first.status_code == 303
    session_path = first.headers["location"]
    resp = client.post("/sessions/classes", data=class_form(f.trainer(conn), room, "18:30", "19:30", "Pilates"))
    assert resp.status_code == 400
    assert "Phòng Yoga đã có lịch 18:00–19:00 ngày 03/11/2026 (Yoga tối)." in resp.text
    assert 'value="Pilates"' in resp.text
    client.post(f"{session_path}/cancel")
    again = client.post("/sessions/classes", data=class_form(f.trainer(conn), room, "18:30", "19:30", "Pilates"),
                        follow_redirects=False)
    assert again.status_code == 303


def test_bad_time_input_is_rejected_politely(login, conn):
    client = login("manager")
    trainer, room = f.trainer(conn), f.room(conn)
    resp = client.post("/sessions/classes", data=class_form(trainer, room, "18:00", "18:10"))
    assert resp.status_code == 400 and "30 đến 120 phút" in resp.text
    resp = client.post("/sessions/classes", data=class_form(trainer, room, "25:00", "26:00"))
    assert resp.status_code == 400 and "Giờ bắt đầu không hợp lệ" in resp.text


def test_maintenance_flow_and_room_history(login, conn):
    room, tech = f.room(conn, "Phòng Tạ"), f.technician(conn, "Phạm Văn Hùng")
    desk = login("receptionist")
    resp = desk.post("/maintenance/new", data={"room_id": str(room), "technician_id": str(tech),
                                               "start_day": DAY, "start_time": "08:00", "end_day": DAY,
                                               "end_time": "12:00", "description": "Bảo dưỡng máy"},
                     follow_redirects=False)
    assert resp.status_code == 303
    [ticket] = maintenance.list_tickets(conn, room_id=room)
    blocked = login("manager").post("/sessions/classes", data=class_form(f.trainer(conn), room, "09:00", "10:00"))
    assert blocked.status_code == 400
    assert "Phòng Tạ đang bảo trì từ 08:00 03/11/2026 đến 12:00 03/11/2026" in blocked.text
    desk.post(f"/maintenance/{ticket['id']}/complete")
    history = desk.get(f"/rooms/{room}").text
    assert "Bảo dưỡng máy" in history and "Hoàn thành" in history and "Phạm Văn Hùng" in history


def test_trainer_sees_only_own_session_and_no_money(login, conn):
    client = login("trainer")
    own = f.klass(conn, client.staff_person_id, f.room(conn), date(2026, 11, 3), "07:00", "08:00", name="Yoga sáng")
    other = f.klass(conn, f.trainer(conn), f.room(conn), date(2026, 11, 3), "07:00", "08:00", name="Tăng cơ")
    page = client.get(f"/sessions/{own}")
    assert page.status_code == 200 and "Yoga sáng" in page.text and "₫" not in page.text and "Hủy buổi" not in page.text
    assert client.get(f"/sessions/{other}").status_code == 403
    assert client.get("/rooms").status_code == 403


def test_room_create_and_edit_preserve_input_when_rejected(login, conn):
    client = login("manager")
    room = f.room(conn, "Phòng Yoga")
    created = client.post("/rooms", data={"name": "Phòng Tạ", "capacity": "0"})
    assert created.status_code == 400
    assert 'value="Phòng Tạ"' in created.text and 'value="0"' in created.text
    edited = client.post(f"/rooms/{room}/edit", data={"name": "Phòng Tạ", "capacity": "-1"})
    assert edited.status_code == 400
    assert 'value="Phòng Tạ"' in edited.text and 'value="-1"' in edited.text
    assert scheduling.get_room(conn, room)["name"] == "Phòng Yoga"

    saved = client.post(f"/rooms/{room}/edit", data={"name": "Phòng Tạ", "capacity": "25"}, follow_redirects=False)
    assert saved.status_code == 303
    assert "Phòng Tạ — 25 người" in client.get(saved.headers["location"]).text
    assert client.get("/rooms/999999").status_code == 404
    assert client.post("/rooms/999999/edit", data={"name": "Phòng Tạ", "capacity": "25"}).status_code == 404


def test_maintenance_filter_only_shows_selected_room(login, conn):
    desk = login("receptionist")
    technician = f.technician(conn)
    first_room = f.room(conn)
    for room, description in [(first_room, "Sửa cửa"), (f.room(conn), "Thay đèn")]:
        maintenance.create_ticket(conn, room_id=room, technician_id=technician,
                                  starts_at=f.at(date.fromisoformat(DAY), "08:00"),
                                  ends_at=f.at(date.fromisoformat(DAY), "12:00"), description=description)

    page = desk.get("/maintenance", params={"room_id": first_room})
    assert page.status_code == 200 and "Sửa cửa" in page.text and "Thay đèn" not in page.text
    page = desk.get("/maintenance", params={"room_id": ""})
    assert page.status_code == 200 and "Sửa cửa" in page.text and "Thay đèn" in page.text
    for invalid in ("abc", "²", "9" * 60):
        assert desk.get("/maintenance", params={"room_id": invalid}).status_code == 422


def test_overnight_session_shows_both_local_dates(login, conn):
    client = login("manager")
    resp = client.post("/sessions/classes",
                       data=class_form(f.trainer(conn), f.room(conn), "23:30", "00:30", "Yoga đêm"),
                       follow_redirects=False)
    assert resp.status_code == 303
    page = client.get(resp.headers["location"])
    assert "03/11/2026 23:30" in page.text and "04/11/2026 00:30" in page.text
