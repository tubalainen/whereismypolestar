"""Issue #8: English, Swedish and Norwegian (bokmål), chosen by the browser or the switcher."""

import json
import re
import string
from datetime import UTC, date, datetime, timedelta
from html import unescape
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import main as main_module
from app.ais.matching import CHECKPOINTS, EUROPE_DESTINATIONS
from app.ais.messages import PositionUpdate, VoyageUpdate
from app.ais.store import AisStore
from app.estimate.engine import load_config
from app.i18n import LANGUAGES, Msg, catalog, from_accept_language, pick_language, translator
from app.main import app, today
from app.schedule import ScheduleStore, parse_search
from app.uecc import NordicCall, ShortSeaSailing, UeccStore

APP = Path(__file__).parent.parent / "app"
TEMPLATES = sorted((APP / "templates").glob("*.html"))
SUV = "polestar-4-suv"
OTHERS = [lang for lang in LANGUAGES if lang != "en"]


def placeholders(value) -> set[str]:
    if isinstance(value, dict):
        return set().union(*(placeholders(v) for v in value.values()))
    if isinstance(value, list):
        return set()
    return {name for _, name, _, _ in string.Formatter().parse(value) if name}


# --- the catalogs ------------------------------------------------------------------------


@pytest.mark.parametrize("lang", OTHERS)
def test_every_key_exists_in_every_language(lang):
    english, other = catalog("en"), catalog(lang)
    assert sorted(set(english) - set(other)) == [], f"missing in {lang}.toml"
    assert sorted(set(other) - set(english)) == [], f"not in en.toml, only in {lang}.toml"


@pytest.mark.parametrize("lang", OTHERS)
def test_translations_have_the_same_shape_and_placeholders(lang):
    english, other = catalog("en"), catalog(lang)
    for key, value in english.items():
        assert type(other[key]) is type(value), key
        if isinstance(value, dict):
            assert set(other[key]) == set(value), key
        if isinstance(value, list):
            assert len(other[key]) == len(value), key
        assert placeholders(other[key]) == placeholders(value), key


def test_date_tables_are_complete():
    for lang in LANGUAGES:
        assert len(catalog(lang)["date.weekdays"]) == 7
        assert len(catalog(lang)["date.months"]) == 12


def test_keys_used_in_templates_and_code_exist():
    used = set()
    for path in TEMPLATES:
        used |= set(re.findall(r"""_\("([\w.]+)"\s*[,)]""", path.read_text(encoding="utf-8")))
    for path in APP.rglob("*.py"):
        used |= set(re.findall(r"""Msg\(\s*"([\w.]+)"\s*[,)]""", path.read_text(encoding="utf-8")))
    # Keys built from data.
    used |= {f"checkpoint.{cp.name}" for cp in CHECKPOINTS}
    used |= {f"route.{name}" for name in ("cape", "suez")}
    used |= {f"country.{code}" for code in ("SE", "NO", "KR", "CN")}
    used |= {f"language.{lang}" for lang in LANGUAGES}
    used |= {f"place.{name}" for name in places()}
    for level in ("high", "medium", "low"):
        used |= {f"confidence.{level}", f"confidence_lower.{level}"}
        used.add(f"ship.confidence_badge.{level}")
    assert len(used) > 100
    assert sorted(used - set(catalog("en"))) == []


def places() -> set[str]:
    """Port and destination names the pages show, by their English name."""
    return {p.name for p in load_config().ports.values()} | set(EUROPE_DESTINATIONS.values())


def test_port_and_destination_names_are_translated_and_english_keeps_the_data_name():
    for name in places():
        assert catalog("en")[f"place.{name}"] == name
    assert translator("sv")(Msg("place.Gothenburg")) == "Göteborg"


# Text that is the same in every language: the app's name, codes and units.
ALLOWED_WORDS = {"VIN", "AIS"}


