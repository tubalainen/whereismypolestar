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
