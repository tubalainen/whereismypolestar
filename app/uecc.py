"""UECC short-sea sailings from Zeebrugge to the Nordic ports (#41).

Cars for Sweden and Norway leave Zeebrugge on UECC's short-sea ro-ro ships. UECC publishes
a tentative schedule as a PDF (an Excel export with real text) at a URL that holds the year
and month of upload. The app looks for the newest one once a day, reads the table with
`pypdf` and stores every Zeebrugge departure that is followed by Nordic calls. All dates in
it are tentative; cells marked "(t)" are flagged on their own as well.

Each page is one service: a header row with the vessels ("MV Auto Eco", "ATL #", ...), a
sub-header with a Port and Voyage column per vessel, then one row per day. Cells are
centred in their columns and many are empty, so a cell belongs to the column whose
sub-header is closest to the cell's centre, not to the n-th word of the row.
"""

import asyncio
import io
import logging
import os
import re
import sqlite3
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from functools import cache
from pathlib import Path

import httpx

log = logging.getLogger(__name__)

PDF_URL = "https://uecc.com/wp-content/uploads/{year}/{month:02d}/Schedule.pdf"
MONTHS_BACK = 3  # the newest issue is usually uploaded in the current or last month
USER_AGENT = "whereismypolestar/0.1 (non-commercial hobby app)"
MAX_PDF_BYTES = 10 * 1024 * 1024
REFRESH_EVERY = timedelta(hours=24)
MAX_ROTATION = timedelta(days=21)  # Zeebrugge to the last Nordic call

# Canonical port name and country by a key of lowercase ASCII letters only. The PDF has
# typos ("Wallhman", "Gotenburg") and the Swedish name with an "ö" that may come out as
# any character (the key drops it: "gteborg").
NORDIC_PORTS = {
    "gothenburg": ("Gothenburg", "SE"),
    "gotenburg": ("Gothenburg", "SE"),
    "goteborg": ("Gothenburg", "SE"),
    "gteborg": ("Gothenburg", "SE"),
    "wallhamn": ("Wallhamn", "SE"),
    "wallhman": ("Wallhamn", "SE"),
    "walhamn": ("Wallhamn", "SE"),
    "malmo": ("Malmo", "SE"),
    "malm": ("Malmo", "SE"),
    "sodertalje": ("Sodertalje", "SE"),
    "sdertlje": ("Sodertalje", "SE"),
    "drammen": ("Drammen", "NO"),
    "oslo": ("Oslo", "NO"),
    "esbjerg": ("Esbjerg", "DK"),
    "copenhagen": ("Copenhagen", "DK"),
    "hanko": ("Hanko", "FI"),
}
ZEEBRUGGE = "zeebrugge"

DAY_ROW = re.compile(
    r"\b(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\s+(\d{1,2})/(\d{1,2})\b"
)
ISSUE_DATE = re.compile(r"Date of Issue:\s*(\d{1,2})/(\d{1,2})/(\d{2,4})")
CELL = re.compile(r"\S+(?: \S+)*")  # words joined by single spaces; 2+ spaces split cells
MARK = re.compile(r"\(\s*([a-z]{1,2})\s*\)", re.IGNORECASE)  # (t), (D), (L), (TS) ...
AT_SEA = {"ii", "ll", "il", "li", "i", "l"}  # placeholder cells between calls
VOYAGE = re.compile(r"^([A-Z]{2,4})?\s*(\d{4,6})$")
VOYAGE_PARTS = re.compile(r"^([A-Z]*)(\d+)$")

