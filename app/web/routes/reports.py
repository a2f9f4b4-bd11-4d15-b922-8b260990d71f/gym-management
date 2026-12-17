from datetime import date, timedelta

from fastapi import APIRouter, Depends, Request

from app.errors import BusinessError
from app.services import clock, reports
from app.web.deps import MANAGER, CurrentUser, get_conn
from app.web.formatting import local_dt, parse_date, parse_int, parse_time
from app.web.templating import render

router = APIRouter()
DEFAULT_RANGE = timedelta(days=6)
LAST_REVENUE_YEAR = date.max.year - 1


@router.get("/reports")
def reports_page(request: Request, year: str = "", start: str = "", end: str = "", free_day: str = "",
                 free_start: str = "", free_end: str = "", conn=Depends(get_conn),
                 user: CurrentUser = Depends(MANAGER)):
    today = clock.today(conn)
    default_anchor = min(today, date.max - timedelta(days=7))
    default_start = default_anchor - timedelta(days=default_anchor.weekday())
    default_year = min(today.year, LAST_REVENUE_YEAR)
    errors = []

    try:
        report_year = parse_int(year, "Năm") if year else default_year
        if not 1 <= report_year <= LAST_REVENUE_YEAR:
            raise BusinessError(f"Năm không hợp lệ. Nhập năm từ 1 đến {LAST_REVENUE_YEAR}.")
    except BusinessError as exc:
        errors.append(str(exc))
        report_year = default_year

    try:
        range_start = parse_date(start, "Từ ngày") if start else default_start
        if end:
            range_end = parse_date(end, "Đến ngày")
        elif range_start < date.max - DEFAULT_RANGE:
            range_end = range_start + DEFAULT_RANGE
        else:
            raise BusinessError("Đến ngày không hợp lệ cho khoảng báo cáo.")
        range_start, range_end = sorted((range_start, range_end))
        if range_end == date.max:
            raise BusinessError("Đến ngày không hợp lệ cho khoảng báo cáo.")
    except BusinessError as exc:
        errors.append(str(exc))
        range_start, range_end = default_start, default_start + DEFAULT_RANGE

    free = None
    if free_day or free_start or free_end:
        try:
            if not (free_day and free_start and free_end):
                raise BusinessError("Nhập đủ ngày, giờ bắt đầu và giờ kết thúc để tìm phòng trống.")
            day = parse_date(free_day)
            start_time = parse_time(free_start, "Giờ bắt đầu")
            end_time = parse_time(free_end, "Giờ kết thúc")
            if end_time <= start_time:
                raise BusinessError("Giờ kết thúc phải sau giờ bắt đầu trong cùng ngày.")
            free = reports.free_rooms(conn, local_dt(day, start_time), local_dt(day, end_time))
        except BusinessError as exc:
            errors.append(str(exc))

    return render(request, "reports.html", {
        "error": " ".join(errors),
        "year": report_year,
        "last_revenue_year": LAST_REVENUE_YEAR,
        "start": range_start,
        "end": range_end,
        "revenue": reports.revenue_by_package_month(conn, report_year),
        "fill": reports.class_fill_rates(conn, range_start, range_end),
        "hours": reports.trainer_hours(conn, range_start, range_end),
        "busiest": reports.busiest_slots(conn, range_start, range_end),
        "expiring": reports.expiring_soon(conn),
        "free_day": free_day,
        "free_start": free_start,
        "free_end": free_end,
        "free": free,
    })
