from datetime import date

import psycopg
import pytest

from app.errors import BusinessError
from app.services import maintenance
from tests import factories as f

DAY = date(2026, 11, 3)


def ticket(conn, room, start="08:00", end="12:00", tech=None, text="Sửa điều hòa"):
    return maintenance.create_ticket(conn, room_id=room, technician_id=tech or f.technician(conn),
                                     starts_at=f.at(DAY, start), ends_at=f.at(DAY, end), description=text)


def test_open_ticket_blocks_the_room_until_completed(conn):
    r, t = f.room(conn, "Phòng Yoga"), f.trainer(conn)
    tid = ticket(conn, r)
    with pytest.raises(BusinessError) as err:
        f.klass(conn, t, r, DAY, "09:00", "10:00")
    assert str(err.value) == f"Phòng Yoga đang bảo trì từ 08:00 03/11/2026 đến 12:00 03/11/2026 (phiếu #{tid})."
    f.klass(conn, t, r, DAY, "12:00", "13:00")       # right after the window is fine
    maintenance.complete_ticket(conn, tid)
    f.klass(conn, t, r, DAY, "09:00", "10:00")


def test_ticket_cannot_cover_already_scheduled_sessions(conn):
    r = f.room(conn, "Phòng Yoga")
    f.klass(conn, f.trainer(conn), r, DAY, "10:00", "11:00", name="Yoga sáng")
    with pytest.raises(BusinessError) as err:
        ticket(conn, r)
    assert "Yoga sáng 10:00–11:00 ngày 03/11/2026" in str(err.value)
    assert "Hãy hủy các buổi này trước" in str(err.value)


def test_only_technicians_and_valid_windows(conn):
    r = f.room(conn)
    with pytest.raises(BusinessError, match="không phải kỹ thuật viên"):
        ticket(conn, r, tech=f.trainer(conn))
    with pytest.raises(BusinessError, match="kết thúc"):
        ticket(conn, r, start="12:00", end="08:00")


def test_ticket_history_is_permanent(conn):
    r = f.room(conn)
    first = ticket(conn, r, "08:00", "09:00", text="Thay gương")
    maintenance.complete_ticket(conn, first)
    second = ticket(conn, r, "10:00", "11:00", text="Lau sàn")
    with pytest.raises(BusinessError, match="đã hoàn thành"):
        maintenance.complete_ticket(conn, first)
    for sql in ("DELETE FROM maintenance_ticket WHERE id = %s",
                "UPDATE maintenance_ticket SET description = 'khác' WHERE id = %s"):
        with pytest.raises(psycopg.errors.RaiseException):
            with conn.transaction():
                conn.execute(sql, (first,))
    history = maintenance.list_tickets(conn, room_id=r)
    assert [(t["id"], t["status"]) for t in history] == [(second, "in_progress"), (first, "done")]
    assert maintenance.get_ticket(conn, first)["completed_at"] is not None
