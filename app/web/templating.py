from pathlib import Path

from fastapi import Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates

from app.web import formatting


def _context(request: Request) -> dict:
    flash = request.session.pop("flash", None) if "session" in request.scope else None
    return {"current_user": getattr(request.state, "user", None), "flash": flash}


templates = Jinja2Templates(directory=Path(__file__).parent / "templates", context_processors=[_context])
templates.env.filters.update(vnd=formatting.format_vnd, dmy=formatting.format_date, hm=formatting.format_time,
                             dmyhm=formatting.format_datetime, label=formatting.label)
templates.env.globals.update(WEEKDAYS=formatting.WEEKDAYS)


def render(request: Request, name: str, context: dict | None = None, status_code: int = 200):
    return templates.TemplateResponse(request, name, context or {}, status_code=status_code)


def redirect(url: str) -> RedirectResponse:
    return RedirectResponse(url, status_code=303)


def flash(request: Request, message: str, kind: str = "ok") -> None:
    request.session["flash"] = {"message": message, "kind": kind}
