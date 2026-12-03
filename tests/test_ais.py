"""AIS collection: message parsing, storage and the collector, without any live network."""

import asyncio
import json
import logging
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import websockets

from app.ais.carriers import load_rules
from app.ais.collector import (
    MAX_MMSIS,
    PortWatcher,
    ShipFollower,
    candidates,
    start_collector,
    subscription,
)
from app.ais.messages import PositionUpdate, VoyageUpdate, ais_eta, parse_message, parse_time
from app.ais.store import AisStore

SAMPLE = Path(__file__).parent / "fixtures" / "ais_sample.jsonl"
KEY = "test-key-do-not-log-1234"


def sample_lines() -> list[str]:
    return SAMPLE.read_text(encoding="utf-8").splitlines()


def sample() -> list[dict]:
    return [json.loads(line) for line in sample_lines()]


# --- parsing -----------------------------------------------------------------------------


def test_parse_position_report():
    update = parse_message(sample()[0])
    assert update == PositionUpdate(
        mmsi=265012000,
        time=datetime(2026, 11, 2, 6, 14, 31, 512345, tzinfo=UTC),
        lat=35.1712,
        lon=128.5731,
        sog=0.1,
        cog=243.1,
        heading=244,
        nav_status=5,
    )


def test_parse_static_data_with_destination_and_eta():
    update = parse_message(sample()[1])
    assert isinstance(update, VoyageUpdate)
    assert update.name == "TRAVIATA"
    assert update.imo == 9700524
    assert update.destination == "BEZEE"
    assert update.eta == datetime(2026, 12, 24, 6, 0, tzinfo=UTC)


def test_position_not_available_is_ignored():
    assert parse_message(sample()[2]) is None


def test_unavailable_heading_becomes_none():
    update = parse_message(sample()[3])
    assert isinstance(update, PositionUpdate)
    assert update.heading is None
    assert update.sog == 17.6


def test_static_data_without_voyage_fields():
    update = parse_message(sample()[4])
    assert isinstance(update, VoyageUpdate)
    assert update.destination is None
    assert update.eta is None
    assert update.imo is None
    assert update.name == "HOEGH AUSTRALIS"  # falls back to the metadata name


def test_unknown_message_types_are_ignored():
    assert parse_message(sample()[5]) is None
    assert parse_message({}) is None


def test_eta_without_year_rolls_into_next_year():
    received = datetime(2026, 12, 20, tzinfo=UTC)
    assert ais_eta({"Month": 1, "Day": 15, "Hour": 8, "Minute": 0}, received) == datetime(
        2027, 1, 15, 8, 0, tzinfo=UTC
    )
    # Slightly in the past: a late ship, still this year.
    assert ais_eta({"Month": 12, "Day": 10, "Hour": 8, "Minute": 0}, received).year == 2026


def test_parse_time_formats():
    expected = datetime(2026, 11, 2, 6, 20, 2, tzinfo=UTC)
    assert parse_time("2026-11-02 06:20:02 +0000 UTC") == expected


# --- storage -----------------------------------------------------------------------------


@pytest.fixture
def store():
    s = AisStore(":memory:")
    yield s
    s.close()


def test_store_keeps_latest_position_and_voyage(store):
    for raw in sample():
        update = parse_message(raw)
        if update:
            store.add(update)
    ship = store.ship(265012000)
    assert ship.name == "TRAVIATA"
    assert ship.destination == "BEZEE"
    assert ship.eta == datetime(2026, 12, 24, 6, 0, tzinfo=UTC)
    assert ship.position.lat == 35.1712
    assert {s.mmsi for s in store.ships()} == {265012000, 257916000}


def test_static_data_without_name_keeps_the_known_name(store):
    first = VoyageUpdate(1, datetime(2026, 11, 1, tzinfo=UTC), "SHIP", 123, "BEZEE", None)
    later = VoyageUpdate(1, datetime(2026, 11, 2, tzinfo=UTC), None, None, "SEGOT", None)
    store.add(first)
    store.add(later)
    ship = store.ship(1)
    assert (ship.name, ship.imo, ship.destination) == ("SHIP", 123, "SEGOT")


def position(mmsi: int, time: datetime) -> PositionUpdate:
    return PositionUpdate(mmsi, time, 35.0, 128.0, 12.0, 90.0, 90, 0)


