"""How long the car has likely stood in Zeebrugge after its ship arrived (#78).

The processing time in Zeebrugge is `zeebrugge_processing` in `legs.toml`: [min, typical,
max] days, read here as a triangular distribution over the day the car is ready. A ready
car leaves on the first short-sea sailing to its country on or after that day (#42), so
each sailing gets the chance of the ready days that lead to it. Without known sailings the
car is counted as leaving on the day it is ready. These are estimates from assumed times,
not measured stays.
"""

from dataclasses import dataclass
from datetime import date, timedelta

Days = tuple[int, int, int]
MIN_SHOWN = 0.02  # sailings less likely than this are left out of the list


@dataclass(frozen=True)
class Departure:
    """One way the car may have left Zeebrugge."""

    vessel: str | None  # None: no known sailing, the day the car is ready
    leaves: date
    days: int  # days in Zeebrugge
    chance: float  # 0..1

    @property
    def percent(self) -> int:
        return round(self.chance * 100)


@dataclass(frozen=True)
class ZeebruggeStay:
    arrived: date
    days_so_far: int  # days since the ship arrived
    likely_days: int  # the median stay
    shortest: int  # 10th percentile
    longest: int  # 90th percentile
    still_there: float  # chance the car has not left yet today
    departures: tuple[Departure, ...]  # by sailing, when sailings are known
    later: float = 0.0  # ready after the last known sailing: on one not in the schedule yet

    @property
    def still_there_percent(self) -> int:
        return round(self.still_there * 100)

    @property
    def later_percent(self) -> int:
        return round(self.later * 100)


def _cdf(x: float, low: int, mode: int, high: int) -> float:
    if x <= low:
        return 0.0
    if x >= high:
        return 1.0
    if x <= mode:
        return (x - low) ** 2 / ((high - low) * (mode - low)) if mode > low else 0.0
    return 1 - (high - x) ** 2 / ((high - low) * (high - mode))


def ready_chances(days: Days) -> dict[int, float]:
    """The chance of each whole day after arrival that the car is ready."""
    low, mode, high = days
    if low == high:
        return {low: 1.0}
    return {
        d: _cdf(d + 0.5, low, mode, high) - _cdf(d - 0.5, low, mode, high)
        for d in range(low, high + 1)
    }


def _percentile(stays: list[tuple[int, float]], q: float) -> int:
    total = 0.0
    for days, chance in sorted(stays):
        total += chance
        if total >= q - 1e-9:
            return days
    return sorted(stays)[-1][0]


def zeebrugge_stay(
    arrived: date, today: date, days: Days, sailings: list[tuple[date, str]] | None = None
) -> ZeebruggeStay:
    """The likely stay of a car whose ship arrived in Zeebrugge on `arrived`.

    `sailings` are (departure from Zeebrugge, vessel) for the car's country.
    """
    ordered = sorted(sailings or [])
    by_departure: dict[tuple[date, str | None], float] = {}
    for ready_day, chance in ready_chances(days).items():
        ready = arrived + timedelta(days=ready_day)
        leaves, vessel = next(((d, v) for d, v in ordered if d >= ready), (ready, None))
        key = (leaves, vessel)
        by_departure[key] = by_departure.get(key, 0.0) + chance
    departures = [
        Departure(vessel, leaves, (leaves - arrived).days, chance)
        for (leaves, vessel), chance in sorted(by_departure.items(), key=lambda i: i[0][0])
    ]
    stays = [(d.days, d.chance) for d in departures]
    return ZeebruggeStay(
        arrived=arrived,
        days_so_far=max((today - arrived).days, 0),
        likely_days=_percentile(stays, 0.5),
        shortest=_percentile(stays, 0.1),
        longest=_percentile(stays, 0.9),
        still_there=sum(d.chance for d in departures if d.leaves > today),
        departures=tuple(d for d in departures if d.vessel is not None and d.chance >= MIN_SHOWN),
        later=sum(d.chance for d in departures if d.vessel is None) if ordered else 0.0,
    )
