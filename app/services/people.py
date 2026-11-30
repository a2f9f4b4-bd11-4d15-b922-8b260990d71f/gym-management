import re
from datetime import date

from app.errors import BusinessError, business_rules

STAFF_TYPES = ("trainer", "technician", "receptionist")

_COLUMNS = ("p.id, p.full_name, p.phone, p.email, p.date_of_birth,"
            " (m.person_id IS NOT NULL) AS is_member, s.staff_type, s.specialty")
_FROM = "person p LEFT JOIN member m ON m.person_id = p.id LEFT JOIN staff s ON s.person_id = p.id"


def normalize_phone(raw: str) -> str:
    digits = re.sub(r"[\s.\-()]", "", raw or "")
    if digits.startswith("+84"):
        digits = "0" + digits[3:]
    elif digits.startswith("84") and len(digits) == 11:
        digits = "0" + digits[2:]
    if not re.fullmatch(r"0\d{9}", digits):
        raise BusinessError("Số điện thoại không hợp lệ (cần 10 chữ số, bắt đầu bằng 0).")
    return digits


def normalize_email(raw: str | None) -> str | None:
    value = (raw or "").strip().lower()
    if not value:
        return None
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
        raise BusinessError("Email không hợp lệ.")
    return value


def _clean_name(raw: str) -> str:
    name = " ".join((raw or "").split())
    if not name:
        raise BusinessError("Họ tên không được để trống.")
    return name


def get_person(conn, person_id: int) -> dict | None:
    return conn.execute(f"SELECT {_COLUMNS} FROM {_FROM} WHERE p.id = %s", (person_id,)).fetchone()


def find_by_phone(conn, phone: str) -> dict | None:
    return conn.execute(f"SELECT {_COLUMNS} FROM {_FROM} WHERE p.phone = %s",
                        (normalize_phone(phone),)).fetchone()


def search_people(conn, q: str = "", *, members_only: bool = False, limit: int = 50) -> list[dict]:
    sql = f"SELECT {_COLUMNS} FROM {_FROM} WHERE TRUE"
    params: list = []
    if members_only:
        sql += " AND m.person_id IS NOT NULL"
    term = (q or "").strip()
    if term:
        conditions = ["unaccent(p.full_name) ILIKE unaccent(%s)", "p.email ILIKE %s"]
        params += [f"%{term}%", f"%{term}%"]
        digits = re.sub(r"\D", "", term)
        if digits:
            conditions.append("p.phone LIKE %s")
            params.append(f"%{digits}%")
        sql += " AND (" + " OR ".join(conditions) + ")"
    sql += " ORDER BY p.full_name, p.id LIMIT %s"
    params.append(limit)
    return conn.execute(sql, params).fetchall()


def list_staff(conn, staff_type: str | None = None) -> list[dict]:
    sql = f"SELECT {_COLUMNS} FROM {_FROM} WHERE s.person_id IS NOT NULL"
    params: list = []
    if staff_type:
        sql += " AND s.staff_type = %s"
        params.append(staff_type)
    return conn.execute(sql + " ORDER BY p.full_name, p.id", params).fetchall()


def create_person(conn, *, full_name: str, phone: str, email: str | None = None,
                  date_of_birth: date | None = None) -> int:
    values = (_clean_name(full_name), normalize_phone(phone), normalize_email(email), date_of_birth)
    with business_rules(), conn.transaction():
        return conn.execute(
            "INSERT INTO person (full_name, phone, email, date_of_birth) VALUES (%s, %s, %s, %s) RETURNING id",
            values).fetchone()["id"]


def make_member(conn, person_id: int) -> None:
    with business_rules(), conn.transaction():
        cur = conn.execute("INSERT INTO member (person_id) VALUES (%s) ON CONFLICT DO NOTHING", (person_id,))
        if cur.rowcount == 0:
            raise BusinessError("Người này đã là hội viên.")


def _check_staff_type(staff_type: str, specialty: str | None) -> str | None:
    if staff_type not in STAFF_TYPES:
        raise BusinessError("Loại nhân viên phải là HLV, kỹ thuật viên hoặc lễ tân.")
    specialty = (specialty or "").strip() or None
    return specialty if staff_type == "trainer" else None


def make_staff(conn, person_id: int, *, staff_type: str, specialty: str | None = None) -> None:
    specialty = _check_staff_type(staff_type, specialty)
    with business_rules(), conn.transaction():
        cur = conn.execute(
            "INSERT INTO staff (person_id, staff_type, specialty) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
            (person_id, staff_type, specialty))
        if cur.rowcount == 0:
            raise BusinessError("Người này đã là nhân viên.")


def create_member(conn, *, full_name: str, phone: str, email: str | None = None,
                  date_of_birth: date | None = None) -> int:
    with business_rules(), conn.transaction():
        person_id = create_person(conn, full_name=full_name, phone=phone, email=email, date_of_birth=date_of_birth)
        make_member(conn, person_id)
    return person_id


def create_staff(conn, *, full_name: str, phone: str, staff_type: str, specialty: str | None = None,
                 email: str | None = None, date_of_birth: date | None = None) -> int:
    _check_staff_type(staff_type, specialty)
    with business_rules(), conn.transaction():
        person_id = create_person(conn, full_name=full_name, phone=phone, email=email, date_of_birth=date_of_birth)
        make_staff(conn, person_id, staff_type=staff_type, specialty=specialty)
    return person_id


def update_person(conn, person_id: int, *, full_name: str, phone: str, email: str | None = None,
                  date_of_birth: date | None = None) -> None:
    values = (_clean_name(full_name), normalize_phone(phone), normalize_email(email), date_of_birth, person_id)
    with business_rules(), conn.transaction():
        cur = conn.execute(
            "UPDATE person SET full_name = %s, phone = %s, email = %s, date_of_birth = %s WHERE id = %s", values)
        if cur.rowcount == 0:
            raise BusinessError("Không tìm thấy người này.")


def update_staff(conn, person_id: int, *, staff_type: str, specialty: str | None = None) -> None:
    specialty = _check_staff_type(staff_type, specialty)
    with business_rules(), conn.transaction():
        cur = conn.execute("UPDATE staff SET staff_type = %s, specialty = %s WHERE person_id = %s",
                           (staff_type, specialty, person_id))
        if cur.rowcount == 0:
            raise BusinessError("Người này không phải nhân viên.")
