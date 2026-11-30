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
    reason: str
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


def europe_destination(raw: str | None) -> str | None:
    if not raw:
        return None
    text = raw.upper()
    for key, name in EUROPE_DESTINATIONS.items():
        if key in text:
            return name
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


def _fmt_day(d: datetime) -> str:
    return str(d.day) + d.strftime(" %b")


def _reason(name: str, call: PortCall, destination: str | None, heading: bool | None) -> str:
    if call.arrived.date() == call.departed.date():
        when = _fmt_day(call.departed)
    else:
        when = f"{_fmt_day(call.arrived)}–{_fmt_day(call.departed)}"
    parts = [f"{name} was in {call.port} {when}"]
    if destination:
        parts.append(f"destination {destination}")
    elif heading:
        parts.append("then sailed west towards Europe")
    elif heading is False:
        parts.append("then sailed east, away from Europe")
    else:
        parts.append("destination not known yet")
    return ", ".join(parts)


ZEEBRUGGE = Port("Zeebrugge", 51.33, 3.20)
ARRIVAL_SLACK = timedelta(days=5)  # around the earliest/latest expected arrival
ARRIVAL_CLOSE = timedelta(days=4)  # this close to the likely arrival counts as medium


def _arrived_in_zeebrugge(history: list[PositionUpdate]) -> datetime | None:
    inside = [
        p.time
        for p in history
        if distance_km(p.lat, p.lon, ZEEBRUGGE.lat, ZEEBRUGGE.lon) <= ZEEBRUGGE.radius_km
    ]
    return min(inside) if inside else None


def match_by_arrival(
    store: AisStore,
    loaded_on: date,
    expected_arrival: tuple[date, date, date],
    skip: set[int] = frozenset(),
) -> list[ShipMatch]:
    """Ships whose arrival in Europe fits the dates: they report a European destination
    with an ETA in the expected window, or were seen arriving in Zeebrugge in it.

    Needed because there is no AIS coverage in the Korean ports (#17). Confidence is at
    most medium: many car carriers sail this way.
    """
    earliest, likely, latest = (datetime.combine(d, time(12), tzinfo=UTC) for d in expected_arrival)
    start, end = earliest - ARRIVAL_SLACK, latest + ARRIVAL_SLACK
    names = {c.mmsi: c.name for c in candidates()}
    matches: list[ShipMatch] = []
    for ship in store.ships():
        if ship.mmsi in skip:
            continue
        name = ship.name or names.get(ship.mmsi) or str(ship.mmsi)
        destination = europe_destination(ship.destination)
        arrived = _arrived_in_zeebrugge(store.history(ship.mmsi, since=start))
        if arrived and arrived <= end:
            when, what = arrived, f"{name} arrived in Zeebrugge {_fmt_day(arrived)}"
        elif destination and ship.eta and start <= ship.eta <= end:
            when = ship.eta
            what = f"{name} reports destination {destination}, arriving about {_fmt_day(ship.eta)}"
        else:
            continue
        gap = abs(when - likely)
        matches.append(
            ShipMatch(
                mmsi=ship.mmsi,
                name=name,
                port_call=None,
                destination=destination or ship.destination,
                eta=ship.eta if destination else None,
                heading_to_europe=True,
                confidence=Confidence.MEDIUM if gap <= ARRIVAL_CLOSE else Confidence.LOW,
                reason=f"{what}, which fits a car loaded on {loaded_on.day} "
                f"{loaded_on.strftime('%b')}",
                gap=gap,
            )
        )
    return matches


def match_ships(
    store: AisStore,
    loaded_on: date | None,
    estimated: bool = False,
    expected_arrival: tuple[date, date, date] | None = None,
) -> list[ShipMatch]:
    """Ships most likely carrying a car loaded on `loaded_on`, best first.

    First ships seen calling at a Korean loading port around that date; then, when
    `expected_arrival` (earliest, likely, latest arrival in Zeebrugge) is given, ships whose
    arrival in Europe fits. `estimated` means the loading date was not entered but
    estimated from an earlier milestone: the window is wider and confidence is at most low.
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

    if expected_arrival:
        by_arrival = match_by_arrival(
            store, loaded_on, expected_arrival, skip={m.mmsi for m in matches}
        )
        if estimated:
            by_arrival = [replace(m, confidence=Confidence.LOW) for m in by_arrival]
        matches += by_arrival

    # Several equally good ships: none of them is certain.
    if sum(m.confidence is Confidence.HIGH for m in matches) > 1:
        matches = [
            replace(m, confidence=Confidence.MEDIUM) if m.confidence is Confidence.HIGH else m
            for m in matches
        ]
    matches.sort(key=lambda m: (CONFIDENCE_ORDER[m.confidence], m.gap))
    return matches
