"""SEC EDGAR acquisition (SPEC §2, §3): filing lists, XBRL facts and 10-K/10-Q documents.

Only this module contacts EDGAR, with the standard library, sending nothing about the user or the
project beyond the `User-Agent` the SEC's fair-access policy asks for:

- `data.sec.gov` (submissions, XBRL company facts) answers a generic client name;
- `www.sec.gov/Archives` (the documents) refuses one, so documents are asked only when
  `SEC_USER_AGENT` is set in the environment (the PO's choice of contact; never printed).

Everything lands in the gitignored `data_cache/ftg/edgar/`, a file per answer, never overwritten
(a rerun skips what is kept). At most ~5 requests a second (the SEC allows 10). A failed request
raises: nothing is written for it, and it is never read as "no filing".

`acceptanceDateTime` is UTC: Apple's results 8-Ks are stamped 20:30Z in summer and 21:30Z in
winter, its 16:30 ET release (checked 2026-12-07; DATA_QUALITY §2).
"""

import gzip
import json
import os
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import polars as pl

from research.fundamental_transmission import universe as u

ROOT = Path(__file__).resolve().parents[2]
EDGAR = ROOT / "data_cache" / "ftg" / "edgar"
GENERIC_AGENT = "ftg-research-script/0.1"
PAUSE_SECONDS = 0.2
PERIODIC_FORMS = ("10-K", "10-Q")


class EdgarError(RuntimeError):
    """EDGAR refused or failed a request; nothing was written for it."""


def agent(archives: bool) -> str:
    declared = os.environ.get("SEC_USER_AGENT", "").strip()
    if declared:
        return declared
    if archives:
        raise EdgarError(
            "www.sec.gov/Archives needs a declared User-Agent: set SEC_USER_AGENT "
            "(e.g. in the gitignored .env) to the contact the SEC should see"
        )
    return GENERIC_AGENT


def fetch(url: str, archives: bool = False) -> bytes:
    request = urllib.request.Request(
        url, headers={"User-Agent": agent(archives), "Accept-Encoding": "gzip"}
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            body: bytes = response.read()
            encoding = response.headers.get("Content-Encoding", "")
    except (urllib.error.URLError, TimeoutError) as exc:
        raise EdgarError(f"{url}: {exc}") from exc
    time.sleep(PAUSE_SECONDS)
    return gzip.decompress(body) if encoding == "gzip" else body


def keep(path: Path, body: bytes) -> None:
    """Write `body` once, via a staged file."""
    if path.exists():
        raise FileExistsError(f"{path.as_posix()} exists; never overwritten")
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = path.with_name(path.name + ".partial")
    staged.write_bytes(body)
    staged.replace(path)


def fetch_kept(path: Path, url: str, archives: bool = False) -> bool:
    """Fetch `url` into `path` unless it's already kept; True when it was fetched now."""
    if path.exists():
        return False
    keep(path, fetch(url, archives))
    return True


# ── submissions and facts (data.sec.gov) ─────────────────────────────────────────────────────


def submission_paths(cik: str) -> list[Path]:
    main = EDGAR / "submissions" / f"CIK{cik}.json"
    paths = [main]
    if main.exists():
        pages = json.loads(main.read_text(encoding="utf-8"))["filings"].get("files", [])
        paths += [EDGAR / "submissions" / str(p["name"]) for p in pages]
    return paths


def pull_submissions() -> int:
    fetched = 0
    for company in u.COMPANIES:
        for cik in company.ciks:
            main = EDGAR / "submissions" / f"CIK{cik}.json"
            fetched += fetch_kept(main, f"https://data.sec.gov/submissions/CIK{cik}.json")
            for page in submission_paths(cik)[1:]:
                url = f"https://data.sec.gov/submissions/{page.name}"
                fetched += fetch_kept(page, url)
    return fetched


def pull_companyfacts() -> int:
    fetched = 0
    for company in u.COMPANIES:
        for cik in company.ciks:
            path = EDGAR / "companyfacts" / f"CIK{cik}.json"
            url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
            try:
                fetched += fetch_kept(path, url)
            except EdgarError:
                if cik == company.ciks[0]:
                    raise  # a predecessor CIK may have no XBRL facts; the current one must
    return fetched


def _columns(block: dict[str, Any]) -> Iterator[dict[str, Any]]:
    names = ("accessionNumber", "filingDate", "acceptanceDateTime", "form", "items")
    for i in range(len(block["form"])):
        row = {n: block[n][i] for n in names}
        row["primaryDocument"] = block["primaryDocument"][i]
        row["reportDate"] = block["reportDate"][i]
        yield row


def filings() -> pl.DataFrame:
    """Every filing of the ten names' CIKs in the kept submissions: form, accession, acceptance
    (UTC), report date, primary document and 8-K items."""
    rows: list[dict[str, Any]] = []
    for company in u.COMPANIES:
        for cik in company.ciks:
            for path in submission_paths(cik):
                if not path.exists():
                    continue
                data = json.loads(path.read_text(encoding="utf-8"))
                block = data["filings"]["recent"] if "filings" in data else data
                rows += [r | {"ticker": company.ticker, "cik": cik} for r in _columns(block)]
    frame = pl.DataFrame(rows).unique(subset=["accessionNumber", "cik"], keep="first")
    return frame.with_columns(
        pl.col("acceptanceDateTime")
        .str.to_datetime("%Y-%m-%dT%H:%M:%S%.fZ", time_zone="UTC")
        .alias("accepted_utc"),
        pl.col("filingDate").str.to_date().alias("filed"),
    ).sort("ticker", "accepted_utc")


def periodic(frame: pl.DataFrame) -> pl.DataFrame:
    """The 10-Ks and 10-Qs (no amendments) filed in the study's window."""
    return frame.filter(
        pl.col("form").is_in(PERIODIC_FORMS)
        & (pl.col("filed") >= u.FILINGS_FROM)
        & (pl.col("filed") <= u.EVENTS_TO)
    )


def document_url(cik: str, accession: str, document: str) -> str:
    return (
        f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/"
        f"{accession.replace('-', '')}/{document}"
    )


def document_path(ticker: str, accession: str) -> Path:
    return EDGAR / "docs" / ticker / f"{accession}.htm"


def pull_documents(frame: pl.DataFrame) -> int:
    fetched = 0
    for row in periodic(frame).iter_rows(named=True):
        path = document_path(row["ticker"], row["accessionNumber"])
        url = document_url(row["cik"], row["accessionNumber"], row["primaryDocument"])
        fetched += fetch_kept(path, url, archives=True)
    return fetched


def pull(documents: bool) -> dict[str, int]:
    counts = {"submissions": pull_submissions(), "companyfacts": pull_companyfacts()}
    if documents:
        counts["documents"] = pull_documents(filings())
    return counts


def plan() -> dict[str, int]:
    """Requests a full pull would send now (submission pages counted once the main files exist)."""
    ciks = sum(len(c.ciks) for c in u.COMPANIES)
    pages = sum(len(submission_paths(cik)) - 1 for c in u.COMPANIES for cik in c.ciks)
    kept = (EDGAR / "submissions").exists()
    docs = periodic(filings()).height if kept else 0
    return {"submissions": ciks + pages, "companyfacts": ciks, "documents": docs}
