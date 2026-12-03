"""#41: UECC short-sea schedule parsing, storage and refresh (no live network).

The fixture is the layout text (pypdf, extraction_mode="layout") of a few rows of the
2 Oct 2026 issue: page 1 (North South, another service) and page 3 (Atlantic &
Scandinavia), separated by a form feed.
"""

import logging
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from app import uecc
from app.uecc import (
    NordicCall,
    UeccStore,
    _year_for,
    candidate_urls,
    parse_issue_date,
    parse_schedule,
    refresh,
    start_uecc_refresh,
)

FIXTURE = Path(__file__).parent / "fixtures" / "uecc_2026-10-02.txt"
NOW = datetime(2026, 12, 3, 8, tzinfo=UTC)
ISSUED = date(2026, 10, 2)


def pages() -> list[str]:
    return FIXTURE.read_text(encoding="utf-8").split("\f")


def by_departure(vessel: str, day: date):
    return next(s for s in parse_schedule(pages()) if s.vessel == vessel and s.zeebrugge == day)


def test_issue_date_is_read():
    assert parse_issue_date(pages()) == ISSUED


def test_every_zeebrugge_departure_with_nordic_calls_is_found():
    found = {(s.vessel, s.voyage, s.zeebrugge) for s in parse_schedule(pages())}
    assert found == {
        ("NORDIC RAY", "NEA26038", date(2026, 9, 28)),
        ("AUTO ADVANCE", "ATL26065", date(2026, 9, 29)),
        ("AUTO ACHIEVE", "ATL26066", date(2026, 10, 3)),
        ("NORDIC RAY", "NEA26039", date(2026, 10, 4)),
        ("AUTO ECO", "ATL26067", date(2026, 10, 6)),
        ("NORDIC RAY", "NEA26040", date(2026, 10, 10)),
    }
    assert all(s.issued == ISSUED for s in parse_schedule(pages()))


def test_zeebrugge_drammen_wallhamn_rotation():
    """Zeebrugge 6/10 -> (Wilhelmshaven, Bremerhaven) -> Drammen 12/10 -> Wallhamn 13/10,
    where the PDF spells it "Wallhman (t)" and has a voyage typo (26027) on the way."""
    eco = by_departure("AUTO ECO", date(2026, 10, 6))
    assert eco.voyage == "ATL26067"
    assert eco.calls == (
        NordicCall("Drammen", "NO", date(2026, 10, 12), False),
        NordicCall("Wallhamn", "SE", date(2026, 10, 13), True),
        NordicCall("Malmo", "SE", date(2026, 10, 14), False),
    )


def test_zeebrugge_drammen_from_the_issue_example():
    advance = by_departure("AUTO ADVANCE", date(2026, 9, 29))
    assert [(c.port, c.arrives) for c in advance.calls] == [
        ("Drammen", date(2026, 10, 4)),
        ("Wallhamn", date(2026, 10, 6)),
    ]


def test_columns_are_told_apart_by_position_and_spellings_normalised():
    """Rows with only the Nordic Ray column filled ("Gotenburg", "NEA 26039", "Gøteborg")
    still land on Nordic Ray, not on the first vessel."""
    ray = by_departure("NORDIC RAY", date(2026, 10, 4))
    assert ray.voyage == "NEA26039"
    assert [(c.port, c.arrives) for c in ray.calls] == [
        ("Drammen", date(2026, 10, 7)),
        ("Gothenburg", date(2026, 10, 8)),
    ]
    ray = by_departure("NORDIC RAY", date(2026, 10, 10))
    assert ray.calls[-1] == NordicCall("Gothenburg", "SE", date(2026, 10, 14), False)


def test_other_services_and_legs_are_ignored():
    vessels = {s.vessel for s in parse_schedule(pages())}
    assert vessels == {"AUTO ECO", "AUTO ADVANCE", "AUTO ACHIEVE", "NORDIC RAY"}
    # Bremerhaven between Zeebrugge and Drammen is not a Nordic call.
    achieve = by_departure("AUTO ACHIEVE", date(2026, 10, 3))
    assert [c.port for c in achieve.calls] == ["Esbjerg", "Drammen", "Malmo"]
    # Only page 1 (no Nordic calls) gives nothing.
    assert parse_schedule(pages()[:1]) == []


def test_a_new_voyage_without_zeebrugge_ends_the_rotation():
    page = pages()[1].splitlines()
    header = next(i for i, line in enumerate(page) if "DAY & DATE" in line)
    # Nordic Ray's columns: the 4th Port / Voyage pair in the sub-header.
    sub = page[header + 1]
    starts = [i for i in range(len(sub)) if sub.startswith("Port", i)]
    voyages = [i for i in range(len(sub)) if sub.startswith("Voyage", i)]

    def row(day: str, port: str, voyage: str) -> str:
        line = f"  Monday           {day}".ljust(len(sub) + 10)
        p, v = starts[3], voyages[3]
        line = line[:p] + port + line[p + len(port) :]
        return line[:v] + voyage + line[v + len(voyage) :]

    rows = [
        row("05/10", "Zeebrugge", "NEA26039"),
        row("07/10", "Drammen", "NEA26039"),
        row("09/10", "Bremerhaven", "NEA26040"),
        row("11/10", "Gothenburg", "NEA26040"),
    ]
    text = "\n".join(page[: header + 2] + rows)
    (sailing,) = parse_schedule([text])
    assert [c.port for c in sailing.calls] == ["Drammen"]


