"""Issue #42: the short-sea sailings a car can take from Zeebrugge to its country."""

from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.ais.messages import PositionUpdate, VoyageUpdate
from app.ais.store import AisStore
from app.estimate.engine import DateRange, EstimateInput, Leg, Milestones, by_sailing, estimate
from app.main import app, today
from app.nordic import nordic_sailings
from app.uecc import NordicCall, ShortSeaSailing, UeccStore

SUV = "polestar-4-suv"
ISSUED = date(2026, 11, 6)
ZEEBRUGGE = (51.33, 3.20)
WALLHAMN = (58.01, 11.70)


def d(month, day):
    return date(2026, month, day)


def sailing(vessel, leaves, *calls, voyage=None, tentative=False):
    return ShortSeaSailing(
        vessel,
        voyage,
        leaves,
        tuple(NordicCall(port, country, arr, tentative) for port, country, arr in calls),
        issued=ISSUED,
    )


@pytest.fixture
def uecc():
    s = UeccStore(":memory:")
    s.save(
        [
            sailing("NORDIC RAY", d(12, 1), ("Gothenburg", "SE", d(12, 4)), voyage="NEA26044"),
            sailing(
                "AUTO ECO", d(12, 6), ("Drammen", "NO", d(12, 11)), ("Wallhamn", "SE", d(12, 12))
            ),
            sailing("NORDIC RAY", d(12, 8), ("Drammen", "NO", d(12, 13)), voyage="NEA26045"),
            sailing("AUTO ADVANCE", d(12, 13), ("Wallhamn", "SE", d(12, 18)), tentative=True),
        ],
        ISSUED,
        datetime(2026, 11, 7, tzinfo=UTC),
    )
    yield s
    s.db.close()


@pytest.fixture
def ais():
    s = AisStore(":memory:", min_interval=timedelta(0))
    yield s
    s.close()


# --- the leg -----------------------------------------------------------------------------


def test_each_bound_takes_the_first_sailing_it_can_catch():
    ready = DateRange(d(12, 2), d(12, 5), d(12, 10))
    pairs = [(d(12, 1), d(12, 4)), (d(12, 6), d(12, 12)), (d(12, 13), d(12, 18))]
    assert by_sailing(ready, (2, 3, 5), pairs) == DateRange(d(12, 12), d(12, 12), d(12, 18))


def test_bounds_without_a_sailing_use_the_configured_days():
    ready = DateRange(d(12, 2), d(12, 5), d(12, 20))
    pairs = [(d(12, 6), d(12, 12))]
    assert by_sailing(ready, (2, 3, 5), pairs) == DateRange(d(12, 12), d(12, 12), d(12, 25))


def test_estimate_uses_the_sailings_for_the_short_sea_leg():
    data = EstimateInput(SUV, "SE", Milestones(loaded_on_ship=d(10, 1)))
    typical = estimate(data)
    ready = next(leg for leg in typical.legs if leg.leg is Leg.ZEEBRUGGE).end
    pairs = [(ready.earliest, ready.earliest + timedelta(days=1))]
    result = estimate(data, short_sea_sailings=pairs)
    leg = next(leg for leg in result.legs if leg.leg is Leg.SHORT_SEA)
    assert leg.end.earliest == ready.earliest + timedelta(days=1)
    assert "short_sea_from_schedule" in result.notes
    assert "short_sea_from_schedule" not in typical.notes


# --- the sailings ------------------------------------------------------------------------


