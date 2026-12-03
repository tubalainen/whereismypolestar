"""Turn an Estimate into what the result page shows: steps, the current stage and the pickup."""

from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from app.estimate.engine import Config, Estimate, Leg, load_config

COUNTRY_NAMES = {"SE": "Sweden", "NO": "Norway"}

RESEARCH_URL = "https://github.com/tubalainen/whereismypolestar/blob/main/docs/shipping-research.md"

BASED_ON_LABELS = {
    "order": "your order date",
    "production": "the date your car went into production",
    "loaded_on_ship": "the date your car was loaded on the ship",
    "registration": "the date your car got its registration number",
    "handover_appointment": "your pickup appointment",
}


class StepState(StrEnum):
    DONE = "done"
    CURRENT = "current"
    UPCOMING = "upcoming"


@dataclass(frozen=True)
class Step:
    key: str
    title: str
    description: str
    start: date
    end: date
    end_earliest: date
    end_latest: date
    state: StepState


@dataclass(frozen=True)
class Timeline:
    steps: list[Step]
    pickup_earliest: date
    pickup_likely: date
    pickup_latest: date
    days_to_pickup: int
    current_title: str
    confidence: str
    based_on: str
    dealer_work_days: int
    assumptions: list[str]
    notes: list[str]
    progress: Progress | None = None


@dataclass(frozen=True)
class Segment:
    key: str
    title: str
    width: float  # percent of the whole bar
    state: StepState


@dataclass(frozen=True)
class Progress:
    percent: int  # 0..100, how far from the journey start to the likely pickup
    day: int  # day number since the journey start
    total_days: int
    start: date
    segments: list[Segment]


def build_progress(steps: list[Step], pickup: date, today: date) -> Progress | None:
    if not steps:
        return None
    start = steps[0].start
    total = max((pickup - start).days, 1)
    elapsed = min(max((today - start).days, 0), total)
    segments = [
        Segment(
            s.key,
            s.title,
            round(100 * max((s.end - s.start).days, 0) / total, 2),
            s.state,
        )
        for s in steps
    ]
    return Progress(round(100 * elapsed / total), elapsed, total, start, segments)


def _port_names(config: Config, country: str) -> str:
    return " or ".join(port.name for port in config.ports_for(country))


def _texts(leg: Leg, country: str, config: Config, china: bool = False) -> tuple[str, str]:
    country_name = COUNTRY_NAMES[country]
    ports = _port_names(config, country)
    work_days = config.dealer_work_days
    if leg is Leg.BEFORE_SHIP:
        if china:
            return (
                "Production and waiting for a ship",
                "Built in China, then waiting at the port.",
            )
        return (
            "Production and waiting for a ship",
            "Built at the Busan plant in South Korea, then waiting at the port.",
        )
    if leg is Leg.LOADING:
        where = "China" if china else "South Korea"
        return f"Loading in {where}", "Loaded onto a car carrier, which then sets sail."
    if leg is Leg.SEA:
        where = "China" if china else "South Korea"
        return "At sea to Zeebrugge", f"The car carrier sails from {where} to Belgium."
    if leg is Leg.ZEEBRUGGE:
        return (
            "Preparation in Zeebrugge",
            "Unloaded and prepared at Polestar's processing centre in Belgium.",
        )
    if leg is Leg.SHORT_SEA:
        return (
            f"By ship to {country_name}",
            f"Waits for a sailing in Zeebrugge, then a smaller ship to {ports}.",
        )
    if leg is Leg.NORDIC_PORT:
        return (
            f"In port in {country_name}",
            f"Unloaded in {ports} and waiting for a truck.",
        )
    if leg is Leg.TRUCK:
        return (
            "By truck to the handover point",
            f"Driven by truck from the port to the handover point in {country_name}.",
        )
    if leg is Leg.INLAND:
        return (
            f"On the way to the handover point in {country_name}",
            "Registered, and on the last stretch to the handover point.",
        )
    return (
        f"Detailing and pickup scheduling ({work_days} work days)",
        "The car is cleaned and checked, and your pickup is booked. "
        "Weekends and public holidays are not counted.",
    )


