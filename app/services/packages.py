from datetime import date
from decimal import Decimal

from app.errors import BusinessError, business_rules

CYCLES = (1, 3, 12)


def _clean_name(raw: str) -> str:
    name = " ".join((raw or "").split())
    if not name:
        raise BusinessError("Tên gói không được để trống.")
    return name


def create_package(conn, *, name: str, price, cycle_months: int) -> int:
    with business_rules(), conn.transaction():
        return conn.execute(
            "INSERT INTO package (name, price, cycle_months) VALUES (%s, %s, %s) RETURNING id",
            (_clean_name(name), Decimal(price), cycle_months)).fetchone()["id"]


def update_package(conn, package_id: int, *, name: str, price, is_active: bool) -> None:
    with business_rules(), conn.transaction():
        cur = conn.execute("UPDATE package SET name = %s, price = %s, is_active = %s WHERE id = %s",
                           (_clean_name(name), Decimal(price), is_active, package_id))
        if cur.rowcount == 0:
            raise BusinessError("Không tìm thấy gói tập.")


def get_package(conn, package_id: int) -> dict | None:
    return conn.execute("SELECT * FROM package WHERE id = %s", (package_id,)).fetchone()


def list_packages(conn, active_only: bool = False) -> list[dict]:
    sql = "SELECT * FROM package" + (" WHERE is_active" if active_only else "") + " ORDER BY name"
    return conn.execute(sql).fetchall()


def subscribe(conn, *, member_id: int, package_id: int, start_date: date) -> int:
    with business_rules(), conn.transaction():
        return conn.execute(
            "INSERT INTO subscription (member_id, package_id, start_date) VALUES (%s, %s, %s) RETURNING id",
            (member_id, package_id, start_date)).fetchone()["id"]


def _transition(conn, subscription_id: int, *, allowed_from: tuple[str, ...], to: str, error: str) -> None:
    with business_rules(), conn.transaction():
        row = conn.execute("SELECT status FROM subscription WHERE id = %s FOR UPDATE", (subscription_id,)).fetchone()
        if row is None:
            raise BusinessError("Không tìm thấy đăng ký gói.")
        if row["status"] not in allowed_from:
            raise BusinessError(error)
        conn.execute("UPDATE subscription SET status = %s WHERE id = %s", (to, subscription_id))


def pause_subscription(conn, subscription_id: int) -> None:
    _transition(conn, subscription_id, allowed_from=("active",), to="paused",
                error="Chỉ tạm dừng được gói đang hiệu lực.")


def resume_subscription(conn, subscription_id: int) -> None:
    _transition(conn, subscription_id, allowed_from=("paused",), to="active",
                error="Chỉ tiếp tục được gói đang tạm dừng.")


def end_subscription(conn, subscription_id: int) -> None:
    _transition(conn, subscription_id, allowed_from=("active", "paused"), to="ended",
                error="Gói này đã kết thúc.")


def get_subscription(conn, subscription_id: int) -> dict | None:
    return conn.execute("SELECT * FROM subscription_current WHERE id = %s", (subscription_id,)).fetchone()


def list_subscriptions(conn, member_id: int) -> list[dict]:
    return conn.execute("SELECT * FROM subscription_current WHERE member_id = %s ORDER BY created_at DESC, id DESC",
                        (member_id,)).fetchall()
