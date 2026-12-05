"""Read where a Polestar was built from its VIN (#33).

The 11th character of the VIN is the plant code. These codes were confirmed with the
NHTSA vPIC decoder (2026-12-02). The first three characters (YSM/YSR, Polestar
Performance AB, Sweden) do not show where the car was built.
"""

import re
from dataclasses import dataclass

from app.i18n import Msg


@dataclass(frozen=True)
class Plant:
    code: str
    city: str
    country: str
    country_code: str  # ISO 3166-1 alpha-2

    @property
    def label(self) -> Msg:
        return Msg("plant.label", city=self.city, country=Msg(f"country.{self.country_code}"))


PLANTS = {
    "K": Plant("K", "Busan", "South Korea", "KR"),
    "F": Plant("F", "Hangzhou Bay", "China", "CN"),
    "L": Plant("L", "Luqiao (Taizhou)", "China", "CN"),
    "B": Plant("B", "Chengdu", "China", "CN"),
}
# World manufacturer identifiers used on Polestar cars (NHTSA vPIC, 2026-12-02), plus LPS
# seen on earlier China-built cars.
POLESTAR_WMIS = ("YSM", "YSR", "7SY", "LPS")
VIN_PATTERN = re.compile(r"^[A-HJ-NPR-Z0-9]{17}$")  # 17 characters, never I, O or Q


class VinError(ValueError):
    """The text is not a usable Polestar VIN; the message is shown to the user."""

    def __init__(self, message: Msg) -> None:
        super().__init__(message)
        self.message = message


def normalize(raw: str) -> str:
    return "".join(raw.split()).upper()


def parse_vin(raw: str) -> tuple[str, Plant | None]:
    """The cleaned VIN and its plant (None when the plant code is not known).

    Raises VinError for text that is not a Polestar VIN.
    """
    vin = normalize(raw)
    if len(vin) != 17:
        raise VinError(Msg("errors.vin_length", length=len(vin)))
    if not VIN_PATTERN.match(vin):
        raise VinError(Msg("errors.vin_characters"))
    if not vin.startswith(POLESTAR_WMIS):
        raise VinError(Msg("errors.vin_not_polestar"))
    return vin, PLANTS.get(vin[10])
