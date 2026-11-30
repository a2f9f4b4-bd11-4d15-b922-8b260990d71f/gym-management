from datetime import time
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request

from app.errors import BusinessError
from app.services import billing, clock, packages, people, scheduling
from app.web.deps import DESK, CurrentUser, get_conn
from app.web.formatting import local_dt, parse_optional_date
from app.web.templating import flash, redirect, render

router = APIRouter()
Text = Annotated[str, Form()]


def _member_or_404(conn, member_id: int) -> dict:
    person = people.get_person(conn, member_id)
    if person is None or not person["is_member"]:
        raise HTTPException(404)
    return person


@router.get("/members")
def member_list(request: Request, q: str = "", conn=Depends(get_conn), user: CurrentUser = Depends(DESK)):
    return render(request, "members/list.html", {"q": q, "rows": people.search_people(conn, q)})


@router.get("/members/new")
def member_new(request: Request, user: CurrentUser = Depends(DESK)):
    return render(request, "members/form.html", {"form": {}, "action": "/members/new", "heading": "Thêm hội viên"})


@router.post("/members/new")
def member_create(request: Request, full_name: Text = "", phone: Text = "", email: Text = "",
                  date_of_birth: Text = "", conn=Depends(get_conn), user: CurrentUser = Depends(DESK)):
    form = {"full_name": full_name, "phone": phone, "email": email, "date_of_birth": date_of_birth}
    ctx = {"form": form, "action": "/members/new", "heading": "Thêm hội viên"}
    try:
        existing = people.find_by_phone(conn, phone)
        if existing is not None and not existing["is_member"]:
            ctx.update(existing=existing,
                       error=f"Số điện thoại này đã thuộc về {existing['full_name']}. "
                             "Hãy đăng ký người này làm hội viên thay vì tạo hồ sơ mới.")
            return render(request, "members/form.html", ctx, 400)
        member_id = people.create_member(conn, full_name=full_name, phone=phone, email=email,
                                         date_of_birth=parse_optional_date(date_of_birth, "Ngày sinh"))
    except BusinessError as exc:
        ctx["error"] = str(exc)
        return render(request, "members/form.html", ctx, 400)
    flash(request, "Đã tạo hội viên.")
    return redirect(f"/members/{member_id}")


@router.post("/people/{person_id}/make-member")
def make_member(request: Request, person_id: int, conn=Depends(get_conn), user: CurrentUser = Depends(DESK)):
    try:
        people.make_member(conn, person_id)
    except BusinessError as exc:
        flash(request, str(exc), "error")
        return redirect("/members")
    flash(request, "Đã đăng ký làm hội viên, dùng lại thông tin cá nhân sẵn có.")
    return redirect(f"/members/{person_id}")


@router.get("/members/{member_id}")
def member_detail(request: Request, member_id: int, conn=Depends(get_conn), user: CurrentUser = Depends(DESK)):
    person = _member_or_404(conn, member_id)
    return render(request, "members/detail.html", {
        "person": person,
        "subscriptions": packages.list_subscriptions(conn, member_id),
        "invoices": billing.list_invoices(conn, member_id=member_id),
        "upcoming": scheduling.member_sessions(conn, member_id, local_dt(clock.today(conn), time())),
        "package_options": [(p["id"], f"{p['name']} — {p['cycle_months']} tháng")
                            for p in packages.list_packages(conn, active_only=True)],
        "today": clock.today(conn).isoformat(),
    })


@router.get("/members/{member_id}/edit")
def member_edit(request: Request, member_id: int, conn=Depends(get_conn), user: CurrentUser = Depends(DESK)):
    person = _member_or_404(conn, member_id)
    form = dict(person, date_of_birth=person["date_of_birth"].isoformat() if person["date_of_birth"] else "")
    return render(request, "members/form.html",
                  {"form": form, "action": f"/members/{member_id}/edit", "heading": "Sửa hội viên"})


@router.post("/members/{member_id}/edit")
def member_update(request: Request, member_id: int, full_name: Text = "", phone: Text = "", email: Text = "",
                  date_of_birth: Text = "", conn=Depends(get_conn), user: CurrentUser = Depends(DESK)):
    _member_or_404(conn, member_id)
    form = {"full_name": full_name, "phone": phone, "email": email, "date_of_birth": date_of_birth}
    try:
        people.update_person(conn, member_id, full_name=full_name, phone=phone, email=email,
                             date_of_birth=parse_optional_date(date_of_birth, "Ngày sinh"))
    except BusinessError as exc:
        return render(request, "members/form.html", {"form": form, "action": f"/members/{member_id}/edit",
                                                     "heading": "Sửa hội viên", "error": str(exc)}, 400)
    flash(request, "Đã lưu thay đổi.")
    return redirect(f"/members/{member_id}")
