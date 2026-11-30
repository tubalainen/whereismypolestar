"""Stylesheet checks that keep both colour schemes readable."""

import re
from pathlib import Path

CSS = (Path(__file__).parents[1] / "app" / "static" / "style.css").read_text(encoding="utf-8")


def rules_for(selector: str) -> list[str]:
    return [body for sel, body in re.findall(r"([^{}]+)\{([^}]*)\}", CSS) if selector in sel]


def test_dropdown_options_follow_the_theme_colours():
    # Regression for #18: a fixed dark text colour made the options black on black in
    # dark mode. Options must take both colours from the theme.
    bodies = rules_for("option")
    assert bodies, "style.css should style dropdown options"
    for body in bodies:
        colours = re.findall(r"(?<![-\w])(color|background(?:-color)?)\s*:\s*([^;]+)", body)
        assert colours, body
        for _, value in colours:
            assert value.strip().startswith("var(--"), f"fixed colour in option rule: {value}"
    assert any("background" in body for body in bodies)
