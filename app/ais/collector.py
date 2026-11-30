"""Background task: keep live positions of the candidate car carriers from aisstream.io.

The API key is sent only in the subscription message and is never logged.
"""

import asyncio
import json
import logging
import os
import tomllib
from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any, Protocol

import websockets

from app.ais.messages import parse_message
from app.ais.store import AisStore

log = logging.getLogger(__name__)

STREAM_URL = "wss://stream.aisstream.io/v0/stream"
SHIPS_PATH = Path(__file__).with_name("ships.toml")
MAX_MMSIS = 50  # aisstream.io limit per subscription
MESSAGE_TYPES = ["PositionReport", "ShipStaticData"]
PRUNE_EVERY = 1000  # messages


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


class Connection(Protocol):
    async def send(self, message: str) -> None: ...
    def __aiter__(self) -> Any: ...


Connect = Callable[[str], AbstractAsyncContextManager[Connection]]
Sleep = Callable[[float], Awaitable[None]]


def _default_connect(url: str) -> AbstractAsyncContextManager[Connection]:
    # aisstream.io often takes 20-60 s to accept a connection, so the open timeout is generous.
    return websockets.connect(url, open_timeout=180, ping_interval=30, max_size=2**20)


class Collector:
    def __init__(
        self,
        api_key: str,
        store: AisStore,
        mmsis: list[int],
        connect: Connect = _default_connect,
        sleep: Sleep = asyncio.sleep,
        min_backoff: float = 2.0,
        max_backoff: float = 300.0,
    ) -> None:
        self._api_key = api_key
        self.store = store
        self.mmsis = mmsis
        self.connect = connect
        self.sleep = sleep
        self.min_backoff = min_backoff
        self.max_backoff = max_backoff
        self.received = 0

    def __repr__(self) -> str:  # never show the key
        return f"Collector(mmsis={len(self.mmsis)}, received={self.received})"

    async def run_once(self) -> int:
        """One connection: subscribe and store messages until it closes. Returns count."""
        count = 0
        async with self.connect(STREAM_URL) as ws:
            await ws.send(json.dumps(subscription(self._api_key, self.mmsis)))
            log.info("AIS stream connected, following %d ships", len(self.mmsis))
            async for raw in ws:
                count += 1
                self.received += 1
                self.handle(raw)
                if self.received % PRUNE_EVERY == 0:
                    self.store.prune()
        return count

    def handle(self, raw: str | bytes) -> None:
        try:
            data = json.loads(raw)
        except ValueError:
            log.warning("AIS stream sent a message that is not JSON")
            return
        if "error" in data:
            # aisstream reports a bad key or subscription this way, then closes.
            reason = str(data["error"])[:200].replace(self._api_key, "***")
            log.error("AIS stream refused the subscription: %s", reason)
            return
        update = parse_message(data)
        if update is not None:
            self.store.add(update)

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
            log.warning("AIS stream %s; reconnecting in %.0f s", reason, backoff)
            await self.sleep(backoff)
            backoff = min(backoff * 2, self.max_backoff)


def data_dir() -> Path:
    return Path(os.environ.get("DATA_DIR", Path(__file__).resolve().parents[2] / "data"))


def start_collector(
    connect: Connect = _default_connect, sleep: Sleep = asyncio.sleep
) -> asyncio.Task | None:
    """Start the background collector if a key is configured; otherwise warn once."""
    api_key = os.environ.get("AISSTREAM_API_KEY", "").strip()
    if not api_key:
        log.warning("AISSTREAM_API_KEY is not set: running without live ship positions")
        return None
    store = AisStore(data_dir() / "ais.sqlite3")
    collector = Collector(api_key, store, [c.mmsi for c in candidates()], connect, sleep)
    return asyncio.create_task(collector.run(), name="ais-collector")
