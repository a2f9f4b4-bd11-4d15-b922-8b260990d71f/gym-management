from datetime import date, datetime
from decimal import Decimal

from app.errors import BusinessError, business_rules

PAYMENT_METHODS = ("cash", "transfer", "card")
INVOICE_STATUSES = ("unpaid", "partial", "paid", "overdue")

_INVOICE_SELECT = ("SELECT s.*, pe.full_name FROM invoice_status s JOIN person pe ON pe.id = s.member_id")


def run_billing(conn, as_of: date | None = None) -> int:
    with business_rules(), conn.transaction():
        return conn.execute("SELECT generate_invoices(COALESCE(%s::date, app_today())) AS n", (as_of,)).fetchone()["n"]


def record_payment(conn, *, invoice_id: int, amount, method: str, recorded_by: int | None = None,
                   paid_at: datetime | None = None, note: str | None = None) -> int:
    if method not in PAYMENT_METHODS:
        raise BusinessError("Hình thức thanh toán phải là tiền mặt, chuyển khoản hoặc thẻ.")
    with business_rules(), conn.transaction():
        return conn.execute(
            "INSERT INTO payment (invoice_id, amount, method, recorded_by, paid_at, note)"
            " VALUES (%s, %s, %s, %s, COALESCE(%s, now()), %s) RETURNING id",
            (invoice_id, Decimal(amount), method, recorded_by, paid_at, (note or "").strip() or None),
        ).fetchone()["id"]


def get_invoice(conn, invoice_id: int) -> dict | None:
    return conn.execute(_INVOICE_SELECT + " WHERE s.id = %s", (invoice_id,)).fetchone()


def list_payments(conn, invoice_id: int) -> list[dict]:
    return conn.execute(
        "SELECT p.*, u.username AS recorded_by_name FROM payment p"
        " LEFT JOIN app_user u ON u.id = p.recorded_by WHERE p.invoice_id = %s ORDER BY p.paid_at, p.id",
        (invoice_id,)).fetchall()


def list_invoices(conn, *, member_id: int | None = None, status: str | None = None) -> list[dict]:
    sql, params = _INVOICE_SELECT + " WHERE TRUE", []
    if member_id is not None:
        sql += " AND s.member_id = %s"
        params.append(member_id)
    if status in INVOICE_STATUSES:
        sql += " AND s.status = %s"
        params.append(status)
    return conn.execute(sql + " ORDER BY s.due_date DESC, s.id DESC LIMIT 500", params).fetchall()


def list_debtors(conn) -> list[dict]:
    return conn.execute("SELECT * FROM debtor ORDER BY days_overdue DESC, amount_owed DESC").fetchall()


def count_invoices(conn) -> int:
    return conn.execute("SELECT count(*) AS n FROM invoice").fetchone()["n"]
