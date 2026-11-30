"""Where is My Polestar: web entry point."""

import contextlib
import logging
import mimetypes
from collections.abc import AsyncIterator
from datetime import date
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.ais.collector import start_collector
from app.order_form import MILESTONE_FIELDS, FormResult, cities, handle_form, models
from app.timeline import RESEARCH_URL, Timeline, build_timeline

BASE_DIR = Path(__file__).resolve().parent
mimetypes.add_type("application/manifest+json", ".webmanifest")

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")


@contextlib.asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    collector = start_collector()
    yield
    if collector:
        collector.cancel()
        with contextlib.suppress(BaseException):
            await collector


app = FastAPI(title="Where is My Polestar", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")


def nice_date(day: date) -> str:
    """For example "Fri 15 Jan 2027"."""
    return day.strftime("%a ") + str(day.day) + day.strftime(" %b %Y")


templates.env.filters["nice_date"] = nice_date


def today() -> date:
    """Today's date; a dependency so tests can fix it."""
    return date.today()


def _render(
    request: Request,
    result: FormResult,
    timeline: Timeline | None = None,
    status_code: int = 200,
) -> HTMLResponse:
    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "form": result,
            "models": models(),
            "cities": cities(),
            "milestones": MILESTONE_FIELDS,
            "timeline": timeline,
            "research_url": RESEARCH_URL,
        },
        status_code=status_code,
    )


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> FileResponse:
    """Browsers and bots ask for /favicon.ico directly."""
    return FileResponse(BASE_DIR / "static" / "icons" / "favicon.ico", media_type="image/x-icon")


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/", response_class=HTMLResponse)
def index(request: Request) -> HTMLResponse:
    return _render(request, FormResult(values={}))


@app.post("/estimate", response_class=HTMLResponse)
async def post_estimate(
    request: Request, current_date: Annotated[date, Depends(today)]
) -> HTMLResponse:
    form = await request.form()
    result = handle_form({key: str(value) for key, value in form.items()}, current_date)
    if result.errors:
        return _render(request, result, status_code=422)
    timeline = build_timeline(result.estimate, result.country, current_date)
    return _render(request, result, timeline)
