"""What the "How we calculate" page shows: each step and its time, from legs.toml.

The numbers come from the same config the estimate uses, so the page never drifts from it.
"""

from dataclasses import dataclass

from app.ais.matching import CHECKPOINTS, checkpoint_name
from app.estimate.engine import Config, Days, Leg, load_config
from app.i18n import Either, Msg, place
from app.timeline import COUNTRY_NAMES


@dataclass(frozen=True)
class MethodStep:
    title: Msg
    text: Msg
    days: tuple[int, int, int] | None  # [shortest, typical, longest] calendar days


@dataclass(frozen=True)
class CountryRoute:
    name: Msg
    ports: Either
    steps: list[MethodStep]


def method_steps(config: Config) -> list[MethodStep]:
    """The steps from the factory to Zeebrugge, the same for every country."""
    legs = config.legs
    return [
        MethodStep(
            Msg("timeline.before_ship.title"),
            Msg("method.steps.order_to_loaded"),
            legs["order_to_loaded"],
        ),
        MethodStep(
            Msg("method.steps.production_to_loaded.title"),
            Msg("method.steps.production_to_loaded.text"),
            legs["production_to_loaded"],
        ),
        MethodStep(
            Msg("method.steps.loading.title"),
            Msg("method.steps.loading.text"),
            legs["loaded_to_departure"],
        ),
        MethodStep(
            Msg("method.steps.sea_korea.title"),
            Msg("method.steps.sea_korea.text", route=Msg(f"route.{config.sea_route}")),
            legs[f"sea_{config.sea_route}"],
        ),
        MethodStep(
            Msg("method.steps.sea_china.title"),
            Msg("method.steps.sea_china.text"),
            legs["sea_china"],
        ),
        MethodStep(
            Msg("timeline.zeebrugge.title"),
            Msg("method.steps.zeebrugge"),
            legs["zeebrugge_processing"],
        ),
    ]


def _truck_steps(config: Config, country: str, whole_country: Days) -> list[MethodStep]:
    """One truck step, or one per region where the time depends on the region (#55)."""
    regions = config.regions(country)
    if not regions:
        return [
            MethodStep(
                Msg("timeline.truck.title"),
                Msg("method.steps.truck"),
                whole_country,
            )
        ]
    return [
        MethodStep(
            Msg("method.steps.truck_region.title", region=region),
            Msg("method.steps.truck_region.text"),
            config.after_zeebrugge(country, region)[Leg.TRUCK],
        )
        for region in regions
    ]


def country_routes(config: Config) -> list[CountryRoute]:
    """The steps after Zeebrugge, per country, over all the ports it may use."""
    routes = []
    for country, name in COUNTRY_NAMES.items():
        after = config.after_zeebrugge(country)
        routes.append(
            CountryRoute(
                name,
                Either(place(p.name) for p in config.ports_for(country)),
                [
                    MethodStep(
                        Msg("timeline.short_sea.title", country=name),
                        Msg("method.steps.short_sea"),
                        after[Leg.SHORT_SEA],
                    ),
                    MethodStep(
                        Msg("method.steps.in_port.title"),
                        Msg("method.steps.in_port.text"),
                        after[Leg.NORDIC_PORT],
                    ),
                    *_truck_steps(config, country, after[Leg.TRUCK]),
                ],
            )
        )
    return routes


def method_context(config: Config | None = None) -> dict:
    config = config or load_config()
    return {
        "steps": method_steps(config),
        "countries": country_routes(config),
        "registration": config.legs["registration_to_handover_point"],
        "dealer_work_days": config.dealer_work_days,
        "checkpoints": [
            checkpoint_name(cp.name) for cp in CHECKPOINTS if config.sea_route in cp.routes
        ],
    }
