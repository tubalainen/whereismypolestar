"""#37: possible ships for cars built in Hangzhou Bay, China, from the Shanghai and Taicang
carrier schedules, kept apart from the Korean sailings (no live network)."""

import json
import sqlite3
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.estimate.engine import EstimateInput, Leg, Milestones, estimate, load_config
from app.main import app, today
from app.schedule import CHINA_ORIGINS, ScheduleStore, match_sailings, parse_search, refresh
from app.ship_view import build_ship_view
from app.timeline import build_timeline

FIXTURES = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 12, 2, 8, tzinfo=UTC)
HANGZHOU_BAY_VIN = "YSRYKEAE1SF000123"


def fixture(name: str) -> dict:
    return json.loads((FIXTURES / f"schedule_{name}.json").read_text(encoding="utf-8"))


@pytest.fixture
def schedule():
    store = ScheduleStore(":memory:")
    store.save(
        parse_search("eukor", fixture("eukor"))
        + parse_search("walwil", fixture("walwil"))
        + parse_search("walwil", fixture("walwil_shanghai"), "CNSHG"),
        NOW,
    )
    return store


def test_shanghai_sailings_keep_their_port():
    sailings = parse_search("walwil", fixture("walwil_shanghai"), "CNSHG")
    thermo = next(s for s in sailings if s.vessel == "THERMOPYLAE")
    assert (thermo.origin, thermo.port, thermo.imo) == ("CNSHG", "Shanghai", 9702443)
    assert thermo.departed.date() == date(2026, 11, 14)
    assert thermo.arrives.date() == date(2026, 12, 18)
    assert "from=CNSHG&to=BEZEE" in thermo.schedule_url()
    # The same response read as Masan sailings gives nothing.
    assert parse_search("walwil", fixture("walwil_shanghai")) == []


def test_korea_and_china_sailings_never_mix(schedule):
    # THEMISA leaves Masan on 5 Nov and Shanghai on 11 Nov on the same voyage.
    [korea] = match_sailings(schedule, date(2026, 11, 5))
    assert (korea.sailing.vessel, korea.sailing.port, korea.confidence) == (
        "THEMISA",
        "Masan",
        "high",
    )
    assert all(m.sailing.origin == "KRMAS" for m in match_sailings(schedule, date(2026, 11, 13)))
    china = match_sailings(schedule, date(2026, 11, 13), origins=CHINA_ORIGINS)
    assert [m.sailing.vessel for m in china] == ["THERMOPYLAE", "THEMISA", "ELEKTRA"]
    assert all(m.sailing.origin == "CNSHG" for m in china)


def test_china_matches_are_always_low_confidence(schedule):
    # Only TOBA left Shanghai in the window: one fitting sailing, still low, because the
    # loading port of China-built cars is not confirmed.
    [match] = match_sailings(schedule, date(2026, 11, 1), origins=CHINA_ORIGINS)
    assert match.sailing.vessel == "TOBA"
    assert match.confidence == "low"


def test_schedule_stored_before_china_is_upgraded(tmp_path):
    path = tmp_path / "schedule.sqlite3"
    old = sqlite3.connect(path)
    old.executescript(
        """
        CREATE TABLE sailings (
            carrier TEXT NOT NULL, voyage TEXT NOT NULL, vessel TEXT NOT NULL, imo INTEGER,
            departed TEXT NOT NULL, arrives TEXT NOT NULL, route_type TEXT NOT NULL,
            final_vessel TEXT NOT NULL, final_imo INTEGER, fetched_at TEXT NOT NULL,
            PRIMARY KEY (vessel, departed, final_vessel));
        INSERT INTO sailings VALUES ('eukor', 'K1', 'OLD SHIP', NULL,
            '2026-11-01T00:00:00+00:00', '2026-12-15T00:00:00+00:00', 'Direct',
            'OLD SHIP', NULL, '2026-11-01T00:00:00+00:00');
        """
    )
    old.close()
    store = ScheduleStore(path)
    [kept] = store.between(datetime(2026, 10, 30, tzinfo=UTC), datetime(2026, 11, 3, tzinfo=UTC))
    assert (kept.vessel, kept.origin) == ("OLD SHIP", "KRMAS")
    store.save(parse_search("walwil", fixture("walwil_shanghai"), "CNSHG"), NOW)
    assert "THERMOPYLAE" in store.vessel_names()


