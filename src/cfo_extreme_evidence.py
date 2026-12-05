"""Offline accession-level verification of the three frozen V1 influence cases."""

import hashlib
import html
import json
import re
from itertools import groupby
from pathlib import Path

from src.cfo_panel import selected_rows
from src.cfo_vintages import RAW, ROOT, STUDY
from src.sec_bulk import bulk_rows

V2 = ROOT / "research/cfo-robustness-v2"
CACHE = RAW / V2.name
CFO = "NetCashProvidedByUsedInOperatingActivities"
RMG = "0001512074"
SUBSET_HASH = "1ef72f4b07c5226384ca84b4571fbea5d6add6ec5471b4f599b608d5b8d1fb27"


def verify(path: Path, expected: str) -> None:
    with path.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    if digest != expected:
        raise ValueError(f"source checksum mismatch: {path.name}")


def original_rows(manifest, replay):
    cached = CACHE / "original-rows.json"
    if cached.exists() and not replay:
        verify(cached, SUBSET_HASH)
        return json.loads(cached.read_bytes())
    verify(
        STUDY / "sources.json",
        "c5546af2b802202e133f4602a35ef632bab06e54daaf4875edea69a366deece2",
    )
    sources = json.loads((STUDY / "sources.json").read_bytes())
    data = {}
    releases = manifest["accession_releases"]
    for release in sorted(set(releases.values())):
        ids = {a for a, rel in releases.items() if rel == release}
        digest = sources[release]["fsds"]["sha256"]
        archive = RAW / "fsds" / digest
        verify(archive, digest)
        for r in bulk_rows(archive, "sub"):
            if r["adsh"] in ids:
                data[r["adsh"]] = {"release": release, "sub": r, "pre": [], "num": []}
        for table in ("pre", "num"):
            for r in selected_rows(archive, table, ids):
                if table == "num" and (r["coreg"] or r["segments"]):
                    continue
                if table == "pre" and r["inpth"] != "0":
                    continue
                data[r["adsh"]][table].append(r)
    return data


def fact(filing, tag, end, quarters, stmt):
    versions = {
        r["version"]
        for r in filing["pre"]
        if r["stmt"] == stmt and r["tag"] == tag and r["inpth"] == "0"
    }
    values = {
        float(r["value"])
        for r in filing["num"]
        if r["tag"] == tag
        and r["version"] in versions
        and r["version"].startswith("us-gaap/")
        and r["ddate"] == end
        and int(r["qtrs"]) == quarters
        and r["uom"] == "USD"
        and not r["coreg"]
        and not r["segments"]
    }
    if len(values) != 1:
        raise ValueError(f"ambiguous or missing {tag} in {filing['sub']['adsh']}")
    return values.pop()


def check_original_faces(receipts):
    # Check the primary human-readable document, excluding exhibits and XBRL.
    phrases = {
        "0001398432-16-000497": [
            "Balance Sheets December 31, 2015 and 2014 (in thousands",
            "(Inclusive of Discontinued Operations) (in thousands)",
            "Total assets $ 29,718 $ 39,790",
            "Net cash used in operating activities (11,443)",
        ],
        "0001398432-16-000652": [
            "(Inclusive of Discontinued Operations) For the Three Months Ended March 31, 2016 and 2015 (In thousands)",
            "Net cash used in operating activities (580)",
        ],
        "0001548123-16-000494": [
            "Total Assets $ 850 $ 1,023",
            "Net cash used for operating activities (3,077) (6,967)",
        ],
    }
    for accession, checks in phrases.items():
        digest = receipts[accession]["sha256"]
        path = CACHE / digest
        verify(path, digest)
        doc = path.read_bytes().split(b"<DOCUMENT>", 1)[1].split(b"</DOCUMENT>", 1)[0]
        face = " ".join(html.unescape(re.sub("<[^>]+>", " ", doc.decode())).split())
        if not all(s.casefold() in face.casefold() for s in checks):
            raise ValueError(f"original statement mismatch: {accession}")


