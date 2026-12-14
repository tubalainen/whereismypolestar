"""Integration tests: the order form posted through the app, with the real estimate config."""

import logging
import re
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.main import app, today
from app.order_form import cities, country_of, handle_form, region_of

TODAY = date(2026, 11, 30)


@pytest.fixture
def client():
    app.dependency_overrides[today] = lambda: TODAY
    yield TestClient(app)
    app.dependency_overrides.clear()


def post(client, **fields):
    data = {"model": "polestar-4-suv", "city": "Göteborg"} | fields
    return client.post("/estimate", data=data)


def test_start_page_shows_the_form(client):
    page = client.get("/")
    assert page.status_code == 200
    for text in ('name="model"', 'name="city"', 'name="loaded_on_ship"', "Clear my data"):
        assert text in page.text
    assert "Polestar 4 SUV" in page.text
    assert "Oslo" in page.text and "Stockholm" in page.text


def test_model_names_are_cupe_and_suv(client):
    # The two models are called exactly "Polestar 4 Cupé" and "Polestar 4 SUV".
    page = client.get("/").text
    select = re.search(r'<select name="model".*?</select>', page, re.S).group(0)
    names = re.findall(r'<option value="[^"]+"[^>]*>([^<]+)</option>', select)
    assert names == ["Polestar 4 SUV", "Polestar 4 Cupé"]


def test_remember_checkbox_is_opt_in_and_not_posted(client):
    # #51: saving the form in the browser needs consent, so the box starts unticked. It has
    # no name, so it is never sent to the server.
    for page in (client.get("/"), post(client, loaded_on_ship="2026-11-02")):
        match = re.search(r'<input[^>]*id="remember-me"[^>]*>', page.text)
        assert match, "remember checkbox missing"
        box = match.group(0)
        assert 'type="checkbox"' in box
        assert "checked" not in box
        assert "name=" not in box
        assert "Remember my answers in this browser" in page.text


def test_form_script_saves_only_with_consent(client):
    # #51: the script writes to localStorage only behind the "remember" check, and drops
    # what the old version saved without asking.
    js = client.get("/static/form.js").text
    assert js.count("setItem(") == 1
    save = js[js.index("function save()") :]
    assert save.index("remember.checked") < save.index("setItem(")
    assert '"wimp.order.v1"' in js and "removeItem(k)" in js


def test_valid_post_shows_the_estimate(client):
    page = post(client, order="2026-09-01", loaded_on_ship="2026-11-02")
    assert page.status_code == 200
    assert "Estimated pickup" in page.text
    assert 'data-leg="sea"' in page.text
    # The submitted values are rendered back into the form.
    assert 'value="2026-11-02"' in page.text


def test_norwegian_city_uses_norway(client):
    result = handle_form(
        {"model": "polestar-4-suv", "city": "Bergen", "loaded_on_ship": "2026-11-02"}, TODAY
    )
    assert result.country == "NO"
    assert result.estimate is not None


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({}, "Enter at least one date."),
        ({"model": ""}, "Choose your car model."),
        ({"city": "Copenhagen"}, "Choose your delivery city."),
        ({"order": "not-a-date"}, "Order date: not a valid date."),
        ({"loaded_on_ship": "2026-12-15"}, "Loaded on ship: cannot be in the future."),
        ({"order": "2020-05-01"}, "Order date: must be in 2023 or later."),
        (
            {"order": "2026-10-01", "loaded_on_ship": "2026-09-01"},
            "Loaded on ship cannot be before order date.",
        ),
    ],
)
def test_invalid_input_shows_a_clear_message(client, fields, message):
    page = post(client, **fields)
    assert page.status_code == 422
    assert message in page.text
    assert "Estimated pickup" not in page.text


def test_form_does_not_ask_for_a_pickup_appointment(client):
    # With a confirmed pickup day there is nothing left to estimate (#83).
    page = client.get("/")
    assert 'name="handover_appointment"' not in page.text
    assert "Pickup appointment" not in page.text


def test_a_remembered_pickup_appointment_is_ignored(client):
    # Browsers may still send the old field from data saved before #83.
    page = post(client, registration="2026-11-20", handover_appointment="2026-12-10")
    assert page.status_code == 200
    assert "Thu 10 Dec 2026" not in page.text
    assert "2026-12-10" not in page.text


def test_form_data_is_not_logged(client, caplog):
    with caplog.at_level(logging.DEBUG):
        post(client, order="2026-09-01", loaded_on_ship="2026-11-02")
    assert "2026-11-02" not in caplog.text
    assert "Göteborg" not in caplog.text


def test_dates_are_not_put_in_the_url(client):
    page = client.get("/")
    assert 'method="post"' in page.text


def test_city_list_covers_both_countries():
    assert set(cities()) == {"SE", "NO"}
    assert country_of("Stockholm") == "SE"
    assert country_of("Oslo") == "NO"
    assert country_of("Atlantis") is None


def test_every_norwegian_city_has_a_region_with_a_truck_time():
    from app.estimate.engine import load_config

    regions = load_config().regions("NO")
    assert regions
    for city in cities()["NO"]:
        assert region_of(city) in regions, city
    assert region_of("Oslo") == "Østlandet"
    assert region_of("Tromsø") == "Nord-Norge"
    assert region_of("Stockholm") is None


def test_result_names_the_region_of_the_truck_time(client):
    def result(city):
        page = post(client, city=city, loaded_on_ship="2026-11-02")
        assert page.status_code == 200
        return page.text

    oslo, tromso = result("Oslo"), result("Tromsø")
    assert "Truck to the handover point in Østlandet" in oslo
    assert "Truck to the handover point in Nord-Norge" in tromso
