"""Find the car carrier(s) most likely carrying the user's car.

A ship is a candidate when its stored AIS history shows a call at a Korean loading port
around the date the car was loaded. It ranks higher when it then heads for Europe (by its
reported destination or by sailing west).
"""

import math
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta
from enum import StrEnum

from app.ais.collector import candidates
from app.ais.messages import PositionUpdate
from app.ais.store import AisStore, ShipState
from app.estimate.route import load_route
from app.i18n import Msg, place


@dataclass(frozen=True)
class Port:
    name: str
    lat: float
    lon: float
    radius_km: float = 15.0


# Korean ports where car carriers load (docs/shipping-research.md section 2).
LOADING_PORTS = [
    Port("Masan", 35.17, 128.57),
    Port("Busan", 35.08, 128.85),
    Port("Pyeongtaek", 36.97, 126.83),
    Port("Ulsan", 35.50, 129.38),
]

# Reported destinations that mean a European port (AIS destinations are free text,
# often UN/LOCODEs like BEZEE).
EUROPE_DESTINATIONS = {
    "ZEEBRUGGE": "Zeebrugge",
    "BEZEE": "Zeebrugge",
    "BE ZEE": "Zeebrugge",
    "GOTHENBURG": "Gothenburg",
    "GOTEBORG": "Gothenburg",
    "SEGOT": "Gothenburg",
    "SE GOT": "Gothenburg",
    "BREMERHAVEN": "Bremerhaven",
    "DEBRV": "Bremerhaven",
    "DE BRV": "Bremerhaven",
    "ANTWERP": "Antwerp",
    "BEANR": "Antwerp",
    "SOUTHAMPTON": "Southampton",
    "GBSOU": "Southampton",
    "DRAMMEN": "Drammen",
    "NODRM": "Drammen",
}

# West of this longitude after leaving Korea means sailing towards the Indian Ocean
# (Europe), not across the Pacific (Americas).
WESTBOUND_LON = 100.0
VISIT_GAP = timedelta(days=2)  # positions further apart are separate port calls
WINDOW_BEFORE = timedelta(days=4)  # the app status can change a few days after departure
WINDOW_AFTER = timedelta(days=7)  # ... or before the car is actually on board
ESTIMATED_SLACK = timedelta(days=10)  # extra window when the loading date is estimated


class Confidence(StrEnum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


CONFIDENCE_ORDER = {Confidence.HIGH: 0, Confidence.MEDIUM: 1, Confidence.LOW: 2}


@dataclass(frozen=True)
class PortCall:
    port: str
    arrived: datetime
    departed: datetime


@dataclass(frozen=True)
class ShipMatch:
    mmsi: int
    name: str
    port_call: PortCall | None  # the Korean port call, when one was seen
    destination: str | None  # European port name if recognised, else the raw text
    eta: datetime | None
    heading_to_europe: bool | None  # None = not known yet
    confidence: Confidence
    reason: Msg
    # How far the evidence is from what the dates predict; ranks equal confidences.
    gap: timedelta = timedelta(0)


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(a))


def port_at(p: PositionUpdate) -> Port | None:
    for port in LOADING_PORTS:
        if distance_km(p.lat, p.lon, port.lat, port.lon) <= port.radius_km:
            return port
    return None


def port_calls(history: list[PositionUpdate]) -> list[PortCall]:
    """Group in-port positions (sorted by time) into calls per port."""
    calls: list[PortCall] = []
    current: tuple[str, datetime, datetime] | None = None
    for p in history:
        port = port_at(p)
        if port is None:
            continue
        if current and current[0] == port.name and p.time - current[2] <= VISIT_GAP:
            current = (current[0], current[1], p.time)
            continue
        if current:
            calls.append(PortCall(*current))
        current = (port.name, p.time, p.time)
    if current:
        calls.append(PortCall(*current))
    return calls


def europe_destination(raw: str | None) -> Msg | None:
    if not raw:
        return None
    text = raw.upper()
    for key, name in EUROPE_DESTINATIONS.items():
        if key in text:
            return place(name)
    return None


def _heading_to_europe(
    ship: ShipState | None, history: list[PositionUpdate], call: PortCall
) -> bool | None:
    # The reported destination is the current voyage's, so it only counts when no newer
    # Korean port call has happened since (checked by the caller via `latest_call`).
    if ship and europe_destination(ship.destination):
        return True
    later = [p for p in history if p.time > call.departed and port_at(p) is None]
    if any(p.lon < WESTBOUND_LON and p.lat < 30 for p in later):
        return True
    if any(p.lon > 140 or p.lon < -100 for p in later):  # across the Pacific
        return False
    return None


