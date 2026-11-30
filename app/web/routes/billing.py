from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request

from app.errors import BusinessError
from app.services import billing
from app.web.deps import DESK, MANAGER, CurrentUser, get_conn
from app.web.formatting import parse_money
from app.web.templating import flash, redirect, render

router = APIRouter()
Text = Annotated[str, Form()]
METHOD_OPTIONS = [("cash", "Tiền mặt"), ("transfer", "Chuyển khoản"), ("card", "Thẻ")]
STATUS_OPTIONS = [("unpaid", "Chưa thanh toán"), ("partial", "Thanh toán một phần"),
                  ("paid", "Đã thanh toán"), ("overdue", "Quá hạn")]


@router.get("/invoices")
def invoice_list(request: Request, status: str = "", conn=Depends(get_conn), user: CurrentUser = Depends(DESK)):
    return render(request, "invoices/list.html", {"rows": billing.list_invoices(conn, status=status or None),
                                                  "status": status, "statuses": STATUS_OPTIONS})


@router.get("/invoices/{invoice_id}")
def invoice_detail(request: Request, invoice_id: int, conn=Depends(get_conn), user: CurrentUser = Depends(DESK)):
    invoice = billing.get_invoice(conn, invoice_id)
    if invoice is None:
        raise HTTPException(404)
    return render(request, "invoices/detail.html", {"invoice": invoice, "methods": METHOD_OPTIONS,
                                                    "payments": billing.list_payments(conn, invoice_id)})


@router.post("/invoices/{invoice_id}/payments")
def record_payment(request: Request, invoice_id: int, amount: Text = "", method: Text = "", note: Text = "",
                   conn=Depends(get_conn), user: CurrentUser = Depends(DESK)):
    try:
        billing.record_payment(conn, invoice_id=invoice_id, amount=parse_money(amount), method=method,
                               recorded_by=user.id, note=note)
        flash(request, "Đã ghi nhận thanh toán.")
    except BusinessError as exc:
        flash(request, str(exc), "error")
    return redirect(f"/invoices/{invoice_id}")


@router.post("/billing/run")
def run_billing(request: Request, conn=Depends(get_conn), user: CurrentUser = Depends(MANAGER)):
    created = billing.run_billing(conn)
    flash(request, f"Đã lập {created} hóa đơn mới.")
    return redirect("/invoices")


@router.get("/debtors")
def debtors(request: Request, conn=Depends(get_conn), user: CurrentUser = Depends(DESK)):
    return render(request, "debtors.html", {"rows": billing.list_debtors(conn)})