def test_only_sailings_after_the_car_is_ready_and_to_the_countrys_ports(uecc):
    sweden = nordic_sailings(uecc, None, "SE", d(12, 2))
    assert [(s.vessel, s.zeebrugge, s.port, s.arrives) for s in sweden] == [
        ("AUTO ECO", d(12, 6), "Wallhamn (Tjörn)", d(12, 12)),  # its Drammen call is skipped
        ("AUTO ADVANCE", d(12, 13), "Wallhamn (Tjörn)", d(12, 18)),
    ]
    assert sweden[1].tentative and not sweden[0].tentative
    # Norway's ports in legs.toml are Drammen and Gothenburg.
    norway = nordic_sailings(uecc, None, "NO", d(12, 1))
    assert [(s.vessel, s.port) for s in norway] == [
        ("NORDIC RAY", "Gothenburg"),
        ("AUTO ECO", "Drammen"),
        ("NORDIC RAY", "Drammen"),
    ]


def test_no_schedule_means_no_sailings():
    assert nordic_sailings(None, None, "SE", d(12, 1)) == []


def test_arrival_seen_in_ais_replaces_the_scheduled_date(uecc, ais):
    mmsi = 230000001
    ais.add(VoyageUpdate(mmsi, datetime(2026, 12, 5, tzinfo=UTC), "AUTO ECO", None, "SEWAL", None))
    for when, (lat, lon) in [
        (datetime(2026, 12, 6, 8, tzinfo=UTC), ZEEBRUGGE),
        (datetime(2026, 12, 7, 8, tzinfo=UTC), (56.0, 8.0)),
        (datetime(2026, 12, 10, 8, tzinfo=UTC), WALLHAMN),
    ]:
        ais.add(PositionUpdate(mmsi, when, lat, lon, 10.0, 0.0, None, 0))
    first = nordic_sailings(uecc, ais, "SE", d(12, 2))[0]
    assert (first.arrives, first.live, first.tentative) == (d(12, 10), "arrived", False)


def test_reported_eta_replaces_the_scheduled_date_while_under_way(uecc, ais):
    mmsi = 230000001
    eta = datetime(2026, 12, 11, 6, tzinfo=UTC)
    ais.add(VoyageUpdate(mmsi, datetime(2026, 12, 7, tzinfo=UTC), "AUTO ECO", None, "SEWAL", eta))
    at_berth = datetime(2026, 12, 6, 8, tzinfo=UTC)
    at_sea = datetime(2026, 12, 7, 8, tzinfo=UTC)
    ais.add(PositionUpdate(mmsi, at_berth, *ZEEBRUGGE, 0.0, 0.0, None, 5))
    ais.add(PositionUpdate(mmsi, at_sea, 56.0, 8.0, 15.0, 10.0, None, 0))
    first = nordic_sailings(uecc, ais, "SE", d(12, 2))[0]
    assert (first.arrives, first.live) == (d(12, 11), "eta")


# --- page --------------------------------------------------------------------------------


@pytest.fixture
def client(monkeypatch, uecc, ais):
    app.dependency_overrides[today] = lambda: d(11, 30)
    monkeypatch.setattr(main_module, "open_store", lambda: ais)
    monkeypatch.setattr(main_module, "open_schedule", lambda: None)
    monkeypatch.setattr(main_module, "open_uecc", lambda: uecc)
    yield TestClient(app)
    app.dependency_overrides.clear()


def post(client, city, loaded):
    return client.post("/estimate", data={"model": SUV, "city": city, "loaded_on_ship": loaded})


def test_result_page_lists_the_sailings_for_sweden_and_norway(client):
    # Loaded 1 Oct: ready in Zeebrugge in early December with the typical times.
    sweden = post(client, "Göteborg", "2026-10-01").text
    assert "Possible ships to Sweden" in sweden
    assert "Wallhamn (Tjörn)" in sweden and "AUTO ADVANCE" in sweden
    assert "tentative sailing schedule" in sweden
    assert "first sailing in UECC" in sweden
    norway = post(client, "Oslo", "2026-10-01").text
    assert "Possible ships to Norway" in norway and "Drammen" in norway


def test_no_sailing_list_without_a_schedule(client, monkeypatch):
    monkeypatch.setattr(main_module, "open_uecc", lambda: None)
    html = post(client, "Göteborg", "2026-10-01").text
    assert "Possible ships to" not in html
