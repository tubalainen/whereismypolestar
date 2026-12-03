"""The app's version, read from pyproject.toml so /release only bumps it in one place."""

import tomllib
from functools import cache
from pathlib import Path

PYPROJECT = Path(__file__).resolve().parent.parent / "pyproject.toml"


@cache
def app_version(path: Path = PYPROJECT) -> str:
    """For example "0.3.0"; "dev" when pyproject.toml is missing or has no version."""
    try:
        with path.open("rb") as f:
            return str(tomllib.load(f)["project"]["version"])
    except OSError, KeyError, tomllib.TOMLDecodeError:
        return "dev"
