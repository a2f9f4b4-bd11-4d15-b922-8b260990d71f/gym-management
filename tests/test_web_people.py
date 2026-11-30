from datetime import date

from app.services import people, scheduling
from tests import factories as f


def test_receptionist_creates_and_finds_a_member(login, conn):
    client = login("receptionist")
    resp = client.post("/members/new", data={"full_name": "Nguyễn Văn An", "phone": "0901 234 567",
                                             "email": "", "date_of_birth": "15/05/1995"}, follow_redirects=False)
    assert resp.status_code == 303
    member_id = int(resp.headers["location"].rsplit("/", 1)[1])
    page = client.get(f"/members/{member_id}").text
    assert "Nguyễn Văn An" in page and "0901234567" in page and "15/05/1995" in page and "Đã tạo hội viên" in page
    assert "Nguyễn Văn An" in client.get("/members", params={"q": "nguyen van"}).text


def test_invalid_input_is_shown_in_the_form(login):
    resp = login("receptionist").post("/members/new", data={"full_name": "X", "phone": "123"})
    assert resp.status_code == 400 and "Số điện thoại không hợp lệ" in resp.text and 'value="X"' in resp.text


def test_existing_staff_phone_offers_to_reuse_the_person(login, conn):
    lan = people.create_staff(conn, full_name="Trần Thị Lan", phone="0900000003", staff_type="trainer")
    client = login("receptionist")
    resp = client.post("/members/new", data={"full_name": "Lan", "phone": "0900000003"})
    assert resp.status_code == 400 and f"/people/{lan}/make-member" in resp.text
    resp = client.post(f"/people/{lan}/make-member", follow_redirects=False)
    assert resp.headers["location"] == f"/members/{lan}"
    assert people.get_person(conn, lan)["is_member"] is True


def test_edit_member(login, conn):
    mid = f.member(conn, "Cũ")
    client = login("receptionist")
    resp = client.post(f"/members/{mid}/edit", data={"full_name": "Mới", "phone": "0912345678", "email": "moi@gym.vn",
                                                     "date_of_birth": ""}, follow_redirects=False)
    assert resp.status_code == 303
    assert people.get_person(conn, mid)["full_name"] == "Mới"


def test_manager_creates_staff_and_assigns_type(login, conn):
    client = login("manager")
    resp = client.post("/staff/new", data={"full_name": "Nguyễn Văn Minh", "phone": "0900000002", "email": "",
                                           "staff_type": "trainer", "specialty": "Yoga"}, follow_redirects=False)
    assert resp.status_code == 303
    [minh] = [s for s in people.list_staff(conn, "trainer") if s["full_name"] == "Nguyễn Văn Minh"]
    assert minh["specialty"] == "Yoga"
    client.post(f"/staff/{minh['id']}/edit", data={"staff_type": "technician", "specialty": ""})
    assert people.get_person(conn, minh["id"])["staff_type"] == "technician"
    assert "Nguyễn Văn Minh" in client.get("/staff").text


def test_existing_member_phone_offers_make_staff(login, conn):
    mid = f.member(conn, "Bùi Văn Em")
    phone = people.get_person(conn, mid)["phone"]
    client = login("manager")
    resp = client.post("/staff/new", data={"full_name": "Em", "phone": phone, "staff_type": "receptionist"})
    assert resp.status_code == 400 and f"/people/{mid}/make-staff" in resp.text
    client.post(f"/people/{mid}/make-staff", data={"staff_type": "receptionist", "specialty": ""})
    assert people.get_person(conn, mid)["staff_type"] == "receptionist"


def test_staff_pages_are_manager_only(login):
    assert login("receptionist").get("/staff").status_code == 403
    assert login("trainer").get("/members").status_code == 403


def test_member_page_lists_upcoming_sessions_by_the_app_clock(login, conn):
    f.set_today(conn, date(2026, 11, 2))          # far from the wall clock: the page must follow app_today()
    member = f.eligible_member(conn, date(2026, 11, 2), "Hội viên Lịch")
    yoga = f.klass(conn, f.trainer(conn), f.room(conn), date(2026, 11, 3), "18:00", "19:00", name="Yoga Lịch Tập")
    scheduling.enroll(conn, session_id=yoga, member_id=member)
    assert "Yoga Lịch Tập" in login("receptionist").get(f"/members/{member}").text
