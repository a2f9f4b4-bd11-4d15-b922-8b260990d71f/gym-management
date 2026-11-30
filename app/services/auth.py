from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.errors import BusinessError, business_rules

ROLES = ("manager", "receptionist", "trainer")
_hasher = PasswordHasher()


def create_user(conn, *, username: str, password: str, role: str, staff_person_id: int | None = None) -> int:
    username = (username or "").strip().lower()
    if not username:
        raise BusinessError("Tên đăng nhập không được để trống.")
    if len(password or "") < 8:
        raise BusinessError("Mật khẩu phải có ít nhất 8 ký tự.")
    if role not in ROLES:
        raise BusinessError("Vai trò không hợp lệ.")
    if role == "trainer":
        row = None
        if staff_person_id is not None:
            row = conn.execute("SELECT staff_type FROM staff WHERE person_id = %s", (staff_person_id,)).fetchone()
        if row is None or row["staff_type"] != "trainer":
            raise BusinessError("Tài khoản HLV phải gắn với một nhân viên là huấn luyện viên.")
    with business_rules(), conn.transaction():
        return conn.execute(
            "INSERT INTO app_user (username, password_hash, role, staff_person_id) VALUES (%s, %s, %s, %s) RETURNING id",
            (username, _hasher.hash(password), role, staff_person_id)).fetchone()["id"]


def authenticate(conn, username: str, password: str) -> dict | None:
    row = conn.execute("SELECT id, password_hash, is_active FROM app_user WHERE username = %s",
                       ((username or "").strip().lower(),)).fetchone()
    if row is None or not row["is_active"]:
        return None
    try:
        _hasher.verify(row["password_hash"], password or "")
    except (VerificationError, InvalidHashError):
        return None
    return {"id": row["id"]}


def get_user(conn, user_id: int) -> dict | None:
    return conn.execute(
        "SELECT u.id, u.username, u.role, u.staff_person_id, u.is_active,"
        " COALESCE(p.full_name, u.username) AS display_name"
        " FROM app_user u LEFT JOIN person p ON p.id = u.staff_person_id WHERE u.id = %s",
        (user_id,)).fetchone()
