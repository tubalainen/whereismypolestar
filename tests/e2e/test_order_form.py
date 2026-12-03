"""E2E: fill in and submit the order form against the running app (BASE_URL)."""

import os
from datetime import date, timedelta

import httpx

BASE_URL = os.environ.get("BASE_URL", "http://localhost:8000")


def test_submit_order_form_and_get_estimate():
    with httpx.Client(base_url=BASE_URL, timeout=10) as client:
        page = client.get("/")
        assert 'id="order-form"' in page.text
        assert client.get("/static/form.js").status_code == 200
        # #51: storing the form in the browser is opt-in.
        assert 'id="remember-me"' in page.text

        loaded = (date.today() - timedelta(days=20)).isoformat()
        result = client.post(
            "/estimate",
            data={"model": "polestar-4-suv", "city": "Oslo", "loaded_on_ship": loaded},
        )
        assert result.status_code == 200
        assert "Estimated pickup" in result.text
        # The result page shows the timeline with the car at sea right now.
        assert 'data-leg="sea" aria-current="step"' in result.text
        assert "How is this calculated?" in result.text
        # Progress bar to pickup and the map with the estimated position at sea.
        assert 'role="progressbar"' in result.text
        assert 'id="route-map"' in result.text
        assert client.get("/static/map.js").status_code == 200


def test_invalid_form_is_rejected_with_a_message():
    with httpx.Client(base_url=BASE_URL, timeout=10) as client:
        result = client.post("/estimate", data={"model": "polestar-4-suv", "city": "Oslo"})
        assert result.status_code == 422
        assert "Enter at least one date." in result.text


def test_hangzhou_bay_car_sails_from_china():
    # #37: a VIN with plant code F gets the route from China and says the port is unconfirmed.
    with httpx.Client(base_url=BASE_URL, timeout=10) as client:
        loaded = (date.today() - timedelta(days=20)).isoformat()
        result = client.post(
            "/estimate",
            data={
                "model": "polestar-4",
                "city": "Oslo",
                "loaded_on_ship": loaded,
                "vin": "YSRYKEAE1SF000123",
            },
        )
        assert result.status_code == 200
        assert "Hangzhou Bay, China" in result.text
        assert "is not confirmed by any public source" in result.text
        assert "sea route from China to Zeebrugge" in result.text
        assert "Loading in China" in result.text


def test_ready_in_zeebrugge_soon_shows_nordic_sailings_when_scheduled():
    # #42: loaded about 50 days ago, the car is ready in Zeebrugge about now. The sailing
    # list comes from UECC's live schedule, which the test cannot control: when the app
    # has fetched it, the list names a ship and a port in the right country.
    loaded = (date.today() - timedelta(days=50)).isoformat()
    with httpx.Client(base_url=BASE_URL, timeout=10) as client:
        for city, country, ports in (
            ("Göteborg", "Sweden", ("Gothenburg", "Wallhamn")),
            ("Oslo", "Norway", ("Drammen", "Gothenburg")),
        ):
            result = client.post(
                "/estimate",
                data={"model": "polestar-4-suv", "city": city, "loaded_on_ship": loaded},
            )
            assert result.status_code == 200
            assert "Estimated pickup" in result.text
            if "Possible ships to" in result.text:
                assert f"Possible ships to {country}" in result.text
                assert "Leaves Zeebrugge" in result.text
                assert any(f"due in {p}" in result.text or f"in {p}" in result.text for p in ports)
