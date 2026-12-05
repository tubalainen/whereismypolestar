"""The short-sea sailings a car can take from Zeebrugge to its country (#42).

Which ship takes a car onward is not known, so this lists the sailings that leave
Zeebrugge after the car can be ready and call at one of the country's ports in
`legs.toml`. Dates come from UECC's tentative schedule (#41); when the ship is followed in
AIS (#40), its arrival seen in a Nordic port, or the ETA it reports, replaces the
scheduled date.
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta

from app.ais.carriers import load_rules
from app.ais.shortsea import legs as ais_legs
from app.ais.shortsea import nordic_destination
from app.ais.store import AisStore
from app.estimate.engine import Config, load_config
from app.i18n import place
from app.uecc import ShortSeaSailing, UeccStore

HORIZON = timedelta(days=60)  # how far ahead of the earliest departure to look
SAME_SAILING = timedelta(days=2)  # AIS departure this close to the scheduled date
SHOWN = 3


@dataclass(frozen=True)
class NordicSailing:
    vessel: str
    voyage: str | None
    zeebrugge: date  # departure from Zeebrugge
    port: str  # display name from legs.toml, e.g. "Wallhamn (Tjörn)"
    arrives: date
    tentative: bool
    live: str | None = None  # "arrived" (seen in a Nordic port) or "eta" (reported by AIS)
    issued: date | None = None  # date of issue of the UECC schedule


def _port_key(name: str) -> str:
    return "".join(c for c in name.lower() if c.isascii() and c.isalpha())


def _first_call(sailing: ShortSeaSailing, keys: set[str]):
    return next((c for c in sailing.calls if _port_key(c.port) in keys), None)


def _ais_update(sailing: NordicSailing, port_name: str, store: AisStore) -> NordicSailing:
    """The sailing with its arrival from AIS, when the ship is followed there."""
    mmsi = store.mmsi_for(None, sailing.vessel)
    if mmsi is None:
        return sailing
    since = datetime.combine(sailing.zeebrugge - SAME_SAILING, time(0), tzinfo=UTC)
    history = store.history(mmsi, since=since)
    for left, arrived, port in ais_legs(history, load_rules()):
        if abs(left.date() - sailing.zeebrugge) > SAME_SAILING:
            continue
        if arrived and port and _port_key(port) == _port_key(port_name):
            return _replace(sailing, arrived.date(), "arrived")
        if arrived is None:
            ship = store.ship(mmsi)
            heading = nordic_destination(ship.destination) if ship else None
            if heading and _port_key(heading) == _port_key(port_name) and ship.eta:
                if ship.eta.date() >= sailing.zeebrugge:
                    return _replace(sailing, ship.eta.date(), "eta")
    return sailing


def _replace(sailing: NordicSailing, arrives: date, live: str) -> NordicSailing:
    return NordicSailing(
        sailing.vessel,
        sailing.voyage,
        sailing.zeebrugge,
        sailing.port,
        arrives,
        tentative=False,
        live=live,
        issued=sailing.issued,
    )


def nordic_sailings(
    uecc: UeccStore | None,
    ais: AisStore | None,
    country: str,
    earliest: date,
    config: Config | None = None,
) -> list[NordicSailing]:
    """Sailings leaving Zeebrugge on or after `earliest` to one of the country's ports,
    by departure. Each sailing counts once, at its first call in the country."""
    if uecc is None:
        return []
    config = config or load_config()
    ports = {_port_key(key): config.ports[key] for key in config.countries[country]}
    found: list[NordicSailing] = []
    for sailing in uecc.sailings(earliest, earliest + HORIZON):
        call = _first_call(sailing, set(ports))
        if call is None:
            continue
        port = ports[_port_key(call.port)]
        item = NordicSailing(
            vessel=sailing.vessel,
            voyage=sailing.voyage,
            zeebrugge=sailing.zeebrugge,
            port=place(port.name),
            arrives=call.arrives,
            tentative=call.tentative or sailing.zeebrugge_tentative,
            issued=sailing.issued,
        )
        found.append(_ais_update(item, call.port, ais) if ais else item)
    found.sort(key=lambda s: (s.zeebrugge, s.arrives))
    return found
