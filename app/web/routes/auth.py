from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request

from app.services import auth
from app.web.deps import ANY, CurrentUser, get_conn
from app.web.templating import redirect, render

router = APIRouter()
HOME = {"manager": "/reports", "receptionist": "/members", "trainer": "/week"}


@router.get("/")
def home(user: CurrentUser = Depends(ANY)):
    return redirect(HOME[user.role])


@router.get("/login")
def login_form(request: Request):
    return render(request, "login.html")


@router.post("/login")
def login_submit(request: Request, username: Annotated[str, Form()] = "", password: Annotated[str, Form()] = "",
                 conn=Depends(get_conn)):
    user = auth.authenticate(conn, username, password)
    if user is None:
        return render(request, "login.html", {"error": "Sai tên đăng nhập hoặc mật khẩu.", "username": username}, 400)
    request.session.clear()
    request.session["user_id"] = user["id"]
    return redirect("/")


@router.post("/logout")
def logout(request: Request):
    request.session.clear()
    return redirect("/login")
