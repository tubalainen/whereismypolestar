"""Where is the car now: the estimated position on the sea route, the likely ship and
its live position, and the map data for the result page."""

import os
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from functools import cache
from pathlib import Path

from app.ais.arrival import zeebrugge_arrival
from app.ais.collector import data_dir
from app.ais.matching import CHECKPOINTS, Confidence, ShipMatch, checkpoint_name, match_ships
from app.ais.store import AisStore
from app.estimate.engine import Config, Estimate, Leg, load_config
from app.estimate.route import Route, load_route
from app.i18n import Msg, place
from app.schedule import (
    CARRIER_NAMES,
    CHINA_ORIGINS,
    KOREA_ORIGINS,
    ScheduledShip,
    ScheduleStore,
    match_sailings,
)

COUNTRY_NAMES = {"KR": Msg("country.KR"), "CN": Msg("country.CN")}
LIVE_MAX_AGE = timedelta(days=3)  # older positions are shown but not used for the ETA
DEFAULT_SPEED_KN = 16.0  # car carriers' typical service speed
MIN_SPEED_KN = 8.0  # slower means waiting or manoeuvring: use the typical speed instead


@dataclass(frozen=True)
class LiveShip:
    mmsi: int
    imo: int | None
    name: str
    confidence: str
    reason: Msg
    lat: float | None
    lon: float | None
    seen: datetime | None
    speed_kn: float | None
    destination: str | None
    vesselfinder_url: str
    others: int  # other possible ships
    # From the carrier schedule (#32), when the ship was found there.
    departed: date | None = None  # from the loading port
    port: str | None = None  # the loading port the schedule names, e.g. "Masan"
    arrives: date | None = None  # in Zeebrugge
    voyage: str | None = None
    carrier: str | None = None
    schedule_url: str | None = None
    via: str | None = None  # the ship that takes over after a transhipment
    # When the ship was seen lying still in Zeebrugge on this voyage (#39).
    arrived: datetime | None = None


@dataclass(frozen=True)
class ShipView:
    route: Route
    fraction: float  # how far along the sea route the car is estimated to be
    estimated_position: tuple[float, float]
    stage: str  # "before", "at_sea" or "after"
    ship: LiveShip | None
    sea_arrival: date | None  # from the ship's live position, when usable
    alternatives: tuple[LiveShip, ...] = ()  # other ships that left at about that time
    # When no ship is found yet: the next watched point the car's ship should pass, and when.
    next_checkpoint: tuple[Msg, date] | None = None
    origin: str = "KR"  # where the car was built: "KR" or "CN" (#37)
    arrival_seen: bool = False  # sea_arrival is the arrival seen in AIS (#39)
    today: date | None = None

    @property
    def has_arrived(self) -> bool:
        """The likely ship is in Zeebrugge: seen there in AIS, or its arrival date, from
        the carrier schedule or its live position, has come (#78)."""
        if self.arrival_seen:
            return True
        arrival, today = self.sea_arrival, self.today
        return bool(self.ship and arrival and today and arrival <= today)

    @property
    def origin_name(self) -> Msg:
        return COUNTRY_NAMES[self.origin]

    def arrival_of(self, ship: LiveShip) -> date | None:
        """When another possible ship arrived in Zeebrugge: seen in AIS (#59), or its
        scheduled date once that has come (#78)."""
        if ship.arrived is not None:
            return ship.arrived.date()
        if ship.arrives and self.today and ship.arrives <= self.today:
            return ship.arrives
        return None

    @property
    def still_at_sea(self) -> tuple[LiveShip, ...]:
        """The other possible ships not yet arrived in Zeebrugge (#59)."""
        return tuple(s for s in self.alternatives if self.arrival_of(s) is None)

    @property
    def arrived_too(self) -> tuple[LiveShip, ...]:
        """The other possible ships already arrived in Zeebrugge (#59)."""
        return tuple(s for s in self.alternatives if self.arrival_of(s) is not None)

    def map_data(self) -> dict:
        done, todo = self.route.split_at(self.fraction)
        data: dict = {
            "routeDone": done,
            "routeTodo": todo,
            "start": self.route.points[0],
            "startLabel": Msg("timeline.loading.title", where=self.origin_name),
            "end": self.route.points[-1],
            "estimated": self.estimated_position,
            "stage": self.stage,
            "ship": None,
        }
        # A ship that has arrived in Zeebrugge is no longer worth following (#59).
        if self.ship and self.ship.lat is not None and not self.has_arrived:
            data["ship"] = _marker(self.ship)
        data["others"] = [_marker(s) for s in self.still_at_sea if s.lat is not None]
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


def _arrived(store: AisStore | None, mmsi: int | None, after: datetime | None) -> datetime | None:
    """When the ship arrived in Zeebrugge on the voyage that left after `after`."""
    if store is None or not mmsi or after is None:
        return None
    return zeebrugge_arrival(store.history(mmsi, since=after), after)


def _noon(day: date) -> datetime:
    return datetime.combine(day, time(12), tzinfo=UTC)


def _live_ship(
    match: ShipMatch, store: AisStore, others: int, loaded_on: date | None = None
) -> LiveShip:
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
        arrived=_arrived(store, match.mmsi, _noon(loaded_on) if loaded_on else None),
    )


