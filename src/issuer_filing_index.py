"""Historical EDGAR master indexes for original filings and deregistrations."""

import io
import json
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from zipfile import ZipFile

import requests

from src.sec_client import freeze, read_snapshot

RELEASES = ("2017q1", "2017q2", "2017q3", "2017q4", "2018q1", "2018q2", "2018q3")


def master_index(
    quarter: str, cache: Path, user_agent: str | None = None, *, releases=RELEASES
) -> tuple[dict, bytes]:
    """Fetch one historical quarterly index or replay its verified snapshot."""
    if quarter not in releases:
        raise ValueError("index outside study period")
    url = f"https://www.sec.gov/Archives/edgar/full-index/{quarter[:4]}/QTR{quarter[-1]}/master.zip"
    cache.mkdir(parents=True, exist_ok=True)
    manifest = cache / f"{quarter}.json"
    if not manifest.exists():
        if not user_agent:
            raise ValueError("SEC contact required for a cache miss")
        with requests.get(
            url,
            headers={"User-Agent": user_agent},
            timeout=(12, 90),
            allow_redirects=False,
        ) as response:
            response.raise_for_status()
            payload = response.content
        with ZipFile(io.BytesIO(payload)) as archive:
            if "master.idx" not in archive.namelist() or archive.testzip():
                raise ValueError("invalid quarterly filing index")
        with tempfile.NamedTemporaryFile(dir=cache) as tmp:
            tmp.write(payload)
            tmp.flush()
            receipt = freeze(Path(tmp.name), url, datetime.now(UTC), cache)
        with tempfile.NamedTemporaryFile(dir=cache) as tmp:
            tmp.write(json.dumps(receipt).encode())
            tmp.flush()
            try:
                os.link(tmp.name, manifest)
            except FileExistsError:
                pass
    receipt = json.loads(manifest.read_text())
    if receipt["source"] != url:
        raise ValueError("unexpected master index source")
    return receipt, read_snapshot(cache, receipt["sha256"])


def index_events(payload: bytes, ciks: set[str], *, extra_forms=()) -> list[dict]:
    """Retain periodic filing and Form 15/25 evidence for historical cohort CIKs."""
    events = []
    with ZipFile(io.BytesIO(payload)) as archive, archive.open("master.idx") as source:
        for line in source:
            fields = line.decode("latin-1").rstrip().split("|")
            if len(fields) != 5 or not fields[0].isdigit():
                continue
            cik, _, form, filed, path = fields
            if cik.zfill(10) in ciks and (
                form.startswith(("15-", "25", "10-Q", "10-K")) or form in extra_forms
            ):
                events.append(
                    {
                        "cik": cik.zfill(10),
                        "form": form,
                        "filed": filed,
                        "accession": Path(path).stem,
                        "document": "https://www.sec.gov/Archives/" + path,
                    }
                )
    return events
