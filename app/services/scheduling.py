from datetime import datetime

from app.errors import BusinessError, business_rules


def _check_slot(starts_at: datetime, ends_at: datetime) -> None:
    if starts_at.tzinfo is None or ends_at.tzinfo is None:
        raise ValueError("starts_at/ends_at must be timezone-aware")
    if ends_at <= starts_at:
        raise BusinessError("Giờ kết thúc phải sau giờ bắt đầu.")


# ----- rooms -----
def create_room(conn, *, name: str, capacity: int) -> int:
    name = " ".join((name or "").split())
    if not name:
        raise BusinessError("Tên phòng không được để trống.")
    with business_rules(), conn.transaction():
        return conn.execute("INSERT INTO room (name, capacity) VALUES (%s, %s) RETURNING id",
                            (name, capacity)).fetchone()["id"]


def update_room(conn, room_id: int, *, name: str, capacity: int) -> None:
    name = " ".join((name or "").split())
    if not name:
        raise BusinessError("Tên phòng không được để trống.")
    with business_rules(), conn.transaction():
        cur = conn.execute("UPDATE room SET name = %s, capacity = %s WHERE id = %s", (name, capacity, room_id))
        if cur.rowcount == 0:
            raise BusinessError("Không tìm thấy phòng.")


def get_room(conn, room_id: int) -> dict | None:
    return conn.execute("SELECT * FROM room WHERE id = %s", (room_id,)).fetchone()


def list_rooms(conn) -> list[dict]:
    return conn.execute("SELECT * FROM room ORDER BY name").fetchall()


# ----- sessions -----
def create_class(conn, *, class_name: str, trainer_id: int, room_id: int, starts_at: datetime,
                 ends_at: datetime, max_capacity: int) -> int:
    _check_slot(starts_at, ends_at)
    class_name = " ".join((class_name or "").split())
    if not class_name:
        raise BusinessError("Tên lớp không được để trống.")
    with business_rules(), conn.transaction():
        return conn.execute(
            "INSERT INTO training_session (kind, class_name, trainer_id, room_id, starts_at, ends_at, max_capacity)"
            " VALUES ('class', %s, %s, %s, %s, %s, %s) RETURNING id",
            (class_name, trainer_id, room_id, starts_at, ends_at, max_capacity)).fetchone()["id"]


def cancel_session(conn, session_id: int) -> None:
    with business_rules(), conn.transaction():
        row = conn.execute("SELECT status FROM training_session WHERE id = %s FOR UPDATE", (session_id,)).fetchone()
        if row is None:
            raise BusinessError("Không tìm thấy buổi tập.")
        if row["status"] == "cancelled":
            raise BusinessError("Buổi này đã được hủy.")
        conn.execute("UPDATE training_session SET status = 'cancelled' WHERE id = %s", (session_id,))


def get_session(conn, session_id: int) -> dict | None:
    return conn.execute("SELECT * FROM session_view WHERE id = %s", (session_id,)).fetchone()


def list_sessions(conn, *, start: datetime, end: datetime, trainer_id: int | None = None,
                  room_id: int | None = None, include_cancelled: bool = False) -> list[dict]:
    sql = "SELECT * FROM session_view WHERE starts_at >= %s AND starts_at < %s"
    params: list = [start, end]
    if trainer_id is not None:
        sql += " AND trainer_id = %s"
        params.append(trainer_id)
    if room_id is not None:
        sql += " AND room_id = %s"
        params.append(room_id)
    if not include_cancelled:
        sql += " AND status = 'scheduled'"
    return conn.execute(sql + " ORDER BY starts_at, room_name", params).fetchall()
