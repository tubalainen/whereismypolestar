"""Issue #7: sea route, estimated position, ship guess by arrival, live sea ETA, progress
bar and the redesigned result page."""

from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.ais.matching import Confidence, match_ships
from app.ais.messages import PositionUpdate, VoyageUpdate
from app.ais.store import AisStore
from app.estimate.engine import EstimateInput, Leg, Milestones, estimate
from app.estimate.route import distance_nm, load_route
from app.main import app, today
from app.ship_view import LiveShip, build_ship_view, live_sea_arrival, vesselfinder_url
from app.timeline import build_timeline

SUV = "polestar-4-suv"
TODAY = date(2026, 11, 30)


def make(**milestones):
    return estimate(EstimateInput(SUV, "SE", Milestones(**milestones)))


@pytest.fixture
def store():
    s = AisStore(":memory:", min_interval=timedelta(0))
    yield s
    s.close()


# --- route -------------------------------------------------------------------------------


def test_routes_run_from_masan_to_zeebrugge():
    for name in ("cape", "suez"):
        route = load_route(name)
        assert route.points[0] == (35.10, 128.60)
        assert route.points[-1] == (51.33, 3.20)
    # Around Africa is clearly longer than through Suez.
    assert load_route("cape").length_nm > load_route("suez").length_nm + 3000


def test_point_at_and_split():
    route = load_route("cape")
    assert route.point_at(0) == route.points[0]
    assert route.point_at(1) == route.points[-1]
    middle = route.point_at(0.5)
    assert -40 < middle[0] < 0  # halfway around Africa is in the southern hemisphere
    done, todo = route.split_at(0.5)
    assert done[-1] == middle == todo[0]
    assert done[0] == route.points[0] and todo[-1] == route.points[-1]


def test_remaining_distance_shrinks_along_the_route():
    route = load_route("cape")
    near_start = route.remaining_nm((33.0, 126.5))
    off_cape = route.remaining_nm((-34.0, 18.0))
    channel = route.remaining_nm((50.5, 0.6))
    assert near_start > off_cape > channel
    assert channel == pytest.approx(distance_nm((50.5, 0.6), (51.1, 1.6)) + 60, abs=20)


# --- estimated position ------------------------------------------------------------------


def test_car_at_sea_gets_a_position_along_the_route():
    view = build_ship_view(make(loaded_on_ship=date(2026, 11, 2)), TODAY, None)
    assert view.stage == "at_sea"
    assert 0.4 < view.fraction < 0.6
    assert view.ship is None and view.sea_arrival is None
    data = view.map_data()
    assert data["routeDone"][-1] == data["estimated"] == data["routeTodo"][0]
    assert data["ship"] is None


def test_before_and_after_the_sea_leg():
    before = build_ship_view(make(loaded_on_ship=date(2026, 11, 29)), TODAY, None)
    assert before.stage == "before" and before.fraction == 0
    after = build_ship_view(make(loaded_on_ship=date(2026, 8, 1)), TODAY, None)
    assert after.stage == "after" and after.fraction == 1


def test_no_map_once_the_car_is_past_the_sea_leg():
    assert build_ship_view(make(registration=date(2026, 11, 28)), TODAY, None) is None


# --- ship guess by arrival (no AIS coverage in Korea) ------------------------------------


def at(month: int, day: int) -> datetime:
    return datetime(2026, month, day, 12, tzinfo=UTC)


def test_ship_reporting_zeebrugge_with_a_fitting_eta_is_matched(store):
    store.add(VoyageUpdate(259038250, at(11, 25), "HOEGH BOREALIS", 9962689, "BEZEE", at(12, 26)))
    store.add(VoyageUpdate(111, at(11, 25), "MORNING LATE", None, "BEZEE", at(3, 1)))  # too late
    store.add(VoyageUpdate(222, at(11, 25), "GLOVIS US", None, "US BAL", at(12, 26)))  # not Europe
    est = make(loaded_on_ship=date(2026, 11, 2))
    sea = next(leg for leg in est.legs if leg.leg is Leg.SEA)
    arrival = (sea.end.earliest, sea.end.likely, sea.end.latest)
    [match] = match_ships(store, date(2026, 11, 2), expected_arrival=arrival)
    assert match.name == "HOEGH BOREALIS"
    assert match.port_call is None
    assert match.confidence is Confidence.MEDIUM  # ETA within 4 days of the likely arrival
    assert match.reason.startswith("HOEGH BOREALIS reports destination Zeebrugge, arriving about")
    assert "fits a car loaded on 2 Nov" in match.reason


def test_ship_seen_arriving_in_zeebrugge_is_matched(store):
    store.add(PositionUpdate(370567000, at(12, 18), 51.33, 3.21, 0.2, 0, None, 5))
    est = make(loaded_on_ship=date(2026, 11, 2))
    sea = next(leg for leg in est.legs if leg.leg is Leg.SEA)
    arrival = (sea.end.earliest, sea.end.likely, sea.end.latest)
    [match] = match_ships(store, date(2026, 11, 2), expected_arrival=arrival)
    assert match.name == "MORNING LINDA"  # from ships.toml
    assert match.reason.startswith("MORNING LINDA arrived in Zeebrugge 18 Dec")


