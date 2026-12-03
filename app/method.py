"""What the "How we calculate" page shows: each step and its time, from legs.toml.

The numbers come from the same config the estimate uses, so the page never drifts from it.
"""

from dataclasses import dataclass

from app.ais.matching import CHECKPOINTS
from app.estimate.engine import Config, Days, Leg, load_config
from app.timeline import COUNTRY_NAMES


@dataclass(frozen=True)
class MethodStep:
    title: str
    text: str
    days: tuple[int, int, int] | None  # [shortest, typical, longest] calendar days


@dataclass(frozen=True)
class CountryRoute:
    name: str
    ports: str
    steps: list[MethodStep]


def _route_name(config: Config) -> str:
    return "around the Cape of Good Hope" if config.sea_route == "cape" else "through Suez"


def method_steps(config: Config) -> list[MethodStep]:
    """The steps from the factory to Zeebrugge, the same for every country."""
    legs = config.legs
    return [
        MethodStep(
            "Production and waiting for a ship",
            "Only used when you have not entered a loading date. Counted from your order "
            "date, or from the production date when you have one (shorter, see below).",
            legs["order_to_loaded"],
        ),
        MethodStep(
            "From production to the ship",
            "Used instead of the step above when you have entered the production date.",
            legs["production_to_loaded"],
        ),
        MethodStep(
            "Loading and departure",
            "From the day the car is loaded until the car carrier leaves the port.",
            legs["loaded_to_departure"],
        ),
        MethodStep(
            "At sea from South Korea to Zeebrugge",
            f"Car carriers sail {_route_name(config)} to Zeebrugge in Belgium. When we find "
            "the likely ship in live ship tracking data, its own arrival replaces this time.",
            legs[f"sea_{config.sea_route}"],
        ),
        MethodStep(
            "At sea from China to Zeebrugge",
            "For cars built in China. Taken from the carriers' schedules for direct sailings "
            "from Shanghai.",
            legs["sea_china"],
        ),
        MethodStep(
            "Preparation in Zeebrugge",
            "The car is unloaded and prepared at Polestar's processing centre in Belgium.",
            legs["zeebrugge_processing"],
        ),
    ]


def _truck_steps(config: Config, country: str, whole_country: Days) -> list[MethodStep]:
    """One truck step, or one per region where the time depends on the region (#55)."""
    regions = config.regions(country)
    if not regions:
        return [
            MethodStep(
                "By truck to the handover point",
                "From the port to where you pick up the car.",
                whole_country,
            )
        ]
    return [
        MethodStep(
            f"By truck to the handover point: {region}",
            "From the port to where you pick up the car, by the city you chose. "
            "Assumed: no public source gives these times.",
            config.after_zeebrugge(country, region)[Leg.TRUCK],
        )
        for region in regions
    ]


def country_routes(config: Config) -> list[CountryRoute]:
    """The steps after Zeebrugge, per country, over all the ports it may use."""
    routes = []
    for country, name in COUNTRY_NAMES.items():
        after = config.after_zeebrugge(country)
        ports = " or ".join(p.name for p in config.ports_for(country))
        routes.append(
            CountryRoute(
                name,
                ports,
                [
                    MethodStep(
                        f"By ship to {name}",
                        "Waiting in Zeebrugge for a sailing, then the crossing. When the "
                        "short-sea schedule has a sailing the car can catch, its arrival "
                        "date is used instead.",
                        after[Leg.SHORT_SEA],
                    ),
                    MethodStep(
                        "In port",
                        "Unloading, storage and waiting for a truck.",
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
        "checkpoints": [cp.name for cp in CHECKPOINTS if config.sea_route in cp.routes],
    }
