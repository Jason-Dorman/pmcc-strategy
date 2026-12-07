"""Restatement audit (SPEC §4): I/B/E/S revenue actuals against what the companies filed.

1. **Every quarter** against XBRL: the first value each company filed for the quarter (a
   three-month revenue fact ending within a week of the I/B/E/S period end; a fourth quarter is
   the first-filed year less the first-filed three quarters), and whether a later filing
   restated it. A gap over 1% is flagged.
2. **A sample** against the original earnings release (fetched by `just ftg-edgar --releases`,
   read offline by `just ftg audit`): the Exhibit 99.1 of the results 8-K
   (item 2.02) for two quarters per name (the first study quarter of 2018 and of 2022), its
   first "revenue … $x billion/million" figure read, kept with the passage.

Writes `results/restatement_audit.csv` and `results/release_audit.csv` (company-filed figures
and derived gaps only; FT-04).
"""

import json
import re
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import polars as pl

from research.fundamental_transmission import edgar as ed
from research.fundamental_transmission import normalize as nz
from research.fundamental_transmission import universe as u
from research.fundamental_transmission.build import RESULTS, write_csv
from research.fundamental_transmission.relationships import filing_text

REVENUE_CONCEPTS = (
    "Revenues",
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "RevenueFromContractWithCustomerIncludingAssessedTax",
    "SalesRevenueNet",
    "SalesRevenueGoodsNet",
)
GAP_FLAG = 0.01
RELEASE_SAMPLE_YEARS = (2018, 2022)


# ── XBRL ────────────────────────────────────────────────────────────────────────────────────


def revenue_facts(ticker: str) -> pl.DataFrame:
    """Every duration revenue fact any of the name's CIKs filed: start, end, value, filed."""
    rows: list[dict[str, Any]] = []
    for cik in u.BY_TICKER[ticker].ciks:
        path = ed.EDGAR / "companyfacts" / f"CIK{cik}.json"
        if not path.exists():
            continue
        facts = json.loads(path.read_text(encoding="utf-8")).get("facts", {}).get("us-gaap", {})
        for concept in REVENUE_CONCEPTS:
            for unit in facts.get(concept, {}).get("units", {}).get("USD", []):
                if "start" not in unit:
                    continue
                rows.append(
                    {
                        "concept": concept,
                        "start": date.fromisoformat(unit["start"]),
                        "end": date.fromisoformat(unit["end"]),
                        "value": float(unit["val"]),
                        "filed": date.fromisoformat(unit["filed"]),
                        "accession": unit["accn"],
                        "form": unit.get("form"),
                    }
                )
    return pl.DataFrame(rows).with_columns(
        (pl.col("end") - pl.col("start")).dt.total_days().alias("days")
    )


def _near(frame: pl.DataFrame, end: date, low: int, high: int) -> pl.DataFrame:
    return frame.filter(
        pl.col("days").is_between(low, high)
        & pl.col("end").is_between(end - timedelta(days=7), end + timedelta(days=7))
    )


def _first_and_restated(frame: pl.DataFrame) -> tuple[float | None, date | None, bool]:
    """The first-filed value, its date, and whether any later filing reported another value
    (beyond 0.1%) for the same span. The largest concept wins on a tie of filing dates."""
    if frame.is_empty():
        return None, None, False
    ordered = frame.sort(["filed", "value"], descending=[False, True])
    first = ordered.row(0, named=True)
    later = ordered.filter(pl.col("filed") > first["filed"])["value"].to_list()
    restated = any(abs(v / first["value"] - 1) > 0.001 for v in later if first["value"])
    return first["value"], first["filed"], restated


def quarter_value(
    facts: pl.DataFrame, period_end: date
) -> tuple[float | None, date | None, bool, str]:
    q = _near(facts, period_end, 80, 100)
    if not q.is_empty():
        value, filed, restated = _first_and_restated(q)
        return value, filed, restated, "quarter"
    year = _near(facts, period_end, 350, 380)
    value, filed, restated = _first_and_restated(year)
    if value is None:
        return None, None, False, "missing"
    starts = year.row(0, named=True)["start"]
    nine = facts.filter(
        pl.col("days").is_between(260, 285)
        & pl.col("start").is_between(starts - timedelta(days=7), starts + timedelta(days=7))
    )
    nine_value, _, nine_restated = _first_and_restated(nine)
    if nine_value is None:
        return None, None, False, "missing"
    return value - nine_value, filed, restated or nine_restated, "derived_q4"


