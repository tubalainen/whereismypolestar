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


# Theme tokens and contrast (#9)

ROOT_BLOCK = re.search(r":root\s*\{([^}]*)\}", CSS).group(1)
DARK_BLOCK = re.search(r"prefers-color-scheme:\s*dark\)\s*\{\s*:root\s*\{([^}]*)\}", CSS).group(1)


def tokens(block: str) -> dict[str, str]:
    return {name: value.strip() for name, value in re.findall(r"(--[\w-]+)\s*:\s*([^;]+);", block)}


LIGHT = tokens(ROOT_BLOCK)
DARK = {**LIGHT, **tokens(DARK_BLOCK)}


def luminance(hex_colour: str) -> float:
    h = hex_colour.lstrip("#")
    channels = [int(h[i : i + 2], 16) / 255 for i in (0, 2, 4)]
    linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast(a: str, b: str) -> float:
    high, low = sorted((luminance(a), luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def surface(theme: dict[str, str]) -> str:
    # --surface is 4 % --fg mixed into --bg.
    fg, bg = theme["--fg"].lstrip("#"), theme["--bg"].lstrip("#")
    mixed = [
        round(int(fg[i : i + 2], 16) * 0.04 + int(bg[i : i + 2], 16) * 0.96) for i in (0, 2, 4)
    ]
    return "#" + "".join(f"{c:02x}" for c in mixed)


def test_colour_and_spacing_tokens_exist():
    for name in ("--bg", "--fg", "--muted", "--accent", "--accent-text", "--surface", "--line"):
        assert name in LIGHT, name
    dark = tokens(DARK_BLOCK)
    for name in ("--bg", "--fg", "--muted", "--accent", "--accent-text", "--ok", "--danger"):
        assert name in dark, f"{name} needs a dark variant"
    assert {f"--space-{n}" for n in range(1, 9)} <= LIGHT.keys()


def test_rules_use_tokens_not_fixed_colours():
    # Hex colours live in the token blocks. Outside them only white is allowed: the ship
    # marker in the map legend mirrors the white ship dot on the map.
    rest = CSS.replace(ROOT_BLOCK, "").replace(DARK_BLOCK, "")
    fixed = set(re.findall(r"#[0-9a-fA-F]{3,6}\b", rest)) - {"#fff"}
    assert not fixed, f"use a token instead of {sorted(fixed)}"


TEXT = ("--fg", "--muted", "--accent-text", "--ok", "--danger")
GRAPHICS = ("--accent", "--control")


def test_text_meets_wcag_aa_in_both_modes():
    for theme in (LIGHT, DARK):
        for background in (theme["--bg"], surface(theme)):
            for name in TEXT:
                ratio = contrast(theme[name], background)
                assert ratio >= 4.5, f"{name} {theme[name]} on {background}: {ratio:.2f}"
            for name in GRAPHICS:
                ratio = contrast(theme[name], background)
                assert ratio >= 3, f"{name} {theme[name]} on {background}: {ratio:.2f}"


def test_map_popup_links_are_readable_on_white():
    assert contrast(LIGHT["--popup-link"], "#ffffff") >= 4.5
