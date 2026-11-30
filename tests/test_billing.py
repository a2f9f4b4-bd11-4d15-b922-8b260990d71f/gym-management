import threading
import time
from datetime import date
from decimal import Decimal

import psycopg
import pytest

from app import db
from app.errors import BusinessError
from app.services import billing, packages
from tests import factories as f


def status(conn, invoice_id):
    return billing.get_invoice(conn, invoice_id)["status"]


def test_status_progression_and_payment_cap(conn):
    f.set_today(conn, date(2026, 11, 4))
    inv = f.first_invoice(conn, f.subscription(conn, start=date(2026, 11, 4), price=500000))
    assert status(conn, inv) == "unpaid"
    billing.record_payment(conn, invoice_id=inv, amount=200000, method="cash")
    assert status(conn, inv) == "partial"
    with pytest.raises(BusinessError, match="vượt quá số còn nợ 300.000 ₫"):
        billing.record_payment(conn, invoice_id=inv, amount=300001, method="cash")
    billing.record_payment(conn, invoice_id=inv, amount=300000, method="transfer")
    invoice = billing.get_invoice(conn, inv)
    assert (invoice["status"], invoice["paid_amount"], invoice["remaining"]) == ("paid", Decimal("500000"), 0)
    with pytest.raises(BusinessError, match="đã được thanh toán đủ"):
        billing.record_payment(conn, invoice_id=inv, amount=1, method="cash")
    assert [p["amount"] for p in billing.list_payments(conn, inv)] == [Decimal("200000"), Decimal("300000")]


def test_payment_input_validation(conn):
    inv = f.first_invoice(conn, f.subscription(conn, start=date(2026, 11, 4)))
    with pytest.raises(BusinessError, match="Hình thức thanh toán"):
        billing.record_payment(conn, invoice_id=inv, amount=1000, method="bitcoin")
    with pytest.raises(BusinessError, match="phải lớn hơn 0"):
        billing.record_payment(conn, invoice_id=inv, amount=0, method="cash")


def test_overdue_after_due_date_and_debtor_list(conn):
    f.set_today(conn, date(2026, 11, 4))
    m = f.member(conn, "Hoàng Thị Bình")
    inv = f.first_invoice(conn, f.subscription(conn, start=date(2026, 11, 4), member=m))
    f.set_today(conn, date(2026, 11, 11))            # due date itself: not overdue yet
    assert status(conn, inv) == "unpaid" and billing.list_debtors(conn) == []
    f.set_today(conn, date(2026, 11, 12))
    assert status(conn, inv) == "overdue"
    billing.record_payment(conn, invoice_id=inv, amount=100000, method="cash")
    assert status(conn, inv) == "overdue"            # partial payment does not clear the debt
    [debtor] = billing.list_debtors(conn)
    assert (debtor["member_id"], debtor["full_name"], debtor["amount_owed"], debtor["days_overdue"]) == (
        m, "Hoàng Thị Bình", Decimal("400000"), 1)
    billing.record_payment(conn, invoice_id=inv, amount=400000, method="card")
    assert status(conn, inv) == "paid" and billing.list_debtors(conn) == []


def periods(conn, subscription_id):
    return [r["period_index"] for r in conn.execute(
        "SELECT period_index FROM invoice WHERE subscription_id = %s ORDER BY period_index", (subscription_id,))]


def test_billing_run_is_idempotent_and_skips_paused_periods(conn):
    f.set_today(conn, date(2026, 11, 4))
    a = f.subscription(conn, start=date(2026, 10, 1))
    b = f.subscription(conn, start=date(2026, 10, 1))
    assert billing.run_billing(conn, date(2026, 11, 4)) == 2      # November (period 1) for both
    assert billing.run_billing(conn, date(2026, 11, 4)) == 0
    total = billing.count_invoices(conn)
    f.set_today(conn, date(2026, 11, 20))
    assert billing.run_billing(conn) == 0 and billing.count_invoices(conn) == total
    packages.pause_subscription(conn, b)
    assert billing.run_billing(conn, date(2026, 12, 5)) == 1      # only a's December
    f.set_today(conn, date(2027, 1, 3))
    packages.resume_subscription(conn, b)                         # bills b's January (period 3) at once
    assert periods(conn, b) == [0, 1, 3]
    assert billing.run_billing(conn, date(2027, 1, 5)) == 1       # a's January only
    assert periods(conn, b) == [0, 1, 3]                          # December (2) skipped while paused
    assert periods(conn, a) == [0, 1, 2, 3]
    assert billing.run_billing(conn) == 0                         # default as_of = app_today(): nothing new


def test_billing_run_never_skips_a_period(conn):
    f.set_today(conn, date(2026, 1, 1))
    sub = f.subscription(conn, start=date(2026, 1, 1))
    assert billing.run_billing(conn, date(2026, 1, 31)) == 0
    assert billing.run_billing(conn, date(2026, 3, 1)) == 2       # February is not skipped
    assert periods(conn, sub) == [0, 1, 2]


def test_back_dated_subscription_gets_every_elapsed_period(conn):
    f.set_today(conn, date(2026, 11, 4))
    sub = f.subscription(conn, start=date(2026, 8, 4))
    assert periods(conn, sub) == [0]
    assert billing.run_billing(conn) == 3                         # September, October, November
    assert periods(conn, sub) == [0, 1, 2, 3]
    assert billing.run_billing(conn) == 0


def test_invoices_and_payments_are_permanent(conn):
    inv = f.first_invoice(conn, f.subscription(conn, start=date(2026, 11, 4)))
    pay = billing.record_payment(conn, invoice_id=inv, amount=1000, method="cash")
    for sql, args in [("DELETE FROM invoice WHERE id = %s", (inv,)),
                      ("DELETE FROM payment WHERE id = %s", (pay,)),
                      ("UPDATE payment SET amount = 5 WHERE id = %s", (pay,))]:
        with pytest.raises(psycopg.errors.RaiseException):
            with conn.transaction():
                conn.execute(sql, args)


def test_concurrent_payments_cannot_exceed_the_invoice(committed_url):
    with db.connect(committed_url) as setup:
        f.set_today(setup, date(2026, 11, 4))
        inv = f.first_invoice(setup, f.subscription(setup, start=date(2026, 11, 4), price=500000))
        setup.commit()
    insert = "INSERT INTO payment (invoice_id, amount, method) VALUES (%s, 300000, 'cash')"
    first, second = db.connect(committed_url), db.connect(committed_url)
    try:
        first.execute(insert, (inv,))                 # holds the invoice row lock, not committed
        outcome = {}

        def pay_second():
            try:
                second.execute(insert, (inv,))
                second.commit()
                outcome["result"] = "committed"
            except psycopg.Error as exc:
                second.rollback()
                outcome["result"] = exc

        worker = threading.Thread(target=pay_second)
        worker.start()
        time.sleep(0.5)
        assert worker.is_alive(), "second payment must wait for the first transaction"
        first.commit()
        worker.join(timeout=10)
        assert isinstance(outcome["result"], psycopg.errors.RaiseException)
        assert "vượt quá" in str(outcome["result"])
    finally:
        first.close()
        second.close()