@pytest.mark.parametrize(
    ("day", "month", "issued", "expected"),
    [
        (6, 10, date(2026, 10, 2), date(2026, 10, 6)),
        (5, 1, date(2026, 12, 28), date(2027, 1, 5)),
        (28, 12, date(2027, 1, 3), date(2026, 12, 28)),
    ],
)
def test_year_is_the_one_nearest_the_issue_date(day, month, issued, expected):
    assert _year_for(day, month, issued) == expected


def test_missing_issue_date_gives_nothing(caplog):
    assert parse_schedule(["Atlantic & Scandinavia Tentative Schedule"]) == []
    assert parse_schedule([]) == []
    assert "no date of issue" in caplog.text


# --- storage ---------------------------------------------------------------------------


def test_store_round_trip():
    store = UeccStore(":memory:")
    sailings = parse_schedule(pages())
    assert store.save(sailings, ISSUED, NOW)
    assert store.issued() == ISSUED
    assert store.last_fetch() == NOW
    assert store.sailings() == sailings
    assert [s.zeebrugge for s in store.sailings(date(2026, 10, 6), date(2026, 10, 6))] == [
        date(2026, 10, 6)
    ]


def test_newer_issue_replaces_overlap_and_older_issue_is_ignored():
    store = UeccStore(":memory:")
    store.save(parse_schedule(pages()), ISSUED, NOW)
    newer = [
        uecc.ShortSeaSailing(
            "NORDIC RAY",
            "NEA26040",
            date(2026, 10, 11),
            (NordicCall("Drammen", "NO", date(2026, 10, 14), True),),
            issued=date(2026, 10, 9),
        )
    ]
    assert store.save(newer, date(2026, 10, 9), NOW)
    kept = store.sailings()
    # Departures before 11/10 stay from the old issue; the 10/10 one is history too.
    assert [s.zeebrugge for s in kept][-1] == date(2026, 10, 11)
    assert kept[-1].calls[0].tentative
    assert any(s.zeebrugge == date(2026, 9, 28) for s in kept)
    assert not store.save(parse_schedule(pages()), ISSUED, NOW)
    assert store.issued() == date(2026, 10, 9)


def test_store_in_data_folder(tmp_path):
    assert uecc.data_path() == tmp_path / "uecc.sqlite3"
    assert uecc.open_uecc() is None
    UeccStore(uecc.data_path())
    assert uecc.open_uecc() is not None


# --- fetching --------------------------------------------------------------------------


def test_candidate_urls_newest_first_across_new_year():
    assert candidate_urls(date(2027, 1, 15)) == [
        "https://uecc.com/wp-content/uploads/2027/01/Schedule.pdf",
        "https://uecc.com/wp-content/uploads/2026/12/Schedule.pdf",
        "https://uecc.com/wp-content/uploads/2026/11/Schedule.pdf",
        "https://uecc.com/wp-content/uploads/2026/10/Schedule.pdf",
    ]


@pytest.fixture
def fake_pdf(monkeypatch):
    """`pdf_pages` gives the fixture text for b"%PDF-fixture"."""

    def fake_pages(content: bytes) -> list[str]:
        if content != b"%PDF-fixture":
            raise ValueError("broken PDF")
        return pages()

    monkeypatch.setattr(uecc, "pdf_pages", fake_pages)


def test_refresh_takes_the_newest_month_that_exists(fake_pdf):
    asked: list[str] = []

    def fetch(url: str) -> bytes | None:
        asked.append(url)
        return b"%PDF-fixture" if "/2026/11/" in url else None

    store = UeccStore(":memory:")
    assert refresh(store, NOW, fetch) == 6
    assert asked == [
        "https://uecc.com/wp-content/uploads/2026/12/Schedule.pdf",
        "https://uecc.com/wp-content/uploads/2026/11/Schedule.pdf",
    ]
    assert store.issued() == ISSUED


def test_refresh_survives_errors(fake_pdf, caplog):
    store = UeccStore(":memory:")
    store.save(parse_schedule(pages()), ISSUED, NOW)

    def down(url: str) -> bytes | None:
        raise TimeoutError

    assert refresh(store, NOW, down) == 0
    assert "fetch failed" in caplog.text and "no PDF found" in caplog.text
    assert refresh(store, NOW, lambda url: b"<html>not found</html>") == 0
    assert "is not a PDF" in caplog.text
    assert refresh(store, NOW, lambda url: b"%PDF-broken") == 0
    assert "could not be read" in caplog.text
    # The stored copy stays.
    assert len(store.sailings()) == 6


def test_refresh_with_changed_layout_stores_nothing(monkeypatch, caplog):
    monkeypatch.setattr(uecc, "pdf_pages", lambda content: ["Date of Issue: 06/11/26 nothing"])
    store = UeccStore(":memory:")
    assert refresh(store, NOW, lambda url: b"%PDF-1.7") == 0
    assert "layout changed" in caplog.text
    assert store.sailings() == [] and store.last_fetch() == NOW


def test_refresh_can_be_turned_off(monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    monkeypatch.setenv("SCHEDULE_FETCH", "off")
    assert start_uecc_refresh() is None
    assert "not fetching the UECC schedule" in caplog.text
