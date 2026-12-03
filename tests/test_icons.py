"""The app icon is served and linked for browsers, phones and the README."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app

ROOT = Path(__file__).parents[1]
client = TestClient(app)


@pytest.mark.parametrize(
    ("path", "media_type"),
    [
        ("/favicon.ico", "image/x-icon"),
        ("/static/icons/icon.svg", "image/svg+xml"),
        ("/static/icons/favicon-32.png", "image/png"),
        ("/static/icons/apple-touch-icon.png", "image/png"),
        ("/static/icons/icon-192.png", "image/png"),
        ("/static/icons/icon-512.png", "image/png"),
        ("/static/manifest.webmanifest", "application/manifest+json"),
    ],
)
def test_icon_files_are_served(path, media_type):
    response = client.get(path)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith(media_type)


def test_page_links_the_icons_and_manifest():
    html = client.get("/").text
    for href in (
        'href="/static/icons/icon.svg"',
        'href="/static/icons/favicon-32.png"',
        'rel="apple-touch-icon"',
        'href="/static/manifest.webmanifest"',
    ):
        assert href in html


def test_manifest_icons_exist():
    manifest = json.loads((ROOT / "app/static/manifest.webmanifest").read_text(encoding="utf-8"))
    assert manifest["name"] == "Where is My Polestar?"
    for icon in manifest["icons"]:
        assert (ROOT / "app" / icon["src"].lstrip("/")).exists(), icon["src"]


@pytest.mark.skipif(
    not (ROOT / "README.md").exists(), reason="repository files are not in the Docker image"
)
def test_readme_and_social_preview():
    assert "app/static/icons/icon.svg" in (ROOT / "README.md").read_text(encoding="utf-8")
    assert (ROOT / "docs/social-preview.png").exists()
