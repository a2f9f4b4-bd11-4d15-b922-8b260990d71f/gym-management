from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request

from app.errors import BusinessError
from app.services import maintenance, scheduling
from app.web.deps import DESK, MANAGER, CurrentUser, get_conn
from app.web.formatting import parse_int
from app.web.templating import flash, redirect, render

router = APIRouter()
Text = Annotated[str, Form()]


def _room_or_404(conn, room_id: int) -> dict:
    room = scheduling.get_room(conn, room_id)
    if room is None:
        raise HTTPException(404)
    return room


@router.get("/rooms")
def room_list(request: Request, conn=Depends(get_conn), user: CurrentUser = Depends(DESK)):
    return render(request, "rooms/list.html", {"rows": scheduling.list_rooms(conn), "form": {}})


@router.post("/rooms")
def room_create(request: Request, name: Text = "", capacity: Text = "", conn=Depends(get_conn),
                user: CurrentUser = Depends(MANAGER)):
    try:
        scheduling.create_room(conn, name=name, capacity=parse_int(capacity, "Sức chứa"))
    except BusinessError as exc:
        return render(request, "rooms/list.html", {
            "rows": scheduling.list_rooms(conn),
            "form": {"name": name, "capacity": capacity},
            "error": str(exc),
        }, 400)
    flash(request, "Đã tạo phòng.")
    return redirect("/rooms")


@router.get("/rooms/{room_id}")
def room_detail(request: Request, room_id: int, conn=Depends(get_conn), user: CurrentUser = Depends(DESK)):
    room = _room_or_404(conn, room_id)
    return render(request, "rooms/detail.html", {
        "room": room, "form": room, "tickets": maintenance.list_tickets(conn, room_id=room_id),
    })


@router.post("/rooms/{room_id}/edit")
def room_update(request: Request, room_id: int, name: Text = "", capacity: Text = "", conn=Depends(get_conn),
                user: CurrentUser = Depends(MANAGER)):
    room = _room_or_404(conn, room_id)
    try:
        scheduling.update_room(conn, room_id, name=name, capacity=parse_int(capacity, "Sức chứa"))
    except BusinessError as exc:
        return render(request, "rooms/detail.html", {
            "room": room,
            "form": {"name": name, "capacity": capacity},
            "tickets": maintenance.list_tickets(conn, room_id=room_id),
            "error": str(exc),
        }, 400)
    flash(request, "Đã lưu phòng.")
    return redirect(f"/rooms/{room_id}")
