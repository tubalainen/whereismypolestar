"""Sea route geometry: distances, a point a given fraction along the route, and how far a
ship still has to go from its live position."""

import math
import tomllib
from dataclasses import dataclass
from functools import cache
from pathlib import Path

ROUTES_PATH = Path(__file__).with_name("routes.toml")
EARTH_NM = 3440.065  # Earth radius in nautical miles

Point = tuple[float, float]


def distance_nm(a: Point, b: Point) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = (
        math.sin((lat2 - lat1) / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    )
    return 2 * EARTH_NM * math.asin(math.sqrt(h))


@dataclass(frozen=True)
class Route:
    name: str
    points: tuple[Point, ...]

    @property
    def length_nm(self) -> float:
        return sum(distance_nm(a, b) for a, b in zip(self.points, self.points[1:], strict=False))

    def point_at(self, fraction: float) -> Point:
        """The point `fraction` (0..1) of the way along the route, by distance."""
        if fraction <= 0:
            return self.points[0]
        if fraction >= 1:
            return self.points[-1]
        target = fraction * self.length_nm
        for a, b in zip(self.points, self.points[1:], strict=False):
            leg = distance_nm(a, b)
            if target <= leg:
                t = target / leg if leg else 0.0
                return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
            target -= leg
        return self.points[-1]

    def split_at(self, fraction: float) -> tuple[list[Point], list[Point]]:
        """The route before and after the point at `fraction` (both include that point)."""
        here = self.point_at(fraction)
        target = min(max(fraction, 0.0), 1.0) * self.length_nm
        done: list[Point] = [self.points[0]]
        for i, (a, b) in enumerate(zip(self.points, self.points[1:], strict=False)):
            leg = distance_nm(a, b)
            if target <= leg:
                return done + [here], [here, *self.points[i + 1 :]]
            done.append(b)
            target -= leg
        return list(self.points), [self.points[-1]]

    def remaining_nm(self, position: Point) -> float:
        """Distance left to the end, from the route segment closest to `position`."""
        best_i, best_d = 0, float("inf")
        for i, p in enumerate(self.points):
            d = distance_nm(position, p)
            if d < best_d:
                best_i, best_d = i, d
        # Go to the next waypoint unless we are past the closest one already.
        nxt = min(best_i + 1, len(self.points) - 1)
        if best_i > 0 and distance_nm(position, self.points[nxt]) > distance_nm(
            self.points[best_i], self.points[nxt]
        ):
            nxt = best_i
        rest = sum(
            distance_nm(a, b)
            for a, b in zip(self.points[nxt:], self.points[nxt + 1 :], strict=False)
        )
        return distance_nm(position, self.points[nxt]) + rest


@cache
def load_route(name: str, path: Path = ROUTES_PATH) -> Route:
    with path.open("rb") as f:
        raw = tomllib.load(f)
    return Route(name, tuple((float(lat), float(lon)) for lat, lon in raw[name]))
