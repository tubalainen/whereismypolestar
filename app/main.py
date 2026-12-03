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
from app.estimate.engine import Leg
from app.estimate.engine import estimate as run_estimate
from app.method import method_context
from app.nordic import SHOWN, NordicSailing, nordic_sailings
from app.order_form import MILESTONE_FIELDS, FormResult, cities, handle_form, models
from app.schedule import open_schedule, start_schedule_refresh
from app.ship_view import ShipView, build_ship_view, open_store
from app.timeline import RESEARCH_URL, Timeline, build_timeline
from app.uecc import open_uecc, start_uecc_refresh
from app.version import app_version

BASE_DIR = Path(__file__).resolve().parent
mimetypes.add_type("application/manifest+json", ".webmanifest")

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")


@contextlib.asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    started = (start_collector(), start_schedule_refresh(), start_uecc_refresh())
    tasks = [t for t in started if t]
    yield
    for task in tasks:
        task.cancel()
        with contextlib.suppress(BaseException):
            await task


app = FastAPI(title="Where is My Polestar?", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")


def nice_date(day: date) -> str:
    """For example "Fri 15 Jan 2027"."""
    return day.strftime("%a ") + str(day.day) + day.strftime(" %b %Y")


def position(lat: float, lon: float) -> str:
    """For example "51.3° N, 3.2° E": a readable latitude and longitude (#59)."""
    ns = "N" if lat >= 0 else "S"
    ew = "E" if lon >= 0 else "W"
    return f"{abs(lat):.1f}° {ns}, {abs(lon):.1f}° {ew}"


templates.env.filters["nice_date"] = nice_date
templates.env.globals["position"] = position
templates.env.globals["app_version"] = app_version()


def today() -> date:
    """Today's date; a dependency so tests can fix it."""
    return date.today()


def _render(
    request: Request,
    result: FormResult,
    timeline: Timeline | None = None,
    status_code: int = 200,
    ship_view: ShipView | None = None,
    nordic: list[NordicSailing] | None = None,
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
            "ship_view": ship_view,
            "map_data": ship_view.map_data() if ship_view else None,
            "research_url": RESEARCH_URL,
            "nordic": (nordic or [])[:SHOWN],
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


@app.get("/how-it-works", response_class=HTMLResponse)
def how_it_works(request: Request) -> HTMLResponse:
    """How each step of the estimate is calculated, with the times from legs.toml."""
    return templates.TemplateResponse(request, "how-it-works.html", method_context())


@app.post("/estimate", response_class=HTMLResponse)
async def post_estimate(
    request: Request, current_date: Annotated[date, Depends(today)]
) -> HTMLResponse:
    form = await request.form()
    result = handle_form({key: str(value) for key, value in form.items()}, current_date)
    if result.errors:
        return _render(request, result, status_code=422)
    store = open_store()
    schedule = open_schedule()
    plant = result.plant
    # Hangzhou Bay cars get ships from the Shanghai and Taicang schedules (#37). Luqiao and
    # Chengdu: not confirmed that they still build cars for Europe, so no ship guess (#33).
    origin = "CN" if plant and plant.country_code == "CN" else "KR"
    view = (
        None
        if origin == "CN" and plant.code != "F"
        else build_ship_view(result.estimate, current_date, store, schedule=schedule, origin=origin)
    )
    sea = {}
    if view and view.sea_arrival:
        # A likely ship with a recent position: its own arrival replaces the typical sea time.
        sea = {"sea_arrival": view.sea_arrival, "sea_arrival_seen": view.arrival_seen}
        result.estimate = run_estimate(result.input, **sea)
        view = build_ship_view(result.estimate, current_date, store, keep=view, origin=origin)
    # The short-sea sailings the car can catch once it is ready in Zeebrugge (#42).
    zeebrugge = next((leg for leg in result.estimate.legs if leg.leg is Leg.ZEEBRUGGE), None)
    nordic = (
        nordic_sailings(open_uecc(), store, result.country, zeebrugge.end.earliest)
        if zeebrugge
        else []
    )
    if nordic:
        pairs = [(s.zeebrugge, s.arrives) for s in nordic]
        result.estimate = run_estimate(result.input, **sea, short_sea_sailings=pairs)
    timeline = build_timeline(
        result.estimate, result.country, current_date, region=result.input.region
    )
    return _render(request, result, timeline, ship_view=view, nordic=nordic)
