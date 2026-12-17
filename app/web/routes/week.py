from datetime import date, time, timedelta

from fastapi import APIRouter, Depends, Request

from app.errors import BusinessError
from app.services import clock, people, scheduling
from app.web.deps import ANY, CurrentUser, Forbidden, get_conn
from app.web.formatting import VN, WEEKDAYS, local_dt, parse_date
from app.web.templating import render

router = APIRouter()
WEEK = timedelta(days=7)
LAST_WEEK_ANCHOR = date.max - WEEK
MAX_ID = 2**63 - 1


def _monday(day: date) -> date:
    return day - timedelta(days=day.weekday())


def _filter_id(raw: str) -> int | None:
    digits = raw.lstrip("0")
    if not (digits.isascii() and digits.isdecimal() and len(digits) <= 19):
        return None
    value = int(digits)
    return value if value <= MAX_ID else None


@router.get("/week")
def week_view(request: Request, week: str = "", trainer_id: str = "", room_id: str = "",
              conn=Depends(get_conn), user: CurrentUser = Depends(ANY)):
    is_trainer = user.role == "trainer"
    if is_trainer:
        if user.staff_person_id is None:
            raise Forbidden()
        selected_trainer, selected_room = user.staff_person_id, None
    else:
        selected_trainer, selected_room = _filter_id(trainer_id), _filter_id(room_id)

    error = None
    default_monday = _monday(min(clock.today(conn), LAST_WEEK_ANCHOR))
    try:
        monday = _monday(parse_date(week, "Ngày chọn")) if week else default_monday
        if monday > LAST_WEEK_ANCHOR:
            raise BusinessError("Ngày chọn không hợp lệ cho lịch tuần.")
    except BusinessError as exc:
        error = str(exc)
        monday = default_monday

    next_monday = monday + WEEK
    sessions = scheduling.list_sessions(conn, start=local_dt(monday, time()),
                                        end=local_dt(next_monday, time()),
                                        trainer_id=selected_trainer, room_id=selected_room)
    days = []
    sessions_by_day = {}
    for offset, name in enumerate(WEEKDAYS):
        day = monday + timedelta(days=offset)
        sessions_by_day[day] = []
        days.append({"date": day, "name": name, "sessions": sessions_by_day[day]})
    for session in sessions:
        sessions_by_day[session["starts_at"].astimezone(VN).date()].append(session)

    filter_qs = ""
    if not is_trainer:
        filter_qs = "".join(f"&{name}={value}" for name, value in (
            ("trainer_id", selected_trainer), ("room_id", selected_room),
        ) if value is not None)
    return render(request, "week.html", {
        "error": error,
        "days": days,
        "monday": monday,
        "sunday": days[-1]["date"],
        "prev_week": monday - WEEK if monday >= date.min + WEEK else None,
        "next_week": next_monday if next_monday <= LAST_WEEK_ANCHOR else None,
        "trainer_id": selected_trainer,
        "room_id": selected_room,
        "filter_qs": filter_qs,
        "trainers": None if is_trainer else people.list_staff(conn, "trainer"),
        "rooms": None if is_trainer else scheduling.list_rooms(conn),
    })
