"""Translations: English (default), Swedish and Norwegian bokmål (#8).

Every text the user sees lives in `app/locales/<lang>.toml`. Templates call `_("key", ...)`.
Python code that builds texts returns a `Msg`: a str holding the English text (so logs and
tests read naturally) that also carries its key and parameters, so a template can render
it again in the visitor's language with `_(msg)`.

Catalog values are `str.format` patterns. A value can also be a table `{ one, other }`,
picked by the `count` parameter. Keys ending in `_html` hold markup: the catalog text is
trusted, every parameter is escaped. Parameters are formatted per language: a date as a
short date ("15 Jan"), a float with the language's decimal sign, a `Msg` in the same
language, a list joined with ", " and an `Either` joined with " or ". A `{name:lower}`
placeholder puts the parameter in lower case.
"""

import tomllib
from dataclasses import dataclass
from datetime import date, datetime
from functools import cache
from pathlib import Path

from markupsafe import Markup

LOCALES_DIR = Path(__file__).parent / "locales"
LANGUAGES = ("en", "sv", "nb")
DEFAULT_LANGUAGE = "en"
COOKIE_NAME = "lang"
# Language tags from Accept-Language and the language they get.
_ALIASES = {"en": "en", "sv": "sv", "nb": "nb", "no": "nb", "nn": "nb"}

type Value = str | list[str] | dict[str, str]


def _flatten(table: dict, prefix: str = "") -> dict[str, Value]:
    flat: dict[str, Value] = {}
    for key, value in table.items():
        name = f"{prefix}{key}"
        if isinstance(value, dict) and set(value) != {"one", "other"}:
            flat |= _flatten(value, f"{name}.")
        else:
            flat[name] = value
    return flat


@cache
def catalog(lang: str) -> dict[str, Value]:
    """The language's texts by dotted key."""
    with (LOCALES_DIR / f"{lang}.toml").open("rb") as f:
        return _flatten(tomllib.load(f))


class Either(tuple):
    """Names joined with the language's "or", e.g. "Wallhamn or Malmö"."""


class _Text(str):
    """A rendered parameter; `{name:lower}` gives it in lower case."""

    def __format__(self, spec: str) -> str:
        return self.lower() if spec == "lower" else format(str(self), spec)


class Msg(str):
    """A text with its key and parameters; its str value is the English text."""

    key: str
    params: dict

    def __new__(cls, key: str, /, **params: object) -> Msg:
        text = super().__new__(cls, translator(DEFAULT_LANGUAGE).render(key, params))
        text.key, text.params = key, params
        return text


def place(name: str) -> Msg:
    """A port or city by its English name, e.g. "Gothenburg" (Göteborg in sv and nb)."""
    return Msg(f"place.{name}")


@dataclass(frozen=True)
class Translator:
    lang: str

    def __call__(self, key: str, /, **params: object) -> str:
        """`_("key", name=...)` in templates; `_(msg)` renders a Msg in this language."""
        if isinstance(key, Msg):
            return self.render(key.key, key.params)
        return self.render(key, params)

    def text(self, key: str) -> Value:
        return catalog(self.lang)[key]

    def render(self, key: str, params: dict) -> str:
        pattern = self.text(key)
        if isinstance(pattern, dict):
            pattern = pattern["one" if params.get("count") == 1 else "other"]
        args = {name: _Text(self.param(value)) for name, value in params.items()}
        if key.endswith("_html"):
            return Markup(pattern).format(**args)
        return pattern.format(**args)

    def param(self, value: object) -> str:
        """A value in this language; text that is not a Msg (a ship's name) stays as it is."""
        if isinstance(value, Msg):
            return self(value)
        if isinstance(value, datetime):
            return self.short_date(value.date())
        if isinstance(value, date):
            return self.short_date(value)
        if isinstance(value, float):
            return self.number(value)
        if isinstance(value, Either):
            return self.text("common.or").join(self.param(v) for v in value)
        if isinstance(value, list | tuple):
            return ", ".join(self.param(v) for v in value)
        return str(value)

    def _date(self, pattern_key: str, day: date) -> str:
        return self.text(pattern_key).format(
            weekday=self.text("date.weekdays")[day.weekday()],
            day=day.day,
            month=self.text("date.months")[day.month - 1],
            year=day.year,
        )

    def long_date(self, day: date) -> str:
        """For example "Fri 15 Jan 2027", "fre 15 jan. 2027"."""
        return self._date("date.long", day)

    def short_date(self, day: date) -> str:
        """For example "15 Jan", "15. jan."."""
        return self._date("date.short", day)

    def sentence(self, text: str) -> str:
        """The text with a full stop, unless it already ends with one (e.g. "18. des.")."""
        return text if text.endswith(".") else f"{text}."

    def number(self, value: float, decimals: int = 1) -> str:
        return f"{value:.{decimals}f}".replace(".", self.text("number.decimal"))

    def position(self, lat: float, lon: float) -> str:
        """For example "51.3° N, 3.2° E": a readable latitude and longitude (#59)."""
        ns = self.text("compass.north" if lat >= 0 else "compass.south")
        ew = self.text("compass.east" if lon >= 0 else "compass.west")
        return f"{self.number(abs(lat))}° {ns}, {self.number(abs(lon))}° {ew}"


@cache
def translator(lang: str) -> Translator:
    return Translator(lang if lang in LANGUAGES else DEFAULT_LANGUAGE)


def from_accept_language(header: str | None) -> str:
    """The supported language the browser prefers most, or English."""
    best, best_q = DEFAULT_LANGUAGE, 0.0
    for part in (header or "").split(","):
        tag, *options = part.strip().split(";")
        lang = _ALIASES.get(tag.strip().lower().split("-")[0])
        q = 1.0
        for option in options:
            name, _, value = option.strip().partition("=")
            if name == "q":
                try:
                    q = float(value)
                except ValueError:
                    q = 0.0
        if lang and q > best_q:
            best, best_q = lang, q
    return best


def pick_language(cookie: str | None, accept_language: str | None) -> str:
    """The language chosen with the switcher, else the browser's preference."""
    if cookie in LANGUAGES:
        return cookie
    return from_accept_language(accept_language)
