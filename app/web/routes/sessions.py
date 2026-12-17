from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request

from app.errors import BusinessError
from app.services import people, scheduling
from app.web.deps import ANY, DESK, MANAGER, CurrentUser, Forbidden, get_conn
from app.web.formatting import parse_int, parse_slot
from app.web.templating import flash, redirect, render

router = APIRouter()
Text = Annotated[str, Form()]


def _choices(conn) -> dict:
    return {
        "trainers": [(trainer["id"], trainer["full_name"]) for trainer in people.list_staff(conn, "trainer")],
        "rooms": [(room["id"], f"{room['name']} ({room['capacity']} người)") for room in scheduling.list_rooms(conn)],
    }


# Declare static session URLs before /sessions/{session_id}.
@router.get("/sessions/new-class")
def class_new(request: Request, conn=Depends(get_conn), user: CurrentUser = Depends(MANAGER)):
    return render(request, "sessions/class_form.html", {"form": {}, **_choices(conn)})


@router.post("/sessions/classes")
def class_create(request: Request, class_name: Text = "", trainer_id: Text = "", room_id: Text = "", day: Text = "",
                 start: Text = "", end: Text = "", max_capacity: Text = "", conn=Depends(get_conn),
                 user: CurrentUser = Depends(MANAGER)):
    form = {
        "class_name": class_name, "trainer_id": trainer_id, "room_id": room_id, "day": day,
        "start": start, "end": end, "max_capacity": max_capacity,
    }
    try:
        starts, ends = parse_slot(day, start, end)
        session_id = scheduling.create_class(
            conn, class_name=class_name, trainer_id=parse_int(trainer_id, "HLV"), room_id=parse_int(room_id, "Phòng"),
            starts_at=starts, ends_at=ends, max_capacity=parse_int(max_capacity, "Sĩ số tối đa"),
        )
    except BusinessError as exc:
        return render(request, "sessions/class_form.html", {"form": form, "error": str(exc), **_choices(conn)}, 400)
    flash(request, "Đã xếp lớp.")
    return redirect(f"/sessions/{session_id}")


def _member_by_phone(conn, raw: str) -> dict:
    person = people.find_by_phone(conn, raw)
    if person is None or not person["is_member"]:
        raise BusinessError("Không tìm thấy hội viên với số điện thoại này.")
    return person


@router.get("/sessions/new-pt")
def pt_new(request: Request, conn=Depends(get_conn), user: CurrentUser = Depends(DESK)):
    return render(request, "sessions/pt_form.html", {"form": {}, **_choices(conn)})


@router.post("/sessions/pt")
def pt_create(request: Request, member_phone: Text = "", trainer_id: Text = "", room_id: Text = "", day: Text = "",
              start: Text = "", end: Text = "", conn=Depends(get_conn), user: CurrentUser = Depends(DESK)):
    form = {
        "member_phone": member_phone, "trainer_id": trainer_id, "room_id": room_id,
        "day": day, "start": start, "end": end,
    }
    try:
        member = _member_by_phone(conn, member_phone)
        starts, ends = parse_slot(day, start, end)
        session_id = scheduling.book_pt(
            conn, member_id=member["id"], trainer_id=parse_int(trainer_id, "HLV"),
            room_id=parse_int(room_id, "Phòng"), starts_at=starts, ends_at=ends,
        )
    except BusinessError as exc:
        return render(request, "sessions/pt_form.html", {"form": form, "error": str(exc), **_choices(conn)}, 400)
    flash(request, "Đã đặt buổi PT.")
    return redirect(f"/sessions/{session_id}")


@router.get("/sessions/{session_id}")
def session_detail(request: Request, session_id: int, conn=Depends(get_conn), user: CurrentUser = Depends(ANY)):
    session = scheduling.get_session(conn, session_id)
    if session is None:
        raise HTTPException(404)
    if user.role == "trainer" and session["trainer_id"] != user.staff_person_id:
        raise Forbidden()
    return render(request, "sessions/detail.html", {
        "s": session,
        "roster": scheduling.session_roster(conn, session_id),
        "can_manage": user.role in ("manager", "receptionist"),
    })


@router.post("/sessions/{session_id}/cancel")
def session_cancel(request: Request, session_id: int, conn=Depends(get_conn), user: CurrentUser = Depends(DESK)):
    try:
        scheduling.cancel_session(conn, session_id)
        flash(request, "Đã hủy buổi và giải phóng khung giờ.")
    except BusinessError as exc:
        flash(request, str(exc), "error")
    return redirect(f"/sessions/{session_id}")


@router.post("/sessions/{session_id}/enrollments")
def enroll(request: Request, session_id: int, member_phone: Text = "", conn=Depends(get_conn),
           user: CurrentUser = Depends(DESK)):
    try:
        member = _member_by_phone(conn, member_phone)
        scheduling.enroll(conn, session_id=session_id, member_id=member["id"])
        flash(request, f"Đã ghi danh {member['full_name']}.")
    except BusinessError as exc:
        flash(request, str(exc), "error")
    return redirect(f"/sessions/{session_id}")


@router.post("/enrollments/{enrollment_id}/cancel")
def unenroll(request: Request, enrollment_id: int, conn=Depends(get_conn), user: CurrentUser = Depends(DESK)):
    enrollment = scheduling.get_enrollment(conn, enrollment_id)
    if enrollment is None:
        raise HTTPException(404)
    try:
        scheduling.cancel_enrollment(conn, enrollment_id)
        flash(request, "Đã hủy ghi danh.")
    except BusinessError as exc:
        flash(request, str(exc), "error")
    return redirect(f"/sessions/{enrollment['session_id']}")
