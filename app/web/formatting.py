import re
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from app.errors import BusinessError

VN = ZoneInfo("Asia/Ho_Chi_Minh")
WEEKDAYS = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ Nhật"]
LABELS = {
    "unpaid": "Chưa thanh toán", "partial": "Thanh toán một phần", "paid": "Đã thanh toán", "overdue": "Quá hạn",
    "active": "Đang hiệu lực", "paused": "Tạm dừng", "ended": "Đã kết thúc",
    "scheduled": "Đã xếp", "cancelled": "Đã hủy", "in_progress": "Đang làm", "done": "Hoàn thành",
    "cash": "Tiền mặt", "transfer": "Chuyển khoản", "card": "Thẻ",
    "trainer": "Huấn luyện viên", "technician": "Kỹ thuật viên", "receptionist": "Lễ tân", "manager": "Quản lý",
    "class": "Lớp nhóm", "pt": "PT 1-1",
}


def label(code) -> str:
    return LABELS.get(code, code)


def format_vnd(amount) -> str:
    if amount is None:
        return ""
    return f"{int(Decimal(amount)):,}".replace(",", ".") + " ₫"


def format_date(value) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        value = value.astimezone(VN).date()
    return value.strftime("%d/%m/%Y")


def format_time(value: datetime) -> str:
    return value.astimezone(VN).strftime("%H:%M") if value else ""


def format_datetime(value: datetime) -> str:
    return value.astimezone(VN).strftime("%d/%m/%Y %H:%M") if value else ""


def parse_date(raw: str, field: str = "Ngày") -> date:
    text = (raw or "").strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise BusinessError(f"{field} không hợp lệ (dd/mm/yyyy).")


def parse_optional_date(raw: str, field: str = "Ngày") -> date | None:
    return parse_date(raw, field) if (raw or "").strip() else None


def parse_time(raw: str, field: str = "Giờ") -> time:
    try:
        return datetime.strptime((raw or "").strip(), "%H:%M").time()
    except ValueError:
        raise BusinessError(f"{field} không hợp lệ (HH:MM).") from None


def local_dt(day: date, t: time) -> datetime:
    return datetime.combine(day, t, tzinfo=VN)


def parse_slot(day: str, start: str, end: str) -> tuple[datetime, datetime]:
    d = parse_date(day)
    starts = local_dt(d, parse_time(start, "Giờ bắt đầu"))
    ends = local_dt(d, parse_time(end, "Giờ kết thúc"))
    if ends <= starts:          # e.g. 23:30–00:30 ends the next day
        ends += timedelta(days=1)
    return starts, ends


def parse_int(raw: str, field: str) -> int:
    try:
        return int((raw or "").strip())
    except ValueError:
        raise BusinessError(f"{field} phải là số nguyên.") from None


def parse_money(raw: str) -> Decimal:
    text = re.sub(r"\s|₫|đ|VND", "", (raw or ""), flags=re.IGNORECASE)
    if re.fullmatch(r"[0-9]+", text):
        digits = text
    else:
        match = re.fullmatch(r"[0-9]{1,3}(?P<sep>[.,])[0-9]{3}(?:(?P=sep)[0-9]{3})*", text)
        if not match:
            raise BusinessError("Số tiền không hợp lệ.")
        digits = text.replace(match["sep"], "")
    if len(digits) > 12:        # numeric(12, 0) in the database
        raise BusinessError("Số tiền không hợp lệ.")
    return Decimal(digits)
