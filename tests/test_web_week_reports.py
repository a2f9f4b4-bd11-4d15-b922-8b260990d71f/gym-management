from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.seed import seed
from app.services import auth
from tests import factories

TODAY = date(2026, 11, 4)


def test_week_view_filters_by_trainer_and_room(login, conn):
    ids = seed(conn, TODAY)
    client = login("manager")
    page = client.get("/week", params={"week": "2026-11-04"}).text
    assert "02/11/2026" in page and "08/11/2026" in page
    assert "Yoga sáng" in page and "Tăng cơ" in page and "PT với Lê Văn An" in page
    by_trainer = client.get("/week", params={"week": "2026-11-02", "trainer_id": ids["lan"]}).text
    assert "Tăng cơ" in by_trainer and "Yoga sáng" not in by_trainer
    by_room = client.get("/week", params={"week": "2026-11-02", "room_id": ids["room_yoga"]}).text
    assert "Yoga tối" in by_room and "Tăng cơ" not in by_room
    assert "Yoga sáng" not in client.get("/week", params={"week": "2026-11-09"}).text


def test_trainer_week_is_forced_to_self(client_as, conn):
    ids = seed(conn, TODAY)
    page = client_as("hlv.minh").get("/week", params={
        "week": "2026-11-02", "trainer_id": ids["lan"], "room_id": ids["room_weights"],
    }).text
    assert "Yoga sáng" in page and "Tăng cơ" not in page
    assert 'name="trainer_id"' not in page and 'name="room_id"' not in page


def test_trainer_week_requires_a_linked_staff_id(client_as, conn, monkeypatch):
    seed(conn, TODAY)
    client = client_as("hlv.minh")
    get_user = auth.get_user

    def get_unlinked_user(conn, user_id):
        user = get_user(conn, user_id)
        return {**user, "staff_person_id": None}

    monkeypatch.setattr(auth, "get_user", get_unlinked_user)
    response = client.get("/week")
    assert response.status_code == 403
    assert "Yoga sáng" not in response.text


def test_calendar_week_uses_local_start_day_and_labels_overnight_end(login, conn):
    factories.set_today(conn, TODAY)
    conn.execute("SET LOCAL TIME ZONE 'UTC'")
    trainer = factories.trainer(conn)
    room = factories.room(conn)
    factories.klass(conn, trainer, room, date(2026, 11, 8), "23:30", "00:30", "Buổi qua đêm")
    factories.klass(conn, trainer, room, date(2026, 11, 9), "00:30", "01:00", "Buổi sáng thứ Hai")
    client = login("manager")

    sunday = client.get("/week?week=2026-11-08")
    assert sunday.status_code == 200
    assert "23:30–00:30" in sunday.text and "09/11/2026" in sunday.text
    assert "Buổi qua đêm" in sunday.text and "Buổi sáng thứ Hai" not in sunday.text
    monday = client.get("/week?week=2026-11-09")
    assert "Buổi sáng thứ Hai" in monday.text and "Buổi qua đêm" not in monday.text


@pytest.mark.parametrize("invalid_week", ["31/02/2026", "9999-12-31"])
def test_invalid_calendar_week_shows_default_and_error(login, conn, invalid_week):
    factories.set_today(conn, TODAY)
    response = login("manager").get("/week", params={"week": invalid_week})
    assert response.status_code == 200
    assert "không hợp lệ" in response.text and "02/11/2026" in response.text


def test_calendar_earliest_week_has_no_previous_link(login):
    response = login("manager").get("/week?week=0001-01-01")
    assert response.status_code == 200
    assert 'name="week" value="0001-01-01"' in response.text
    assert "Tuần trước" not in response.text


def test_calendar_handles_malformed_and_overflowing_filters(login, conn):
    seed(conn, TODAY)
    response = login("manager").get("/week", params={"trainer_id": "²", "room_id": "9223372036854775808"})
    assert response.status_code == 200
    assert "Yoga sáng" in response.text


def test_reports_page_shows_hand_computed_numbers(client_as, conn):
    seed(conn, TODAY)
    page = client_as("quanly").get("/reports", params={
        "year": "2026", "start": "2026-11-02", "end": "2026-11-08",
        "free_day": "2026-11-03", "free_start": "18:00", "free_end": "19:00"}).text
    for expected in ["1.000.000 ₫", "4.800.000 ₫", "600.000 ₫", "100.0%", "30.0%", "6.7%",
                     "Nguyễn Văn Minh", "3.0", "2.5", "Thứ Năm", "18:00", "Ngô Thị Giang", "09/11/2026", "Phòng PT"]:
        assert expected in page, expected
    assert "Phòng Tạ" not in page.split("Phòng trống")[1]


def test_reports_tolerate_bad_input(client_as, conn):
    seed(conn, TODAY)
    resp = client_as("quanly").get("/reports", params={"start": "31/02/2026"})
    assert resp.status_code == 200 and "không hợp lệ" in resp.text


@pytest.mark.parametrize("query,error", [
    ({"year": "hai nghìn"}, "Năm phải là số nguyên"),
    ({"year": "0"}, "Năm không hợp lệ"),
    ({"year": "9999"}, "Năm không hợp lệ"),
    ({"year": "9223372036854775808"}, "Năm không hợp lệ"),
    ({"start": "9999-12-30"}, "Đến ngày không hợp lệ"),
    ({"end": "9999-12-31"}, "Đến ngày không hợp lệ"),
    ({"free_day": "2026-11-03"}, "Nhập đủ ngày, giờ bắt đầu và giờ kết thúc"),
    ({"free_day": "31/02/2026", "free_start": "18:00", "free_end": "19:00"}, "Ngày không hợp lệ"),
    ({"free_day": "2026-11-03", "free_start": "18:00", "free_end": "24:00"}, "Giờ kết thúc không hợp lệ"),
    ({"free_day": "2026-11-03", "free_start": "18:00", "free_end": "18:00"}, "Giờ kết thúc phải sau giờ bắt đầu"),
    ({"free_day": "2026-11-03", "free_start": "19:00", "free_end": "18:00"}, "Giờ kết thúc phải sau giờ bắt đầu"),
])
def test_reports_show_validation_errors_without_room_results(login, conn, query, error):
    factories.set_today(conn, TODAY)
    response = login("manager").get("/reports", params=query)
    assert response.status_code == 200
    assert error in response.text and "Phòng trống" in response.text
    assert "Không có phòng trống." not in response.text


@pytest.mark.parametrize("path", ["/week", "/reports"])
def test_week_and_reports_require_login(app, path):
    response = TestClient(app).get(path, follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/login"