def _assumptions(
    config: Config, country: str, china: bool = False, region: str | None = None
) -> list[str]:
    def typical(name: str) -> int:
        return config.legs[name][1]

    if china:
        sea_min, sea_typ, sea_max = config.legs["sea_china"]
        sea = (
            "Cars built in China sail to Zeebrugge, Belgium. Which Chinese port they leave "
            "from is not confirmed; the time comes from the carrier schedules for direct "
            f"sailings from Shanghai: typically {sea_typ} days ({sea_min} to {sea_max})."
        )
    else:
        route = "around the Cape of Good Hope" if config.sea_route == "cape" else "through Suez"
        sea_min, sea_typ, sea_max = config.legs[f"sea_{config.sea_route}"]
        sea = (
            f"Cars are loaded in South Korea and sail {route} to Zeebrugge, Belgium: "
            f"typically {sea_typ} days ({sea_min} to {sea_max})."
        )
    after = config.after_zeebrugge(country, region)

    def span(leg: Leg) -> str:
        low, typ, high = after[leg]
        return f"typically {typ} {'day' if typ == 1 else 'days'} ({low} to {high})"

    country_name = COUNTRY_NAMES[country]
    first, *others = config.ports_for(country)
    port_line = f"Cars for {country_name} are assumed to arrive in {first.name}"
    if others:
        port_line += f", or in {' or '.join(p.name for p in others)}"
    return [
        sea,
        f"Preparation in Zeebrugge takes typically {typical('zeebrugge_processing')} days.",
        f"{port_line}. Waiting for a sailing and the crossing: {span(Leg.SHORT_SEA)}. "
        f"In port: {span(Leg.NORDIC_PORT)}. Truck to the handover point"
        f"{f' in {region}' if region else ''}: {span(Leg.TRUCK)}.",
        f"At the dealer, {config.dealer_work_days} work days for detailing and pickup "
        "scheduling, skipping weekends and public holidays.",
        "The earliest and latest dates add up the shortest and longest time for every step.",
    ]


def build_timeline(
    estimate: Estimate,
    country: str,
    today: date,
    config: Config | None = None,
    region: str | None = None,
) -> Timeline:
    config = config or load_config()
    # Texts about China only where the Shanghai sailing time is used (Hangzhou Bay, #37).
    china = "sea_from_china" in estimate.notes
    steps: list[Step] = []
    for leg in estimate.legs:
        title, description = _texts(leg.leg, country, config, china)
        if leg.leg is Leg.SEA and "sea_arrival_seen_in_ais" in estimate.notes:
            description += (
                " The ship has arrived in Zeebrugge (seen in ship tracking data),"
                " so your car has most likely been unloaded."
            )
        if today >= leg.end.likely:
            state = StepState.DONE
        elif today >= leg.start.likely:
            state = StepState.CURRENT
        else:
            state = StepState.UPCOMING
        steps.append(
            Step(
                leg.leg.value,
                title,
                description,
                leg.start.likely,
                leg.end.likely,
                leg.end.earliest,
                leg.end.latest,
                state,
            )
        )

    current = next((s for s in steps if s.state is StepState.CURRENT), None)
    if current:
        current_title = current.title
    elif estimate.pickup.likely <= today:
        current_title = "Ready for pickup, or very close"
    elif steps and today < steps[0].start:
        current_title = "Not shipped yet"
    else:
        current_title = "Pickup booked"

    return Timeline(
        steps=steps,
        pickup_earliest=estimate.pickup.earliest,
        pickup_likely=estimate.pickup.likely,
        pickup_latest=estimate.pickup.latest,
        days_to_pickup=max((estimate.pickup.likely - today).days, 0),
        current_title=current_title,
        confidence=estimate.confidence.value,
        based_on=BASED_ON_LABELS[estimate.based_on],
        dealer_work_days=config.dealer_work_days,
        assumptions=_assumptions(config, country, china, region),
        notes=estimate.notes,
        progress=build_progress(steps, estimate.pickup.likely, today),
    )
