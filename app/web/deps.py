from dataclasses import dataclass

from fastapi import Depends, Request

from app import db
from app.services import auth


class NotAuthenticated(Exception):
    pass


class Forbidden(Exception):
    pass


def get_conn(request: Request):
    with db.get_pool(request.app.state.database_url).connection() as conn:
        yield conn


@dataclass(frozen=True)
class CurrentUser:
    id: int
    username: str
    role: str
    staff_person_id: int | None
    display_name: str


def current_user(request: Request, conn=Depends(get_conn)) -> CurrentUser:
    user_id = request.session.get("user_id")
    row = auth.get_user(conn, user_id) if user_id else None
    if row is None or not row["is_active"]:
        request.session.clear()
        raise NotAuthenticated()
    user = CurrentUser(id=row["id"], username=row["username"], role=row["role"],
                       staff_person_id=row["staff_person_id"], display_name=row["display_name"])
    request.state.user = user
    return user


def require_roles(*roles: str):
    def dependency(user: CurrentUser = Depends(current_user)) -> CurrentUser:
        if user.role not in roles:
            raise Forbidden()
        return user
    return dependency


MANAGER = require_roles("manager")
DESK = require_roles("manager", "receptionist")
ANY = require_roles("manager", "receptionist", "trainer")
