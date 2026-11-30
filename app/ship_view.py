"""Where is the car now: the estimated position on the sea route, the likely ship and
its live position, and the map data for the result page."""

import os
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from functools import cache
from pathlib import Path

from app.ais.collector import data_dir
from app.ais.matching import CHECKPOINTS, Confidence, ShipMatch, match_ships
from app.ais.store import AisStore
from app.estimate.engine import Config, Estimate, Leg, load_config
from app.estimate.route import Route, load_route

LIVE_MAX_AGE = timedelta(days=3)  # older positions are shown but not used for the ETA
DEFAULT_SPEED_KN = 16.0  # car carriers' typical service speed
MIN_SPEED_KN = 8.0  # slower means waiting or manoeuvring: use the typical speed instead


@dataclass(frozen=True)
class LiveShip:
    mmsi: int
    imo: int | None
    name: str
    confidence: str
    reason: str
    lat: float | None
    lon: float | None
    seen: datetime | None
    speed_kn: float | None
    destination: str | None
    vesselfinder_url: str
    others: int  # other possible ships


@dataclass(frozen=True)
class ShipView:
    route: Route
    fraction: float  # how far along the sea route the car is estimated to be
    estimated_position: tuple[float, float]
    stage: str  # "before", "at_sea" or "after"
    ship: LiveShip | None
    sea_arrival: date | None  # from the ship's live position, when usable
    alternatives: tuple[LiveShip, ...] = ()  # other ships that left Korea at about that time
    # When no ship is found yet: the next watched point the car's ship should pass, and when.
    next_checkpoint: tuple[str, date] | None = None

    def map_data(self) -> dict:
        done, todo = self.route.split_at(self.fraction)
        data: dict = {
            "routeDone": done,
            "routeTodo": todo,
            "start": self.route.points[0],
            "end": self.route.points[-1],
            "estimated": self.estimated_position,
            "stage": self.stage,
            "ship": None,
        }
        if self.ship and self.ship.lat is not None:
            data["ship"] = _marker(self.ship)
        data["others"] = [_marker(s) for s in self.alternatives if s.lat is not None]
        return data


def _marker(ship: LiveShip) -> dict:
    return {"name": ship.name, "lat": ship.lat, "lon": ship.lon, "url": ship.vesselfinder_url}


def vesselfinder_url(mmsi: int, imo: int | None) -> str:
    if imo:
        return f"https://www.vesselfinder.com/vessels/details/{imo}"
    return f"https://www.vesselfinder.com/?mmsi={mmsi}"


@cache
def _store_at(path: str) -> AisStore:
    return AisStore(path)


def open_store() -> AisStore | None:
    """The AIS database the collector writes, or None when there is none yet."""
    path = Path(os.environ.get("AIS_DB", data_dir() / "ais.sqlite3"))
    return _store_at(str(path)) if path.exists() else None


def _sea_leg(estimate: Estimate):
    return next((leg for leg in estimate.legs if leg.leg is Leg.SEA), None)


def _loading(estimate: Estimate) -> tuple[date, bool] | None:
    """The loading date and whether it was estimated (not entered)."""
    leg = next((leg for leg in estimate.legs if leg.leg is Leg.LOADING), None)
    if leg is None:
        return None
    return leg.start.likely, estimate.based_on != "loaded_on_ship"


def _live_ship(match: ShipMatch, store: AisStore, others: int) -> LiveShip:
    state = store.ship(match.mmsi)
    pos = state.position if state else None
    return LiveShip(
        mmsi=match.mmsi,
        imo=state.imo if state else None,
        name=match.name,
        confidence=match.confidence.value,
        reason=match.reason,
        lat=pos.lat if pos else None,
        lon=pos.lon if pos else None,
        seen=pos.time if pos else None,
        speed_kn=pos.sog if pos else None,
        destination=match.destination,
        vesselfinder_url=vesselfinder_url(match.mmsi, state.imo if state else None),
        others=others,
    )


def live_sea_arrival(ship: LiveShip, route: Route, now: datetime) -> date | None:
    """Arrival in Zeebrugge from the ship's live position and speed, if usable."""
    if ship.confidence == Confidence.LOW.value or ship.lat is None or ship.seen is None:
        return None
    if now - ship.seen > LIVE_MAX_AGE:
        return None
    speed = ship.speed_kn if ship.speed_kn and ship.speed_kn >= MIN_SPEED_KN else DEFAULT_SPEED_KN
    hours = route.remaining_nm((ship.lat, ship.lon)) / speed
    return (ship.seen + timedelta(hours=hours)).date()


def next_checkpoint(loaded_on: date, today: date, route_name: str) -> tuple[str, date] | None:
    """The next watched route point a ship that left Korea on `loaded_on` should pass."""
    for cp in CHECKPOINTS:
        if route_name in cp.routes:
            when = loaded_on + cp.sailing_time(route_name)
            if when >= today:
                return cp.name, when
    return None


def build_ship_view(
    estimate: Estimate,
    today: date,
    store: AisStore | None,
    config: Config | None = None,
    keep: ShipView | None = None,
) -> ShipView | None:
    """None when the estimate has no sea leg (the car is already past it).

    Pass `keep` to keep the ships found earlier: after the likely ship's live position has
    narrowed the sea leg, the view is rebuilt without matching again.
    """
    config = config or load_config()
    sea = _sea_leg(estimate)
    if sea is None:
        return None
    route = load_route(config.sea_route)
    start, end = sea.start.likely, sea.end.likely
    if today <= start:
        fraction, stage = 0.0, "before"
    elif today >= end:
        fraction, stage = 1.0, "after"
    else:
        fraction, stage = (today - start).days / max((end - start).days, 1), "at_sea"

    loading = _loading(estimate)
    ship = keep.ship if keep else None
    alternatives = keep.alternatives if keep else ()
    if keep is None and store and loading:
        loaded_on, estimated = loading
        matches = match_ships(store, loaded_on, estimated=estimated)
        if matches:
            ship = _live_ship(matches[0], store, len(matches) - 1)
            alternatives = tuple(_live_ship(m, store, 0) for m in matches[1:])
    upcoming = None
    if ship is None and loading:
        upcoming = next_checkpoint(loading[0], today, config.sea_route)

    now = datetime.combine(today, datetime.now(UTC).time(), tzinfo=UTC)
    return ShipView(
        route=route,
        fraction=fraction,
        estimated_position=route.point_at(fraction),
        stage=stage,
        ship=ship,
        sea_arrival=live_sea_arrival(ship, route, now) if ship else None,
        alternatives=alternatives,
        next_checkpoint=upcoming,
    )
