"""Issue #39: the likely ship's actual arrival in Zeebrugge, seen in AIS."""

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.ais.arrival import zeebrugge_arrival
from app.ais.matching import CHECKPOINTS
from app.ais.messages import PositionUpdate, VoyageUpdate
from app.ais.store import AisStore
from app.estimate.engine import EstimateInput, Leg, Milestones, estimate
from app.estimate.route import load_route
from app.main import app, position, today
from app.ship_view import LiveShip, ShipView, live_sea_arrival
from app.timeline import build_timeline

SUV = "polestar-4-suv"
LOADED = datetime(2026, 10, 1, 12, tzinfo=UTC)
MMSI = 257916000
BERTH = (51.335, 3.205)


def pos(when, lat=BERTH[0], lon=BERTH[1], sog=0.0, nav=0):
    return PositionUpdate(MMSI, when, lat, lon, sog, 90.0, None, nav)


def day(month, d, hour=12):
    return datetime(2026, month, d, hour, tzinfo=UTC)


# --- finding the arrival -----------------------------------------------------------------


def test_arrival_is_the_first_stop_in_zeebrugge():
    history = [
        pos(day(11, 19, 20), lat=51.40, lon=3.05, sog=14.0),  # coming in
        pos(day(11, 20, 2)),
        pos(day(11, 20, 3)),
        pos(day(11, 21, 9)),
    ]
    assert zeebrugge_arrival(history, LOADED) == day(11, 20, 2)


def test_one_moored_report_is_enough_but_one_stopped_report_is_not():
    assert zeebrugge_arrival([pos(day(11, 20), nav=5, sog=None)], LOADED) == day(11, 20)
    assert zeebrugge_arrival([pos(day(11, 20))], LOADED) is None
    # Two stops days apart are not one stay either.
    assert zeebrugge_arrival([pos(day(11, 20)), pos(day(11, 23))], LOADED) is None


def test_stop_from_the_previous_voyage_is_ignored():
    # In Zeebrugge a week after loading in Korea: that was the voyage before.
    earlier = [pos(day(10, 8, 1)), pos(day(10, 8, 2))]
    assert zeebrugge_arrival(earlier, LOADED) is None
    later = earlier + [pos(day(11, 18, 1)), pos(day(11, 18, 2))]
    assert zeebrugge_arrival(later, LOADED) == day(11, 18, 1)


def test_passing_by_or_waiting_at_anchor_is_not_an_arrival():
    passing = [pos(day(11, 20, h), sog=15.0) for h in range(1, 4)]
    anchored = [pos(day(11, 20, h), sog=0.0, nav=1) for h in range(1, 4)]
    elsewhere = [pos(day(11, 20, h), lat=51.0, lon=1.5) for h in range(1, 4)]  # Dover
    for history in (passing, anchored, elsewhere):
        assert zeebrugge_arrival(history, LOADED) is None


# --- using it ----------------------------------------------------------------------------


def ship(confidence="medium", arrived=None, arrives=None):
    return LiveShip(
        1, None, "X", confidence, "", 51.33, 3.2, day(11, 29), 0.0, "Zeebrugge", "u", 0,
        arrives=arrives, arrived=arrived,
    )  # fmt: skip


def test_seen_arrival_wins_over_schedule_and_position():
    route = load_route("cape")
    seen = ship(arrived=day(11, 20), arrives=date(2026, 11, 25))
    assert live_sea_arrival(seen, route, day(11, 30)) == date(2026, 11, 20)
    # Not trusted for a ship we are unsure about.
    assert live_sea_arrival(ship("low", arrived=day(11, 20)), route, day(11, 30)) is None


def test_seen_arrival_is_noted_in_the_estimate_and_timeline():
    data = EstimateInput(SUV, "SE", Milestones(loaded_on_ship=LOADED.date()))
    result = estimate(data, sea_arrival=date(2026, 11, 20), sea_arrival_seen=True)
    sea = next(leg for leg in result.legs if leg.leg is Leg.SEA)
    assert sea.end.earliest == sea.end.latest == date(2026, 11, 20)
    assert "sea_arrival_seen_in_ais" in result.notes
    assert "sea_arrival_from_live_ship" not in result.notes
    step = next(s for s in build_timeline(result, "SE", date(2026, 11, 30)).steps if s.key == "sea")
    assert "arrived in Zeebrugge" in step.description
    assert "most likely been unloaded" in step.description


# --- page --------------------------------------------------------------------------------


@pytest.fixture
def store():
    s = AisStore(":memory:", min_interval=timedelta(0))
    yield s
    s.close()


@pytest.fixture
def client(monkeypatch, store):
    app.dependency_overrides[today] = lambda: date(2026, 11, 30)
    monkeypatch.setattr(main_module, "open_store", lambda: store)
    monkeypatch.setattr(main_module, "open_schedule", lambda: None)
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_result_page_shows_the_arrival_seen_in_ais(client, store):
    # Left Korea on the loading date, seen westbound at Singapore, then in Zeebrugge.
    singapore = CHECKPOINTS[0]
    store.add(VoyageUpdate(MMSI, day(10, 9), "HOEGH AUSTRALIS", 9962691, "BEZEE", None))
    passed = LOADED + singapore.sailing_time("cape")
    store.add(PositionUpdate(MMSI, passed, 1.2, 103.9, 17.0, 250, None, 0))
    store.add(pos(day(11, 20, 2)))
    store.add(pos(day(11, 20, 3)))
    html = client.post(
        "/estimate", data={"model": SUV, "city": "Malmö", "loaded_on_ship": "2026-10-01"}
    ).text
    assert "HOEGH AUSTRALIS" in html
    assert "Arrived in Zeebrugge" in html and "seen in ship tracking data" in html
    assert "seen arriving in Zeebrugge in ship tracking data (AIS)" in html
    # #59: say plainly that the ship is in, and stop pointing at it.
    assert "most likely been unloaded" in html
    assert "Follow HOEGH AUSTRALIS on VesselFinder" not in html
    assert "<dt>Speed</dt>" not in html and "<dt>Last seen</dt>" not in html


# --- #59: an arrived ship is no longer followed, the others still are -------------------


def view(ship, alternatives, arrival_seen=True):
    route = load_route("cape")
    return ShipView(
        route=route,
        fraction=1.0,
        estimated_position=route.points[-1],
        stage="after",
        ship=ship,
        sea_arrival=date(2026, 12, 1) if arrival_seen else None,
        alternatives=alternatives,
        arrival_seen=arrival_seen,
    )


def named(name, arrived=None, lat=40.0):
    return replace(ship(arrived=arrived), name=name, lat=lat)


def test_arrived_ship_and_arrived_alternatives_leave_the_map():
    v = view(
        named("MORNING PRIDE", arrived=day(12, 1)),
        (named("ARCTIC TERN"), named("GLOVIS SUN", arrived=day(11, 30))),
    )
    assert [s.name for s in v.still_at_sea] == ["ARCTIC TERN"]
    assert [s.name for s in v.arrived_too] == ["GLOVIS SUN"]
    data = v.map_data()
    assert data["ship"] is None
    assert [o["name"] for o in data["others"]] == ["ARCTIC TERN"]
    # Not arrived yet: the likely ship stays on the map.
    assert view(named("MORNING PRIDE"), (), arrival_seen=False).map_data()["ship"]


def test_position_has_hemispheres():
    assert position(51.335, 3.205) == "51.3° N, 3.2° E"
    assert position(-34.36, -18.47) == "34.4° S, 18.5° W"
