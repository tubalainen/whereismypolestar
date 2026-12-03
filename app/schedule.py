"""Car carrier sailing schedules: which ships left for Zeebrugge, from where and when.

EUKOR and Wallenius Wilhelmsen publish their sailings on public schedule pages backed by
one search service. Busan-built cars are loaded in Masan (Gapo New Port, #32). For cars
built in Hangzhou Bay, China, the app also reads the Shanghai and Taicang sailings (#37):
Shanghai has the best support as their loading port, but no source confirms it, so those
matches are never more than low confidence. The app makes at most a few requests a day
and keeps the sailings in SQLite. Pages never trigger a request: they only read the
stored copy.
"""

import asyncio
import logging
import os
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from functools import cache
from pathlib import Path

import httpx

log = logging.getLogger(__name__)

SEARCH_URL = "https://p-cx-wsched-weu-app.azurewebsites.net/api/{tenant}/schedules/search"
PAGE_URL = {
    "eukor": "https://www.eukor.com/schedules/by-ports",
    "walwil": "https://www.walleniuswilhelmsen.com/schedules/by-ports",
}
CARRIER_NAMES = {"eukor": "EUKOR", "walwil": "Wallenius Wilhelmsen"}
DESTINATION = "BEZEE"
# Loading ports by UN/LOCODE as the schedule service writes them (Shanghai is CNSHG there).
PORT_NAMES = {"KRMAS": "Masan", "CNSHG": "Shanghai", "CNTAC": "Taicang"}
KOREA_ORIGINS = ("KRMAS",)
CHINA_ORIGINS = ("CNSHG", "CNTAC")
USER_AGENT = "whereismypolestar/0.1 (non-commercial hobby app)"
# The search returns sailings around a date: these offsets cover the last few months and
# the coming weeks. One Shanghai query returns about two months either side (sailings
# every few days), so two offsets are enough there.
KOREA_OFFSETS_DAYS = (-120, -75, -30, 0, 30)
CHINA_OFFSETS_DAYS = (-60, 0)
# (carrier, origin, offsets). Taicang is only in EUKOR's port list.
QUERIES = (
    ("eukor", "KRMAS", KOREA_OFFSETS_DAYS),
    ("walwil", "KRMAS", KOREA_OFFSETS_DAYS),
    ("eukor", "CNSHG", CHINA_OFFSETS_DAYS),
    ("walwil", "CNSHG", CHINA_OFFSETS_DAYS),
    ("eukor", "CNTAC", CHINA_OFFSETS_DAYS),
)
REFRESH_EVERY = timedelta(hours=24)

