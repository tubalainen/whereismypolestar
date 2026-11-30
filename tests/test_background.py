"""The photo background (#22) is served, referenced and stays out of the way."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app

ROOT = Path(__file__).parents[1]
CSS = (ROOT / "app/static/style.css").read_text(encoding="utf-8")
client = TestClient(app)


@pytest.mark.parametrize("name", ["car-bg-2400.webp", "car-bg-1280.webp", "car-edges-mask.webp"])
def test_background_images_are_served_and_small(name):
    response = client.get(f"/static/img/{name}")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/webp"
    assert len(response.content) < 400_000
    assert f"/static/img/{name}" in CSS


def test_page_has_a_decorative_backdrop():
    html = client.get("/").text
    assert '<div class="backdrop" aria-hidden="true"></div>' in html


def test_shimmer_respects_reduced_motion():
    reduced = CSS.split("@media (prefers-reduced-motion: reduce)")[1]
    assert ".backdrop::after" in reduced and "animation: none" in reduced
