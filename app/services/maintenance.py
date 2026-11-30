from datetime import datetime

from app.errors import BusinessError, business_rules

_SELECT = ("SELECT m.*, r.name AS room_name, p.full_name AS technician_name FROM maintenance_ticket m"
           " JOIN room r ON r.id = m.room_id JOIN person p ON p.id = m.technician_id")


def create_ticket(conn, *, room_id: int, technician_id: int, starts_at: datetime, ends_at: datetime,
                  description: str) -> int:
    description = (description or "").strip()
    if not description:
        raise BusinessError("Nội dung bảo trì không được để trống.")
    if ends_at <= starts_at:
        raise BusinessError("Thời gian kết thúc bảo trì phải sau thời gian bắt đầu.")
    with business_rules(), conn.transaction():
        return conn.execute(
            "INSERT INTO maintenance_ticket (room_id, technician_id, starts_at, ends_at, description)"
            " VALUES (%s, %s, %s, %s, %s) RETURNING id",
            (room_id, technician_id, starts_at, ends_at, description)).fetchone()["id"]


def complete_ticket(conn, ticket_id: int) -> None:
    with business_rules(), conn.transaction():
        row = conn.execute("SELECT status FROM maintenance_ticket WHERE id = %s FOR UPDATE", (ticket_id,)).fetchone()
        if row is None:
            raise BusinessError("Không tìm thấy phiếu bảo trì.")
        if row["status"] == "done":
            raise BusinessError("Phiếu bảo trì này đã hoàn thành.")
        conn.execute("UPDATE maintenance_ticket SET status = 'done' WHERE id = %s", (ticket_id,))


def get_ticket(conn, ticket_id: int) -> dict | None:
    return conn.execute(_SELECT + " WHERE m.id = %s", (ticket_id,)).fetchone()


def list_tickets(conn, *, room_id: int | None = None, status: str | None = None) -> list[dict]:
    sql, params = _SELECT + " WHERE TRUE", []
    if room_id is not None:
        sql += " AND m.room_id = %s"
        params.append(room_id)
    if status in ("in_progress", "done"):
        sql += " AND m.status = %s"
        params.append(status)
    return conn.execute(sql + " ORDER BY m.starts_at DESC, m.id DESC", params).fetchall()