def literal_text(source: str) -> list[str]:
    """Words a template shows that do not come from a translation: text between tags and
    the values of attributes people see or hear."""
    source = re.sub(r"\{#.*?#\}|\{%.*?%\}|\{\{.*?\}\}", " ", source, flags=re.S)
    attributes = re.findall(r"""\s(?:alt|title|aria-label|placeholder|label)="([^"]*)\"""", source)
    text = re.sub(r"<[^>]*>", " ", source)
    words = re.findall(r"[^\W\d_]{2,}", " ".join([text, *attributes]))
    return [w for w in words if w not in ALLOWED_WORDS]


@pytest.mark.parametrize("path", TEMPLATES, ids=lambda p: p.name)
def test_templates_have_no_hardcoded_text(path):
    assert literal_text(path.read_text(encoding="utf-8")) == []


def test_map_script_has_no_texts_of_its_own():
    script = (APP / "static" / "map.js").read_text(encoding="utf-8")
    code = re.sub(r"//.*", "", script).replace('"use strict"', "")
    strings = re.findall(r'"([^"]*)"', code)
    assert [s for s in strings if re.search(r"[A-Za-z]{2,} [A-Za-z]{2,}", s)] == []


# --- formatting --------------------------------------------------------------------------


def test_dates_per_language():
    day = date(2027, 1, 15)
    assert translator("en").long_date(day) == "Fri 15 Jan 2027"
    assert translator("sv").long_date(day) == "fre 15 jan 2027"
    assert translator("nb").long_date(day) == "fre. 15. jan. 2027"
    assert translator("nb").short_date(date(2026, 11, 2)) == "2. nov."


def test_numbers_and_positions_per_language():
    assert translator("en").number(17.25) == "17.2"
    assert translator("sv").number(17.25) == "17,2"
    assert translator("sv").position(51.335, 3.205) == "51,3° N, 3,2° Ö"
    assert translator("nb").position(-34.36, -18.47) == "34,4° S, 18,5° V"


def test_a_message_is_english_text_that_renders_in_any_language():
    msg = Msg("reason.after_loading_date", count=2)
    assert msg == "2 days after your loading date"
    assert translator("sv")(msg) == "2 dagar efter ditt lastningsdatum"
    assert translator("nb")(Msg("reason.after_loading_date", count=1)) == (
        "1 dag etter lastedatoen din"
    )


def test_nested_messages_and_lower_case_follow_the_language():
    later, earlier = Msg("milestones.loaded_on_ship.label"), Msg("milestones.order.label")
    msg = Msg("errors.out_of_order", later=later, earlier=earlier)
    assert msg == "Loaded on ship cannot be before order date."
    assert translator("sv")(msg) == "Lastad på fartyg kan inte vara före orderdatum."


def test_markup_keys_escape_their_parameters():
    html = translator("en")("ship.next_check_html", place="<script>", date="1 Dec")
    assert "<strong>&lt;script&gt;</strong>" in html


# --- choosing the language -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("header", "lang"),
    [
        ("sv-SE,sv;q=0.9,en-US;q=0.8,en;q=0.7", "sv"),
        ("nb-NO,nb;q=0.9", "nb"),
        ("no", "nb"),
        ("nn-NO", "nb"),
        ("en-GB,en;q=0.9,sv;q=0.8", "en"),
        ("de-DE,de;q=0.9,sv;q=0.5", "sv"),
        ("en;q=0.2, nb;q=0.8", "nb"),
        ("de-DE,fr", "en"),
        ("", "en"),
        (None, "en"),
        ("sv;q=abc,;;,=,nb;q=", "en"),
        ("*", "en"),
    ],
)
def test_language_from_accept_language(header, lang):
    assert from_accept_language(header) == lang


def test_cookie_wins_over_the_browser_and_bad_cookies_are_ignored():
    assert pick_language("nb", "sv-SE") == "nb"
    assert pick_language("de", "sv-SE") == "sv"
    assert pick_language(None, None) == "en"


@pytest.fixture
def client():
    return TestClient(app)


