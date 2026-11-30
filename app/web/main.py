from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware

from app import config
from app.web import routes
from app.web.deps import Forbidden, NotAuthenticated
from app.web.templating import redirect, render


def create_app(database_url: str | None = None) -> FastAPI:
    application = FastAPI(title="Quản lý phòng gym", docs_url=None, redoc_url=None, openapi_url=None)
    application.state.database_url = database_url or config.DATABASE_URL
    # SameSite=lax blocks cross-site form posts; internal app on a trusted network.
    application.add_middleware(SessionMiddleware, secret_key=config.SECRET_KEY, same_site="lax",
                               max_age=12 * 3600)
    application.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")
    for router in routes.ALL:
        application.include_router(router)

    @application.exception_handler(NotAuthenticated)
    async def _not_authenticated(request: Request, exc: NotAuthenticated):
        return redirect("/login")

    @application.exception_handler(Forbidden)
    async def _forbidden(request: Request, exc: Forbidden):
        return render(request, "error.html", {"message": "Bạn không có quyền truy cập chức năng này."}, 403)

    @application.exception_handler(RequestValidationError)
    async def _validation_error(request: Request, exc: RequestValidationError):
        return render(request, "error.html", {"message": "Dữ liệu gửi lên không hợp lệ."}, 422)

    @application.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException):
        messages = {404: "Không tìm thấy trang hoặc dữ liệu.", 405: "Thao tác không được hỗ trợ."}
        return render(request, "error.html", {"message": messages.get(exc.status_code, str(exc.detail))},
                      exc.status_code)

    return application


app = create_app()
