"""The short-sea leg from Zeebrugge to Sweden and Norway, read from stored AIS data (#40).

Car carriers found in any watched area (`watch.toml`) are followed worldwide, so a ship
that loads in Zeebrugge and sails to a Nordic port has its whole passage in the store.
Departure and arrival are read from positions; the reported destination is only the
current voyage's (the store keeps one per ship), so it is attached to an open leg only.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta

from app.ais.carriers import Area, CarrierRules, load_rules
from app.ais.messages import PositionUpdate
from app.ais.store import AisStore

DEPARTURE_AREA = "Zeebrugge"

# Areas in watch.toml where cars are unloaded. The other Nordic areas (Skagen, Kattegat,
# Øresund, outer Oslofjord) are sea points that ships only pass.
NORDIC_PORTS = ("Gothenburg", "Wallhamn", "Drammen", "Malmö")

# Reported destinations that mean a Nordic port: UN/LOCODEs and free text, as in
# `EUROPE_DESTINATIONS`. No bare three-letter codes: DFDS reports routes like GOT-ZEE-GOT.
NORDIC_DESTINATIONS = {
    "GOTHENBURG": "Gothenburg",
    "GOTEBORG": "Gothenburg",
    "GÖTEBORG": "Gothenburg",
    "SEGOT": "Gothenburg",
    "SE GOT": "Gothenburg",
    "WALLHAMN": "Wallhamn",
    "SEWAL": "Wallhamn",
    "SE WAL": "Wallhamn",
    "DRAMMEN": "Drammen",
    "NODRM": "Drammen",
    "NO DRM": "Drammen",
    "MALMO": "Malmö",
    "MALMÖ": "Malmö",
    "SEMMA": "Malmö",
    "SE MMA": "Malmö",
}

# A Nordic arrival this long after leaving Zeebrugge is not the same short-sea passage
# (Zeebrugge to Drammen is about 3 days at sea).
MAX_PASSAGE = timedelta(days=10)


def nordic_destination(raw: str | None) -> str | None:
    """The Nordic port a reported destination names, or None.

    Destinations like `DKEBJ>SEWAL` give the previous port first, so only the text after
    the last `>` counts.
    """
    if not raw:
        return None
    final = raw.upper().rsplit(">", 1)[-1]
    for key, name in NORDIC_DESTINATIONS.items():
        if key in final:
            return name
    return None


@dataclass(frozen=True)
class ShortSeaCall:
    mmsi: int
    name: str | None
    left_zeebrugge: datetime  # the last position seen in Zeebrugge
    arrived: datetime | None  # the first position seen in a Nordic port; None = not yet
    port: str | None  # where it arrived
    destination: str | None  # Nordic port it reports heading for (open leg only)


def _area(areas: tuple[Area, ...], p: PositionUpdate, names: tuple[str, ...]) -> str | None:
    for area in areas:
        if area.name in names and area.contains(p.lat, p.lon):
            return area.name
    return None


def legs(
    history: list[PositionUpdate], rules: CarrierRules
) -> list[tuple[datetime, datetime | None, str | None]]:
    """(left Zeebrugge, arrived, port) for each passage from Zeebrugge to a Nordic port.

    `history` is sorted by time. The last item has no arrival when the ship has left
    Zeebrugge and not been seen in a Nordic port yet.
    """
    found: list[tuple[datetime, datetime | None, str | None]] = []
    left: datetime | None = None
    departed = False  # seen outside Zeebrugge since `left`
    for p in history:
        if _area(rules.areas, p, (DEPARTURE_AREA,)):
            left, departed = p.time, False
            continue
        if left is None:
            continue
        if p.time - left > MAX_PASSAGE:
            left = None
            continue
        departed = True
        port = _area(rules.areas, p, NORDIC_PORTS)
        if port:
            found.append((left, p.time, port))
            left = None
    if left is not None and departed:
        found.append((left, None, None))
    return found


def short_sea_calls(store: AisStore, since: datetime | None = None) -> list[ShortSeaCall]:
    """Passages from Zeebrugge to a Nordic port, newest departure first.

    Arrived passages are always included. A passage under way is included when the ship
    reports a Nordic destination.
    """
    rules = load_rules()
    calls: list[ShortSeaCall] = []
    for ship in store.ships():
        found = legs(store.history(ship.mmsi, since=since), rules)
        for i, (left, arrived, port) in enumerate(found):
            destination = None
            if arrived is None and i == len(found) - 1:
                destination = nordic_destination(ship.destination)
                if destination is None:
                    continue  # left Zeebrugge for somewhere else
            calls.append(ShortSeaCall(ship.mmsi, ship.name, left, arrived, port, destination))
    calls.sort(key=lambda c: c.left_zeebrugge, reverse=True)
    return calls
