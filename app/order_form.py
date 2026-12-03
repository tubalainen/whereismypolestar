"""Parse and validate the order form, then run the estimate.

The form values are never stored or logged on the server: they live only in the user's
browser and in the single request that computes the estimate.
"""

import tomllib
from dataclasses import dataclass, field
from datetime import date, timedelta
from functools import cache
from pathlib import Path

from app.estimate.engine import (
    Estimate,
    EstimateError,
    EstimateInput,
    Milestones,
    estimate,
    load_config,
)
from app.vin import Plant, VinError, parse_vin

CITIES_PATH = Path(__file__).parent / "estimate" / "cities.toml"

# Milestone fields in the order they happen, with their form labels.
MILESTONE_FIELDS: list[tuple[str, str, str]] = [
    ("order", "Order date", "When you placed the order."),
    ("production", "In production", "When the status changed to production."),
    ("loaded_on_ship", "Loaded on ship", "When the status changed to shipped / in transit."),
    ("registration", "Registration number assigned", "When the car got its plate number."),
    ("handover_appointment", "Pickup appointment", "The date you were offered for pickup."),
]
EARLIEST_DATE = date(2023, 1, 1)
MAX_APPOINTMENT_DAYS_AHEAD = 365


@cache
def city_regions() -> dict[str, dict[str, str | None]]:
    """Country code -> city -> region (None where the country has no regions).

    A country is a list of cities, or a table of region -> cities. A country whose ports
    have truck times per region (legs.toml) must give every city one of those regions.
    """
    with CITIES_PATH.open("rb") as f:
        raw = tomllib.load(f)
    config = load_config()
    result: dict[str, dict[str, str | None]] = {}
    for country, value in raw.items():
        known = config.regions(country) if country in config.countries else []
        if isinstance(value, dict):
            for region in value:
                if region not in known:
                    raise ValueError(f"cities.toml: {country} region {region!r} has no truck time")
            result[country] = {city: region for region, names in value.items() for city in names}
        else:
            if known:
                raise ValueError(f"cities.toml: every {country} city needs a region")
            result[country] = dict.fromkeys(value)
    return result


def cities() -> dict[str, list[str]]:
    """Country code -> sorted city names."""
    return {country: sorted(names) for country, names in city_regions().items()}


def country_of(city: str) -> str | None:
    for country, names in city_regions().items():
        if city in names:
            return country
    return None


def region_of(city: str) -> str | None:
    for names in city_regions().values():
        if city in names:
            return names[city]
    return None


def models() -> dict[str, str]:
    """Model id -> display name."""
    return {key: value["name"] for key, value in load_config().models.items()}


@dataclass
class FormResult:
    values: dict[str, str]
    errors: list[str] = field(default_factory=list)
    estimate: Estimate | None = None
    country: str | None = None
    plant: Plant | None = None  # where the car was built, from the VIN (#33)
    vin_given: bool = False
    input: EstimateInput | None = None


def _parse_date(name: str, label: str, raw: str, today: date, errors: list[str]) -> date | None:
    if not raw:
        return None
    try:
        day = date.fromisoformat(raw)
    except ValueError:
        errors.append(f"{label}: not a valid date.")
        return None
    if day < EARLIEST_DATE:
        errors.append(f"{label}: must be in {EARLIEST_DATE.year} or later.")
    elif name == "handover_appointment":
        if day > today + timedelta(days=MAX_APPOINTMENT_DAYS_AHEAD):
            errors.append(f"{label}: is more than a year ahead.")
    elif day > today:
        errors.append(f"{label}: cannot be in the future.")
    return day


def handle_form(form: dict[str, str], today: date) -> FormResult:
    values = {key: (form.get(key) or "").strip() for key in ("model", "city", "vin")}
    values |= {name: (form.get(name) or "").strip() for name, _, _ in MILESTONE_FIELDS}
    result = FormResult(values)
    errors = result.errors

    if values["model"] not in models():
        errors.append("Choose your car model.")
    country = country_of(values["city"])
    if country is None:
        errors.append("Choose your delivery city.")

    dates = {
        name: _parse_date(name, label, values[name], today, errors)
        for name, label, _ in MILESTONE_FIELDS
    }
    plant = None
    if values["vin"]:
        try:
            values["vin"], plant = parse_vin(values["vin"])
            result.plant, result.vin_given = plant, True
        except VinError as exc:
            errors.append(str(exc))
    if not any(dates.values()):
        errors.append("Enter at least one date.")
    known = [(label, dates[name]) for name, label, _ in MILESTONE_FIELDS if dates[name]]
    for (earlier_label, earlier), (later_label, later) in zip(known, known[1:], strict=False):
        if later < earlier:
            errors.append(f"{later_label} cannot be before {earlier_label.lower()}.")
    if errors:
        return result

    try:
        result.input = EstimateInput(
            values["model"],
            country,
            Milestones(**dates),
            city=values["city"],
            region=region_of(values["city"]),
            plant_country=plant.country_code if plant else None,
            plant_code=plant.code if plant else None,
        )
        result.estimate = estimate(result.input)
    except EstimateError as exc:
        errors.append(str(exc))
    result.country = country
    return result
