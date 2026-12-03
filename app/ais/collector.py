"""Background tasks that keep car carrier data from aisstream.io.

Two connections (an aisstream.io account may hold three):

- `ShipFollower`: the candidate ships from `ships.toml` plus every car carrier found in a
  watched port, anywhere in the world (MMSI filter). The subscription is replaced on the
  open connection when the follow list changes.
- `PortWatcher`: everything in the boxes of `watch.toml` (Korean loading ports, points on
  the route, Zeebrugge, and the Nordic ports and sea points of the short-sea leg).
  Ships that look like car carriers are added to the follow list; nothing else is stored.

The API key is sent only in subscription messages and is never logged.
"""

import asyncio
import json
import logging
import os
import time
import tomllib
from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import timedelta
from functools import cache
from pathlib import Path
from typing import Any, Protocol

import websockets

from app.ais.carriers import CarrierRules, load_rules
from app.ais.messages import PositionUpdate, VoyageUpdate, parse_message
from app.ais.store import AisStore

log = logging.getLogger(__name__)

STREAM_URL = "wss://stream.aisstream.io/v0/stream"
SHIPS_PATH = Path(__file__).with_name("ships.toml")
MAX_MMSIS = 200  # aisstream.io limit per subscription
MESSAGE_TYPES = ["PositionReport", "ShipStaticData"]
PRUNE_EVERY = 1000  # messages
REFRESH_SECONDS = 60.0  # how often the follow list is checked (updates: max 1/s)


@dataclass(frozen=True)
class Candidate:
    name: str
    operator: str
    imo: int
    mmsi: int
    tier: str


@cache
def candidates(path: Path = SHIPS_PATH) -> tuple[Candidate, ...]:
    with path.open("rb") as f:
        ships = tuple(Candidate(**ship) for ship in tomllib.load(f)["ships"])
    if len(ships) > MAX_MMSIS:
        raise ValueError(f"aisstream.io accepts at most {MAX_MMSIS} MMSIs")
    return ships


def subscription(api_key: str, mmsis: list[int]) -> dict[str, Any]:
    return {
        "APIKey": api_key,
        # The whole world; the MMSI filter does the narrowing.
        "BoundingBoxes": [[[-90, -180], [90, 180]]],
        "FiltersShipMMSI": [str(m) for m in mmsis],
        "FilterMessageTypes": MESSAGE_TYPES,
    }


def area_subscription(api_key: str, boxes: list[list[list[float]]]) -> dict[str, Any]:
    return {"APIKey": api_key, "BoundingBoxes": boxes, "FilterMessageTypes": MESSAGE_TYPES}


class Connection(Protocol):
    async def send(self, message: str) -> None: ...
    async def recv(self) -> str | bytes: ...


Connect = Callable[[str], AbstractAsyncContextManager[Connection]]
Sleep = Callable[[float], Awaitable[None]]


def _default_connect(url: str) -> AbstractAsyncContextManager[Connection]:
    # aisstream.io often takes 20-60 s to accept a connection, so the open timeout is generous.
    return websockets.connect(url, open_timeout=180, ping_interval=30, max_size=2**20)


class Collector:
    """One aisstream.io connection with reconnects and backoff. Subclasses decide the
    subscription and what to store."""

    name = "AIS stream"

    def __init__(
        self,
        api_key: str,
        store: AisStore,
        connect: Connect = _default_connect,
        sleep: Sleep = asyncio.sleep,
        min_backoff: float = 2.0,
        max_backoff: float = 300.0,
        refresh_seconds: float = REFRESH_SECONDS,
    ) -> None:
        self._api_key = api_key
        self.store = store
        self.connect = connect
        self.sleep = sleep
        self.min_backoff = min_backoff
        self.max_backoff = max_backoff
        self.refresh_seconds = refresh_seconds
        self.received = 0

    def __repr__(self) -> str:  # never show the key
        return f"{type(self).__name__}(received={self.received})"

    def subscription(self) -> dict[str, Any]:
        raise NotImplementedError

    def describe(self) -> str:
        return "connected"

    def store_update(self, update: PositionUpdate | VoyageUpdate, data: dict) -> None:
        raise NotImplementedError

    async def run_once(self) -> int:
        """One connection: subscribe and store messages until it closes. Returns count."""
        count = 0
        async with self.connect(STREAM_URL) as ws:
            sent = self.subscription()
            await ws.send(json.dumps(sent))
            log.info("%s connected: %s", self.name, self.describe())
            next_refresh = time.monotonic() + self.refresh_seconds
            while True:
                try:
                    raw = await asyncio.wait_for(ws.recv(), timeout=self.refresh_seconds)
                except TimeoutError:
                    raw = None
                except websockets.ConnectionClosedOK:
                    break
                if raw is not None:
                    count += 1
                    self.received += 1
                    self.handle(raw)
                    if self.received % PRUNE_EVERY == 0:
                        self.store.prune()
                if time.monotonic() >= next_refresh:
                    next_refresh = time.monotonic() + self.refresh_seconds
                    wanted = self.subscription()
                    if wanted != sent:
                        await ws.send(json.dumps(wanted))
                        sent = wanted
                        log.info("%s subscription updated: %s", self.name, self.describe())
        return count

    def handle(self, raw: str | bytes) -> None:
        try:
            data = json.loads(raw)
        except ValueError:
            log.warning("%s sent a message that is not JSON", self.name)
            return
        if "error" in data:
            # aisstream reports a bad key or subscription this way, then closes.
            reason = str(data["error"])[:200].replace(self._api_key, "***")
            log.error("%s refused the subscription: %s", self.name, reason)
            return
        update = parse_message(data)
        if update is not None:
            self.store_update(update, data)

    async def run(self, max_attempts: int | None = None) -> None:
        """Run forever (or `max_attempts` connections), reconnecting with backoff."""
        backoff = self.min_backoff
        attempts = 0
        while max_attempts is None or attempts < max_attempts:
            attempts += 1
            received_before = self.received
            try:
                await self.run_once()
                reason = "closed"
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # never let the collector crash the app
                reason = f"error ({type(exc).__name__})"
            # A connection that delivered data was healthy: start the backoff over.
            if self.received > received_before:
                backoff = self.min_backoff
            log.warning("%s %s; reconnecting in %.0f s", self.name, reason, backoff)
            await self.sleep(backoff)
            backoff = min(backoff * 2, self.max_backoff)


