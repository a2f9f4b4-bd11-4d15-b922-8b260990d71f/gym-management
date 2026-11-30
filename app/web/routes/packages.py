from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request

from app.errors import BusinessError
from app.services import packages
from app.web.deps import DESK, MANAGER, CurrentUser, get_conn
from app.web.formatting import parse_date, parse_int, parse_money
from app.web.templating import flash, redirect, render

router = APIRouter()
Text = Annotated[str, Form()]
CYCLE_OPTIONS = [(1, "1 tháng"), (3, "3 tháng"), (12, "12 tháng")]


@router.get("/packages")
def package_list(request: Request, conn=Depends(get_conn), user: CurrentUser = Depends(DESK)):
    return render(request, "packages/list.html", {"rows": packages.list_packages(conn)})


@router.get("/packages/new")
def package_new(request: Request, user: CurrentUser = Depends(MANAGER)):
    return render(request, "packages/form.html", {"form": {"is_active": True}, "cycles": CYCLE_OPTIONS})


@router.post("/packages/new")
def package_create(request: Request, name: Text = "", price: Text = "", cycle_months: Text = "",
                   conn=Depends(get_conn), user: CurrentUser = Depends(MANAGER)):
    form = {"name": name, "price": price, "cycle_months": cycle_months, "is_active": True}
    try:
        packages.create_package(conn, name=name, price=parse_money(price),
                                cycle_months=parse_int(cycle_months, "Chu kỳ"))
    except BusinessError as exc:
        return render(request, "packages/form.html", {"form": form, "cycles": CYCLE_OPTIONS, "error": str(exc)}, 400)
    flash(request, "Đã tạo gói tập.")
    return redirect("/packages")


@router.get("/packages/{package_id}/edit")
def package_edit(request: Request, package_id: int, conn=Depends(get_conn), user: CurrentUser = Depends(MANAGER)):
    pkg = packages.get_package(conn, package_id)
    if pkg is None:
        raise HTTPException(404)
    return render(request, "packages/form.html", {"form": dict(pkg, price=int(pkg["price"])), "cycles": CYCLE_OPTIONS})


@router.post("/packages/{package_id}/edit")
def package_update(request: Request, package_id: int, name: Text = "", price: Text = "", is_active: Text = "",
                   conn=Depends(get_conn), user: CurrentUser = Depends(MANAGER)):
    try:
        packages.update_package(conn, package_id, name=name, price=parse_money(price), is_active=is_active == "on")
    except BusinessError as exc:
        flash(request, str(exc), "error")
        return redirect(f"/packages/{package_id}/edit")
    flash(request, "Đã lưu gói tập. Hóa đơn đã lập giữ nguyên số tiền cũ.")
    return redirect("/packages")


@router.post("/members/{member_id}/subscriptions")
def subscribe(request: Request, member_id: int, package_id: Text = "", start_date: Text = "",
              conn=Depends(get_conn), user: CurrentUser = Depends(DESK)):
    try:
        packages.subscribe(conn, member_id=member_id, package_id=parse_int(package_id, "Gói tập"),
                           start_date=parse_date(start_date, "Ngày bắt đầu"))
        flash(request, "Đã đăng ký gói và lập hóa đơn kỳ đầu.")
    except BusinessError as exc:
        flash(request, str(exc), "error")
    return redirect(f"/members/{member_id}")


@router.post("/subscriptions/{subscription_id}/{action}")
def subscription_action(request: Request, subscription_id: int, action: str, conn=Depends(get_conn),
                        user: CurrentUser = Depends(DESK)):
    handlers = {"pause": (packages.pause_subscription, "Đã tạm dừng gói."),
                "resume": (packages.resume_subscription, "Đã tiếp tục gói."),
                "end": (packages.end_subscription, "Đã kết thúc gói.")}
    sub = packages.get_subscription(conn, subscription_id)
    if sub is None or action not in handlers:
        raise HTTPException(404)
    handler, message = handlers[action]
    try:
        handler(conn, subscription_id)
        flash(request, message)
    except BusinessError as exc:
        flash(request, str(exc), "error")
    return redirect(f"/members/{sub['member_id']}")