SCHEMA = """
CREATE TABLE IF NOT EXISTS uecc_calls (
    vessel TEXT NOT NULL,
    voyage TEXT,
    zeebrugge TEXT NOT NULL,
    zeebrugge_tentative INTEGER NOT NULL,
    port TEXT NOT NULL,
    country TEXT NOT NULL,
    arrives TEXT NOT NULL,
    tentative INTEGER NOT NULL,
    issued TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    PRIMARY KEY (vessel, zeebrugge, port, arrives)
);
CREATE TABLE IF NOT EXISTS uecc_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


@dataclass(frozen=True)
class NordicCall:
    port: str  # canonical name, e.g. "Wallhamn"
    country: str  # "SE", "NO", "DK" or "FI"
    arrives: date
    tentative: bool  # marked "(t)" in the schedule (the whole schedule is tentative too)


@dataclass(frozen=True)
class ShortSeaSailing:
    vessel: str  # e.g. "AUTO ECO"
    voyage: str | None  # e.g. "ATL26067" or "NEA26040"; None when the PDF gives none
    zeebrugge: date  # departure from Zeebrugge
    calls: tuple[NordicCall, ...]
    zeebrugge_tentative: bool = False
    issued: date | None = None  # date of issue of the schedule it comes from


@dataclass(frozen=True)
class _Cell:
    text: str
    centre: float


@dataclass
class _Column:
    kind: str  # "port", "voyage" or "vessel"
    centre: float
    vessel: str | None  # None: the vessel is in this row's "vessel" cell (extra tonnage)
    prefix: str = ""  # voyage prefix from the header, e.g. "ATL"
    group: int = 0


@dataclass
class _Call:
    day: date
    port: str  # as written, without marks
    tentative: bool
    voyage: str | None


def _cells(line: str) -> list[_Cell]:
    return [_Cell(m.group(), (m.start() + m.end() - 1) / 2) for m in CELL.finditer(line)]


def _key(name: str) -> str:
    return re.sub(r"[^a-z]", "", name.lower())


def _year_for(day: int, month: int, issued: date) -> date | None:
    """The date nearest the issue date: a December issue lists January days too."""
    options = []
    for year in (issued.year - 1, issued.year, issued.year + 1):
        try:
            options.append(date(year, month, day))
        except ValueError:
            continue
    return min(options, key=lambda d: abs((d - issued).days), default=None)


def parse_issue_date(pages: list[str]) -> date | None:
    for text in pages:
        if m := ISSUE_DATE.search(text):
            day, month, year = (int(g) for g in m.groups())
            try:
                return date(year + 2000 if year < 100 else year, month, day)
            except ValueError:
                return None
    return None


def _columns(header: str, sub: str) -> list[_Column]:
    """Columns from the vessel header row and the Port / Voyage sub-header below it."""
    vessels = [c for c in _cells(header) if c.text.upper().startswith("MV ")]
    prefixes = [c for c in _cells(header) if re.fullmatch(r"[A-Z]{2,4} ?#", c.text)]
    columns: list[_Column] = []
    pair = -1
    extra = False
    for cell in _cells(sub):
        kind = cell.text.lower()
        if kind == "vessel":
            extra = True
            pair += 1
            columns.append(_Column("vessel", cell.centre, None, group=pair))
        elif kind == "port":
            if not extra:
                pair += 1
            if extra:
                columns.append(_Column("port", cell.centre, None, group=pair))
            elif pair < len(vessels):
                name = vessels[pair].text[3:].strip().upper()
                prefix = prefixes[pair].text.rstrip("# ").strip() if pair < len(prefixes) else ""
                columns.append(_Column("port", cell.centre, name, prefix, pair))
        elif kind == "voyage" and columns:
            last = columns[-1]
            columns.append(_Column("voyage", cell.centre, last.vessel, last.prefix, last.group))
    return columns


def _voyage(text: str, prefix: str) -> str | None:
    m = VOYAGE.match(text.strip().upper())
    if not m:
        return None
    return f"{m.group(1) or prefix}{m.group(2)}"


def _read_page(text: str, issued: date) -> dict[str, list[_Call]]:
    """Port calls per vessel on one page, in date order."""
    lines = text.splitlines()
    header = next((i for i, line in enumerate(lines) if "DAY & DATE" in line), None)
    if header is None or header + 1 >= len(lines):
        return {}
    columns = _columns(lines[header], lines[header + 1])
    if not any(c.kind == "port" for c in columns):
        return {}
    # Cells outside the vessel columns (week, day, trailing date) are swallowed by these.
    edge_left = min(c.centre for c in columns) - 20
    calls: dict[str, list[_Call]] = {}
    for line in lines[header + 2 :]:
        day_match = DAY_ROW.search(line)
        if not day_match:
            continue
        day = _year_for(int(day_match.group(1)), int(day_match.group(2)), issued)
        if day is None:
            continue
        row: dict[int, dict[str, str]] = {}
        for cell in _cells(line[day_match.end() :]):
            centre = cell.centre + day_match.end()
            if centre < edge_left or re.fullmatch(r"\d{1,2}/\d{1,2}", cell.text):
                continue
            column = min(columns, key=lambda c: abs(c.centre - centre))
            row.setdefault(column.group, {"_vessel": column.vessel or "", "_prefix": ""})
            row[column.group][column.kind] = cell.text
            row[column.group]["_prefix"] = column.prefix
        for group in row.values():
            vessel = (group.get("vessel") or group["_vessel"]).strip().upper()
            vessel = re.sub(r"^MV\s+", "", vessel)
            port = group.get("port", "")
            tentative = any(m.lower() == "t" for m in MARK.findall(port))
            port = MARK.sub("", port).strip()
            if not vessel or not port or port.lower() in AT_SEA:
                continue
            voyage = _voyage(group.get("voyage", ""), group["_prefix"])
            calls.setdefault(vessel, []).append(_Call(day, port, tentative, voyage))
    return calls


def _next_voyage(current: str, other: str | None) -> bool:
    """True when `other` is one of the next few voyages of the same series. Voyages count
    up by one; anything else is taken for a typo (the PDF has "26027" inside 26067)."""
    a, b = VOYAGE_PARTS.match(current), VOYAGE_PARTS.match(other or "")
    if not a or not b or a.group(1) != b.group(1):
        return False
    return 0 < int(b.group(2)) - int(a.group(2)) <= 5


def _sailings(vessel: str, calls: list[_Call], issued: date | None) -> list[ShortSeaSailing]:
    """Each Zeebrugge call opens a sailing; the Nordic calls until the vessel's next
    Zeebrugge call belong to it. Other calls on the way (Bremerhaven, ...) are skipped."""
    found: list[ShortSeaSailing] = []
    calls = sorted(calls, key=lambda c: c.day)
    for i, start in enumerate(calls):
        if _key(start.port) != ZEEBRUGGE:
            continue
        nordic: list[NordicCall] = []
        voyages: list[str] = [start.voyage] if start.voyage else []
        for call in calls[i + 1 :]:
            if _key(call.port) == ZEEBRUGGE or call.day - start.day > MAX_ROTATION:
                break
            if voyages and _next_voyage(voyages[0], call.voyage):
                break  # the ship started its next voyage without calling at Zeebrugge
            if call.voyage:
                voyages.append(call.voyage)
            if port := NORDIC_PORTS.get(_key(call.port)):
                nordic.append(NordicCall(port[0], port[1], call.day, call.tentative))
        if not nordic:
            continue  # an Atlantic or Biscay leg, or the rotation runs past the table
        # The Zeebrugge voyage wins; otherwise the most common one (the PDF has typos).
        voyage = start.voyage or (Counter(voyages).most_common(1)[0][0] if voyages else None)
        found.append(
            ShortSeaSailing(vessel, voyage, start.day, tuple(nordic), start.tentative, issued)
        )
    return found


def parse_schedule(pages: list[str]) -> list[ShortSeaSailing]:
    """Zeebrugge departures with Nordic calls from the layout text of every page.

    Pages without such calls (North South, Biscay & Bristol, contacts) give nothing, but
    a Zeebrugge to Nordic call on any page is kept.
    """
    issued = parse_issue_date(pages)
    if issued is None:
        log.warning("UECC schedule: no date of issue found")
        return []
    calls: dict[str, list[_Call]] = {}
    for text in pages:
        for vessel, found in _read_page(text, issued).items():
            calls.setdefault(vessel, []).extend(found)
    sailings: list[ShortSeaSailing] = []
    for vessel, found in calls.items():
        sailings += _sailings(vessel, found, issued)
    return sorted(sailings, key=lambda s: (s.zeebrugge, s.vessel))


def pdf_pages(content: bytes) -> list[str]:
    from pypdf import PdfReader  # imported here: only the daily refresh needs it

    reader = PdfReader(io.BytesIO(content))
    return [page.extract_text(extraction_mode="layout") for page in reader.pages]


# --- storage ---------------------------------------------------------------------------


class UeccStore:
    def __init__(self, path: Path | str) -> None:
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def issued(self) -> date | None:
        row = self.db.execute("SELECT value FROM uecc_meta WHERE key = 'issued'").fetchone()
        return date.fromisoformat(row[0]) if row else None

    def last_fetch(self) -> datetime | None:
        row = self.db.execute("SELECT value FROM uecc_meta WHERE key = 'fetched_at'").fetchone()
        return datetime.fromisoformat(row[0]) if row else None

    def mark_fetched(self, now: datetime) -> None:
        with self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO uecc_meta VALUES ('fetched_at', ?)", (now.isoformat(),)
            )

    def save(self, sailings: list[ShortSeaSailing], issued: date, now: datetime) -> bool:
        """Store one issue. Its sailings replace what an older issue said from its first
        Zeebrugge departure on; earlier ones stay as history. An issue older than the
        stored one is ignored (returns False)."""
        stored = self.issued()
        if stored is not None and issued < stored:
            return False
        with self.db:
            if sailings:
                first = min(s.zeebrugge for s in sailings)
                self.db.execute("DELETE FROM uecc_calls WHERE zeebrugge >= ?", (first.isoformat(),))
            for s in sailings:
                for call in s.calls:
                    self.db.execute(
                        "INSERT OR REPLACE INTO uecc_calls VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (
                            s.vessel,
                            s.voyage,
                            s.zeebrugge.isoformat(),
                            int(s.zeebrugge_tentative),
                            call.port,
                            call.country,
                            call.arrives.isoformat(),
                            int(call.tentative),
                            issued.isoformat(),
                            now.isoformat(),
                        ),
                    )
            self.db.execute(
                "INSERT OR REPLACE INTO uecc_meta VALUES ('issued', ?)", (issued.isoformat(),)
            )
            self.db.execute(
                "INSERT OR REPLACE INTO uecc_meta VALUES ('fetched_at', ?)", (now.isoformat(),)
            )
        return True

    def sailings(self, start: date | None = None, end: date | None = None) -> list[ShortSeaSailing]:
        """Stored sailings that leave Zeebrugge between `start` and `end` (inclusive)."""
        rows = self.db.execute(
            "SELECT * FROM uecc_calls WHERE zeebrugge BETWEEN ? AND ? "
            "ORDER BY zeebrugge, vessel, arrives",
            ((start or date.min).isoformat(), (end or date.max).isoformat()),
        ).fetchall()
        grouped: dict[tuple[str, str], list[sqlite3.Row]] = {}
        for r in rows:
            grouped.setdefault((r["zeebrugge"], r["vessel"]), []).append(r)
        return [
            ShortSeaSailing(
                vessel=group[0]["vessel"],
                voyage=group[0]["voyage"],
                zeebrugge=date.fromisoformat(group[0]["zeebrugge"]),
                calls=tuple(
                    NordicCall(
                        r["port"],
                        r["country"],
                        date.fromisoformat(r["arrives"]),
                        bool(r["tentative"]),
                    )
                    for r in group
                ),
                zeebrugge_tentative=bool(group[0]["zeebrugge_tentative"]),
                issued=date.fromisoformat(group[0]["issued"]),
            )
            for group in grouped.values()
        ]


# --- fetching --------------------------------------------------------------------------

Fetch = Callable[[str], bytes | None]  # URL -> PDF bytes, or None when there is none


def http_fetch(url: str) -> bytes | None:
    with httpx.stream(
        "GET", url, headers={"User-Agent": USER_AGENT}, timeout=30, follow_redirects=True
    ) as response:
        if response.status_code == 404:
            return None
        response.raise_for_status()
        content = b""
        for chunk in response.iter_bytes():
            content += chunk
            if len(content) > MAX_PDF_BYTES:
                raise ValueError("UECC schedule PDF is too large")
    return content


def candidate_urls(today: date) -> list[str]:
    """The schedule URL for this month and the months before it, newest first."""
    urls = []
    year, month = today.year, today.month
    for _ in range(MONTHS_BACK + 1):
        urls.append(PDF_URL.format(year=year, month=month))
        year, month = (year - 1, 12) if month == 1 else (year, month - 1)
    return urls


def refresh(store: UeccStore, now: datetime, fetch: Fetch = http_fetch) -> int:
    """Find the newest schedule PDF, parse it and store it; returns how many sailings were
    stored. Errors are logged and the stored copy stays."""
    for url in candidate_urls(now.date()):
        try:
            content = fetch(url)
        except Exception as exc:  # network or HTTP errors
            log.warning("UECC schedule fetch failed for %s (%s)", url, type(exc).__name__)
            continue
        if content is None:
            continue
        if not content.startswith(b"%PDF"):
            log.warning("UECC schedule at %s is not a PDF", url)
            continue
        break
    else:
        log.warning("UECC schedule: no PDF found")
        store.mark_fetched(now)
        return 0
    try:
        pages = pdf_pages(content)
        issued = parse_issue_date(pages)
        sailings = parse_schedule(pages)
    except Exception as exc:  # a changed or broken PDF must not stop the app
        log.warning("UECC schedule could not be read (%s)", type(exc).__name__)
        store.mark_fetched(now)
        return 0
    if issued is None or not sailings:
        log.warning("UECC schedule at %s has no Nordic sailings; layout changed?", url)
        store.mark_fetched(now)
        return 0
    if not store.save(sailings, issued, now):
        log.info("UECC schedule at %s (issue %s) is older than the stored one", url, issued)
        store.mark_fetched(now)
        return 0
    log.info("UECC schedule refreshed: issue %s, %d Nordic sailings", issued, len(sailings))
    return len(sailings)


def data_path() -> Path:
    base = Path(os.environ.get("DATA_DIR", Path(__file__).resolve().parents[1] / "data"))
    return base / "uecc.sqlite3"


async def refresh_daily(store: UeccStore, fetch: Fetch = http_fetch) -> None:
    while True:
        last = store.last_fetch()
        now = datetime.now(UTC)
        if last is None or now - last >= REFRESH_EVERY:
            await asyncio.to_thread(refresh, store, now, fetch)
            wait = REFRESH_EVERY
        else:
            wait = REFRESH_EVERY - (now - last)
        await asyncio.sleep(max(wait.total_seconds(), 60))


def start_uecc_refresh() -> asyncio.Task | None:
    """Daily background refresh; `SCHEDULE_FETCH=off` turns it off with the carrier
    schedule (tests, test copies)."""
    if os.environ.get("SCHEDULE_FETCH", "on").strip().lower() == "off":
        log.info("SCHEDULE_FETCH=off: not fetching the UECC schedule")
        return None
    return asyncio.create_task(refresh_daily(UeccStore(data_path())), name="uecc")


@cache
def _uecc_at(path: str) -> UeccStore:
    return UeccStore(path)


def open_uecc() -> UeccStore | None:
    """The stored short-sea sailings, or None before the first fetch."""
    path = data_path()
    return _uecc_at(str(path)) if path.exists() else None
