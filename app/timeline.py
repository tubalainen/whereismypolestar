"""Turn an Estimate into what the result page shows: steps, the current stage and the pickup."""

from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from app.estimate.engine import Config, Estimate, Leg, load_config
from app.i18n import Either, Msg, place

COUNTRY_NAMES = {"SE": Msg("country.SE"), "NO": Msg("country.NO")}

RESEARCH_URL = "https://github.com/tubalainen/whereismypolestar/blob/main/docs/shipping-research.md"

BASED_ON_LABELS = {
    name: Msg(f"based_on.{name}")
    for name in ("order", "production", "loaded_on_ship", "registration", "handover_appointment")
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


def _texts(leg: Leg, country: str, config: Config, china: bool = False) -> tuple[Msg, Msg]:
    country_name = COUNTRY_NAMES[country]
    ports = Either(place(port.name) for port in config.ports_for(country))
    where = Msg("country.CN") if china else Msg("country.KR")
    if leg is Leg.BEFORE_SHIP:
        return (
            Msg("timeline.before_ship.title"),
            Msg("timeline.before_ship.china" if china else "timeline.before_ship.korea"),
        )
    if leg is Leg.LOADING:
        return Msg("timeline.loading.title", where=where), Msg("timeline.loading.text")
    if leg is Leg.SEA:
        return Msg("timeline.sea.title"), Msg("timeline.sea.text", where=where)
    if leg is Leg.ZEEBRUGGE:
        return Msg("timeline.zeebrugge.title"), Msg("timeline.zeebrugge.text")
    if leg is Leg.SHORT_SEA:
        return (
            Msg("timeline.short_sea.title", country=country_name),
            Msg("timeline.short_sea.text", ports=ports),
        )
    if leg is Leg.NORDIC_PORT:
        return (
            Msg("timeline.nordic_port.title", country=country_name),
            Msg("timeline.nordic_port.text", ports=ports),
        )
    if leg is Leg.TRUCK:
        return Msg("timeline.truck.title"), Msg("timeline.truck.text", country=country_name)
    if leg is Leg.INLAND:
        return (
            Msg("timeline.inland.title", country=country_name),
            Msg("timeline.inland.text"),
        )
    return (
        Msg("timeline.dealer.title", days=config.dealer_work_days),
        Msg("timeline.dealer.text"),
    )


def _assumptions(
    config: Config, country: str, china: bool = False, region: str | None = None
) -> list[Msg]:
    def typical(name: str) -> int:
        return config.legs[name][1]

    if china:
        sea_min, sea_typ, sea_max = config.legs["sea_china"]
        sea = Msg("assumptions.sea_china", typical=sea_typ, low=sea_min, high=sea_max)
    else:
        sea_min, sea_typ, sea_max = config.legs[f"sea_{config.sea_route}"]
        sea = Msg(
            "assumptions.sea_korea",
            route=Msg(f"route.{config.sea_route}"),
            typical=sea_typ,
            low=sea_min,
            high=sea_max,
        )
    after = config.after_zeebrugge(country, region)

    def span(leg: Leg) -> Msg:
        low, typ, high = after[leg]
        return Msg("assumptions.span", count=typ, low=low, high=high)

    country_name = COUNTRY_NAMES[country]
    first, *others = config.ports_for(country)
    if others:
        ports = Msg(
            "assumptions.ports_or",
            country=country_name,
            first=place(first.name),
            others=Either(place(p.name) for p in others),
        )
    else:
        ports = Msg("assumptions.ports", country=country_name, first=place(first.name))
    spans = {
        "ports": ports,
        "short_sea": span(Leg.SHORT_SEA),
        "port": span(Leg.NORDIC_PORT),
        "truck": span(Leg.TRUCK),
    }
    return [
        sea,
        Msg("assumptions.zeebrugge", days=typical("zeebrugge_processing")),
        Msg("assumptions.after_region", region=region, **spans)
        if region
        else Msg("assumptions.after", **spans),
        Msg("assumptions.dealer", days=config.dealer_work_days),
        Msg("assumptions.range"),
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
            description = Msg("timeline.sea.arrived", text=description)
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
        current_title = Msg("timeline.current.ready")
    elif steps and today < steps[0].start:
        current_title = Msg("timeline.current.not_shipped")
    else:
        current_title = Msg("timeline.current.booked")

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
