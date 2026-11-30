from contextlib import contextmanager

import psycopg
from psycopg import errors as pg


class BusinessError(Exception):
    """A rejected operation. str(error) is a Vietnamese message that is safe to show to users."""


# Constraint / unique-index name -> message. Trigger errors (RAISE EXCEPTION) carry their own message.
CONSTRAINT_MESSAGES: dict[str, str] = {
    "person_phone_key": "Số điện thoại đã được dùng cho người khác.",
    "person_email_key": "Email đã được dùng cho người khác.",
    "person_phone_format": "Số điện thoại không hợp lệ (cần 10 chữ số, bắt đầu bằng 0).",
    "person_name_not_blank": "Họ tên không được để trống.",
    "staff_type_valid": "Loại nhân viên phải là HLV, kỹ thuật viên hoặc lễ tân.",
    "app_user_username_key": "Tên đăng nhập đã tồn tại.",
    "package_name_key": "Tên gói đã tồn tại.",
    "package_price_positive": "Giá gói phải lớn hơn 0.",
    "package_cycle_valid": "Chu kỳ thanh toán phải là 1, 3 hoặc 12 tháng.",
    "subscription_one_active_per_member": "Hội viên đã có một gói đang hiệu lực. Hãy tạm dừng hoặc kết thúc gói đó trước.",
    "invoice_one_per_period": "Kỳ thanh toán này đã có hóa đơn.",
    "payment_amount_positive": "Số tiền thanh toán phải lớn hơn 0.",
    "payment_method_valid": "Hình thức thanh toán phải là tiền mặt, chuyển khoản hoặc thẻ.",
    "room_name_key": "Tên phòng đã tồn tại.",
    "room_capacity_positive": "Sức chứa phòng phải lớn hơn 0.",
    "session_duration_valid": "Mỗi buổi tập phải dài từ 30 đến 120 phút.",
    "session_capacity_positive": "Sĩ số tối đa phải lớn hơn 0.",
    "session_kind_fields": "Thông tin buổi tập không hợp lệ (lớp nhóm cần tên lớp; buổi PT cần hội viên).",
    "session_pt_not_self": "HLV không thể đặt buổi PT với chính mình.",
    "session_trainer_no_overlap": "HLV vừa được xếp trùng giờ bởi một thao tác khác. Vui lòng tải lại trang và thử lại.",
    "session_room_no_overlap": "Phòng vừa được xếp trùng giờ bởi một thao tác khác. Vui lòng tải lại trang và thử lại.",
    "enrollment_member_no_overlap": "Hội viên vừa được xếp trùng giờ bởi một thao tác khác. Vui lòng tải lại trang và thử lại.",
    "enrollment_one_active_per_member_session": "Hội viên đã ghi danh buổi này.",
    "maintenance_period_valid": "Thời gian kết thúc bảo trì phải sau thời gian bắt đầu.",
}


def translate(exc: psycopg.Error) -> BusinessError | None:
    if isinstance(exc, pg.RaiseException):
        return BusinessError(exc.diag.message_primary)
    name = exc.diag.constraint_name
    if name in CONSTRAINT_MESSAGES:
        return BusinessError(CONSTRAINT_MESSAGES[name])
    if isinstance(exc, pg.NumericValueOutOfRange):
        return BusinessError("Số tiền quá lớn.")
    if isinstance(exc, pg.ForeignKeyViolation):
        return BusinessError("Dữ liệu tham chiếu không tồn tại.")
    if isinstance(exc, pg.DeadlockDetected | pg.SerializationFailure):
        return BusinessError("Hệ thống đang bận, vui lòng thử lại.")
    return None


@contextmanager
def business_rules():
    """Re-raise known database rule violations as BusinessError.

    Use as `with business_rules(), conn.transaction():` so the transaction rolls back first.
    """
    try:
        yield
    except psycopg.Error as exc:
        translated = translate(exc)
        if translated is None:
            raise
        raise translated from exc