def reconstruct(filings: list[dict]) -> dict:
    """Return as-filed USD components for one anchor and its five subsequent filings."""
    anchor, q1, q2, _, _, next_q1 = filings
    s = anchor["sub"]
    year = int(s["fy"]) + 1
    ends = [
        f"{year - 1}1231",
        f"{year}0331",
        f"{year}0630",
        f"{year}0930",
        f"{year}1231",
        f"{year + 1}0331",
    ]
    for v, end, fp in zip(
        filings, ends, ["FY", "Q1", "Q2", "Q3", "FY", "Q1"], strict=True
    ):
        sub = v["sub"]
        if (
            sub["period"] != end
            or sub["fy"] != end[:4]
            or sub["cik"] != s["cik"]
            or sub["fp"] != fp
            or sub["nciks"] != "1"
            or sub["fye"] != "1231"
            or sub["form"] != ("10-K" if fp == "FY" else "10-Q")
        ):
            raise ValueError("noncomparable original fiscal period or registrant scope")
    opening = fact(anchor, "Assets", f"{year - 2}1231", 0, "BS")
    closing = fact(anchor, "Assets", ends[0], 0, "BS")
    prior_cfo = fact(anchor, CFO, ends[0], 4, "CF")
    ytd = [
        fact(f, CFO, end, q, "CF")
        for f, end, q in zip(filings[1:], ends[1:], [1, 2, 3, 4, 1], strict=True)
    ]
    rmg = (s["cik"].zfill(10), s["adsh"], q1["sub"]["adsh"]) == (
        RMG,
        "0001398432-16-000497",
        "0001398432-16-000652",
    )
    multiplier = 1000 if rmg else 1
    corroborating_close = fact(q2, "Assets", ends[0], 0, "BS")
    if corroborating_close != closing * multiplier:
        raise ValueError("prior closing balance fails cross-accession check")
    if rmg and fact(next_q1, CFO, ends[1], 1, "CF") != ytd[0] * multiplier:
        raise ValueError("Q1 unit multiplier fails comparative check")
    if not rmg:
        liabilities = fact(anchor, "Liabilities", ends[0], 0, "BS")
        equity = fact(anchor, "StockholdersEquity", ends[0], 0, "BS")
        if closing != liabilities + equity:
            raise ValueError("anchor balance sheet does not tie")
    qtrs = [ytd[1] - ytd[0] * multiplier, ytd[2] - ytd[1], ytd[3] - ytd[2], ytd[4]]
    avg = (opening + closing) / 2
    return {
        "cik": s["cik"].zfill(10),
        "name": s["name"],
        "vintage": year,
        "filings": [
            {k: v["sub"][k] for k in ("adsh", "period", "filed", "form", "name")}
            for v in filings
        ],
        "grid_opening_assets": opening,
        "grid_closing_assets": closing,
        "grid_prior_cfo": prior_cfo,
        "grid_ytd_cfo": ytd,
        "anchor_and_first_q1_unit_multiplier": multiplier,
        "v1_average_assets": avg,
        "v1_forward_cfo": ytd[3] - ytd[0] + ytd[4],
        "quarter_cfo_usd": qtrs,
        "forward_cfo_usd": sum(qtrs),
        "average_assets_usd": avg * multiplier,
        "prior_cfo_usd": prior_cfo * multiplier,
        "target": sum(qtrs) / (avg * multiplier),
    }


def evidence(replay_archives: bool = False) -> list[dict]:
    """Verify receipts and rebuild the three reviewed ratios from first filings."""
    verify(
        V2 / "sources.json",
        "5c43b617f6fc44ce30eed831d4536a87be1a61947cb63825650b86621ff497a0",
    )
    manifest = json.loads((V2 / "sources.json").read_bytes())
    check_original_faces(manifest["submissions"])
    data = original_rows(manifest, replay_archives)
    if {a: v["release"] for a, v in data.items()} != manifest["accession_releases"]:
        raise ValueError("accession set changed")
    rows = sorted(data.values(), key=lambda v: (v["sub"]["cik"], v["sub"]["period"]))
    return [
        reconstruct(list(group))
        for _, group in groupby(rows, key=lambda v: v["sub"]["cik"])
    ]
