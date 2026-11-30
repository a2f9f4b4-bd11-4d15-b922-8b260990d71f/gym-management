from datetime import date

from app.services import billing, packages
from tests import factories as f


def test_manager_manages_packages_receptionist_cannot(login, conn):
    manager = login("manager")
    resp = manager.post("/packages/new", data={"name": "Cơ bản", "price": "500.000", "cycle_months": "1"},
                        follow_redirects=False)
    assert resp.status_code == 303
    [pkg] = packages.list_packages(conn)
    assert pkg["price"] == 500000
    bad = manager.post("/packages/new", data={"name": "Lỗi", "price": "0", "cycle_months": "1"})
    assert bad.status_code == 400 and "Giá gói phải lớn hơn 0" in bad.text
    desk = login("receptionist")
    assert "500.000 ₫" in desk.get("/packages").text
    assert desk.get("/packages/new").status_code == 403
    assert desk.post(f"/packages/{pkg['id']}/edit", data={"name": "X", "price": "1", "is_active": "on"}).status_code == 403


def test_sell_package_then_collect_payments(login, conn):
    f.set_today(conn, date(2026, 11, 4))
    member = f.member(conn, "Vũ Văn Cường")
    pkg = f.package(conn, price=500000)
    client = login("receptionist")
    page = client.post(f"/members/{member}/subscriptions", data={"package_id": str(pkg), "start_date": "2026-11-04"}).text
    assert "Đã đăng ký gói" in page and "Chưa thanh toán" in page
    [invoice] = billing.list_invoices(conn, member_id=member)
    page = client.post(f"/invoices/{invoice['id']}/payments", data={"amount": "200.000", "method": "cash", "note": ""}).text
    assert "Đã ghi nhận thanh toán" in page and "Thanh toán một phần" in page
    page = client.post(f"/invoices/{invoice['id']}/payments", data={"amount": "400000", "method": "card"}).text
    assert "vượt quá số còn nợ 300.000 ₫" in page
    page = client.post(f"/invoices/{invoice['id']}/payments", data={"amount": "300000", "method": "transfer"}).text
    assert "Đã thanh toán" in page and "Chuyển khoản" in page


def test_subscription_actions(login, conn):
    f.set_today(conn, date(2026, 11, 4))
    member = f.member(conn)
    sub = f.subscription(conn, start=date(2026, 11, 1), member=member)
    client = login("receptionist")
    assert "Tạm dừng" in client.post(f"/subscriptions/{sub}/pause").text
    assert packages.get_subscription(conn, sub)["status"] == "paused"
    client.post(f"/subscriptions/{sub}/resume")
    client.post(f"/subscriptions/{sub}/end")
    assert packages.get_subscription(conn, sub)["status"] == "ended"
    assert "Chỉ tiếp tục" in client.post(f"/subscriptions/{sub}/resume").text


def test_billing_run_and_debtors(login, conn):
    f.set_today(conn, date(2026, 11, 20))
    member = f.member(conn, "Hoàng Thị Bình")
    f.subscription(conn, start=date(2026, 10, 1), member=member)
    manager = login("manager")
    assert "Đã lập 1 hóa đơn mới" in manager.post("/billing/run").text
    assert "Đã lập 0 hóa đơn mới" in manager.post("/billing/run").text
    debtors = manager.get("/debtors").text
    # October invoice (due 08/10) + November invoice (due 08/11), both unpaid on 20/11: 1.000.000 ₫, 43 days
    assert "Hoàng Thị Bình" in debtors and "1.000.000 ₫" in debtors and "<td>43</td>" in debtors
    assert "Quá hạn" in manager.get("/invoices", params={"status": "overdue"}).text
    assert login("receptionist").post("/billing/run").status_code == 403