def test_refresh_reads_shanghai_and_taicang():
    store = ScheduleStore(":memory:")
    calls: list[tuple[str, str]] = []

    def fetch(tenant: str, origin: str, around: date) -> dict:
        calls.append((tenant, origin))
        return fixture("walwil_shanghai") if origin == "CNSHG" else {"schedules": []}

    assert refresh(store, NOW, fetch) == 2 * 2 * 4  # 2 carriers x 2 dates x 4 sailings
    assert ("walwil", "CNSHG") in calls and ("eukor", "CNTAC") in calls
    assert ("walwil", "CNTAC") not in calls  # Taicang is only in EUKOR's network
    assert len(calls) <= 16  # still a handful of requests a day


def china_estimate(loaded: date, plant_code: str = "F"):
    data = EstimateInput(
        "polestar-4",
        "SE",
        Milestones(loaded_on_ship=loaded),
        plant_country="CN",
        plant_code=plant_code,
    )
    return estimate(data)


def test_china_built_cars_use_the_measured_shanghai_sailing_time():
    sea = next(leg for leg in china_estimate(date(2026, 11, 13)).legs if leg.leg is Leg.SEA)
    assert (sea.end.likely - sea.start.likely).days == load_config().legs["sea_china"][1]
    timeline = build_timeline(china_estimate(date(2026, 11, 13)), "SE", date(2026, 11, 30))
    texts = " ".join(f"{s.title} {s.description}" for s in timeline.steps)
    assert "Loading in China" in texts and "South Korea" not in texts
    assert "not confirmed" in timeline.assumptions[0]


@pytest.mark.parametrize("plant_code", ["L", "B"])
def test_luqiao_and_chengdu_cars_keep_the_korean_sailing_time(plant_code):
    config = load_config()
    result = china_estimate(date(2026, 11, 13), plant_code)
    sea = next(leg for leg in result.legs if leg.leg is Leg.SEA)
    assert (sea.end.likely - sea.start.likely).days == config.legs[f"sea_{config.sea_route}"][1]
    assert "sea_from_china" not in result.notes


def test_ship_view_for_china_shows_possible_ships_without_changing_dates(schedule):
    view = build_ship_view(
        china_estimate(date(2026, 11, 13)), date(2026, 11, 30), None, schedule=schedule, origin="CN"
    )
    assert view.route.points[0] == (31.40, 121.70)  # starts in Shanghai
    assert view.ship.name == "THERMOPYLAE" and view.ship.port == "Shanghai"
    assert "left Shanghai 14 Nov" in view.ship.reason
    assert view.ship.confidence == "low"
    assert view.sea_arrival is None  # a possible ship never moves the dates
    assert view.next_checkpoint is None
    assert view.map_data()["startLabel"] == "Loading in China"


@pytest.fixture
def client(monkeypatch, schedule):
    app.dependency_overrides[today] = lambda: date(2026, 11, 30)
    monkeypatch.setattr(main_module, "open_store", lambda: None)
    monkeypatch.setattr(main_module, "open_schedule", lambda: schedule)
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_result_page_for_a_hangzhou_bay_car(client):
    html = client.post(
        "/estimate",
        data={
            "model": "polestar-4",
            "city": "Oslo",
            "loaded_on_ship": "2026-11-13",
            "vin": HANGZHOU_BAY_VIN,
        },
    ).text
    assert "Hangzhou Bay, China" in html
    assert "Possible ship" in html and "THERMOPYLAE" in html
    assert "Left Shanghai" in html
    assert "is not confirmed by any public source" in html
    assert 'id="route-map"' in html
    assert "Ship tracking not available yet" not in html


def test_no_possible_ships_promised_when_none_fit(client):
    html = client.post(
        "/estimate",
        data={
            "model": "polestar-4",
            "city": "Oslo",
            "loaded_on_ship": "2026-11-26",
            "vin": HANGZHOU_BAY_VIN,
        },
    ).text
    assert "is not confirmed by any public source" in html
    assert "The ships below" not in html
    assert "No sailing from Shanghai or Taicang" in html


def test_korean_car_on_the_same_date_never_gets_a_shanghai_ship(client):
    html = client.post(
        "/estimate",
        data={"model": "polestar-4-suv", "city": "Oslo", "loaded_on_ship": "2026-11-13"},
    ).text
    assert "Left Shanghai" not in html and "Possible ship" not in html
