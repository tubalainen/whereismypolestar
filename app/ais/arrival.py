"""When a car carrier actually arrived in Zeebrugge, from its stored AIS history (#39).

AIS coverage in Zeebrugge is good (probe 2026-12-03: 92 position reports from 49 ships in
10 minutes), and car carriers lie still at the berth for hours or days, so a ship that
stops in the port has arrived. A ship that only passes by, or waits at anchor, has not.
"""

from datetime import datetime, timedelta

from app.ais.messages import PositionUpdate

# Same box as the Zeebrugge area in watch.toml (about 15 km around the port).
ZEEBRUGGE = (51.33, 3.20)
HALF_LAT, HALF_LON = 0.14, 0.17
STOPPED_KN = 0.5  # at the berth
AT_ANCHOR = 1  # AIS navigational status: waiting outside, not arrived yet
MOORED = 5
# The shortest crossing from Asia (Suez) takes over a month: a stop in Zeebrugge sooner
# than this after loading belongs to the ship's previous voyage.
MIN_VOYAGE = timedelta(days=25)
SAME_STOP = timedelta(hours=12)  # two stopped positions this close are one stay


def in_zeebrugge(p: PositionUpdate) -> bool:
    lat, lon = ZEEBRUGGE
    return abs(p.lat - lat) <= HALF_LAT and abs(p.lon - lon) <= HALF_LON


def _stopped(p: PositionUpdate) -> bool:
    if p.nav_status == MOORED:
        return True
    return p.nav_status != AT_ANCHOR and p.sog is not None and p.sog <= STOPPED_KN


def zeebrugge_arrival(history: list[PositionUpdate], loaded: datetime) -> datetime | None:
    """The first time the ship lay still in Zeebrugge on the voyage after `loaded`.

    `history` is sorted by time. Two stopped positions close together are needed (one could
    be a glitch), unless the ship reports itself moored.
    """
    after = loaded + MIN_VOYAGE
    stops = [p for p in history if p.time >= after and in_zeebrugge(p) and _stopped(p)]
    for i, stop in enumerate(stops):
        nxt = stops[i + 1] if i + 1 < len(stops) else None
        if stop.nav_status == MOORED or (nxt and nxt.time - stop.time <= SAME_STOP):
            return stop.time
    return None
