"""Shared test setup."""

import pytest


@pytest.fixture(autouse=True)
def isolated_data(monkeypatch, tmp_path):
    """Every test gets an empty data folder, so stored AIS data or a downloaded carrier
    schedule (e.g. on the lab server) never leaks into a test."""
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.delenv("AIS_DB", raising=False)