def checkpoint_name(name: str) -> Msg:
    """A watched route point's name in the visitor's language, e.g. "Cape Town"."""
    return Msg(f"checkpoint.{name}")


def _reason(name: str, call: PortCall, destination: str | None, heading: bool | None) -> Msg:
    if call.arrived.date() == call.departed.date():
        when = Msg("reason.day", day=call.departed)
    else:
        when = Msg("reason.days", start=call.arrived, end=call.departed)
    was_in = Msg("reason.was_in", name=name, port=call.port, when=when)
    if destination:
        return Msg("reason.destination", text=was_in, destination=destination)
    if heading:
        return Msg("reason.sailed_west", text=was_in)
    if heading is False:
        return Msg("reason.sailed_east", text=was_in)
    return Msg("reason.destination_unknown", text=was_in)


@dataclass(frozen=True)
class Checkpoint:
    """A watched point on the Korea -> Europe route with AIS coverage (#27)."""

    name: str
    lat: float
    lon: float
    half_lat: float
    half_lon: float
    routes: tuple[str, ...]  # sea routes (routes.toml) that pass here
    courses: tuple[tuple[float, float], ...]  # course ranges of a ship heading for Europe

    def contains(self, lat: float, lon: float) -> bool:
        return abs(lat - self.lat) <= self.half_lat and abs(lon - self.lon) <= self.half_lon

    def heading_for_europe(self, cog: float | None) -> bool:
        return cog is None or any(lo <= cog <= hi for lo, hi in self.courses)

    def sailing_time(self, route_name: str) -> timedelta:
        """Typical time from the Korean loading port to this point along the route."""
        route = load_route(route_name)
        nm = route.length_nm - route.remaining_nm((self.lat, self.lon))
        return timedelta(hours=nm / TYPICAL_SPEED_KN)


# Same boxes as in watch.toml. Courses: westbound through the Singapore Strait, northbound
# or westbound round the Cape, westbound through Gibraltar.
CHECKPOINTS = (
    Checkpoint("Singapore Strait", 1.20, 103.90, 0.35, 0.60, ("cape", "suez"), ((180, 330),)),
    Checkpoint("Cape Town", -34.20, 18.20, 1.00, 1.20, ("cape",), ((250, 360), (0, 40))),
    Checkpoint("Gibraltar", 36.00, -5.60, 0.30, 0.60, ("suez",), ((240, 300),)),
)
TYPICAL_SPEED_KN = 16.0  # car carriers' service speed
SPEED_SPREAD = 0.15  # 14-18.5 kn: the worked-back departure is this uncertain (share of time)
DEPARTURE_CLOSE = timedelta(days=3)  # this close to the loading date (plus uncertainty): medium
PASSAGE_GAP = timedelta(days=3)  # sightings further apart are separate passages


@dataclass(frozen=True)
class Departure:
    checkpoint: str
    seen: datetime
    departed: datetime  # when the ship left Korea, worked back from `seen`
    uncertainty: timedelta


def departures(history: list[PositionUpdate]) -> list[Departure]:
    """When the ship left Korea, worked back from each passage of a watched route point
    while heading for Europe. `history` is sorted by time."""
    found: list[Departure] = []
    for cp in CHECKPOINTS:
        last: datetime | None = None
        for p in history:
            if not cp.contains(p.lat, p.lon) or not cp.heading_for_europe(p.cog):
                continue
            if last is None or p.time - last > PASSAGE_GAP:  # first sighting of a passage
                sailing = cp.sailing_time(cp.routes[0])
                found.append(Departure(cp.name, p.time, p.time - sailing, sailing * SPEED_SPREAD))
            last = p.time
    return found


def _departure_reason(name: str, dep: Departure, destination: str | None, raw: str | None) -> Msg:
    days = max(1, round(dep.uncertainty.total_seconds() / 86400))
    text = Msg(
        "reason.passed",
        name=name,
        checkpoint=checkpoint_name(dep.checkpoint),
        seen=dep.seen,
        departed=dep.departed,
        count=days,
    )
    if destination or raw:
        return Msg("reason.destination", text=text, destination=destination or raw)
    return Msg("reason.destination_not_reported", text=text)


