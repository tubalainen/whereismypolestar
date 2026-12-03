"""Turn a car model, milestone dates and a country into an estimated delivery timeline.

The estimate starts from the latest milestone the user knows and adds leg durations from
`legs.toml`. Every date is a range: earliest, likely and latest.
"""

import tomllib
from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import StrEnum
from functools import cache
from pathlib import Path

from app.estimate.workdays import SUPPORTED_COUNTRIES, add_work_days

CONFIG_PATH = Path(__file__).with_name("legs.toml")


class EstimateError(ValueError):
    """The input cannot produce an estimate (unknown model, no dates, dates out of order)."""


class Confidence(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class Leg(StrEnum):
    BEFORE_SHIP = "before_ship"
    LOADING = "loading"
    SEA = "sea"
    ZEEBRUGGE = "zeebrugge"
    SHORT_SEA = "short_sea"  # Zeebrugge -> Nordic port: waiting for a sailing + crossing
    NORDIC_PORT = "nordic_port"  # unloading and storage in the Nordic port
    TRUCK = "truck"  # Nordic port -> handover point
    INLAND = "inland"  # registration -> handover point (when the registration date is known)
    DEALER = "dealer"


@dataclass(frozen=True)
class DateRange:
    earliest: date
    likely: date
    latest: date

    @classmethod
    def exact(cls, day: date) -> DateRange:
        return cls(day, day, day)

    def plus_days(self, days: tuple[int, int, int]) -> DateRange:
        low, typical, high = days
        return DateRange(
            self.earliest + timedelta(days=low),
            self.likely + timedelta(days=typical),
            self.latest + timedelta(days=high),
        )

    def plus_work_days(self, work_days: int, country: str) -> DateRange:
        return DateRange(
            add_work_days(self.earliest, work_days, country),
            add_work_days(self.likely, work_days, country),
            add_work_days(self.latest, work_days, country),
        )


@dataclass(frozen=True)
class Milestones:
    """Dates the customer has seen in the Polestar app; all optional."""

    order: date | None = None
    production: date | None = None
    loaded_on_ship: date | None = None
    registration: date | None = None
    handover_appointment: date | None = None

    def known(self) -> list[tuple[str, date]]:
        return [(name, day) for name, day in vars(self).items() if day is not None]


@dataclass(frozen=True)
class EstimateInput:
    model: str
    country: str
    milestones: Milestones
    city: str | None = None
    region: str | None = None  # the city's region, for the truck time (#55)
    plant_country: str | None = None  # "KR" or "CN" when known from the VIN (#33)
    plant_code: str | None = None  # the VIN's plant code, e.g. "F" for Hangzhou Bay (#37)


@dataclass(frozen=True)
class LegEstimate:
    leg: Leg
    start: DateRange
    end: DateRange


@dataclass(frozen=True)
class Estimate:
    legs: list[LegEstimate]
    pickup: DateRange
    confidence: Confidence
    based_on: str
    notes: list[str] = field(default_factory=list)


Days = tuple[int, int, int]


@dataclass(frozen=True)
class Port:
    key: str
    name: str
    short_sea: Days
    port: Days
    truck: dict[str, Days]  # per country
    # Per country and region (e.g. NO -> "Nord-Norge"), replacing `truck` for cities in it.
    truck_regions: dict[str, dict[str, Days]] = field(default_factory=dict)

    def truck_days(self, country: str, region: str | None = None) -> Days:
        return self.truck_regions.get(country, {}).get(region, self.truck[country])


@dataclass(frozen=True)
class Config:
    sea_route: str
    dealer_work_days: int
    legs: dict[str, Days]
    ports: dict[str, Port]
    countries: dict[str, list[str]]  # country -> port keys, most likely first
    models: dict[str, dict]

    def ports_for(self, country: str) -> list[Port]:
        return [self.ports[key] for key in self.countries[country]]

    def regions(self, country: str) -> list[str]:
        """The regions with their own truck time in the country (the same in every port)."""
        return list(self.ports_for(country)[0].truck_regions.get(country, {}))

    def after_zeebrugge(self, country: str, region: str | None = None) -> dict[Leg, Days]:
        """[min, typical, max] per leg after Zeebrugge, over the country's ports.

        Typical comes from the first (most likely) port; min and max cover every port.
        The truck time is the region's when the region has one, else the country's.
        """
        ports = self.ports_for(country)
        per_leg = {
            Leg.SHORT_SEA: [p.short_sea for p in ports],
            Leg.NORDIC_PORT: [p.port for p in ports],
            Leg.TRUCK: [p.truck_days(country, region) for p in ports],
        }
        return {
            leg: (min(d[0] for d in days), days[0][1], max(d[2] for d in days))
            for leg, days in per_leg.items()
        }


def _days(value: list[int], name: str) -> Days:
    if len(value) != 3 or not value[0] <= value[1] <= value[2] or value[0] < 0:
        raise ValueError(f"{name} must be [min, typical, max] days, got {value}")
    return (value[0], value[1], value[2])


def _port(key: str, raw: dict) -> Port:
    return Port(
        key,
        raw["name"],
        _days(raw["short_sea"], f"ports.{key}.short_sea"),
        _days(raw["port"], f"ports.{key}.port"),
        {c: _days(v, f"ports.{key}.truck.{c}") for c, v in raw["truck"].items()},
        {
            c: {r: _days(v, f"ports.{key}.truck_regions.{c}.{r}") for r, v in regions.items()}
            for c, regions in raw.get("truck_regions", {}).items()
        },
    )


def parse_config(raw: dict) -> Config:
    legs = {k: _days(v, k) for k, v in raw["legs"].items()}
    ports = {k: _port(k, v) for k, v in raw["ports"].items()}
    countries = {c: list(keys) for c, keys in raw["countries"].items()}
    for country, keys in countries.items():
        if not keys:
            raise ValueError(f"countries.{country} needs at least one port")
        for key in keys:
            if key not in ports:
                raise ValueError(f"countries.{country}: unknown port {key!r}")
            if country not in ports[key].truck:
                raise ValueError(f"ports.{key}.truck has no time for {country}")
        regions = [set(ports[key].truck_regions.get(country, {})) for key in keys]
        if any(r != regions[0] for r in regions):
            raise ValueError(f"countries.{country}: every port needs the same truck regions")
    if raw["sea_route"] not in ("cape", "suez"):
        raise ValueError("sea_route must be 'cape' or 'suez'")
    return Config(
        raw["sea_route"], int(raw["dealer_work_days"]), legs, ports, countries, raw["models"]
    )


@cache
def load_config(path: Path = CONFIG_PATH) -> Config:
    with path.open("rb") as f:
        return parse_config(tomllib.load(f))


def sea_leg_name(config: Config, data: EstimateInput) -> str:
    """Hangzhou Bay cars get the Shanghai sailing time from the carrier schedules (#37);
    the rest the Korean one for `sea_route`. Luqiao and Chengdu cars keep the Korean time:
    it is not confirmed how, or whether, they still reach Europe."""
    if data.plant_code == "F" and "sea_china" in config.legs:
        return "sea_china"
    return f"sea_{config.sea_route}"


def _validate(data: EstimateInput, config: Config) -> None:
    if data.model not in config.models:
        raise EstimateError(f"Unknown model: {data.model}")
    if data.country not in SUPPORTED_COUNTRIES or data.country not in config.countries:
        raise EstimateError(f"Unsupported country: {data.country}")
    if data.region is not None and data.region not in config.regions(data.country):
        raise EstimateError(f"Unknown region for {data.country}: {data.region}")
    known = data.milestones.known()
    if not known:
        raise EstimateError("At least one milestone date is needed")
    for (earlier_name, earlier), (later_name, later) in zip(known, known[1:], strict=False):
        if later < earlier:
            raise EstimateError(f"{later_name} ({later}) is before {earlier_name} ({earlier})")


def by_sailing(ready: DateRange, days: Days, sailings: list[tuple[date, date]]) -> DateRange:
    """When the car reaches the Nordic port: for each of the earliest, likely and latest
    day it is ready in Zeebrugge, the arrival of the first sailing leaving on or after it.
    Without such a sailing, the configured [min, typical, max] days are used for that bound.
    """
    fallback = ready.plus_days(days)

    def first(day: date, default: date) -> date:
        return next((arr for dep, arr in sorted(sailings) if dep >= day), default)

    bounds = sorted(
        (
            first(ready.earliest, fallback.earliest),
            first(ready.likely, fallback.likely),
            first(ready.latest, fallback.latest),
        )
    )
    return DateRange(*bounds)


def estimate(
    data: EstimateInput,
    config: Config | None = None,
    sea_arrival: date | None = None,
    sea_arrival_seen: bool = False,
    short_sea_sailings: list[tuple[date, date]] | None = None,
) -> Estimate:
    """Estimate the journey from the latest known milestone to pickup at the dealer.

    `sea_arrival` is the arrival in Zeebrugge worked out from a likely ship's live position.
    When given, it replaces the typical sea time (only while the car is not past the sea leg).
    `sea_arrival_seen` means the ship was seen arriving there in AIS, not predicted (#39).
    `short_sea_sailings` are (Zeebrugge departure, Nordic arrival) pairs for the country's
    ports (#42): the short-sea leg then ends with the first sailing the car can catch.
    """
    config = config or load_config()
    _validate(data, config)
    m = data.milestones
    legs: list[LegEstimate] = []
    notes: list[str] = []

    def add(leg: Leg, start: DateRange, days: tuple[int, int, int]) -> DateRange:
        end = start.plus_days(days)
        legs.append(LegEstimate(leg, start, end))
        return end

    if m.handover_appointment:
        pickup = DateRange.exact(m.handover_appointment)
        return Estimate([], pickup, Confidence.HIGH, "handover_appointment", notes)

    if m.registration:
        at_handover_point = add(
            Leg.INLAND,
            DateRange.exact(m.registration),
            config.legs["registration_to_handover_point"],
        )
        confidence, based_on = Confidence.HIGH, "registration"
    else:
        if m.loaded_on_ship:
            loaded = DateRange.exact(m.loaded_on_ship)
            confidence, based_on = Confidence.MEDIUM, "loaded_on_ship"
        elif m.production:
            loaded = add(
                Leg.BEFORE_SHIP, DateRange.exact(m.production), config.legs["production_to_loaded"]
            )
            confidence, based_on = Confidence.LOW, "production"
        else:
            loaded = add(Leg.BEFORE_SHIP, DateRange.exact(m.order), config.legs["order_to_loaded"])
            confidence, based_on = Confidence.LOW, "order"
        departed = add(Leg.LOADING, loaded, config.legs["loaded_to_departure"])
        if sea_arrival and sea_arrival >= departed.earliest:
            in_zeebrugge = DateRange.exact(sea_arrival)
            legs.append(LegEstimate(Leg.SEA, departed, in_zeebrugge))
            seen = "sea_arrival_seen_in_ais" if sea_arrival_seen else "sea_arrival_from_live_ship"
            notes.append(seen)
        else:
            sea_name = sea_leg_name(config, data)
            in_zeebrugge = add(Leg.SEA, departed, config.legs[sea_name])
            if sea_name == "sea_china":
                notes.append("sea_from_china")
        at = add(Leg.ZEEBRUGGE, in_zeebrugge, config.legs["zeebrugge_processing"])
        for leg, days in config.after_zeebrugge(data.country, data.region).items():
            if leg is Leg.SHORT_SEA and short_sea_sailings:
                end = by_sailing(at, days, short_sea_sailings)
                legs.append(LegEstimate(leg, at, end))
                notes.append("short_sea_from_schedule")
                at = end
            else:
                at = add(leg, at, days)
        at_handover_point = at

    pickup = at_handover_point.plus_work_days(config.dealer_work_days, data.country)
    legs.append(LegEstimate(Leg.DEALER, at_handover_point, pickup))

    if data.plant_country == "CN":
        notes.append("built_in_china")
        if confidence is not Confidence.HIGH:
            confidence = Confidence.LOW
    elif data.plant_country != "KR" and not config.models[data.model].get("korea_only", False):
        notes.append("model_may_be_built_in_china")
        if confidence is Confidence.MEDIUM:
            confidence = Confidence.LOW
    return Estimate(legs, pickup, confidence, based_on, notes)
