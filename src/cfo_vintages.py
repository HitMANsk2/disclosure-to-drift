"""Frozen 2014–19 annual CFO forecast cohorts and historical source receipts."""

import hashlib
import json
import os
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path

from pandas.tseries.holiday import USFederalHolidayCalendar

from src.issuer_cohort import select_cohort
from src.issuer_filing_index import master_index
from src.sec_bulk import bulk_rows, cache_quarter
from src.sec_client import NY, usable_time

ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT / "research/cfo-forecast-v1"
RAW = ROOT / "data/raw"
YEARS = tuple(range(2014, 2020))
RELEASES = tuple(
    f"{y}q{q}" for y in range(2014, 2021) for q in range(1, 5) if (y, q) <= (2020, 3)
)
PROTOCOL_SHA = "7ba50c746877f81ccdf06808dd4655d2ff911708e328cc060681da7bba49ba05"
HOLIDAYS = set(USFederalHolidayCalendar().holidays("2014-01-01", "2020-12-31").date)
HOLIDAYS.update(
    map(date.fromisoformat, ("2014-12-26", "2018-12-05", "2018-12-24", "2019-12-24"))
)


@lru_cache(maxsize=32768)
def _usable(accepted, filed, form):
    t = datetime.fromisoformat(accepted).replace(tzinfo=NY)
    d = max(t.date(), date.fromisoformat(filed))
    if not date(2014, 1, 1) <= d < date(2021, 1, 1):
        raise ValueError("outside historical development/validation clock")
    d += timedelta(days=1)
    while d.weekday() > 4 or d in HOLIDAYS:
        d += timedelta(days=1)
    return usable_time({"form": form, "accepted": t, "filed": filed}, {d})


def vintage_clock(row):
    return _usable(row["accepted"], row["filed"], row["form"])


def pinned(path: Path, obj: dict):
    """Create once, reject changed protocol, source edition or membership on replay."""
    if path.exists():
        if json.loads(path.read_bytes()) != obj:
            raise ValueError(f"freeze mismatch: {path.name}")
    else:
        with path.open("x") as f:
            f.write(json.dumps(obj, indent=2) + "\n")


def freeze_cohorts():
    if hashlib.sha256((STUDY / "protocol.md").read_bytes()).hexdigest() != PROTOCOL_SHA:
        raise ValueError("changed protocol")
    pilot = json.loads((ROOT / "research/issuer-expansion-cohort.json").read_bytes())[
        "issuers"
    ]
    vintages = {}
    for y in YEARS:
        key = f"{y}q1"
        receipt = cache_quarter(key, RAW / "fsds", os.getenv("SEC_USER_AGENT"))
        members, counts = select_cohort(
            bulk_rows(RAW / "fsds" / receipt["sha256"], "sub"),
            year=y,
            limit=150,
            clock=vintage_clock,
        )
        if y == 2017 and [r["adsh"] for r in members[:100]] != [
            r["adsh"] for r in pilot
        ]:
            raise ValueError("known pilot does not match")
        for i, r in enumerate(members):
            r["exploratory_2017"] = y == 2017 and i < 100
        vintages[str(y)] = {
            "source_sha256": receipt["sha256"],
            "counts": counts,
            "issuers": members,
        }
    pinned(
        STUDY / "cohorts.json", {"protocol_sha256": PROTOCOL_SHA, "vintages": vintages}
    )


def acquire():
    """Freeze all metadata-only cohorts, then cache and pin approved releases serially."""
    freeze_cohorts()
    agent = os.getenv("SEC_USER_AGENT")
    receipts = {}
    for q in RELEASES:
        fsds = cache_quarter(q, RAW / "fsds", agent)
        master, _ = master_index(q, RAW / "edgar-index", agent, releases=RELEASES)
        receipts[q] = {"fsds": fsds, "master": master}
        print(q, flush=True)
    pin = STUDY / "sources.json"
    if pin.exists():
        old = json.loads(pin.read_bytes())
        for q, group in receipts.items():
            for k, r in group.items():
                r["retrieved_at"] = old[q][k]["retrieved_at"]
    pinned(pin, receipts)


if __name__ == "__main__":
    acquire()
