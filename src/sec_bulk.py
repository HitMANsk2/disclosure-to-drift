"""Download, pin and stream quarterly SEC Financial Statement Data Sets."""

import csv
import io
import json
import os
import re
import tempfile
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from zipfile import BadZipFile, ZipFile

import requests

from src.sec_client import freeze, read_snapshot, timestamp

BASE = "https://www.sec.gov/files/dera/data/financial-statement-data-sets"
TABLE_KEYS = {
    "sub": {"adsh", "cik", "name", "sic", "form", "filed", "accepted", "period", "fp"},
    "num": {
        "adsh",
        "tag",
        "version",
        "ddate",
        "qtrs",
        "uom",
        "segments",
        "coreg",
        "value",
    },
    "tag": {"tag", "version"},
    "pre": {"adsh", "tag", "version", "stmt", "report", "line"},
}


def _reader(source, table):
    reader = csv.DictReader(source, delimiter="\t", quoting=csv.QUOTE_NONE)
    fields = reader.fieldnames or []
    if len(set(fields)) != len(fields) or not TABLE_KEYS[table].issubset(fields):
        raise ValueError(f"unsupported SEC {table} schema")
    return reader


def bulk_rows(
    archive: Path, table: str, accessions: set[str] | None = None
) -> Iterator[dict]:
    """Stream original UTF-8 fields, optionally matching exact submission accessions."""
    if table not in TABLE_KEYS or (table == "tag" and accessions is not None):
        raise ValueError("invalid table or accession filter")
    with (
        ZipFile(archive) as bundle,
        bundle.open(table + ".txt") as member,
        io.TextIOWrapper(member, encoding="utf-8-sig", newline="") as source,
    ):
        for row in _reader(source, table):
            if None in row or None in row.values():
                raise ValueError(f"malformed SEC {table} row")
            if accessions is None or row["adsh"] in accessions:
                yield row


def _validate_zip(path):
    with ZipFile(path) as bundle:
        names = bundle.namelist()
        for table in TABLE_KEYS:
            member = table + ".txt"
            if names.count(member) != 1:
                raise ValueError(f"expected one SEC {member}")
            with (
                bundle.open(member) as stream,
                io.TextIOWrapper(stream, encoding="utf-8-sig") as source,
            ):
                _reader(source, table)
        corrupt = bundle.testzip()
        if corrupt:
            raise BadZipFile(f"bad CRC in {corrupt}")


def cache_quarter(quarter: str, cache: Path, user_agent: str | None = None) -> dict:
    """Retrieve once, or verify pinned bytes offline. Return the provenance receipt.

    Uses the reprocessed four-table SEC layout. Contact information is sent only
    to the official URL. The receipt points to cache/sha256 and contains no contact.
    """
    if not re.fullmatch(r"20[0-9]{2}q[1-4]", quarter):
        raise ValueError("expected YYYYqN")
    url = f"{BASE}/{quarter}.zip"
    cache.mkdir(parents=True, exist_ok=True)
    manifest = cache / f"{quarter}.json"

    def cached_receipt():
        receipt = json.loads(manifest.read_bytes())
        if receipt["source"] != url:
            raise ValueError("receipt URL differs from requested quarter")
        timestamp(receipt["retrieved_at"])
        read_snapshot(cache, receipt["sha256"])
        return receipt

    if manifest.exists():
        return cached_receipt()
    if not user_agent or not re.search(r"[^\s<>@]+@[^\s<>@]+\.[^\s<>@]+", user_agent):
        raise ValueError(
            "configure SEC_USER_AGENT with the project name and contact email"
        )
    with tempfile.NamedTemporaryFile(dir=cache) as raw:
        with requests.get(
            url,
            headers={"User-Agent": user_agent},
            stream=True,
            timeout=(12, 90),
            allow_redirects=False,
        ) as response:
            response.raise_for_status()
            if response.status_code != 200:
                raise ValueError(
                    f"expected a complete SEC download, got HTTP {response.status_code}"
                )
            for chunk in response.iter_content(1024 * 1024):
                raw.write(chunk)
        raw.flush()
        path = Path(raw.name)
        _validate_zip(path)
        receipt = freeze(path, url, datetime.now(UTC), cache)
    with tempfile.NamedTemporaryFile(dir=cache) as tmp:
        tmp.write(json.dumps(receipt, indent=2).encode() + b"\n")
        tmp.flush()
        try:
            os.link(tmp.name, manifest)
        except FileExistsError:
            return cached_receipt()
    return receipt