def restatements() -> pl.DataFrame:
    actuals = nz.actuals().filter(pl.col("report_utc").dt.date() >= u.EVENTS_FROM)
    rows: list[dict[str, Any]] = []
    facts = {t: revenue_facts(t) for t in u.TICKERS}
    for a in actuals.iter_rows(named=True):
        if a["period_end"] is None:
            continue
        value, filed, restated, kind = quarter_value(
            facts[a["ticker"]], date.fromisoformat(a["period_end"])
        )
        gap = a["revenue_actual"] / value - 1 if value and a["revenue_actual"] else None
        rows.append(
            {
                "ticker": a["ticker"],
                "fperiod": a["fperiod"],
                "period_end": a["period_end"],
                "xbrl_kind": kind,
                "xbrl_first_filed": filed,
                "xbrl_later_restated": restated,
                "ibes_vs_first_filed": gap,
                "flag": gap is not None and abs(gap) > GAP_FLAG,
            }
        )
    out = pl.DataFrame(rows)
    write_csv(out, RESULTS / "restatement_audit.csv")
    return out


# ── earnings releases ───────────────────────────────────────────────────────────────────────

RELEASE_FIGURE = re.compile(
    r"(?:revenue|revenues|net sales)\b[^$]{0,80}?\$\s?([\d,]+(?:\.\d+)?)\s?(billion|million)",
    re.IGNORECASE,
)


def release_sample(actuals: pl.DataFrame, filings: pl.DataFrame) -> list[dict[str, Any]]:
    """For each name and sample year, the first study quarter reported that year and its
    results 8-K (item 2.02) accepted within a day of the I/B/E/S report time."""
    picks: list[dict[str, Any]] = []
    for ticker in u.TICKERS:
        for year in RELEASE_SAMPLE_YEARS:
            quarter = actuals.filter(
                (pl.col("ticker") == ticker) & (pl.col("report_utc").dt.year() == year)
            ).sort("report_utc")
            if quarter.is_empty():
                continue
            q = quarter.row(0, named=True)
            k = filings.filter(
                (pl.col("ticker") == ticker)
                & pl.col("form").is_in(["8-K"])
                & pl.col("items").str.contains("2.02")
                & (pl.col("accepted_utc") - q["report_utc"]).dt.total_hours().abs().le(24)
            )
            if not k.is_empty():
                picks.append(q | k.row(0, named=True))
    return picks


def exhibit_name(index_html: str) -> str | None:
    """The EX-99.1 document's file name from a filing index page."""
    for row in re.findall(r"(?is)<tr[^>]*>(.*?)</tr>", index_html):
        if re.search(r">\s*EX-99\.?1\s*<", row):
            link = re.search(r'href="[^"]*/([^"/]+\.htm[l]?)"', row)
            if link:
                return link.group(1)
    return None


def _kept(path: Path, url: str, fetch: bool) -> None:
    """Fetch `url` into `path` when asked to (`just ftg-edgar --releases`); offline, a missing
    file is an error, never an empty answer."""
    if fetch:
        ed.fetch_kept(path, url, archives=True)
    elif not path.exists():
        raise FileNotFoundError(f"{path.name} not kept; run just ftg-edgar --releases")


def release_figure(cik: str, accession: str, fetch: bool) -> tuple[float | None, str | None]:
    folder = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession.replace('-', '')}"
    index_path = ed.EDGAR / "releases" / f"{accession}-index.htm"
    _kept(index_path, f"{folder}/{accession}-index.htm", fetch)
    name = exhibit_name(index_path.read_text(encoding="utf-8", errors="replace"))
    if name is None:
        return None, None
    doc = ed.EDGAR / "releases" / f"{accession}_{name}"
    _kept(doc, f"{folder}/{name}", fetch)
    text = filing_text(doc.read_text(encoding="utf-8", errors="replace"))
    m = RELEASE_FIGURE.search(text)
    if m is None:
        return None, None
    scale = 1e9 if m.group(2).lower() == "billion" else 1e6
    passage = text[max(0, m.start() - 80) : m.end() + 40].replace("\n", " ")
    return float(m.group(1).replace(",", "")) * scale, passage


def releases(fetch: bool = False) -> pl.DataFrame:
    actuals = nz.actuals()
    rows: list[dict[str, Any]] = []
    for pick in release_sample(actuals, ed.filings()):
        value, passage = release_figure(pick["cik"], pick["accessionNumber"], fetch)
        gap = pick["revenue_actual"] / value - 1 if value else None
        rows.append(
            {
                "ticker": pick["ticker"],
                "fperiod": pick["fperiod"],
                "accession": pick["accessionNumber"],
                "accepted_utc": pick["accepted_utc"],
                "release_revenue": value,
                "ibes_vs_release": gap,
                "flag": gap is None or abs(gap) > GAP_FLAG,
                "passage": passage,
            }
        )
    out = pl.DataFrame(rows)
    write_csv(out, RESULTS / "release_audit.csv")
    return out
