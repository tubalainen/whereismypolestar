"""E2E: runs against the app started with `docker compose up` (BASE_URL)."""

import os

import httpx

BASE_URL = os.environ.get("BASE_URL", "http://localhost:8000")


def test_start_page_and_styles_are_served():
    page = httpx.get(f"{BASE_URL}/", timeout=10)
    assert page.status_code == 200
    assert "Where is My Polestar" in page.text

    css = httpx.get(f"{BASE_URL}/static/style.css", timeout=10)
    assert css.status_code == 200