@pytest.mark.parametrize("lang", LANGUAGES)
def test_pages_set_html_lang(client, lang):
    client.cookies.set("lang", lang)
    for path in ("/", "/how-it-works"):
        assert f'<html lang="{lang}">' in client.get(path).text


def test_browser_language_picks_the_page_language(client):
    html = client.get("/", headers={"Accept-Language": "sv-SE,sv;q=0.9"}).text
    assert '<html lang="sv">' in html
    assert "Din bil och dina datum" in html
    assert "Your car and dates" not in html
    assert '<html lang="en">' in client.get("/", headers={"Accept-Language": "fr"}).text


def test_switcher_remembers_the_choice_in_a_cookie(client):
    response = client.get("/lang/nb?next=/how-it-works", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/how-it-works"
    cookie = response.headers["set-cookie"]
    assert cookie.startswith("lang=nb;") and "Max-Age=" in cookie and "SameSite=lax" in cookie
    html = client.get("/how-it-works", headers={"Accept-Language": "sv"}).text
    assert '<html lang="nb">' in html and "Slik beregner vi" in html


def test_switcher_only_goes_back_to_known_pages(client):
    for target in ("https://example.com/", "//example.com", "/estimate", "/static/x"):
        response = client.get(f"/lang/sv?next={target}", follow_redirects=False)
        assert response.headers["location"] == "/"
    assert client.get("/lang/de", follow_redirects=False).status_code == 404


def test_every_page_links_to_every_language(client):
    html = client.get("/").text
    for lang in LANGUAGES:
        assert f'href="/lang/{lang}?next=/"' in html
    assert 'aria-current="true">English</a>' in html


def test_no_cookie_is_set_without_using_the_switcher(client):
    assert "set-cookie" not in client.get("/", headers={"Accept-Language": "sv"}).headers


# --- no English left on translated pages ---------------------------------------------------


def english_fragments(lang: str) -> set[str]:
    """Pieces of English catalog text that a page in `lang` must not show."""
    english, other = catalog("en"), catalog(lang)
    fragments = set()
    for key, value in english.items():
        if value == other[key] or key.startswith(("language.", "checkpoint.")):
            continue
        texts = value.values() if isinstance(value, dict) else [value]
        for text in texts:
            if isinstance(text, str):
                for part in re.split(r"\{[^}]*\}|<[^>]*>", text):
                    if len(part.strip()) >= 14:
                        fragments.add(unescape(part.strip()))
    return fragments


def visible_text(html: str) -> str:
    html = re.sub(r"<script[^>]*>.*?</script>", " ", html, flags=re.S)
    attributes = " ".join(
        re.findall(r'(?:alt|title|aria-label|placeholder|label|content)="([^"]*)"', html)
    )
    return unescape(re.sub(r"<[^>]*>", " ", html) + " " + attributes)


def assert_no_english(pages: dict, lang: str) -> None:
    fragments = english_fragments(lang)
    for name, response in pages.items():
        text = visible_text(response.text)
        leaks = sorted(f for f in fragments if f in text)
        assert leaks == [], f"{name} in {lang}"
        assert "Gothenburg" not in text, f"{name} in {lang}"
        assert ".." not in text.replace("...", ""), f"{name} in {lang}"


MMSI = 257916000
SINGAPORE = (1.2, 103.9)
BERTH = (51.335, 3.205)


@pytest.fixture
def stores(monkeypatch):
    ais = AisStore(":memory:", min_interval=timedelta(0))
    uecc = UeccStore(":memory:")
    issued = date(2026, 11, 6)
    calls = [("Gothenburg", "SE", 4), ("Drammen", "NO", 5)]
    uecc.save(
        [
            ShortSeaSailing(
                "AUTO ECO",
                f"V{n}",
                date(2026, 12, 1) + timedelta(days=7 * n),
                tuple(
                    NordicCall(
                        port, country, date(2026, 12, 1) + timedelta(days=7 * n + days), n > 2
                    )
                    for port, country, days in calls
                ),
                issued=issued,
            )
            for n in range(10)
        ],
        issued,
        datetime(2026, 11, 7, tzinfo=UTC),
    )
    app.dependency_overrides[today] = lambda: date(2026, 11, 30)
    monkeypatch.setattr(main_module, "open_store", lambda: ais)
    monkeypatch.setattr(main_module, "open_schedule", lambda: None)
    monkeypatch.setattr(main_module, "open_uecc", lambda: uecc)
    yield ais
    app.dependency_overrides.clear()
    ais.close()
    uecc.db.close()


def add_ships(ais):
    """Two ships that left Korea on 2 Nov and passed Singapore, and one that left on 1 Oct
    and has arrived in Zeebrugge."""
    singapore = CHECKPOINTS[0]
    for i, (mmsi, name) in enumerate([(MMSI, "HOEGH AUSTRALIS"), (370567000, "MORNING LINDA")]):
        passed = datetime(2026, 11, 2 + i, 12, tzinfo=UTC) + singapore.sailing_time("cape")
        ais.add(PositionUpdate(mmsi, passed, *SINGAPORE, 17.0, 250, None, 0))
        ais.add(VoyageUpdate(mmsi, passed, name, None, "BEZEE" if i == 0 else "", None))
    arrived = 311000999
    passed = datetime(2026, 10, 1, 12, tzinfo=UTC) + singapore.sailing_time("cape")
    ais.add(VoyageUpdate(arrived, passed, "GRANDE EUROPA", None, "BEZEE", None))
    ais.add(PositionUpdate(arrived, passed, *SINGAPORE, 17.0, 250, None, 0))
    for hour in (2, 3):
        when = datetime(2026, 11, 20, hour, tzinfo=UTC)
        ais.add(PositionUpdate(arrived, when, *BERTH, 0.0, 0, None, 0))


FORMS = {
    "errors": {
        "model": "",
        "city": "Copenhagen",
        "order": "2026-11-10",
        "loaded_on_ship": "2026-11-01",
        "registration": "2020-01-01",
        "vin": "ABC",
    },
    "bad_vin": {"model": SUV, "city": "Oslo", "order": "x", "vin": "WVWZZZ1JZXW000001"},
    "future": {
        "model": SUV,
        "city": "Oslo",
        "production": "2027-05-01",
        "handover_appointment": "2028-05-01",
    },
    "ships": {"model": SUV, "city": "Malmö", "loaded_on_ship": "2026-11-02"},
    "arrived_nordic_se": {"model": SUV, "city": "Göteborg", "loaded_on_ship": "2026-10-01"},
    "arrived_nordic_no": {"model": SUV, "city": "Tromsø", "loaded_on_ship": "2026-10-01"},
    "not_found_yet": {"model": SUV, "city": "Malmö", "loaded_on_ship": "2026-11-28"},
    "passed_points": {"model": SUV, "city": "Bergen", "loaded_on_ship": "2026-09-01"},
    "order_only": {"model": SUV, "city": "Malmö", "order": "2026-11-01"},
    "registration": {"model": SUV, "city": "Oslo", "registration": "2026-11-28"},
    "appointment": {"model": SUV, "city": "Malmö", "handover_appointment": "2026-12-10"},
    "hangzhou": {
        "model": SUV,
        "city": "Malmö",
        "loaded_on_ship": "2026-11-02",
        "vin": "YSMYKEAE1RF000001",
    },
    "luqiao": {
        "model": SUV,
        "city": "Malmö",
        "loaded_on_ship": "2026-11-02",
        "vin": "YSMYKEAE1RL000001",
    },
}


@pytest.mark.parametrize("lang", OTHERS)
def test_translated_pages_show_no_english(stores, lang):
    add_ships(stores)
    client = TestClient(app, cookies={"lang": lang})
    pages = {"/": client.get("/"), "/how-it-works": client.get("/how-it-works")}
    pages |= {name: client.post("/estimate", data=form) for name, form in FORMS.items()}
    assert {
        name: r.status_code for name, r in pages.items() if r.status_code not in (200, 422)
    } == {}
    assert_no_english(pages, lang)
    # The scenarios reach the parts of the page they are there for.
    ships = visible_text(pages["ships"].text)
    assert "HOEGH AUSTRALIS" in ships and "MORNING LINDA" in ships
    assert "AUTO ECO" in visible_text(pages["arrived_nordic_se"].text)
    assert "GRANDE EUROPA" in visible_text(pages["arrived_nordic_no"].text)


def test_map_texts_follow_the_language(stores):
    add_ships(stores)
    client = TestClient(app, cookies={"lang": "sv"})
    html = client.post("/estimate", data=FORMS["ships"]).text
    raw = re.search(r'<script type="application/json" id="map-data">(.*?)</script>', html, re.S)
    data = json.loads(raw.group(1))
    assert data["startLabel"] == "Lastning i Sydkorea"
    assert data["labels"]["open_vesselfinder"] == "Öppna i VesselFinder"
    assert data["labels"]["on_vesselfinder"] == "{name} på VesselFinder"


def test_swedish_result_uses_swedish_dates_and_numbers(stores):
    add_ships(stores)
    client = TestClient(app, cookies={"lang": "sv"})
    html = client.post("/estimate", data=FORMS["ships"]).text
    assert "Beräknad hämtning" in html
    assert re.search(r"(mån|tis|ons|tors|fre|lör|sön) \d{1,2} [a-zåäö]{3} 20\d\d", html)
    assert re.search(r"\d+,\d knop", html)


def test_sentences_ending_in_a_norwegian_date_get_one_full_stop():
    # "18. des." already ends with a full stop: the page must not add a second one.
    nb, en = translator("nb"), translator("en")
    reason = Msg("reason.was_in", name="TRAVIATA", port="Masan", when=date(2026, 12, 18))
    assert nb.sentence(nb(reason)) == "TRAVIATA lå i Masan 18. des."
    assert en.sentence(en(reason)) == "TRAVIATA was in Masan 18 Dec."


def schedule_fixture(name: str) -> dict:
    path = Path(__file__).parent / "fixtures" / f"schedule_{name}.json"
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture
def schedule(monkeypatch):
    store = ScheduleStore(":memory:")
    store.save(
        parse_search("eukor", schedule_fixture("eukor"))
        + parse_search("walwil", schedule_fixture("walwil"))
        + parse_search("walwil", schedule_fixture("walwil_shanghai"), "CNSHG"),
        datetime(2026, 12, 2, 8, tzinfo=UTC),
    )
    app.dependency_overrides[today] = lambda: date(2026, 11, 30)
    monkeypatch.setattr(main_module, "open_store", lambda: None)
    monkeypatch.setattr(main_module, "open_schedule", lambda: store)
    monkeypatch.setattr(main_module, "open_uecc", lambda: None)
    yield store
    app.dependency_overrides.clear()


SCHEDULE_FORMS = {
    "korea_oct": {"model": SUV, "city": "Malmö", "loaded_on_ship": "2026-10-16"},
    "korea_nov": {"model": SUV, "city": "Oslo", "loaded_on_ship": "2026-11-02"},
    "hangzhou": {
        "model": "polestar-4",
        "city": "Oslo",
        "loaded_on_ship": "2026-11-13",
        "vin": "YSRYKEAE1SF000123",
    },
}


@pytest.mark.parametrize("lang", OTHERS)
def test_ships_from_the_carrier_schedules_in_every_language(schedule, lang):
    client = TestClient(app, cookies={"lang": lang})
    pages = {name: client.post("/estimate", data=form) for name, form in SCHEDULE_FORMS.items()}
    assert all(r.status_code == 200 for r in pages.values())
    assert "THERMOPYLAE" in pages["hangzhou"].text
    assert "MORNING PRIDE" in pages["korea_oct"].text
    assert_no_english(pages, lang)
