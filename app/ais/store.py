"""SQLite storage for ship positions and voyage data (no user data is ever stored here)."""

import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from app.ais.messages import PositionUpdate, VoyageUpdate

SCHEMA = """
CREATE TABLE IF NOT EXISTS voyages (
    mmsi INTEGER PRIMARY KEY,
    name TEXT,
    imo INTEGER,
    destination TEXT,
    eta TEXT,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS positions (
    mmsi INTEGER NOT NULL,
    time TEXT NOT NULL,
    lat REAL NOT NULL,
    lon REAL NOT NULL,
    sog REAL,
    cog REAL,
    heading INTEGER,
    nav_status INTEGER,
    PRIMARY KEY (mmsi, time)
);
CREATE INDEX IF NOT EXISTS positions_time ON positions (time);
CREATE TABLE IF NOT EXISTS followed (
    mmsi INTEGER PRIMARY KEY,
    name TEXT,
    area TEXT NOT NULL,
    first_seen TEXT NOT NULL,
    last_seen TEXT NOT NULL
);
"""


@dataclass(frozen=True)
class FollowedShip:
    mmsi: int
    name: str | None
    area: str
    first_seen: datetime
    last_seen: datetime


@dataclass(frozen=True)
class ShipState:
    mmsi: int
    name: str | None
    imo: int | None
    destination: str | None
    eta: datetime | None
    position: PositionUpdate | None


def _iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat(timespec="seconds")


