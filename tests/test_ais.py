"""AIS collection: message parsing, storage and the collector, without any live network."""

import asyncio
import json
import logging
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app.ais.collector import Collector, candidates, start_collector, subscription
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


class FakeWebSocket:
    def __init__(self, messages: list[str], error: Exception | None = None) -> None:
        self.messages = messages
        self.error = error
        self.sent: list[dict] = []

    async def send(self, message: str) -> None:
        self.sent.append(json.loads(message))

    def __aiter__(self):
        return self._iterate()

    async def _iterate(self):
        for message in self.messages:
            yield message
        if self.error:
            raise self.error


def fake_connect(sockets: list[FakeWebSocket | Exception]):
    calls: list[str] = []

    @asynccontextmanager
    async def connect(url: str):
        calls.append(url)
        item = sockets.pop(0)
        if isinstance(item, Exception):
            raise item
        yield item

    return connect, calls


def test_subscription_message():
    sub = subscription(KEY, [1, 2])
    assert sub["APIKey"] == KEY
    assert sub["FiltersShipMMSI"] == ["1", "2"]
    assert sub["FilterMessageTypes"] == ["PositionReport", "ShipStaticData"]
    assert sub["BoundingBoxes"] == [[[-90, -180], [90, 180]]]


def test_collector_subscribes_and_stores_messages(store):
    ws = FakeWebSocket(sample_lines())
    connect, calls = fake_connect([ws])
    collector = Collector(KEY, store, [265012000, 257916000], connect=connect)
    count = asyncio.run(collector.run_once())
    assert count == len(sample_lines())
    assert calls == ["wss://stream.aisstream.io/v0/stream"]
    assert ws.sent[0]["APIKey"] == KEY
    assert ws.sent[0]["FiltersShipMMSI"] == ["265012000", "257916000"]
    assert store.ship(265012000).destination == "BEZEE"


def test_collector_reconnects_with_backoff_and_never_raises(store, caplog):
    sleeps: list[float] = []

    async def sleep(seconds: float) -> None:
        sleeps.append(seconds)

    connect, calls = fake_connect(
        [
            OSError("network down"),
            OSError("still down"),
            FakeWebSocket(sample_lines()[:2], error=ConnectionResetError("dropped")),
            FakeWebSocket([]),
        ]
    )
    collector = Collector(KEY, store, [265012000], connect=connect, sleep=sleep, min_backoff=2)
    with caplog.at_level(logging.DEBUG):
        asyncio.run(collector.run(max_attempts=4))
    assert len(calls) == 4
    # Doubles while failing; back to the minimum after a connection that delivered data,
    # even when that connection then dropped with an error.
    assert sleeps == [2, 4, 2, 4]
    assert store.ship(265012000) is not None
    assert KEY not in caplog.text
    assert KEY not in repr(collector)


def test_backoff_has_a_ceiling(store):
    sleeps: list[float] = []

    async def sleep(seconds: float) -> None:
        sleeps.append(seconds)

    connect, _ = fake_connect([OSError()] * 6)
    collector = Collector(KEY, store, [1], connect=connect, sleep=sleep, max_backoff=10)
    asyncio.run(collector.run(max_attempts=6))
    assert sleeps == [2, 4, 8, 10, 10, 10]


def test_refused_subscription_is_logged_without_the_key(store, caplog):
    collector = Collector(KEY, store, [1])
    with caplog.at_level(logging.ERROR):
        collector.handle(json.dumps({"error": f"Api Key {KEY} is not valid"}))
        collector.handle("not json")
    assert "refused the subscription" in caplog.text
    assert KEY not in caplog.text


def test_missing_key_warns_once_and_starts_nothing(monkeypatch, caplog):
    monkeypatch.delenv("AISSTREAM_API_KEY", raising=False)
    with caplog.at_level(logging.WARNING):
        assert start_collector() is None
    assert caplog.text.count("AISSTREAM_API_KEY is not set") == 1


def test_start_collector_with_key_runs_in_the_background(monkeypatch, tmp_path, caplog):
    monkeypatch.setenv("AISSTREAM_API_KEY", KEY)
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    connect, _ = fake_connect([FakeWebSocket(sample_lines())] + [OSError()] * 100)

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
    assert KEY not in caplog.text


async def _instant_sleep(_: float) -> None:
    await asyncio.sleep(0)


def test_candidate_list_is_valid():
    ships = candidates()
    assert 0 < len(ships) <= 50
    assert len({s.mmsi for s in ships}) == len(ships)
    assert all(len(str(s.imo)) == 7 and len(str(s.mmsi)) == 9 for s in ships)
