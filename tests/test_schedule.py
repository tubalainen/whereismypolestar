"""#32: carrier schedule parsing, storage, refresh and ship matching (no live network)."""

import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.ais.messages import PositionUpdate, VoyageUpdate
from app.ais.store import AisStore
from app.estimate.engine import EstimateInput, Leg, Milestones, estimate
from app.main import app, today
from app.schedule import (
    ScheduleStore,
    match_sailings,
    parse_search,
    refresh,
    start_schedule_refresh,
)
from app.ship_view import build_ship_view

FIXTURES = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 12, 2, 8, tzinfo=UTC)


def fixture(tenant: str) -> dict:
    return json.loads((FIXTURES / f"schedule_{tenant}.json").read_text(encoding="utf-8"))


@pytest.fixture
def schedule():
    store = ScheduleStore(":memory:")
    store.save(
        parse_search("eukor", fixture("eukor")) + parse_search("walwil", fixture("walwil")), NOW
    )
    return store


def test_parse_direct_and_transhipment_sailings():
    sailings = parse_search("eukor", fixture("eukor"))
    arctic = next(s for s in sailings if s.vessel == "ARCTIC TERN")
    assert arctic.imo == 1044120
    assert arctic.voyage == "K6099-ATN"
    assert arctic.departed.date() == date(2026, 10, 18)
    assert arctic.arrives.date() == date(2026, 12, 2)
    assert arctic.direct
    assert arctic.schedule_url() == (
        "https://www.eukor.com/schedules/by-ports?from=KRMAS&to=BEZEE"
        "&date=2026-10-18&dateType=departure"
    )
    cadwell = next(s for s in sailings if s.vessel == "CADWELL")
    assert not cadwell.direct and cadwell.final_vessel == "MORNING CRYSTAL"


def test_malformed_rows_are_skipped(caplog):
    assert parse_search("eukor", {"schedules": [{"legs": []}, {}]}) == []
    assert parse_search("eukor", {}) == []
    assert "unexpected shape" in caplog.text


def test_both_carriers_are_stored_without_duplicates(schedule):
    arctic = [
        s for s in schedule.between(NOW - timedelta(days=60), NOW) if s.vessel == "ARCTIC TERN"
    ]
    assert len(arctic) == 1  # listed by EUKOR and Wallenius Wilhelmsen
    assert {
        "ARCTIC TERN",
        "MORNING PRIDE",
        "MORNING NINNI",
        "THERMOPYLAE",
    } <= schedule.vessel_names()
    assert schedule.last_fetch() == NOW


def test_loading_on_16_oct_finds_morning_pride_and_arctic_tern(schedule):
    # The example from #32: for a car loaded on 16 Oct, Morning Pride left Masan the evening
    # before and Arctic Tern two days after. The closest departure comes first.
    matches = match_sailings(schedule, date(2026, 10, 16))
    assert [m.sailing.vessel for m in matches] == ["MORNING PRIDE", "ARCTIC TERN"]
    assert matches[0].confidence == "medium"  # two ships fit
    assert -1 < matches[0].gap_days < 0
    assert matches[1].gap_days == pytest.approx(2.3, abs=0.4)


def test_a_single_fitting_sailing_is_high_confidence(schedule):
    [match] = match_sailings(schedule, date(2026, 11, 5))
    assert match.sailing.vessel == "THEMISA"
    assert match.confidence == "high"


def test_estimated_loading_date_is_low_confidence_with_a_wider_window(schedule):
    matches = match_sailings(schedule, date(2026, 10, 5), estimated=True)
    assert matches and all(m.confidence == "low" for m in matches)
    assert match_sailings(schedule, date(2026, 10, 5)) == []


def test_refresh_queries_both_carriers_and_survives_failures():
    store = ScheduleStore(":memory:")
    calls: list[tuple[str, str, date]] = []

    def fetch(tenant: str, origin: str, around: date) -> dict:
        calls.append((tenant, origin, around))
        if tenant == "walwil":
            raise OSError("down")
        return fixture("eukor")

    assert refresh(store, NOW, fetch) == 5 * len(parse_search("eukor", fixture("eukor")))
    assert {t for t, _, _ in calls} == {"eukor", "walwil"}
    assert len([c for c in calls if c[1] == "KRMAS"]) == 10
    assert store.vessel_names()  # the working carrier was stored


