"""Issue #78: say plainly that the ship has arrived, and how long the car has likely stood
in Zeebrugge."""

import json
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.estimate.engine import EstimateInput, Milestones, estimate
from app.main import app, today
from app.schedule import ScheduleStore, parse_search
from app.ship_view import build_ship_view
from app.uecc import NordicCall, ShortSeaSailing, UeccStore
from app.zeebrugge import ready_chances, zeebrugge_stay

FIXTURES = Path(__file__).parent / "fixtures"
PROCESSING = (3, 7, 14)
ARRIVED = date(2026, 12, 2)  # MORNING PRIDE in the EUKOR schedule fixture
SAILINGS = [(date(2026, 12, 6), "AUTO ECO"), (date(2026, 12, 13), "AUTO ADVANCE")]


# --- the stay ----------------------------------------------------------------------------


def test_ready_day_chances_add_up_and_peak_at_the_typical_day():
    chances = ready_chances(PROCESSING)
    assert min(chances) == 3 and max(chances) == 14
    assert sum(chances.values()) == pytest.approx(1.0)
    assert max(chances, key=chances.get) == 7
    assert ready_chances((5, 5, 5)) == {5: 1.0}


def test_each_sailing_gets_the_chance_of_the_ready_days_that_lead_to_it():
    stay = zeebrugge_stay(ARRIVED, date(2026, 12, 14), PROCESSING, SAILINGS)
    eco, advance = stay.departures
    # Ready on 5 or 6 Dec (3-4 days): AUTO ECO on 6 Dec. Ready 7-13 Dec: AUTO ADVANCE.
    assert (eco.vessel, eco.leaves, eco.days) == ("AUTO ECO", date(2026, 12, 6), 4)
    assert (advance.vessel, advance.days) == ("AUTO ADVANCE", 11)
    assert eco.chance == pytest.approx(2.25 / 44)
    assert advance.chance == pytest.approx(1 - 2.25 / 44 - 2.5**2 / 77)
    assert stay.likely_days == 11
    assert stay.days_so_far == 12
    # Only a car not ready before 15 Dec is still there on 14 Dec.
    assert stay.still_there == pytest.approx(2.25 / 77)
    assert stay.still_there_percent == 3


def test_without_sailings_the_car_leaves_when_it_is_ready():
    stay = zeebrugge_stay(ARRIVED, date(2026, 12, 4), PROCESSING)
    assert stay.departures == ()
    assert stay.likely_days == 8  # the median: the long tail to 14 days pulls it past 7
    assert (stay.shortest, stay.longest) == (5, 11)
    assert stay.still_there == pytest.approx(1.0)
    later = zeebrugge_stay(ARRIVED, date(2026, 12, 9), PROCESSING)
    assert 0.3 < later.still_there < 0.7  # the typical day has passed


def test_unlikely_sailings_are_left_out():
    stay = zeebrugge_stay(ARRIVED, ARRIVED, PROCESSING, [(date(2026, 12, 5), "EARLY")] + SAILINGS)
    assert "EARLY" not in [d.vessel for d in stay.departures]


# --- the ship view -----------------------------------------------------------------------


@pytest.fixture
def schedule():
    def fixture(tenant: str) -> dict:
        return json.loads((FIXTURES / f"schedule_{tenant}.json").read_text(encoding="utf-8"))

    store = ScheduleStore(":memory:")
    store.save(
        parse_search("eukor", fixture("eukor")) + parse_search("walwil", fixture("walwil")),
        datetime(2026, 12, 2, 8, tzinfo=UTC),
    )
    return store


def make():
    data = EstimateInput("polestar-4-suv", "SE", Milestones(loaded_on_ship=date(2026, 10, 16)))
    return estimate(data)


def test_scheduled_arrival_that_has_passed_counts_as_arrived(schedule):
    before = build_ship_view(make(), date(2026, 12, 1), None, schedule=schedule)
    assert not before.has_arrived
    after = build_ship_view(make(), date(2026, 12, 14), None, schedule=schedule)
    assert after.has_arrived and not after.arrival_seen
    assert after.sea_arrival == ARRIVED
    # ARCTIC TERN was due on 2 Dec as well: no longer listed as at sea.
    assert [s.name for s in after.arrived_too] == ["ARCTIC TERN"]
    assert after.still_at_sea == ()
    assert after.map_data()["others"] == []


# --- page --------------------------------------------------------------------------------


@pytest.fixture
def uecc():
    s = UeccStore(":memory:")
    issued = date(2026, 11, 6)
    s.save(
        [
            ShortSeaSailing(
                vessel,
                None,
                leaves,
                (NordicCall("Wallhamn", "SE", arrives, False),),
                issued=issued,
            )
            for leaves, vessel, arrives in (
                (date(2026, 12, 6), "AUTO ECO", date(2026, 12, 9)),
                (date(2026, 12, 13), "AUTO ADVANCE", date(2026, 12, 17)),
            )
        ],
        issued,
        datetime(2026, 11, 7, tzinfo=UTC),
    )
    yield s
    s.db.close()


@pytest.fixture
def client(monkeypatch, schedule, uecc):
    app.dependency_overrides[today] = lambda: date(2026, 12, 14)
    monkeypatch.setattr(main_module, "open_store", lambda: None)
    monkeypatch.setattr(main_module, "open_schedule", lambda: schedule)
    monkeypatch.setattr(main_module, "open_uecc", lambda: uecc)
    yield TestClient(app)
    app.dependency_overrides.clear()


def post(client, **cookies):
    client.cookies.clear()
    for key, value in cookies.items():
        client.cookies.set(key, value)
    return client.post(
        "/estimate",
        data={"model": "polestar-4-suv", "city": "Göteborg", "loaded_on_ship": "2026-10-16"},
    ).text


def test_result_page_says_the_ship_has_arrived_without_ais(client):
    # Regression: with only the schedule's date, the page still said "Arrives in Zeebrugge".
    html = post(client)
    assert "The ship has arrived: MORNING PRIDE reached Zeebrugge" in html
    assert "the ship your car most likely came on" in html
    assert "Arrived in Zeebrugge" in html and "Arrives in Zeebrugge" not in html
    assert "Arrival date from the EUKOR schedule" in html
    assert "Follow MORNING PRIDE on VesselFinder" not in html


def test_result_page_shows_the_time_in_zeebrugge(client):
    html = post(client)
    assert "Time in Zeebrugge" in html
    assert "12 days" in html  # since 2 Dec
    assert "Chance it is still in Zeebrugge today" in html
    assert "AUTO ECO" in html and "AUTO ADVANCE" in html
    assert "11 days in Zeebrugge" in html
    assert "These times are assumed" in html


def test_time_in_zeebrugge_in_swedish(client):
    html = post(client, lang="sv")
    assert "Fartyget är framme" in html
    assert "Tid i Zeebrugge" in html and "11 dagar i Zeebrugge" in html


def test_ready_after_the_last_known_sailing_is_counted_as_a_later_sailing():
    stay = zeebrugge_stay(ARRIVED, date(2026, 12, 14), PROCESSING, SAILINGS)
    assert stay.later == pytest.approx(2.5**2 / 77)
    assert stay.later_percent + sum(d.percent for d in stay.departures) == 100
    assert zeebrugge_stay(ARRIVED, ARRIVED, PROCESSING).later == 0.0


def test_page_shows_the_later_sailing_and_no_empty_range(client):
    html = post(client)
    assert "A later sailing, not in the schedule yet" in html
    assert "about 11 days<" in html and "11 to 11" not in html