def match_by_departure(
    store: AisStore,
    loaded_on: date,
    estimated: bool = False,
    skip: set[int] = frozenset(),
) -> list[ShipMatch]:
    """Car carriers that left Korea around `loaded_on`, worked back from where they were
    later seen on the route (#27). Needed because there is no AIS coverage in Korea.

    Medium confidence needs a European destination and a departure close to the loading
    date; anything else is low.
    """
    loaded = datetime.combine(loaded_on, time(12), tzinfo=UTC)
    slack = ESTIMATED_SLACK if estimated else timedelta(0)
    names = {c.mmsi: c.name for c in candidates()}
    matches: list[ShipMatch] = []
    for ship in store.ships():
        if ship.mmsi in skip:
            continue
        history = store.history(ship.mmsi, since=loaded - WINDOW_BEFORE - slack)
        fitting = [
            d
            for d in departures(history)
            if loaded - WINDOW_BEFORE - slack - d.uncertainty
            <= d.departed
            <= loaded + WINDOW_AFTER + slack + d.uncertainty
        ]
        if not fitting:
            continue
        dep = min(fitting, key=lambda d: abs(d.departed - loaded))
        name = ship.name or names.get(ship.mmsi) or str(ship.mmsi)
        destination = europe_destination(ship.destination)
        gap = abs(dep.departed - loaded)
        close = gap <= DEPARTURE_CLOSE + dep.uncertainty
        confidence = (
            Confidence.MEDIUM if destination and close and not estimated else Confidence.LOW
        )
        matches.append(
            ShipMatch(
                mmsi=ship.mmsi,
                name=name,
                port_call=None,
                destination=destination or ship.destination,
                eta=ship.eta if destination else None,
                heading_to_europe=True if destination else None,
                confidence=confidence,
                reason=_departure_reason(name, dep, destination, ship.destination),
                gap=gap,
            )
        )
    return matches


def match_ships(
    store: AisStore,
    loaded_on: date | None,
    estimated: bool = False,
) -> list[ShipMatch]:
    """Ships that left Korea around `loaded_on`, best first.

    Ships seen calling at a Korean loading port around that date, and ships whose
    departure from Korea is worked back from where they were later seen on the route.
    `estimated` means the loading date was not entered but estimated from an earlier
    milestone: the window is wider and confidence is at most low.
    """
    if loaded_on is None:
        return []
    loaded = datetime.combine(loaded_on, time(12), tzinfo=UTC)
    slack = ESTIMATED_SLACK if estimated else timedelta(0)
    window_start = loaded - WINDOW_BEFORE - slack
    window_end = loaded + WINDOW_AFTER + slack
    names = {c.mmsi: c.name for c in candidates()}

    matches: list[ShipMatch] = []
    for ship in store.ships():
        history = store.history(ship.mmsi, since=window_start - timedelta(days=30))
        calls = [
            c for c in port_calls(history) if c.departed >= window_start and c.arrived <= window_end
        ]
        if not calls:
            continue
        call = min(calls, key=lambda c: abs(c.departed - loaded))
        later_korean_call = any(c.arrived > call.departed + VISIT_GAP for c in port_calls(history))
        state = None if later_korean_call else ship
        heading = _heading_to_europe(state, history, call)
        destination = europe_destination(state.destination) if state else None
        raw_destination = state.destination if state else None
        name = ship.name or names.get(ship.mmsi) or str(ship.mmsi)

        close = abs(call.departed - loaded) <= timedelta(days=2) or (
            call.arrived - timedelta(days=1) <= loaded <= call.departed + timedelta(days=1)
        )
        if heading is False:
            continue  # sailed away from Europe: not our ship
        if estimated:
            confidence = Confidence.LOW
        elif heading and close:
            confidence = Confidence.HIGH
        elif heading or close:
            confidence = Confidence.MEDIUM
        else:
            confidence = Confidence.LOW

        matches.append(
            ShipMatch(
                mmsi=ship.mmsi,
                name=name,
                port_call=call,
                destination=destination or raw_destination,
                eta=state.eta if state and destination else None,
                heading_to_europe=heading,
                confidence=confidence,
                reason=_reason(name, call, destination, heading),
                gap=abs(call.departed - loaded),
            )
        )

    matches += match_by_departure(store, loaded_on, estimated, skip={m.mmsi for m in matches})

    # Several equally good ships: none of them is certain.
    if sum(m.confidence is Confidence.HIGH for m in matches) > 1:
        matches = [
            replace(m, confidence=Confidence.MEDIUM) if m.confidence is Confidence.HIGH else m
            for m in matches
        ]
    matches.sort(key=lambda m: (CONFIDENCE_ORDER[m.confidence], m.gap))
    return matches
