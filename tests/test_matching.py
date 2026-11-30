"""Ship matching with fixed position histories (no network, in-memory database)."""

from datetime import UTC, date, datetime, timedelta

import pytest

from app.ais.matching import (
    Confidence,
    europe_destination,
    match_ships,
    port_calls,
)
from app.ais.messages import PositionUpdate, VoyageUpdate
from app.ais.store import AisStore

MASAN = (35.17, 128.57)
BUSAN = (35.08, 128.85)
OPEN_SEA_EAST_CHINA = (31.0, 124.5)
MALACCA = (2.5, 101.5)
INDIAN_OCEAN = (5.9, 90.0)
PACIFIC = (38.0, 150.0)

TRAVIATA = 265012000  # names come from ships.toml when no AIS name is stored
TITUS = 249011000
OTHER = 111111111


def at(day: int, hour: int = 12, month: int = 11) -> datetime:
    return datetime(2026, month, day, hour, tzinfo=UTC)


@pytest.fixture
def store():
    s = AisStore(":memory:", min_interval=timedelta(0))
    yield s
    s.close()


def track(store: AisStore, mmsi: int, points: list[tuple[datetime, tuple[float, float]]]):
    for when, (lat, lon) in points:
        store.add(PositionUpdate(mmsi, when, lat, lon, 0.0, 0.0, None, 0))


def voyage(store: AisStore, mmsi: int, destination: str | None, eta: datetime | None = None):
    store.add(VoyageUpdate(mmsi, at(5), None, None, destination, eta))


def in_port(port, first_day: int, last_day: int):
    return [(at(d, h), port) for d in range(first_day, last_day + 1) for h in (6, 18)]


def test_no_ais_history_gives_no_matches(store):
    assert match_ships(store, date(2026, 11, 2)) == []


def test_no_loading_date_gives_no_matches(store):
    track(store, TRAVIATA, in_port(MASAN, 1, 3))
    assert match_ships(store, None) == []


def test_ship_in_port_on_loading_day_bound_for_europe_is_high(store):
    track(store, TRAVIATA, in_port(MASAN, 1, 3) + [(at(4), OPEN_SEA_EAST_CHINA)])
    voyage(store, TRAVIATA, "BEZEE@@", at(24, 6, 12))
    [match] = match_ships(store, date(2026, 11, 2))
    assert match.mmsi == TRAVIATA
    assert match.name == "TRAVIATA"
    assert match.confidence is Confidence.HIGH
    assert match.port_call.port == "Masan"
    assert match.destination == "Zeebrugge"
    assert match.eta == at(24, 6, 12)
    assert match.reason == "TRAVIATA was in Masan 1 Nov–3 Nov, destination Zeebrugge"


def test_westbound_track_counts_as_heading_to_europe(store):
    track(store, TRAVIATA, in_port(BUSAN, 2, 2) + [(at(9), MALACCA), (at(11), INDIAN_OCEAN)])
    [match] = match_ships(store, date(2026, 11, 2))
    assert match.heading_to_europe is True
    assert match.confidence is Confidence.HIGH
    assert "sailed west towards Europe" in match.reason


def test_ship_that_sailed_across_the_pacific_is_excluded(store):
    track(store, TRAVIATA, in_port(MASAN, 1, 2) + [(at(8), PACIFIC)])
    assert match_ships(store, date(2026, 11, 2)) == []


def test_direction_unknown_close_in_time_is_medium(store):
    track(store, TRAVIATA, in_port(MASAN, 1, 2))
    [match] = match_ships(store, date(2026, 11, 2))
    assert match.confidence is Confidence.MEDIUM
    assert match.heading_to_europe is None
    assert "destination not known yet" in match.reason


def test_port_call_outside_the_window_is_ignored(store):
    track(store, TRAVIATA, in_port(MASAN, 1, 2))
    assert match_ships(store, date(2026, 11, 20)) == []


def test_several_ships_in_port_the_same_days_are_all_medium_and_ranked(store):
    track(store, TRAVIATA, in_port(MASAN, 1, 2))
    voyage(store, TRAVIATA, "ZEEBRUGGE")
    track(store, TITUS, in_port(BUSAN, 2, 3))
    voyage(store, TITUS, "BEZEE")
    matches = match_ships(store, date(2026, 11, 2))
    assert [m.mmsi for m in matches] == [TRAVIATA, TITUS]
    assert all(m.confidence is Confidence.MEDIUM for m in matches)


def test_better_match_ranks_first(store):
    track(store, OTHER, in_port(MASAN, 6, 7))  # in the window, but later and no direction
    track(store, TRAVIATA, in_port(MASAN, 1, 2))
    voyage(store, TRAVIATA, "SEGOT")
    matches = match_ships(store, date(2026, 11, 2))
    assert [m.mmsi for m in matches] == [TRAVIATA, OTHER]
    assert matches[0].confidence is Confidence.HIGH
    assert matches[1].confidence is Confidence.LOW
    assert matches[1].name == str(OTHER)


def test_estimated_loading_date_widens_window_and_caps_confidence(store):
    track(store, TRAVIATA, in_port(MASAN, 10, 11))
    voyage(store, TRAVIATA, "BEZEE")
    assert match_ships(store, date(2026, 11, 22)) == []
    [match] = match_ships(store, date(2026, 11, 22), estimated=True)
    assert match.confidence is Confidence.LOW


def test_destination_of_a_later_voyage_is_not_used(store):
    # Called at Masan on 1-2 Nov, then again on 20 Nov; the current destination belongs
    # to the newer voyage, so it says nothing about the first one.
    track(store, TRAVIATA, in_port(MASAN, 1, 2) + in_port(MASAN, 20, 21))
    voyage(store, TRAVIATA, "BEZEE")
    [match] = match_ships(store, date(2026, 11, 2))
    assert match.destination is None
    assert match.heading_to_europe is None


def test_port_calls_split_by_gap_and_port():
    history = [
        PositionUpdate(1, when, lat, lon, 0, 0, None, 0)
        for when, (lat, lon) in in_port(MASAN, 1, 2)
        + [(at(3), OPEN_SEA_EAST_CHINA)]
        + in_port(MASAN, 8, 8)
        + in_port(BUSAN, 9, 9)
    ]
    calls = port_calls(history)
    assert [(c.port, c.arrived.day, c.departed.day) for c in calls] == [
        ("Masan", 1, 2),
        ("Masan", 8, 8),
        ("Busan", 9, 9),
    ]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("BEZEE", "Zeebrugge"),
        ("ZEEBRUGGE VIA GOT", "Zeebrugge"),
        ("SE GOT", "Gothenburg"),
        ("US BAL>PA CTB", None),
        (None, None),
    ],
)
def test_europe_destination(raw, expected):
    assert europe_destination(raw) == expected