# --- live sea arrival --------------------------------------------------------------------


SEEN = datetime(2026, 11, 29, 12, tzinfo=UTC)


def live(confidence="medium", seen=SEEN, lat=-34.0, lon=18.0, speed=18.0):
    return LiveShip(1, None, "X", confidence, "", lat, lon, seen, speed, "Zeebrugge", "u", 0)


def test_live_sea_arrival_from_position_and_speed():
    route = load_route("cape")
    eta = live_sea_arrival(live(), route, at(11, 30))
    hours = route.remaining_nm((-34.0, 18.0)) / 18.0
    assert eta == (at(11, 29) + timedelta(hours=hours)).date()


def test_live_sea_arrival_not_used_when_unsure_or_stale():
    route = load_route("cape")
    assert live_sea_arrival(live(confidence="low"), route, at(11, 30)) is None
    assert live_sea_arrival(live(seen=at(11, 20)), route, at(11, 30)) is None
    assert live_sea_arrival(live(lat=None, lon=None), route, at(11, 30)) is None
    slow = live_sea_arrival(live(speed=0.3), route, at(11, 30))  # anchored: typical speed
    assert slow == (at(11, 29) + timedelta(hours=route.remaining_nm((-34.0, 18.0)) / 16)).date()


def test_live_sea_arrival_replaces_the_typical_sea_time():
    data = EstimateInput(SUV, "SE", Milestones(loaded_on_ship=date(2026, 11, 2)))
    result = estimate(data, sea_arrival=date(2026, 12, 20))
    sea = next(leg for leg in result.legs if leg.leg is Leg.SEA)
    assert sea.end.likely == sea.end.earliest == sea.end.latest == date(2026, 12, 20)
    assert "sea_arrival_from_live_ship" in result.notes
    assert result.pickup.likely < estimate(data).pickup.likely


def test_vesselfinder_links():
    assert (
        vesselfinder_url(257916000, 9962691)
        == "https://www.vesselfinder.com/vessels/details/9962691"
    )
    assert vesselfinder_url(257916000, None) == "https://www.vesselfinder.com/?mmsi=257916000"


# --- progress ----------------------------------------------------------------------------


def test_progress_from_loading_to_pickup():
    est = make(loaded_on_ship=date(2026, 11, 2))
    progress = build_timeline(est, "SE", TODAY).progress
    total = (est.pickup.likely - date(2026, 11, 2)).days
    assert progress.total_days == total
    assert progress.day == 28
    assert progress.percent == round(100 * 28 / total)
    assert sum(s.width for s in progress.segments) == pytest.approx(100, abs=0.5)
    assert [s.key for s in progress.segments][0] == "loading"


def test_progress_is_capped_and_absent_without_steps():
    done = build_timeline(make(loaded_on_ship=date(2026, 1, 5)), "SE", TODAY).progress
    assert done.percent == 100
    appointment = make(handover_appointment=date(2026, 12, 10))
    assert build_timeline(appointment, "SE", TODAY).progress is None


# --- page --------------------------------------------------------------------------------


@pytest.fixture
def client(monkeypatch, store):
    app.dependency_overrides[today] = lambda: TODAY
    monkeypatch.setattr(main_module, "open_store", lambda: store)
    yield TestClient(app)
    app.dependency_overrides.clear()


def post(client, **fields):
    return client.post("/estimate", data={"model": SUV, "city": "Malmö"} | fields)


def test_result_page_has_progress_map_and_no_ship_yet(client):
    html = post(client, loaded_on_ship="2026-11-02").text
    assert 'role="progressbar"' in html and 'aria-valuenow="' in html
    assert 'id="route-map"' in html and 'id="map-data"' in html
    assert "leaflet@1.9.4" in html and "/static/map.js" in html
    assert "Not found yet" in html
    assert "Change your car or dates" in html  # the form folds away under the result


def test_result_page_shows_the_likely_ship_with_vesselfinder(client, store):
    store.add(VoyageUpdate(257916000, at(11, 25), "HOEGH AUSTRALIS", 9962691, "BEZEE", at(12, 26)))
    store.add(PositionUpdate(257916000, at(11, 29), -34.2, 18.3, 18.5, 280, None, 0))
    html = post(client, loaded_on_ship="2026-11-02").text
    assert "HOEGH AUSTRALIS" in html
    assert "https://www.vesselfinder.com/vessels/details/9962691" in html
    assert "Arrives in Zeebrugge" in html  # live position fed into the estimate
    assert "live position and speed instead of the typical sailing time" in html


def test_start_page_has_no_map(client):
    html = client.get("/").text
    assert "route-map" not in html and "leaflet" not in html
    assert "Your car and dates" in html