SCHEMA = """
CREATE TABLE IF NOT EXISTS sailings (
    carrier TEXT NOT NULL,
    voyage TEXT NOT NULL,
    vessel TEXT NOT NULL,
    imo INTEGER,
    departed TEXT NOT NULL,
    arrives TEXT NOT NULL,
    route_type TEXT NOT NULL,
    final_vessel TEXT NOT NULL,
    final_imo INTEGER,
    fetched_at TEXT NOT NULL,
    origin TEXT NOT NULL DEFAULT 'KRMAS',
    PRIMARY KEY (vessel, departed, final_vessel)
);
CREATE TABLE IF NOT EXISTS schedule_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


@dataclass(frozen=True)
class Sailing:
    carrier: str  # "eukor" or "walwil"
    voyage: str  # voyage reference of the first leg, e.g. "K6099-ATN"
    vessel: str  # the ship that leaves the loading port
    imo: int | None
    departed: datetime  # from the loading port
    arrives: datetime  # in Zeebrugge
    route_type: str  # "Direct", "Transhipment" or "Consecutive"
    final_vessel: str  # the ship that arrives in Zeebrugge (same as vessel when direct)
    final_imo: int | None
    origin: str = "KRMAS"  # UN/LOCODE of the loading port

    @property
    def direct(self) -> bool:
        return self.vessel == self.final_vessel

    @property
    def port(self) -> str:
        return PORT_NAMES.get(self.origin, self.origin)

    def schedule_url(self) -> str:
        day = self.departed.date().isoformat()
        return (
            f"{PAGE_URL[self.carrier]}?from={self.origin}&to={DESTINATION}"
            f"&date={day}&dateType=departure"
        )


def _imo(value: object) -> int | None:
    try:
        number = int(str(value))
    except ValueError:
        return None
    return number if 1000000 <= number <= 9999999 else None


def _when(value: str) -> datetime:
    return datetime.fromisoformat(value).replace(tzinfo=UTC)


def parse_search(carrier: str, data: dict, origin: str = "KRMAS") -> list[Sailing]:
    """Sailings from `origin` in one search response; malformed rows are skipped."""
    sailings: list[Sailing] = []
    for row in data.get("schedules") or []:
        try:
            legs = row["legs"]
            first, last = legs[0], legs[-1]
            if row["departurePort"]["unLoCode"] != origin:
                continue
            sailings.append(
                Sailing(
                    carrier=carrier,
                    voyage=str(first.get("voyageReference") or ""),
                    vessel=first["vessel"]["name"].strip().upper(),
                    imo=_imo(first["vessel"].get("imoNumber")),
                    departed=_when(row["departureDate"]),
                    arrives=_when(row["arrivalDate"]),
                    route_type=str(row.get("routeType") or ""),
                    final_vessel=last["vessel"]["name"].strip().upper(),
                    final_imo=_imo(last["vessel"].get("imoNumber")),
                    origin=origin,
                )
            )
        except KeyError, IndexError, TypeError, ValueError:
            log.warning("Skipped a schedule row with an unexpected shape")
    return sailings


class ScheduleStore:
    def __init__(self, path: Path | str) -> None:
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        columns = {r["name"] for r in self.db.execute("PRAGMA table_info(sailings)")}
        if "origin" not in columns:  # stored before #37: every sailing then left Masan
            with self.db:
                self.db.execute(
                    "ALTER TABLE sailings ADD COLUMN origin TEXT NOT NULL DEFAULT 'KRMAS'"
                )

    def save(self, sailings: list[Sailing], now: datetime) -> None:
        with self.db:
            for s in sailings:
                self.db.execute(
                    """
                    INSERT INTO sailings (carrier, voyage, vessel, imo, departed, arrives,
                        route_type, final_vessel, final_imo, fetched_at, origin)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT (vessel, departed, final_vessel) DO UPDATE SET
                        arrives = CASE WHEN carrier = excluded.carrier
                                       THEN excluded.arrives ELSE arrives END,
                        voyage = CASE WHEN carrier = excluded.carrier
                                      THEN excluded.voyage ELSE voyage END,
                        fetched_at = excluded.fetched_at
                    """,
                    (
                        s.carrier,
                        s.voyage,
                        s.vessel,
                        s.imo,
                        s.departed.isoformat(),
                        s.arrives.isoformat(),
                        s.route_type,
                        s.final_vessel,
                        s.final_imo,
                        now.isoformat(),
                        s.origin,
                    ),
                )
            self.db.execute(
                "INSERT OR REPLACE INTO schedule_meta VALUES ('fetched_at', ?)", (now.isoformat(),)
            )

    def last_fetch(self) -> datetime | None:
        row = self.db.execute("SELECT value FROM schedule_meta WHERE key = 'fetched_at'").fetchone()
        return datetime.fromisoformat(row[0]) if row else None

    def _sailing(self, r: sqlite3.Row) -> Sailing:
        return Sailing(
            r["carrier"],
            r["voyage"],
            r["vessel"],
            r["imo"],
            datetime.fromisoformat(r["departed"]),
            datetime.fromisoformat(r["arrives"]),
            r["route_type"],
            r["final_vessel"],
            r["final_imo"],
            r["origin"],
        )

    def between(
        self, start: datetime, end: datetime, origins: tuple[str, ...] = KOREA_ORIGINS
    ) -> list[Sailing]:
        """Sailings that left one of `origins` between `start` and `end`. Korea and China
        never mix: the same ship can call at both on one voyage."""
        marks = ", ".join("?" * len(origins))
        rows = self.db.execute(
            f"SELECT * FROM sailings WHERE departed BETWEEN ? AND ? AND origin IN ({marks}) "
            "ORDER BY departed",
            (start.isoformat(), end.isoformat(), *origins),
        ).fetchall()
        return [self._sailing(r) for r in rows]

    def vessel_sailings(self, vessel: str) -> list[Sailing]:
        rows = self.db.execute(
            "SELECT * FROM sailings WHERE vessel = ? ORDER BY departed", (vessel,)
        ).fetchall()
        return [self._sailing(r) for r in rows]

    def vessel_names(self) -> set[str]:
        rows = self.db.execute(
            "SELECT vessel FROM sailings UNION SELECT final_vessel FROM sailings"
        )
        return {name for (name,) in rows}


# --- matching --------------------------------------------------------------------------

WINDOW_BEFORE = timedelta(days=3)  # the app status can change a little after the ship sails
WINDOW_AFTER = timedelta(days=5)  # ... or several days before


@dataclass(frozen=True)
class ScheduledShip:
    sailing: Sailing
    confidence: str  # "high", "medium" or "low"
    gap_days: float  # departure minus loading date
    loaded_on: date | None = None


def match_sailings(
    store: ScheduleStore,
    loaded_on: date,
    estimated: bool = False,
    origins: tuple[str, ...] = KOREA_ORIGINS,
) -> list[ScheduledShip]:
    """Sailings from `origins` around the loading date, closest departure first.

    One fitting sailing gives high confidence, several give medium; an estimated loading
    date (not entered by the user) gives low. Sailings from China are always low: the
    loading port of China-built cars is not confirmed (#37).
    """
    loaded = datetime.combine(loaded_on, datetime.min.time(), tzinfo=UTC) + timedelta(hours=12)
    slack = timedelta(days=10) if estimated else timedelta(0)
    found = store.between(loaded - WINDOW_BEFORE - slack, loaded + WINDOW_AFTER + slack, origins)
    # Closest departure first. Neither side is preferred: the app status can change a
    # little before or after the ship actually sails. Direct sailings win a tie.
    ranked = sorted(found, key=lambda s: (abs((s.departed - loaded).total_seconds()), not s.direct))
    if estimated or any(o in CHINA_ORIGINS for o in origins):
        level = "low"
    else:
        level = "high" if len({s.vessel for s in ranked}) == 1 else "medium"
    return [
        ScheduledShip(s, level, round((s.departed - loaded).total_seconds() / 86400, 1), loaded_on)
        for s in ranked
    ]


# --- fetching --------------------------------------------------------------------------

Fetch = Callable[[str, str, date], dict]


def http_fetch(tenant: str, origin: str, around: date) -> dict:
    response = httpx.get(
        SEARCH_URL.format(tenant=tenant),
        params={
            "origin": origin,
            "destination": DESTINATION,
            "date": around.isoformat(),
            "dateType": "departure",
        },
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        timeout=30,
    )
    response.raise_for_status()
    return response.json()


def refresh(store: ScheduleStore, now: datetime, fetch: Fetch = http_fetch) -> int:
    """Fetch the sailings around today from both carriers and every loading port; returns
    how many were stored. A failing query is logged and skipped; the stored copy stays."""
    sailings: list[Sailing] = []
    for tenant, origin, offsets in QUERIES:
        for offset in offsets:
            try:
                data = fetch(tenant, origin, now.date() + timedelta(days=offset))
            except Exception as exc:  # network, HTTP or JSON errors
                log.warning(
                    "Schedule fetch failed for %s %s (%s)", tenant, origin, type(exc).__name__
                )
                continue
            sailings += parse_search(tenant, data, origin)
    if sailings:
        store.save(sailings, now)
    log.info("Schedule refreshed: %d sailings to Zeebrugge", len(sailings))
    return len(sailings)


def data_path() -> Path:
    base = Path(os.environ.get("DATA_DIR", Path(__file__).resolve().parents[1] / "data"))
    return base / "schedule.sqlite3"


async def refresh_daily(store: ScheduleStore, fetch: Fetch = http_fetch) -> None:
    while True:
        last = store.last_fetch()
        now = datetime.now(UTC)
        if last is None or now - last >= REFRESH_EVERY:
            await asyncio.to_thread(refresh, store, now, fetch)
            wait = REFRESH_EVERY
        else:
            wait = REFRESH_EVERY - (now - last)
        await asyncio.sleep(max(wait.total_seconds(), 60))


def start_schedule_refresh() -> asyncio.Task | None:
    """Daily background refresh; `SCHEDULE_FETCH=off` turns it off (tests, test copies)."""
    if os.environ.get("SCHEDULE_FETCH", "on").strip().lower() == "off":
        log.info("SCHEDULE_FETCH=off: not fetching carrier schedules")
        return None
    return asyncio.create_task(refresh_daily(ScheduleStore(data_path())), name="schedule")


@cache
def _schedule_at(path: str) -> ScheduleStore:
    return ScheduleStore(path)


def open_schedule() -> ScheduleStore | None:
    """The stored sailings, or None before the first fetch."""
    path = data_path()
    return _schedule_at(str(path)) if path.exists() else None
