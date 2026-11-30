"""Where is My Polestar: web entry point."""

from datetime import date
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.order_form import MILESTONE_FIELDS, FormResult, cities, handle_form, models

BASE_DIR = Path(__file__).resolve().parent

app = FastAPI(title="Where is My Polestar")
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")


def today() -> date:
    """Today's date; a dependency so tests can fix it."""
    return date.today()


def _render(request: Request, result: FormResult, status_code: int = 200) -> HTMLResponse:
    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "form": result,
            "models": models(),
            "cities": cities(),
            "milestones": MILESTONE_FIELDS,
        },
        status_code=status_code,
    )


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
    return _render(request, result, status_code=422 if result.errors else 200)
