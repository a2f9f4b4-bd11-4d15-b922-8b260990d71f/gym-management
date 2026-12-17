from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Form, Query, Request

from app.errors import BusinessError
from app.services import maintenance, people, scheduling
from app.web.deps import DESK, CurrentUser, get_conn
from app.web.formatting import local_dt, parse_date, parse_int, parse_time
from app.web.templating import flash, redirect, render

router = APIRouter()
Text = Annotated[str, Form()]
RoomFilter = Annotated[int, Query(gt=0, le=2**63 - 1)] | Literal[""]


def _room_choices(conn) -> list[tuple[int, str]]:
    return [(room["id"], room["name"]) for room in scheduling.list_rooms(conn)]


def _choices(conn) -> dict:
    return {
        "rooms": _room_choices(conn),
        "technicians": [(tech["id"], tech["full_name"]) for tech in people.list_staff(conn, "technician")],
    }


@router.get("/maintenance")
def ticket_list(request: Request, room_id: RoomFilter = "", conn=Depends(get_conn),
                user: CurrentUser = Depends(DESK)):
    selected = room_id or None
    return render(request, "maintenance/list.html", {
        "rows": maintenance.list_tickets(conn, room_id=selected), "room_id": selected, "rooms": _room_choices(conn),
    })


@router.get("/maintenance/new")
def ticket_new(request: Request, conn=Depends(get_conn), user: CurrentUser = Depends(DESK)):
    return render(request, "maintenance/form.html", {"form": {}, **_choices(conn)})


@router.post("/maintenance/new")
def ticket_create(request: Request, room_id: Text = "", technician_id: Text = "", start_day: Text = "",
                  start_time: Text = "", end_day: Text = "", end_time: Text = "", description: Text = "",
                  conn=Depends(get_conn), user: CurrentUser = Depends(DESK)):
    form = {
        "room_id": room_id, "technician_id": technician_id, "start_day": start_day, "start_time": start_time,
        "end_day": end_day, "end_time": end_time, "description": description,
    }
    try:
        maintenance.create_ticket(
            conn, room_id=parse_int(room_id, "Phòng"), technician_id=parse_int(technician_id, "Kỹ thuật viên"),
            starts_at=local_dt(parse_date(start_day, "Ngày bắt đầu"), parse_time(start_time, "Giờ bắt đầu")),
            ends_at=local_dt(parse_date(end_day, "Ngày kết thúc"), parse_time(end_time, "Giờ kết thúc")),
            description=description,
        )
    except BusinessError as exc:
        return render(request, "maintenance/form.html", {"form": form, "error": str(exc), **_choices(conn)}, 400)
    flash(request, "Đã tạo phiếu bảo trì.")
    return redirect("/maintenance")


@router.post("/maintenance/{ticket_id}/complete")
def ticket_complete(request: Request, ticket_id: int, conn=Depends(get_conn), user: CurrentUser = Depends(DESK)):
    try:
        maintenance.complete_ticket(conn, ticket_id)
        flash(request, "Đã đánh dấu hoàn thành.")
    except BusinessError as exc:
        flash(request, str(exc), "error")
    return redirect("/maintenance")