class ShipFollower(Collector):
    """Follows the seed ships and the car carriers found in watched ports, worldwide."""

    name = "AIS ship follower"

    def __init__(self, api_key: str, store: AisStore, seeds: list[int], **kwargs: Any) -> None:
        super().__init__(api_key, store, **kwargs)
        self.seeds = seeds

    def mmsis(self) -> list[int]:
        found = [s.mmsi for s in self.store.followed(limit=MAX_MMSIS)]
        merged = list(dict.fromkeys(self.seeds + found))
        return merged[:MAX_MMSIS]

    def subscription(self) -> dict[str, Any]:
        return subscription(self._api_key, self.mmsis())

    def describe(self) -> str:
        return f"following {len(self.mmsis())} ships"

    def store_update(self, update: PositionUpdate | VoyageUpdate, data: dict) -> None:
        self.store.add(update)
        self.store.seen(update.mmsi, update.time)


class PortWatcher(Collector):
    """Watches the port areas and adds car carriers found there to the follow list."""

    name = "AIS port watcher"

    def __init__(
        self,
        api_key: str,
        store: AisStore,
        rules: CarrierRules,
        extra_names: Callable[[], set[str]] = set,
        **kwargs: Any,
    ) -> None:
        super().__init__(api_key, store, **kwargs)
        self.rules = rules
        self.extra_names = extra_names  # ship names from the carrier schedule (#32)
        self.following = {s.mmsi for s in store.followed()}

    def subscription(self) -> dict[str, Any]:
        return area_subscription(self._api_key, [a.box() for a in self.rules.areas])

    def describe(self) -> str:
        return f"watching {', '.join(a.name for a in self.rules.areas)}"

    def store_update(self, update: PositionUpdate | VoyageUpdate, data: dict) -> None:
        if isinstance(update, VoyageUpdate):
            static = (data.get("Message") or {}).get("ShipStaticData") or {}
            name = " ".join((update.name or "").upper().replace("_", " ").split())
            if not (self.rules.is_car_carrier(update.name, static) or name in self.extra_names()):
                return
            area = self.rules.area_of(data.get("MetaData") or {})
            if self.store.follow(update.mmsi, update.name, area, update.time):
                log.info("Car carrier %s found in %s", update.name or update.mmsi, area)
            self.following.add(update.mmsi)
        elif update.mmsi not in self.following:
            return  # not a car carrier (or not identified yet): never stored
        self.store.add(update)
        self.store.seen(update.mmsi, update.time)


def data_dir() -> Path:
    return Path(os.environ.get("DATA_DIR", Path(__file__).resolve().parents[2] / "data"))


async def _forget_stale_daily(store: AisStore, keep: set[int], forget_after: timedelta) -> None:
    while True:
        removed = store.forget_stale(forget_after, keep)
        if removed:
            log.info("Forgot %d car carriers not seen for %d days", removed, forget_after.days)
        await asyncio.sleep(24 * 3600)


def _schedule_names() -> set[str]:
    """Names of the ships in the carrier schedule; empty until it has been fetched."""
    from app.schedule import open_schedule  # avoid an import cycle at module load

    schedule = open_schedule()
    return schedule.vessel_names() if schedule else set()


def start_collector(
    connect: Connect = _default_connect, sleep: Sleep = asyncio.sleep
) -> asyncio.Task | None:
    """Start the background collectors if a key is configured; otherwise warn once.

    `AIS_COLLECTOR=off` turns them off, e.g. for test copies on the lab server: an
    aisstream.io account may hold only 3 connections and this app uses 2.
    """
    if os.environ.get("AIS_COLLECTOR", "on").strip().lower() == "off":
        log.info("AIS_COLLECTOR=off: running without live ship positions")
        return None
    api_key = os.environ.get("AISSTREAM_API_KEY", "").strip()
    if not api_key:
        log.warning("AISSTREAM_API_KEY is not set: running without live ship positions")
        return None
    store = AisStore(data_dir() / "ais.sqlite3")
    rules = load_rules()
    seeds = [c.mmsi for c in candidates()]
    follower = ShipFollower(api_key, store, seeds, connect=connect, sleep=sleep)
    watcher = PortWatcher(
        api_key, store, rules, extra_names=_schedule_names, connect=connect, sleep=sleep
    )

    async def run_all() -> None:
        await asyncio.gather(
            follower.run(),
            watcher.run(),
            _forget_stale_daily(store, set(seeds), timedelta(days=rules.forget_after_days)),
        )

    return asyncio.create_task(run_all(), name="ais-collector")