def test_positions_are_thinned_and_history_is_ordered(store):
    start = datetime(2026, 11, 1, tzinfo=UTC)
    stored = [store.add(position(7, start + timedelta(minutes=m))) for m in range(0, 35, 5)]
    assert stored == [True, False, True, False, True, False, True]
    history = store.history(7)
    assert [p.time.minute for p in history] == [0, 10, 20, 30]
    assert store.ship(7).position.time.minute == 30


def test_prune_removes_positions_older_than_retention():
    s = AisStore(":memory:", retention=timedelta(days=30))
    now = datetime(2026, 11, 30, tzinfo=UTC)
    s.add(position(7, now - timedelta(days=40)))
    s.add(position(7, now - timedelta(days=1)))
    assert s.prune(now) == 1
    assert len(s.history(7)) == 1


def test_store_creates_its_folder(tmp_path):
    s = AisStore(tmp_path / "nested" / "ais.sqlite3")
    s.add(position(7, datetime(2026, 11, 1, tzinfo=UTC)))
    s.close()
    assert (tmp_path / "nested" / "ais.sqlite3").exists()


# --- collector ---------------------------------------------------------------------------

WAIT = object()  # the fake connection stays silent longer than the refresh interval


class FakeWebSocket:
    """Plays a script of messages, silences (WAIT) and errors, then closes normally."""

    def __init__(self, script: list) -> None:
        self.script = list(script)
        self.sent: list[dict] = []

    async def send(self, message: str) -> None:
        self.sent.append(json.loads(message))

    async def recv(self):
        if not self.script:
            raise websockets.ConnectionClosedOK(None, None)
        item = self.script.pop(0)
        if item is WAIT:
            await asyncio.sleep(1)  # cancelled by the collector's timeout
        if isinstance(item, Exception):
            raise item
        return item


def fake_connect(sockets: list):
    calls: list[str] = []

    @asynccontextmanager
    async def connect(url: str):
        calls.append(url)
        item = sockets.pop(0)
        if isinstance(item, Exception):
            raise item
        yield item

    return connect, calls


async def _instant_sleep(_: float) -> None:
    await asyncio.sleep(0)


def follower(store, connect, seeds=(265012000, 257916000), **kwargs):
    kwargs.setdefault("sleep", _instant_sleep)
    return ShipFollower(KEY, store, list(seeds), connect=connect, **kwargs)


def test_subscription_message():
    sub = subscription(KEY, [1, 2])
    assert sub["APIKey"] == KEY
    assert sub["FiltersShipMMSI"] == ["1", "2"]
    assert sub["FilterMessageTypes"] == ["PositionReport", "ShipStaticData"]
    assert sub["BoundingBoxes"] == [[[-90, -180], [90, 180]]]


def test_follower_subscribes_and_stores_messages(store):
    ws = FakeWebSocket(sample_lines())
    connect, calls = fake_connect([ws])
    count = asyncio.run(follower(store, connect).run_once())
    assert count == len(sample_lines())
    assert calls == ["wss://stream.aisstream.io/v0/stream"]
    assert ws.sent[0]["APIKey"] == KEY
    assert ws.sent[0]["FiltersShipMMSI"] == ["265012000", "257916000"]
    assert store.ship(265012000).destination == "BEZEE"


def test_follower_adds_ships_found_in_ports_and_updates_the_subscription(store):
    when = datetime(2026, 11, 30, tzinfo=UTC)
    store.follow(999000001, "MORNING LIGHT", "Masan", when)
    ws = FakeWebSocket([WAIT, WAIT])
    connect, _ = fake_connect([ws])
    f = follower(store, connect, refresh_seconds=0.01)

    async def scenario():
        task = asyncio.create_task(f.run_once())
        await asyncio.sleep(0)
        store.follow(999000002, "GLOVIS SUN", "Busan", when)  # found while connected
        await task

    asyncio.run(scenario())
    assert ws.sent[0]["FiltersShipMMSI"][-1] == "999000001"
    assert sorted(ws.sent[-1]["FiltersShipMMSI"][-2:]) == ["999000001", "999000002"]
    assert len(ws.sent) == 2  # only resent when the list changed


def test_follow_list_is_capped_with_seeds_first(store):
    when = datetime(2026, 11, 30, tzinfo=UTC)
    for i in range(MAX_MMSIS + 20):
        store.follow(500000000 + i, None, "Busan", when + timedelta(minutes=i))
    mmsis = follower(store, None).mmsis()
    assert len(mmsis) == MAX_MMSIS
    assert mmsis[:2] == [265012000, 257916000]
    assert 500000000 + MAX_MMSIS + 19 in mmsis  # most recently seen kept
    assert 500000000 not in mmsis  # least recently seen dropped