def test_refresh_keeps_the_stored_copy_when_everything_fails(schedule):
    def fetch(tenant: str, origin: str, around: date) -> dict:
        raise OSError("down")

    assert refresh(schedule, NOW + timedelta(days=1), fetch) == 0
    assert schedule.last_fetch() == NOW  # not marked as fetched
    assert "ARCTIC TERN" in schedule.vessel_names()


def test_schedule_fetch_can_be_switched_off(monkeypatch):
    monkeypatch.setenv("SCHEDULE_FETCH", "off")
    assert start_schedule_refresh() is None


# --- ship view and page ------------------------------------------------------------------


def make(loaded: date):
    return estimate(EstimateInput("polestar-4-suv", "SE", Milestones(loaded_on_ship=loaded)))


def test_ship_view_uses_the_schedule_and_its_zeebrugge_date(schedule):
    view = build_ship_view(make(date(2026, 10, 16)), date(2026, 11, 30), None, schedule=schedule)
    assert view.ship.name == "MORNING PRIDE"
    assert view.ship.departed == date(2026, 10, 15)
    assert view.ship.voyage == "K6096-MPR"
    assert view.ship.vesselfinder_url == "https://www.vesselfinder.com/vessels/details/9681431"
    assert view.sea_arrival == date(2026, 12, 2)
    assert [s.name for s in view.alternatives] == ["ARCTIC TERN"]


def test_live_position_is_found_by_imo(schedule):
    ais = AisStore(":memory:")
    ais.add(VoyageUpdate(257000001, NOW, "MORNING PRIDE", 9681431, "BEZEE", None))
    ais.add(PositionUpdate(257000001, NOW, 49.9, -3.1, 17.2, 60, None, 0))
    view = build_ship_view(make(date(2026, 10, 16)), date(2026, 12, 1), ais, schedule=schedule)
    assert (view.ship.lat, view.ship.lon) == (49.9, -3.1)
    assert view.map_data()["ship"]["name"] == "MORNING PRIDE"


def test_without_schedule_the_ais_matching_still_works(schedule):
    view = build_ship_view(
        make(date(2026, 3, 1)), date(2026, 3, 20), AisStore(":memory:"), schedule=schedule
    )
    assert view.ship is None  # nothing in the schedule or AIS for March


@pytest.fixture
def client(monkeypatch, schedule):
    app.dependency_overrides[today] = lambda: date(2026, 11, 30)
    monkeypatch.setattr(main_module, "open_store", lambda: None)
    monkeypatch.setattr(main_module, "open_schedule", lambda: schedule)
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_result_page_shows_the_scheduled_ship(client):
    html = client.post(
        "/estimate",
        data={"model": "polestar-4-suv", "city": "Oslo", "loaded_on_ship": "2026-10-16"},
    ).text
    assert "ARCTIC TERN" in html and "MORNING PRIDE" in html
    assert "Left Masan" in html and "K6096-MPR" in html
    assert "Wed 2 Dec 2026" in html  # scheduled arrival in Zeebrugge
    assert "See the sailing in the EUKOR schedule" in html
    assert "from the EUKOR sailing schedule" in html
    estimated = make(date(2026, 10, 16))
    sea = next(leg for leg in estimated.legs if leg.leg is Leg.SEA)
    assert sea.end.likely != date(2026, 12, 2)  # the schedule changed the estimate


def test_voyage_number_stays_with_its_carrier(schedule):
    # Regression: Arctic Tern is listed by EUKOR (K6099-ATN) and Wallenius Wilhelmsen
    # (AH617-ATN). Saving the second must not put its voyage number next to EUKOR's name.
    [arctic] = [s for s in schedule.vessel_sailings("ARCTIC TERN")]
    assert (arctic.carrier, arctic.voyage) == ("eukor", "K6099-ATN")


def test_reason_counts_calendar_days(schedule):
    # Regression: Morning Pride left on the evening of 15 Oct; for a car loaded on 16 Oct
    # that is the day before, not "on your loading date".
    view = build_ship_view(make(date(2026, 10, 16)), date(2026, 11, 30), None, schedule=schedule)
    assert "left Masan 15 Oct, 1 day before your loading date" in view.ship.reason
    assert "left Masan 18 Oct, 2 days after your loading date" in view.alternatives[0].reason
