"""Freeze a historical issuer cohort using only anchor submission metadata."""

import hashlib
import json
import re
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

from config import PILOT_CIKS
from src.sec_bulk import bulk_rows, cache_quarter
from src.sec_client import NY, usable_time

PROTOCOL = Path(__file__).resolve().parents[1] / "research/issuer-expansion-protocol.md"
# Federal holidays in the development filing interval, 2017 through September 2018.
HOLIDAYS = set(
    map(
        date.fromisoformat,
        [
            "2017-01-02",
            "2017-01-16",
            "2017-02-20",
            "2017-05-29",
            "2017-07-04",
            "2017-09-04",
            "2017-10-09",
            "2017-11-10",
            "2017-11-23",
            "2017-12-25",
            "2018-01-01",
            "2018-01-15",
            "2018-02-19",
            "2018-05-28",
            "2018-07-04",
            "2018-09-03",
            "2018-10-08",
        ],
    )
)


def filing_clock(row: dict) -> datetime:
    """Apply the project's SEC proxy within this study's calendar."""
    accepted = datetime.fromisoformat(row["accepted"]).replace(tzinfo=NY)
    filed = date.fromisoformat(row["filed"])
    day = max(accepted.date(), filed)
    if not date(2017, 1, 1) <= day <= date(2018, 9, 30):
        raise ValueError("filing outside study calendar")
    day += timedelta(days=1)
    while day.weekday() > 4 or day in HOLIDAYS:
        day += timedelta(days=1)
    return usable_time({**row, "accepted": accepted, "filed": filed.isoformat()}, {day})


def instance_end(row: dict) -> str:
    """Date corroboration from a dated XBRL instance name, if present."""
    match = re.search(r"(\d{8})\.xml$", row["instance"], re.IGNORECASE)
    return match[1] if match else ""


def select_cohort(
    rows, *, year: int = 2017, limit: int = 100, clock=filing_clock
) -> tuple[list[dict], dict]:
    """Apply the frozen metadata-only screen and hash rank one row per CIK."""
    counts = Counter()
    eligible = {}
    for row in rows:
        counts["all_submissions"] += 1
        if row["form"] != "10-K" or not f"{year}0101" <= row["filed"] <= f"{year}0331":
            continue
        counts["original_10k_in_quarter"] += 1
        if (row["fp"], row["fy"], row["period"], row["fye"]) != (
            "FY",
            str(year - 1),
            f"{year - 1}1231",
            "1231",
        ):
            continue
        if (
            instance_end(row) != row["period"]
            or row["countryinc"] != "US"
            or row["nciks"] != "1"
        ):
            continue
        counts["calendar_and_registrant_screen"] += 1
        cik = row["cik"].zfill(10)
        if not row["sic"].isdigit() or cik in PILOT_CIKS:
            continue
        sic = int(row["sic"])
        if not sic or 4900 <= sic < 5000 or 6000 <= sic < 7000:
            continue
        usable = clock(row)
        if usable.date() > date(year, 3, 31):
            continue
        entry = {
            k: row[k]
            for k in ("adsh", "name", "sic", "filed", "accepted", "instance", "period")
        }
        entry.update(
            cik=cik,
            usable=usable.isoformat(),
            rank_key=hashlib.sha256((f"dtd-{year}-v1|" + cik).encode()).hexdigest(),
        )
        old = eligible.get(cik)
        if not old or (entry["accepted"], entry["adsh"]) < (
            old["accepted"],
            old["adsh"],
        ):
            eligible[cik] = entry
    counts["eligible_issuers"] = len(eligible)
    return sorted(eligible.values(), key=lambda r: (r["rank_key"], r["cik"]))[
        :limit
    ], dict(counts)


def freeze_cohort(cache: Path, destination: Path) -> dict:
    """Write a replayable, immutable selection, before loading any subsequent archive."""
    receipt = cache_quarter("2017q1", cache)
    rows, counts = select_cohort(bulk_rows(cache / receipt["sha256"], "sub"))
    manifest = {
        "protocol_sha256": hashlib.sha256(PROTOCOL.read_bytes()).hexdigest(),
        "source": receipt,
        "screen_counts": counts,
        "issuers": rows,
    }
    if destination.exists():
        frozen = json.loads(destination.read_text())
        # Another retrieval of identical bytes can have a later receipt time.
        manifest["source"] = {
            **receipt,
            "retrieved_at": frozen["source"]["retrieved_at"],
        }
        if frozen != manifest:
            raise ValueError("cohort freeze differs")
    else:
        with destination.open("x") as source:
            json.dump(manifest, source, indent=2)
            source.write("\n")
    return manifest
