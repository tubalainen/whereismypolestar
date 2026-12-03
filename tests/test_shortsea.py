"""The short-sea leg Zeebrugge -> Sweden/Norway: watched areas, destinations, calls (#40)."""

from datetime import UTC, datetime, timedelta

import pytest

from app.ais.carriers import load_rules
from app.ais.messages import PositionUpdate, VoyageUpdate
from app.ais.shortsea import (
    NORDIC_DESTINATIONS,
    NORDIC_PORTS,
    ShortSeaCall,
    nordic_destination,
    short_sea_calls,
)
from app.ais.store import AisStore

T0 = datetime(2026, 12, 1, 8, tzinfo=UTC)
ZEEBRUGGE = (51.33, 3.20)
NORTH_SEA = (55.50, 6.00)
SKAGEN = (57.80, 10.70)
GOTHENBURG = (57.69, 11.85)
WALLHAMN = (58.01, 11.70)
DRAMMEN = (59.74, 10.22)
MALMO = (55.62, 12.98)


@pytest.fixture
def store():
    s = AisStore(":memory:")
    yield s
    s.close()


def at(store: AisStore, mmsi: int, hours: float, where: tuple[float, float]) -> None:
    when = T0 + timedelta(hours=hours)
    store.add(PositionUpdate(mmsi, when, where[0], where[1], None, None, None, None))


def voyage(store: AisStore, mmsi: int, name: str, destination: str) -> None:
    store.add(VoyageUpdate(mmsi, T0, name, None, destination, None))


# --- watched areas -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("lat", "lon", "area"),
    [
        (*GOTHENBURG, "Gothenburg"),
        (*WALLHAMN, "Wallhamn"),
        (*DRAMMEN, "Drammen"),
        (*MALMO, "Malmö"),
        (59.10, 10.60, "Outer Oslofjord"),
        (*SKAGEN, "Skagen"),
        (57.20, 11.30, "Kattegat"),
        (56.03, 12.62, "Øresund"),
        (*NORTH_SEA, "unknown"),
    ],
)
def test_nordic_areas_are_watched(lat, lon, area):
    assert load_rules().area_of({"latitude": lat, "longitude": lon}) == area


def test_nordic_areas_do_not_overlap():
    rules = load_rules()
    nordic = [a for a in rules.areas if a.lat > 55]
    assert len(nordic) == 8
    for a in nordic:
        assert [b.name for b in nordic if b.contains(a.lat, a.lon)] == [a.name]


def test_nordic_ports_and_destinations_name_watched_areas():
    names = {a.name for a in load_rules().areas}
    assert set(NORDIC_PORTS) <= names
    assert set(NORDIC_DESTINATIONS.values()) == set(NORDIC_PORTS)


# --- destinations ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("SEGOT", "Gothenburg"),
        ("SE GOT", "Gothenburg"),
        ("GOTHENBURG", "Gothenburg"),
        ("Göteborg", "Gothenburg"),
        ("SEWAL", "Wallhamn"),
        ("DKEBJ>SEWAL", "Wallhamn"),  # GRANDE MICHIGAN, probe 2026-12-03
        ("WALLHAMN", "Wallhamn"),
        ("NODRM", "Drammen"),
        ("NO DRM", "Drammen"),
        ("drammen", "Drammen"),
        ("SEMMA", "Malmö"),  # UECC AUTO ECO leaving Zeebrugge, probe 2026-12-03
        ("MALMO", "Malmö"),
        ("SEGOT>BEZEE", None),  # leaving Gothenburg for Zeebrugge
        ("GOT-ZEE-GOT", None),  # DFDS route text: no bare three-letter codes
        ("BEZEE", None),
        ("", None),
        (None, None),
    ],
)
def test_nordic_destination(raw, expected):
    assert nordic_destination(raw) == expected


# --- short-sea calls ---------------------------------------------------------------------


def test_arrival_in_a_nordic_port_after_zeebrugge(store):
    voyage(store, 1, "AUTO ECO", "SEMMA")
    at(store, 1, 0, ZEEBRUGGE)
    at(store, 1, 6, ZEEBRUGGE)
    at(store, 1, 20, NORTH_SEA)
    at(store, 1, 40, SKAGEN)  # a sea point, not a port
    at(store, 1, 50, GOTHENBURG)
    at(store, 1, 52, GOTHENBURG)
    calls = short_sea_calls(store)
    # The destination belongs to the current voyage, not the arrived passage.
    left, arrived = T0 + timedelta(hours=6), T0 + timedelta(hours=50)
    assert calls == [ShortSeaCall(1, "AUTO ECO", left, arrived, "Gothenburg", None)]


def test_ship_under_way_with_a_nordic_destination(store):
    voyage(store, 2, "GRANDE MICHIGAN", "DKEBJ>SEWAL")
    at(store, 2, 0, ZEEBRUGGE)
    at(store, 2, 20, NORTH_SEA)
    [call] = short_sea_calls(store)
    assert call.left_zeebrugge == T0
    assert call.arrived is None and call.port is None
    assert call.destination == "Wallhamn"


def test_ships_not_on_the_short_sea_leg_are_left_out(store):
    voyage(store, 3, "MORNING LINDA", "KRPTK")  # left Zeebrugge for Korea
    at(store, 3, 0, ZEEBRUGGE)
    at(store, 3, 20, NORTH_SEA)
    voyage(store, 4, "TITUS", "SEGOT")  # still in Zeebrugge: has not left
    at(store, 4, 0, ZEEBRUGGE)
    at(store, 4, 3, ZEEBRUGGE)
    voyage(store, 5, "NORDIC RAY", "NODRM")  # in a Nordic port without Zeebrugge before
    at(store, 5, 0, DRAMMEN)
    assert short_sea_calls(store) == []


def test_a_late_nordic_arrival_is_not_the_same_passage(store):
    voyage(store, 6, "TITUS", "SEGOT")
    at(store, 6, 0, ZEEBRUGGE)
    at(store, 6, 20, NORTH_SEA)
    at(store, 6, 24 * 30, GOTHENBURG)  # a month later: another voyage
    assert short_sea_calls(store) == []


def test_several_passages_newest_first(store):
    voyage(store, 7, "NORDIC RAY", "NODRM")
    at(store, 7, 0, ZEEBRUGGE)
    at(store, 7, 48, WALLHAMN)
    at(store, 7, 24 * 6, ZEEBRUGGE)
    at(store, 7, 24 * 6 + 20, NORTH_SEA)
    calls = short_sea_calls(store)
    assert [(c.port, c.destination) for c in calls] == [(None, "Drammen"), ("Wallhamn", None)]
    assert calls[0].left_zeebrugge > calls[1].left_zeebrugge
    since = short_sea_calls(store, since=T0 + timedelta(days=5))
    assert [c.destination for c in since] == ["Drammen"]