def test_collector_reconnects_with_backoff_and_never_raises(store, caplog):
    sleeps: list[float] = []

    async def sleep(seconds: float) -> None:
        sleeps.append(seconds)

    connect, calls = fake_connect(
        [
            OSError("network down"),
            OSError("still down"),
            FakeWebSocket(sample_lines()[:2] + [ConnectionResetError("dropped")]),
            FakeWebSocket([]),
        ]
    )
    f = follower(store, connect, seeds=[265012000], sleep=sleep, min_backoff=2)
    with caplog.at_level(logging.DEBUG):
        asyncio.run(f.run(max_attempts=4))
    assert len(calls) == 4
    # Doubles while failing; back to the minimum after a connection that delivered data,
    # even when that connection then dropped with an error.
    assert sleeps == [2, 4, 2, 4]
    assert store.ship(265012000) is not None
    assert KEY not in caplog.text
    assert KEY not in repr(f)


def test_backoff_has_a_ceiling(store):
    sleeps: list[float] = []

    async def sleep(seconds: float) -> None:
        sleeps.append(seconds)

    connect, _ = fake_connect([OSError()] * 6)
    f = follower(store, connect, seeds=[1], sleep=sleep, max_backoff=10)
    asyncio.run(f.run(max_attempts=6))
    assert sleeps == [2, 4, 8, 10, 10, 10]


def test_refused_subscription_is_logged_without_the_key(store, caplog):
    f = follower(store, None, seeds=[1])
    with caplog.at_level(logging.ERROR):
        f.handle(json.dumps({"error": f"Api Key {KEY} is not valid"}))
        f.handle("not json")
    assert "refused the subscription" in caplog.text
    assert KEY not in caplog.text


# --- port watcher ------------------------------------------------------------------------


def static(mmsi: int, name: str, lat: float, lon: float, length: int = 200) -> str:
    return json.dumps(
        {
            "MessageType": "ShipStaticData",
            "MetaData": {
                "MMSI": mmsi,
                "latitude": lat,
                "longitude": lon,
                "time_utc": "2026-11-30 10:00:00 +0000 UTC",
            },
            "Message": {
                "ShipStaticData": {
                    "UserID": mmsi,
                    "Name": name,
                    "Type": 70,
                    "Dimension": {"A": length - 20, "B": 20, "C": 16, "D": 16},
                    "Destination": "BEZEE",
                    "Eta": {"Month": 12, "Day": 24, "Hour": 6, "Minute": 0},
                }
            },
        }
    )


def report(mmsi: int, lat: float, lon: float, minute: int = 5) -> str:
    return json.dumps(
        {
            "MessageType": "PositionReport",
            "MetaData": {"MMSI": mmsi, "time_utc": f"2026-11-30 10:{minute:02d}:00 +0000 UTC"},
            "Message": {"PositionReport": {"UserID": mmsi, "Latitude": lat, "Longitude": lon}},
        }
    )


def test_port_watcher_subscribes_to_the_port_areas(store):
    ws = FakeWebSocket([])
    connect, _ = fake_connect([ws])
    asyncio.run(PortWatcher(KEY, store, load_rules(), connect=connect).run_once())
    sub = ws.sent[0]
    assert "FiltersShipMMSI" not in sub
    assert len(sub["BoundingBoxes"]) == 17
    masan = [[round(v, 2) for v in corner] for corner in sub["BoundingBoxes"][0]]
    assert masan == [[35.03, 128.4], [35.31, 128.74]]


def test_port_watcher_keeps_car_carriers_and_drops_other_ships(store, caplog):
    watcher = PortWatcher(KEY, store, load_rules())
    with caplog.at_level(logging.INFO):
        for raw in [
            report(440000001, 35.17, 128.57),  # not identified yet: dropped
            static(440000001, "MORNING CALM@@@", 35.17, 128.57),
            report(440000001, 35.18, 128.58, minute=20),
            static(440000002, "HMM ALGECIRAS", 35.08, 128.85, length=399),  # container ship
            report(440000002, 35.08, 128.85),
            static(440000003, "TITUS", 51.33, 3.20),  # known Wallenius Wilhelmsen name
        ]:
            watcher.handle(raw)
    followed = {s.mmsi: s for s in store.followed()}
    assert set(followed) == {440000001, 440000003}
    assert followed[440000001].area == "Masan"
    assert followed[440000003].area == "Zeebrugge"
    assert len(store.history(440000001)) == 1  # only the report after identification
    assert store.ship(440000001).destination == "BEZEE"
    assert store.ship(440000002) is None
    assert "Car carrier MORNING CALM found in Masan" in caplog.text