def _dt(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


class AisStore:
    """Positions are thinned to one per ship per `min_interval` and kept for `retention`."""

    def __init__(
        self,
        path: Path | str,
        min_interval: timedelta = timedelta(minutes=10),
        retention: timedelta = timedelta(days=180),
    ) -> None:
        self.min_interval = min_interval
        self.retention = retention
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def close(self) -> None:
        self.db.close()

    def add(self, update: PositionUpdate | VoyageUpdate) -> bool:
        """Store an update; returns False when a position was skipped by thinning."""
        if isinstance(update, VoyageUpdate):
            self._add_voyage(update)
            return True
        return self._add_position(update)

    def _add_voyage(self, v: VoyageUpdate) -> None:
        with self.db:
            self.db.execute(
                """
                INSERT INTO voyages (mmsi, name, imo, destination, eta, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT (mmsi) DO UPDATE SET
                    name = COALESCE(excluded.name, name),
                    imo = COALESCE(excluded.imo, imo),
                    destination = excluded.destination,
                    eta = excluded.eta,
                    updated_at = excluded.updated_at
                """,
                (v.mmsi, v.name, v.imo, v.destination, v.eta and _iso(v.eta), _iso(v.time)),
            )

    def _add_position(self, p: PositionUpdate) -> bool:
        last = self.db.execute(
            "SELECT MAX(time) FROM positions WHERE mmsi = ?", (p.mmsi,)
        ).fetchone()[0]
        if last and p.time - datetime.fromisoformat(last) < self.min_interval:
            return False
        with self.db:
            self.db.execute(
                "INSERT OR IGNORE INTO positions VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (p.mmsi, _iso(p.time), p.lat, p.lon, p.sog, p.cog, p.heading, p.nav_status),
            )
        return True

    def follow(self, mmsi: int, name: str | None, area: str, seen: datetime) -> bool:
        """Remember a car carrier seen in a watched area; returns True if it is new."""
        with self.db:
            new = (
                self.db.execute("SELECT 1 FROM followed WHERE mmsi = ?", (mmsi,)).fetchone() is None
            )
            self.db.execute(
                """
                INSERT INTO followed (mmsi, name, area, first_seen, last_seen)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT (mmsi) DO UPDATE SET
                    name = COALESCE(excluded.name, name),
                    area = excluded.area,
                    last_seen = MAX(last_seen, excluded.last_seen)
                """,
                (mmsi, name, area, _iso(seen), _iso(seen)),
            )
        return new

    def seen(self, mmsi: int, when: datetime) -> None:
        """Update when a followed ship was last heard from (any message)."""
        with self.db:
            self.db.execute(
                "UPDATE followed SET last_seen = MAX(last_seen, ?) WHERE mmsi = ?",
                (_iso(when), mmsi),
            )

    def followed(self, limit: int | None = None) -> list[FollowedShip]:
        """Followed ships, most recently seen first."""
        rows = self.db.execute(
            "SELECT * FROM followed ORDER BY last_seen DESC LIMIT ?", (limit or -1,)
        ).fetchall()
        return [
            FollowedShip(
                r["mmsi"],
                r["name"],
                r["area"],
                datetime.fromisoformat(r["first_seen"]),
                datetime.fromisoformat(r["last_seen"]),
            )
            for r in rows
        ]

    def forget_stale(
        self, older_than: timedelta, keep: set[int], now: datetime | None = None
    ) -> int:
        """Drop followed ships not seen for `older_than`, with all their data (not `keep`)."""
        cutoff = _iso((now or datetime.now(UTC)) - older_than)
        stale = [
            mmsi
            for (mmsi,) in self.db.execute(
                "SELECT mmsi FROM followed WHERE last_seen < ?", (cutoff,)
            ).fetchall()
            if mmsi not in keep
        ]
        with self.db:
            for mmsi in stale:
                for table in ("followed", "voyages", "positions"):
                    self.db.execute(f"DELETE FROM {table} WHERE mmsi = ?", (mmsi,))
        return len(stale)

    def prune(self, now: datetime | None = None) -> int:
        """Delete positions older than the retention period; returns how many."""
        cutoff = _iso((now or datetime.now(UTC)) - self.retention)
        with self.db:
            return self.db.execute("DELETE FROM positions WHERE time < ?", (cutoff,)).rowcount

    def _position(self, row: sqlite3.Row) -> PositionUpdate:
        return PositionUpdate(
            mmsi=row["mmsi"],
            time=datetime.fromisoformat(row["time"]),
            lat=row["lat"],
            lon=row["lon"],
            sog=row["sog"],
            cog=row["cog"],
            heading=row["heading"],
            nav_status=row["nav_status"],
        )

    def history(self, mmsi: int, since: datetime | None = None) -> list[PositionUpdate]:
        rows = self.db.execute(
            "SELECT * FROM positions WHERE mmsi = ? AND time >= ? ORDER BY time",
            (mmsi, _iso(since) if since else ""),
        ).fetchall()
        return [self._position(row) for row in rows]

    def ship(self, mmsi: int) -> ShipState | None:
        voyage = self.db.execute("SELECT * FROM voyages WHERE mmsi = ?", (mmsi,)).fetchone()
        last = self.db.execute(
            "SELECT * FROM positions WHERE mmsi = ? ORDER BY time DESC LIMIT 1", (mmsi,)
        ).fetchone()
        if voyage is None and last is None:
            return None
        return ShipState(
            mmsi=mmsi,
            name=voyage["name"] if voyage else None,
            imo=voyage["imo"] if voyage else None,
            destination=voyage["destination"] if voyage else None,
            eta=_dt(voyage["eta"]) if voyage else None,
            position=self._position(last) if last else None,
        )

    def mmsi_for(self, imo: int | None, name: str | None = None) -> int | None:
        """A ship's MMSI from the IMO (or, failing that, the name) in its static data."""
        if imo:
            row = self.db.execute("SELECT mmsi FROM voyages WHERE imo = ?", (imo,)).fetchone()
            if row:
                return row[0]
        if name:
            row = self.db.execute(
                "SELECT mmsi FROM voyages WHERE UPPER(name) = ? ORDER BY updated_at DESC LIMIT 1",
                (" ".join(name.upper().split()),),
            ).fetchone()
            if row:
                return row[0]
        return None

    def ships(self) -> list[ShipState]:
        rows = self.db.execute(
            "SELECT mmsi FROM voyages UNION SELECT DISTINCT mmsi FROM positions ORDER BY mmsi"
        ).fetchall()
        return [state for (mmsi,) in rows if (state := self.ship(mmsi))]
