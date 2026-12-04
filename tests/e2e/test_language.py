"""E2E (#8): the page language follows the browser, and the switcher remembers a choice."""

import os

import httpx

BASE_URL = os.environ.get("BASE_URL", "http://localhost:8000")


def test_browser_language_picks_swedish_or_norwegian():
    sv = httpx.get(f"{BASE_URL}/", headers={"Accept-Language": "sv-SE,sv;q=0.9"}, timeout=10)
    assert '<html lang="sv">' in sv.text and "Din bil och dina datum" in sv.text
    nb = httpx.get(f"{BASE_URL}/how-it-works", headers={"Accept-Language": "nb-NO"}, timeout=10)
    assert '<html lang="nb">' in nb.text and "Slik beregner vi" in nb.text


def test_switcher_sets_a_cookie_that_wins_over_the_browser():
    with httpx.Client(base_url=BASE_URL, timeout=10) as client:
        switch = client.get("/lang/nb?next=/how-it-works")
        assert switch.status_code == 303
        assert switch.headers["location"] == "/how-it-works"
        page = client.get("/how-it-works", headers={"Accept-Language": "sv"})
        assert '<html lang="nb">' in page.text