def test_port_watcher_knows_ships_followed_before_a_restart(store):
    store.follow(440000001, "MORNING CALM", "Masan", datetime(2026, 11, 1, tzinfo=UTC))
    watcher = PortWatcher(KEY, store, load_rules())
    watcher.handle(report(440000001, 35.17, 128.57))
    assert len(store.history(440000001)) == 1


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("HOEGH TRIGGER", True),
        ("MORNING LINDA", True),
        ("GLOVIS SUPERIOR", True),
        ("CORAL HIGHWAY", True),
        ("COURAGEOUS ACE", True),
        ("AQUARIUS LEADER", True),
        ("TRAVIATA", True),
        # Seen live in Zeebrugge (2026-11-30): car carriers and other large cargo ships.
        ("CELESTE ACE", True),
        ("GLOVIS LIGHTHOUSE", True),
        ("ORCHID LEADER", True),
        ("NEPTUNE_AEGLI", True),
        ("MSC PANTERA", False),
        ("OOCL GDYNIA", False),
        ("CHAUMINE", False),
        ("LONGSTONE", False),
        ("OCEAN PEACE", False),
        ("HMM ALGECIRAS", False),
        ("PAN BUSAN", False),
        # Seen live on the short-sea leg (2026-12-03).
        ("AUTO ECO", True),
        ("GRANDE MICHIGAN", True),
        ("NORDIC RAY", True),
        ("NORDIC PEARL", False),  # a ferry: NORDIC RAY is an exact name, not a prefix
        ("FLANDRIA SEAWAYS", False),
        (None, False),
    ],
)
def test_car_carrier_names(name, expected):
    assert load_rules().is_car_carrier(name, {}) is expected


def test_stale_followed_ships_are_forgotten_with_their_data(store):
    now = datetime(2026, 11, 30, tzinfo=UTC)
    store.follow(1, "OLD", "Busan", now - timedelta(days=200))
    store.add(PositionUpdate(1, now - timedelta(days=200), 35.0, 128.0, 0, 0, None, 0))
    store.follow(2, "SEED", "Busan", now - timedelta(days=200))
    store.follow(3, "NEW", "Busan", now - timedelta(days=1))
    assert store.forget_stale(timedelta(days=120), keep={2}, now=now) == 1
    assert {s.mmsi for s in store.followed()} == {2, 3}
    assert store.history(1) == []


# --- start-up ----------------------------------------------------------------------------


def test_missing_key_warns_once_and_starts_nothing(monkeypatch, caplog):
    monkeypatch.delenv("AISSTREAM_API_KEY", raising=False)
    monkeypatch.delenv("AIS_COLLECTOR", raising=False)
    with caplog.at_level(logging.WARNING):
        assert start_collector() is None
    assert caplog.text.count("AISSTREAM_API_KEY is not set") == 1


def test_collector_can_be_switched_off(monkeypatch, caplog):
    monkeypatch.setenv("AISSTREAM_API_KEY", KEY)
    monkeypatch.setenv("AIS_COLLECTOR", "off")
    with caplog.at_level(logging.INFO):
        assert start_collector() is None
    assert "AIS_COLLECTOR=off" in caplog.text


def test_start_collector_runs_both_connections_in_the_background(monkeypatch, tmp_path, caplog):
    monkeypatch.setenv("AISSTREAM_API_KEY", KEY)
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.delenv("AIS_COLLECTOR", raising=False)
    sockets = [FakeWebSocket(sample_lines()), FakeWebSocket([])] + [OSError()] * 200
    connect, _ = fake_connect(sockets)

    async def scenario():
        task = start_collector(connect=connect, sleep=_instant_sleep)
        assert task is not None
        await asyncio.sleep(0.05)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    with caplog.at_level(logging.DEBUG):
        asyncio.run(scenario())
    assert (tmp_path / "ais.sqlite3").exists()
    assert "AIS ship follower connected" in caplog.text
    assert "AIS port watcher connected" in caplog.text
    assert KEY not in caplog.text


def test_candidate_list_is_valid():
    ships = candidates()
    assert 0 < len(ships) <= MAX_MMSIS
    assert len({s.mmsi for s in ships}) == len(ships)
    assert all(len(str(s.imo)) == 7 and len(str(s.mmsi)) == 9 for s in ships)
