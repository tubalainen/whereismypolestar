"""#33: VIN field, the factory from the 11th character, and China-built cars."""

import logging
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.estimate.engine import Confidence, EstimateInput, Milestones, estimate
from app.main import app, today
from app.vin import VinError, parse_vin

KOREA_VIN = "YSRYKEAE1TK000123"  # 11th character K: Busan
CHINA_VIN = "YSRYKEAE1SF000123"  # 11th character F: Hangzhou Bay


@pytest.mark.parametrize(
    ("vin", "city", "country"),
    [
        (KOREA_VIN, "Busan", "KR"),
        (CHINA_VIN, "Hangzhou Bay", "CN"),
        ("YSMYKEAE1SL000123", "Luqiao (Taizhou)", "CN"),
        ("YSMYKEAE1SB000123", "Chengdu", "CN"),
    ],
)
def test_plant_from_the_11th_character(vin, city, country):
    cleaned, plant = parse_vin(vin)
    assert cleaned == vin
    assert (plant.city, plant.country_code) == (city, country)


def test_vin_is_cleaned_and_unknown_plants_are_not_guessed():
    cleaned, plant = parse_vin(" ysryk eae1t z000123 ")
    assert cleaned == "YSRYKEAE1TZ000123"
    assert plant is None


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        ("YSRYKEAE1TK00012", "should be 17 characters, this has 16"),
        ("YSRYKEAE1TK00012O", "never the letters I, O or Q"),
        ("WVWZZZ1KZ6W000123", "does not look like a Polestar VIN"),
    ],
)
def test_invalid_vins_are_rejected(raw, message):
    with pytest.raises(VinError, match=message):
        parse_vin(raw)


def run(model="polestar-4", plant_country=None):
    data = EstimateInput(
        model, "SE", Milestones(loaded_on_ship=date(2026, 11, 2)), plant_country=plant_country
    )
    return estimate(data)


def test_korean_vin_removes_the_china_note_for_the_coupe():
    assert "model_may_be_built_in_china" in run().notes
    korea = run(plant_country="KR")
    assert korea.notes == [] and korea.confidence is Confidence.MEDIUM


def test_china_built_car_is_flagged_with_low_confidence():
    china = run(model="polestar-4-suv", plant_country="CN")
    assert china.notes == ["built_in_china"]
    assert china.confidence is Confidence.LOW


@pytest.fixture
def client(monkeypatch):
    app.dependency_overrides[today] = lambda: date(2026, 11, 30)
    monkeypatch.setattr(main_module, "open_store", lambda: None)
    yield TestClient(app)
    app.dependency_overrides.clear()


def post(client, **fields):
    data = {"model": "polestar-4", "city": "Oslo", "loaded_on_ship": "2026-11-02"} | fields
    return client.post("/estimate", data=data)


def test_form_has_the_vin_field_and_guide(client):
    html = client.get("/").text
    assert 'name="vin"' in html
    assert "Count to the <strong>11th character</strong>" in html
    assert "<td>K</td><td>Busan, South Korea</td>" in html


def test_korean_vin_shows_the_factory(client):
    html = post(client, vin=KOREA_VIN.lower()).text
    assert "Busan, South Korea" in html and "(from your VIN)" in html
    assert 'id="route-map"' in html
    assert "Some Polestar 4 cars are built in China" not in html
    assert f'value="{KOREA_VIN}"' in html  # cleaned and shown back in the form


def test_luqiao_vin_shows_no_ship_guess(client):
    # Hangzhou Bay cars get possible ships since #37; Luqiao and Chengdu still do not.
    html = post(client, vin="YSMYKEAE1SL000123").text
    assert "Luqiao (Taizhou), China" in html
    assert "Ship tracking not available yet" in html
    assert 'id="route-map"' not in html


def test_unknown_plant_code_is_shown_as_unknown(client):
    html = post(client, vin="YSRYKEAE1TZ000123").text
    assert "Unknown factory" in html


def test_invalid_vin_shows_a_message(client):
    page = post(client, vin="ABC")
    assert page.status_code == 422
    assert "VIN: should be 17 characters, this has 3." in page.text


def test_vin_is_optional(client):
    html = post(client).text
    assert 'class="built-in"' not in html


def test_vin_is_not_logged(client, caplog):
    with caplog.at_level(logging.DEBUG):
        post(client, vin=KOREA_VIN)
    assert KOREA_VIN not in caplog.text
