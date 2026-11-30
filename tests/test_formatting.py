from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

import pytest

from app.errors import BusinessError
from app.web import formatting as fm


def test_display_formats():
    assert fm.format_vnd(Decimal("1500000")) == "1.500.000 ₫"
    assert fm.format_vnd(0) == "0 ₫"
    assert fm.format_date(date(2026, 11, 4)) == "04/11/2026"
    utc = datetime(2026, 11, 3, 11, 0, tzinfo=timezone.utc)
    assert fm.format_time(utc) == "18:00"
    assert fm.format_date(datetime(2026, 11, 3, 18, 0, tzinfo=timezone.utc)) == "04/11/2026"   # 01:00 next day in VN
    assert fm.format_datetime(utc) == "03/11/2026 18:00"
    assert fm.label("overdue") == "Quá hạn" and fm.label("unknown") == "unknown"


def test_form_parsing():
    assert fm.parse_date("2026-11-04") == fm.parse_date("04/11/2026") == date(2026, 11, 4)
    assert fm.parse_optional_date("") is None
    assert fm.parse_time("18:30") == time(18, 30)
    start, end = fm.parse_slot("2026-11-03", "18:00", "19:00")
    assert start.utcoffset() == timedelta(hours=7) and (start.hour, end.hour) == (18, 19)
    start, end = fm.parse_slot("2026-11-03", "23:30", "00:30")
    assert end - start == timedelta(hours=1)
    assert fm.parse_money("1.500.000 ₫") == Decimal(1500000)
    assert fm.parse_int("12", "Sĩ số") == 12


@pytest.mark.parametrize("call", [
    lambda: fm.parse_date("31/02/2026"), lambda: fm.parse_time("25:00"), lambda: fm.parse_money("-500"),
    lambda: fm.parse_money("abc"), lambda: fm.parse_money("1.500,50"), lambda: fm.parse_money("1,5"),
    lambda: fm.parse_money("1.50"), lambda: fm.parse_money("²"), lambda: fm.parse_money(""),
    lambda: fm.parse_money("1.500,000"), lambda: fm.parse_int("x", "Sĩ số"),
    lambda: fm.parse_money("1000000000000"), lambda: fm.parse_money("1.000.000.000.000"),
])
def test_bad_input_raises_business_error(call):
    with pytest.raises(BusinessError):
        call()


@pytest.mark.parametrize("raw", ["1.500.000 ₫", "1,500,000", "500000", "500.000đ"])
def test_money_accepts_plain_and_grouped(raw):
    assert fm.parse_money(raw) == Decimal(raw.replace(".", "").replace(",", "").rstrip(" ₫đ"))


def test_money_limit_is_twelve_digits():
    assert fm.parse_money("999.999.999.999") == Decimal(999999999999)
    with pytest.raises(BusinessError, match="Số tiền không hợp lệ"):
        fm.parse_money("1000000000000")
