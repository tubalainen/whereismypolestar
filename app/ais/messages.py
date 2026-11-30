"""Parse aisstream.io messages into position and voyage updates.

Message format: https://aisstream.io/documentation (MessageType, MetaData, Message).
"""

from dataclasses import dataclass
from datetime import UTC, datetime


@dataclass(frozen=True)
class PositionUpdate:
    mmsi: int
    time: datetime
    lat: float
    lon: float
    sog: float | None  # speed over ground, knots
    cog: float | None  # course over ground, degrees
    heading: int | None
    nav_status: int | None


@dataclass(frozen=True)
class VoyageUpdate:
    mmsi: int
    time: datetime
    name: str | None
    imo: int | None
    destination: str | None
    eta: datetime | None


def parse_time(raw: str | None) -> datetime:
    """aisstream time_utc, e.g. "2026-11-30 12:01:02.123456789 +0000 UTC"."""
    if not raw:
        return datetime.now(UTC)
    stamp = raw.split(" +")[0]
    if "." in stamp:
        whole, fraction = stamp.split(".", 1)
        stamp = f"{whole}.{fraction[:6]}"
        fmt = "%Y-%m-%d %H:%M:%S.%f"
    else:
        fmt = "%Y-%m-%d %H:%M:%S"
    return datetime.strptime(stamp, fmt).replace(tzinfo=UTC)


def _clean_text(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.replace("@", " ").strip()
    return " ".join(text.split()) or None


def ais_eta(eta: dict | None, received: datetime) -> datetime | None:
    """AIS ETA has month/day/hour/minute but no year: take the next such moment.

    Month or day 0, hour 24 or minute 60 mean "not available".
    """
    if not eta:
        return None
    month, day = eta.get("Month", 0), eta.get("Day", 0)
    hour, minute = eta.get("Hour", 24), eta.get("Minute", 60)
    if not (1 <= month <= 12 and 1 <= day <= 31):
        return None
    hour = hour if 0 <= hour <= 23 else 0
    minute = minute if 0 <= minute <= 59 else 0
    for year in (received.year, received.year + 1):
        try:
            candidate = datetime(year, month, day, hour, minute, tzinfo=UTC)
        except ValueError:
            continue
        # A reported ETA slightly in the past is still this year's (ship running late).
        if (candidate - received).days >= -30:
            return candidate
    return None


def _number(value: object, unavailable: float | None = None) -> float | None:
    if not isinstance(value, int | float) or value == unavailable:
        return None
    return float(value)


def parse_message(raw: dict) -> PositionUpdate | VoyageUpdate | None:
    """One decoded aisstream message -> an update, or None for anything we do not use."""
    kind = raw.get("MessageType")
    meta = raw.get("MetaData") or {}
    body = (raw.get("Message") or {}).get(kind) or {}
    mmsi = meta.get("MMSI") or body.get("UserID")
    if not isinstance(mmsi, int):
        return None
    time = parse_time(meta.get("time_utc"))

    if kind in ("PositionReport", "StandardClassBPositionReport"):
        lat, lon = body.get("Latitude"), body.get("Longitude")
        if not isinstance(lat, int | float) or not isinstance(lon, int | float):
            return None
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):  # 91/181 = not available
            return None
        heading = body.get("TrueHeading")
        return PositionUpdate(
            mmsi=mmsi,
            time=time,
            lat=float(lat),
            lon=float(lon),
            sog=_number(body.get("Sog"), 102.3),
            cog=_number(body.get("Cog"), 360),
            heading=heading if isinstance(heading, int) and heading != 511 else None,
            nav_status=body.get("NavigationalStatus"),
        )

    if kind == "ShipStaticData":
        imo = body.get("ImoNumber")
        return VoyageUpdate(
            mmsi=mmsi,
            time=time,
            name=_clean_text(body.get("Name")) or _clean_text(meta.get("ShipName")),
            imo=imo if isinstance(imo, int) and imo > 0 else None,
            destination=_clean_text(body.get("Destination")),
            eta=ais_eta(body.get("Eta"), time),
        )
    return None
