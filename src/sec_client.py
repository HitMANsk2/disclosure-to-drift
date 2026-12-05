"""Offline source snapshots and the periodic-filing availability clock."""

import hashlib
import json
import os
import tempfile
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from config import PILOT_CIKS

NY = ZoneInfo("America/New_York")
CATALOG = Path(__file__).resolve().parents[1] / "research/pilots.json"
PERIODIC = {"10-K", "10-Q", "10-K/A", "10-Q/A"}


def timestamp(value: str | datetime) -> datetime:
    """Normalize an explicitly zoned instant to exchange local time."""
    t = datetime.fromisoformat(value) if isinstance(value, str) else value
    if t.utcoffset() is None:
        raise ValueError("timestamp needs an explicit timezone")
    return t.astimezone(NY)


def cutoff(day: date) -> datetime:
    """Exclusive upper bound for information usable on a formation date."""
    return datetime.combine(day + timedelta(days=1), time.min, NY)


def usable_time(filing: dict, sec_days: set[date]) -> datetime:
    """Use sourced dissemination, else the next documented SEC business day.

    sec_days must contain every open day over the filing's proxy interval.
    An earnings-release timestamp is a separate field and never used here.
    """
    if filing["form"] not in PERIODIC:
        raise ValueError("expected periodic filing")
    if filing.get("public_at") and filing.get("dissemination_source"):
        return timestamp(filing["public_at"])
    later = max(
        timestamp(filing["accepted"]).date(), date.fromisoformat(filing["filed"])
    )
    next_day = min((d for d in sec_days if d > later), default=None)
    if next_day is None:
        raise ValueError("SEC calendar coverage ends before proxy date")
    return datetime.combine(next_day, time.max, NY)


def freeze(path: Path, url: str, retrieved_at: datetime, archive: Path) -> dict:
    """Store immutable source bytes once and return replayable provenance."""
    observed = timestamp(retrieved_at)
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    archive.mkdir(parents=True, exist_ok=True)
    target = archive / digest
    with tempfile.NamedTemporaryFile(dir=archive, delete=False) as tmp:
        tmp.write(raw)
    try:
        try:
            os.link(tmp.name, target)
        except FileExistsError:
            pass
        read_snapshot(archive, digest)
    finally:
        Path(tmp.name).unlink()
    return {"source": url, "retrieved_at": observed.isoformat(), "sha256": digest}


def read_snapshot(archive: Path, digest: str) -> bytes:
    """Verify content identity before replay."""
    if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
        raise ValueError("invalid source digest")
    raw = (archive / digest).read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("source digest mismatch")
    return raw


def pilot_audit() -> dict:
    """Return accession-specific source links and explicit coverage gaps."""
    raw = CATALOG.read_bytes()
    catalog = json.loads(raw)
    rows = catalog["records"]
    if {r["cik"] for r in rows} != PILOT_CIKS or len(rows) != len(PILOT_CIKS):
        raise ValueError("incomplete pilot register")
    for row in rows:
        acc = row["accession"]
        base = f"https://www.sec.gov/Archives/edgar/data/{int(row['cik'])}/{acc.replace('-', '')}/"
        row.update(
            filing_url=base + row["document"],
            index_url=f"{base}{acc}-index.{row['index_extension']}",
            sample="pilot",
            public_time_method="acceptance_and_filing_date_proxy",
        )
    return {
        **catalog,
        "catalog_sha256": hashlib.sha256(raw).hexdigest(),
        "broad_universe_status": "unverified",
        "missing_coverage": [
            "historical listing denominator",
            "class-level capitalization",
            "official close vintages",
            "actions and exits",
            "total returns",
        ],
    }
