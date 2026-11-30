from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request

from app.errors import BusinessError
from app.services import people
from app.web.deps import MANAGER, CurrentUser, get_conn
from app.web.templating import flash, redirect, render

router = APIRouter()
Text = Annotated[str, Form()]
TYPE_OPTIONS = [("trainer", "Huấn luyện viên"), ("technician", "Kỹ thuật viên"), ("receptionist", "Lễ tân")]


@router.get("/staff")
def staff_list(request: Request, conn=Depends(get_conn), user: CurrentUser = Depends(MANAGER)):
    return render(request, "staff/list.html", {"rows": people.list_staff(conn)})


@router.get("/staff/new")
def staff_new(request: Request, user: CurrentUser = Depends(MANAGER)):
    return render(request, "staff/form.html", {"form": {}, "types": TYPE_OPTIONS})


@router.post("/staff/new")
def staff_create(request: Request, full_name: Text = "", phone: Text = "", email: Text = "", staff_type: Text = "",
                 specialty: Text = "", conn=Depends(get_conn), user: CurrentUser = Depends(MANAGER)):
    form = {"full_name": full_name, "phone": phone, "email": email, "staff_type": staff_type, "specialty": specialty}
    ctx = {"form": form, "types": TYPE_OPTIONS}
    try:
        existing = people.find_by_phone(conn, phone)
        if existing is not None and existing["staff_type"] is None:
            ctx.update(existing=existing,
                       error=f"Số điện thoại này đã thuộc về {existing['full_name']}. "
                             "Hãy thêm vai trò nhân viên cho người này thay vì tạo hồ sơ mới.")
            return render(request, "staff/form.html", ctx, 400)
        people.create_staff(conn, full_name=full_name, phone=phone, email=email, staff_type=staff_type,
                            specialty=specialty)
    except BusinessError as exc:
        ctx["error"] = str(exc)
        return render(request, "staff/form.html", ctx, 400)
    flash(request, "Đã tạo nhân viên.")
    return redirect("/staff")


@router.post("/people/{person_id}/make-staff")
def make_staff(request: Request, person_id: int, staff_type: Text = "", specialty: Text = "",
               conn=Depends(get_conn), user: CurrentUser = Depends(MANAGER)):
    try:
        people.make_staff(conn, person_id, staff_type=staff_type, specialty=specialty)
        flash(request, "Đã thêm vai trò nhân viên, dùng lại thông tin cá nhân sẵn có.")
    except BusinessError as exc:
        flash(request, str(exc), "error")
    return redirect("/staff")


@router.get("/staff/{person_id}/edit")
def staff_edit(request: Request, person_id: int, conn=Depends(get_conn), user: CurrentUser = Depends(MANAGER)):
    person = people.get_person(conn, person_id)
    if person is None or person["staff_type"] is None:
        raise HTTPException(404)
    return render(request, "staff/form.html", {"form": person, "types": TYPE_OPTIONS, "editing": True})


@router.post("/staff/{person_id}/edit")
def staff_update(request: Request, person_id: int, staff_type: Text = "", specialty: Text = "",
                 conn=Depends(get_conn), user: CurrentUser = Depends(MANAGER)):
    try:
        people.update_staff(conn, person_id, staff_type=staff_type, specialty=specialty)
        flash(request, "Đã cập nhật loại nhân viên.")
    except BusinessError as exc:
        flash(request, str(exc), "error")
    return redirect("/staff")
