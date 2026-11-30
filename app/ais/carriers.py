"""Which ships in a watched port look like car carriers, and which area they are in.

Rules live in `watch.toml` so they can be tuned without code changes.
"""

import tomllib
from dataclasses import dataclass
from functools import cache
from pathlib import Path

WATCH_PATH = Path(__file__).with_name("watch.toml")


@dataclass(frozen=True)
class Area:
    name: str
    lat: float
    lon: float
    half_lat: float
    half_lon: float

    def box(self) -> list[list[float]]:
        return [
            [self.lat - self.half_lat, self.lon - self.half_lon],
            [self.lat + self.half_lat, self.lon + self.half_lon],
        ]

    def contains(self, lat: float, lon: float) -> bool:
        return abs(lat - self.lat) <= self.half_lat and abs(lon - self.lon) <= self.half_lon


@dataclass(frozen=True)
class CarrierRules:
    areas: tuple[Area, ...]
    name_prefixes: tuple[str, ...]
    name_suffixes: tuple[str, ...]
    name_contains: tuple[str, ...]
    known_names: frozenset[str]
    forget_after_days: int

    def is_car_carrier(self, name: str | None, static: dict) -> bool:
        """True when the ship's name matches a car-carrier operator's naming pattern.

        AIS has no ship type for car carriers (they report "cargo", like container ships
        and bulk carriers of the same size), so the name is the reliable signal.
        """
        if not name:
            return False
        # Some ships use underscores for spaces in AIS (e.g. "NEPTUNE_AEGLI").
        upper = " ".join(name.upper().replace("_", " ").split())
        return (
            upper in self.known_names
            or upper.startswith(self.name_prefixes)
            or upper.endswith(self.name_suffixes)
            or any(part in upper for part in self.name_contains)
        )

    def area_of(self, meta: dict) -> str:
        lat, lon = meta.get("latitude"), meta.get("longitude")
        if isinstance(lat, int | float) and isinstance(lon, int | float):
            for area in self.areas:
                if area.contains(lat, lon):
                    return area.name
        return "unknown"


def parse_rules(raw: dict, known_names: set[str]) -> CarrierRules:
    areas = tuple(
        Area(a["name"], a["lat"], a["lon"], a.get("half_lat", 0.14), a.get("half_lon", 0.17))
        for a in raw["areas"]
    )
    names = raw["car_carrier_names"]
    return CarrierRules(
        areas=areas,
        name_prefixes=tuple(p.upper() for p in names.get("prefixes", [])),
        name_suffixes=tuple(s.upper() for s in names.get("suffixes", [])),
        name_contains=tuple(s.upper() for s in names.get("contains", [])),
        known_names=frozenset(n.upper() for n in known_names | set(names.get("known", []))),
        forget_after_days=int(raw["follow"]["forget_after_days"]),
    )


@cache
def load_rules(path: Path = WATCH_PATH) -> CarrierRules:
    from app.ais.collector import candidates  # avoid an import cycle at module load

    with path.open("rb") as f:
        raw = tomllib.load(f)
    return parse_rules(raw, {c.name for c in candidates()})
