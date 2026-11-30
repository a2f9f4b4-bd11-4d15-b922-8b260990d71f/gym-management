import psycopg
import pytest

from app.errors import BusinessError
from app.services import auth, people
from tests import factories as f


def test_create_member_normalises_and_is_searchable(conn):
    pid = people.create_member(conn, full_name="  Nguyễn   Văn An ", phone="0901 234 567", email="An@Example.com")
    person = people.get_person(conn, pid)
    assert person["full_name"] == "Nguyễn Văn An"
    assert person["phone"] == "0901234567"
    assert person["email"] == "an@example.com"
    assert person["is_member"] is True and person["staff_type"] is None
    for query in ("nguyen van an", "1234", "an@example"):
        assert [r["id"] for r in people.search_people(conn, query)] == [pid], query


def test_phone_is_unique_regardless_of_formatting(conn):
    people.create_member(conn, full_name="A", phone="0901234567")
    with pytest.raises(BusinessError, match="Số điện thoại đã được dùng"):
        people.create_member(conn, full_name="B", phone="+84 901 234 567")


def test_email_is_unique_case_insensitively(conn):
    people.create_member(conn, full_name="A", phone=f.phone(), email="a@gym.vn")
    with pytest.raises(BusinessError, match="Email đã được dùng"):
        people.create_member(conn, full_name="B", phone=f.phone(), email="A@GYM.VN")


@pytest.mark.parametrize("raw", ["12345", "1901234567", "09012345678", "abc", ""])
def test_invalid_phone_is_rejected(conn, raw):
    with pytest.raises(BusinessError, match="Số điện thoại không hợp lệ"):
        people.create_member(conn, full_name="X", phone=raw)


def test_staff_type_is_enforced_even_outside_the_app(conn):
    pid = people.create_person(conn, full_name="Y", phone=f.phone())
    with pytest.raises(psycopg.errors.CheckViolation):
        with conn.transaction():
            conn.execute("INSERT INTO staff (person_id, staff_type) VALUES (%s, 'cleaner')", (pid,))
    with pytest.raises(BusinessError, match="Loại nhân viên"):
        people.make_staff(conn, pid, staff_type="cleaner")


def test_specialty_is_kept_only_for_trainers(conn):
    t = people.create_staff(conn, full_name="T", phone=f.phone(), staff_type="trainer", specialty="Yoga")
    r = people.create_staff(conn, full_name="R", phone=f.phone(), staff_type="receptionist", specialty="Yoga")
    assert people.get_person(conn, t)["specialty"] == "Yoga"
    assert people.get_person(conn, r)["specialty"] is None


def test_staff_can_become_member_without_retyping(conn):
    lan = people.create_staff(conn, full_name="Trần Thị Lan", phone=f.phone(), staff_type="trainer", specialty="Tăng cơ")
    people.make_member(conn, lan)
    person = people.get_person(conn, lan)
    assert person["is_member"] is True and person["staff_type"] == "trainer"
    assert conn.execute("SELECT count(*) AS n FROM person").fetchone()["n"] == 1
    with pytest.raises(BusinessError, match="đã là hội viên"):
        people.make_member(conn, lan)


def test_update_person_and_staff_type(conn):
    pid = f.staff(conn, "receptionist", "Hoa")
    people.update_person(conn, pid, full_name="Đỗ Thị Hoa", phone="0900000099", email=None)
    people.update_staff(conn, pid, staff_type="trainer", specialty="Pilates")
    person = people.get_person(conn, pid)
    assert (person["full_name"], person["phone"], person["staff_type"], person["specialty"]) == (
        "Đỗ Thị Hoa", "0900000099", "trainer", "Pilates")
    assert [s["id"] for s in people.list_staff(conn, "trainer")] == [pid]


def test_login_roundtrip(conn):
    tid = f.trainer(conn, "HLV Test")
    uid = auth.create_user(conn, username="HLV.Test", password="matkhau123", role="trainer", staff_person_id=tid)
    assert auth.authenticate(conn, "hlv.test", "matkhau123") == {"id": uid}
    assert auth.authenticate(conn, "hlv.test", "sai-mat-khau") is None
    assert auth.authenticate(conn, "khong-ton-tai", "matkhau123") is None
    user = auth.get_user(conn, uid)
    assert (user["role"], user["display_name"], user["staff_person_id"]) == ("trainer", "HLV Test", tid)


def test_trainer_account_must_link_to_a_trainer(conn):
    receptionist = f.staff(conn, "receptionist")
    with pytest.raises(BusinessError, match="Tài khoản HLV"):
        auth.create_user(conn, username="x", password="matkhau123", role="trainer", staff_person_id=receptionist)
    with pytest.raises(BusinessError, match="ít nhất 8"):
        auth.create_user(conn, username="y", password="ngan", role="manager")


def test_raw_trainer_login_must_link_to_a_trainer(conn):
    receptionist = f.staff(conn, "receptionist")
    with pytest.raises(psycopg.errors.RaiseException, match="Tài khoản HLV phải gắn với một nhân viên là huấn luyện viên"):
        with conn.transaction():
            conn.execute("INSERT INTO app_user (username, password_hash, role, staff_person_id)"
                         " VALUES ('raw', 'x', 'trainer', %s)", (receptionist,))
    uid = auth.create_user(conn, username="le.tan", password="matkhau123", role="receptionist",
                           staff_person_id=receptionist)
    with pytest.raises(psycopg.errors.RaiseException, match="Tài khoản HLV"):
        with conn.transaction():
            conn.execute("UPDATE app_user SET role = 'trainer' WHERE id = %s", (uid,))


def test_trainer_type_change_blocked_by_linked_login(conn):
    tid = f.trainer(conn, "Phạm Văn Long")
    auth.create_user(conn, username="long", password="matkhau123", role="trainer", staff_person_id=tid)
    with pytest.raises(BusinessError, match=r"^Không thể đổi loại nhân viên của Phạm Văn Long: "
                                            r"tài khoản HLV đang liên kết\.$"):
        people.update_staff(conn, tid, staff_type="receptionist")
    assert people.get_person(conn, tid)["staff_type"] == "trainer"
    people.update_staff(conn, tid, staff_type="trainer", specialty="Boxing")   # same type: allowed