def _scheduled_ship(match: ScheduledShip, store: AisStore | None, others: int) -> LiveShip:
    sailing = match.sailing
    mmsi = store.mmsi_for(sailing.imo, sailing.vessel) if store else None
    state = store.ship(mmsi) if store and mmsi else None
    pos = state.position if state else None
    # Calendar days between the loading date and the departure (#32).
    if match.loaded_on:
        days = (sailing.departed.date() - match.loaded_on).days
    else:
        days = round(match.gap_days)
    if days == 0:
        timing = Msg("reason.on_loading_date")
    elif days > 0:
        timing = Msg("reason.after_loading_date", count=days)
    else:
        timing = Msg("reason.before_loading_date", count=-days)
    reason = Msg(
        "reason.schedule",
        carrier=CARRIER_NAMES[sailing.carrier],
        vessel=sailing.vessel,
        port=sailing.port,
        departed=sailing.departed,
        timing=timing,
        arrives=sailing.arrives,
    )
    if not sailing.direct:
        reason = Msg("reason.changing_ship", text=reason, vessel=sailing.final_vessel)
    return LiveShip(
        mmsi=mmsi or 0,
        imo=sailing.imo,
        name=sailing.vessel,
        confidence=match.confidence,
        reason=reason,
        lat=pos.lat if pos else None,
        lon=pos.lon if pos else None,
        seen=pos.time if pos else None,
        speed_kn=pos.sog if pos else None,
        destination=place("Zeebrugge"),
        vesselfinder_url=vesselfinder_url(mmsi or 0, sailing.imo),
        others=others,
        departed=sailing.departed.date(),
        port=sailing.port,
        arrives=sailing.arrives.date(),
        voyage=sailing.voyage or None,
        carrier=CARRIER_NAMES[sailing.carrier],
        schedule_url=sailing.schedule_url(),
        via=None if sailing.direct else sailing.final_vessel,
        arrived=_arrived(store, mmsi, sailing.departed),
    )


def live_sea_arrival(ship: LiveShip, route: Route, now: datetime) -> date | None:
    """Arrival in Zeebrugge: the arrival seen in AIS when the ship has been there (#39);
    else the carrier's scheduled date when the ship came from the schedule; otherwise from
    the ship's live position and speed, if usable."""
    if ship.arrived and ship.confidence != Confidence.LOW.value:
        return ship.arrived.date()
    if ship.arrives and ship.confidence != Confidence.LOW.value:
        return ship.arrives
    if ship.confidence == Confidence.LOW.value or ship.lat is None or ship.seen is None:
        return None
    if now - ship.seen > LIVE_MAX_AGE:
        return None
    speed = ship.speed_kn if ship.speed_kn and ship.speed_kn >= MIN_SPEED_KN else DEFAULT_SPEED_KN
    hours = route.remaining_nm((ship.lat, ship.lon)) / speed
    return (ship.seen + timedelta(hours=hours)).date()


def next_checkpoint(loaded_on: date, today: date, route_name: str) -> tuple[Msg, date] | None:
    """The next watched route point a ship that left Korea on `loaded_on` should pass."""
    for cp in CHECKPOINTS:
        if route_name in cp.routes:
            when = loaded_on + cp.sailing_time(route_name)
            if when >= today:
                return checkpoint_name(cp.name), when
    return None


def build_ship_view(
    estimate: Estimate,
    today: date,
    store: AisStore | None,
    config: Config | None = None,
    keep: ShipView | None = None,
    schedule: ScheduleStore | None = None,
    origin: str = "KR",
) -> ShipView | None:
    """None when the estimate has no sea leg (the car is already past it).

    Pass `keep` to keep the ships found earlier: after the likely ship's live position has
    narrowed the sea leg, the view is rebuilt without matching again.

    `origin` "CN" is a car built in Hangzhou Bay, China (#37): its ships come only from
    the Shanghai and Taicang schedules, always at low confidence, so they never change the
    dates. There is no AIS coverage in Chinese ports, and the route points are timed from
    Korea, so AIS matching is not used for these cars.
    """
    config = config or load_config()
    sea = _sea_leg(estimate)
    if sea is None:
        return None
    china = origin == "CN"
    route = load_route(f"{config.sea_route}_china" if china else config.sea_route)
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
    if keep is None and loading:
        loaded_on, estimated = loading
        # The carrier schedule says exactly which ships left Masan when (#32).
        origins = CHINA_ORIGINS if china else KOREA_ORIGINS
        scheduled = match_sailings(schedule, loaded_on, estimated, origins) if schedule else []
        if scheduled:
            ship = _scheduled_ship(scheduled[0], store, len(scheduled) - 1)
            alternatives = tuple(_scheduled_ship(m, store, 0) for m in scheduled[1:])
        elif store and not china:
            matches = match_ships(store, loaded_on, estimated=estimated)
            if matches:
                ship = _live_ship(matches[0], store, len(matches) - 1, loaded_on)
                alternatives = tuple(_live_ship(m, store, 0, loaded_on) for m in matches[1:])
    upcoming = None
    if ship is None and loading and not china:
        upcoming = next_checkpoint(loading[0], today, config.sea_route)

    now = datetime.combine(today, datetime.now(UTC).time(), tzinfo=UTC)
    sea_arrival = live_sea_arrival(ship, route, now) if ship else None
    return ShipView(
        route=route,
        fraction=fraction,
        estimated_position=route.point_at(fraction),
        stage=stage,
        ship=ship,
        sea_arrival=sea_arrival,
        alternatives=alternatives,
        next_checkpoint=upcoming,
        origin=origin,
        arrival_seen=bool(sea_arrival and ship.arrived and sea_arrival == ship.arrived.date()),
        today=today,
    )
