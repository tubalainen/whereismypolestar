import tomllib
from pathlib import Path

from fastapi.testclient import TestClient

from app.estimate.engine import load_config
from app.main import app

client = TestClient(app)


def test_healthz_returns_ok():
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_index_shows_name_and_disclaimer():
    response = client.get("/")
    assert response.status_code == 200
    assert "Where is My Polestar?" in response.text
    assert "Not affiliated" in response.text


def test_footer_shows_version_without_github_link():
    with (Path(__file__).parent.parent / "pyproject.toml").open("rb") as f:
        version = tomllib.load(f)["project"]["version"]
    html = client.get("/").text
    footer = html[html.index("<footer") :]
    assert f"Version {version}" in footer
    assert "github" not in footer.lower()


def test_footer_links_to_how_we_calculate():
    footer = client.get("/").text.split("<footer")[1]
    assert 'href="/how-it-works"' in footer


def test_how_it_works_page_shows_the_steps_from_the_config():
    config = load_config()
    response = client.get("/how-it-works")
    assert response.status_code == 200
    html = response.text
    assert "How we calculate" in html
    assert "Not affiliated" in html
    assert f"{config.dealer_work_days} work days" in html
    low, typical, high = config.legs[f"sea_{config.sea_route}"]
    assert f"<td>{typical} days</td><td>{low}–{high} days</td>" in html
    for country in ("Sweden", "Norway"):
        assert f"By ship to {country}" in html


def test_how_it_works_page_shows_truck_times_per_norwegian_region():
    html = client.get("/how-it-works").text
    for region in ("Østlandet", "Sør- og Vestlandet", "Trøndelag", "Nord-Norge"):
        assert f"By truck to the handover point: {region}" in html


def test_page_metadata_says_unofficial():
    # #9: the disclaimer is in the page metadata as well as in the footer.
    for path in ("/", "/how-it-works"):
        html = client.get(path).text
        description = html.split('<meta name="description" content="')[1].split('"')[0].lower()
        assert "unofficial" in description, path
        assert "not affiliated with polestar" in description, path
