"""Customer and supplier relationships from the filings' own words (SPEC §3).

Deterministic and auditable: each filing's text is split into sentences; a sentence naming
another universe company is classified by fixed keyword patterns, and the passage is kept with
the filing's accession, URL and acceptance time. Nothing comes from present-day knowledge, and no
language model reads the filings: an unrecognised sentence is `other`, never guessed.

Types (the counterparty C as the filer F describes it):
- `customer`: C buys from F (sales to C, C accounted for x% of revenue, C among our customers);
- `supplier`: C sells to F (we purchase from C, C supplies or manufactures for us);
- `competitor`: C competes with F (kept, never used as a link: its direction is ambiguous);
- `other`: trademarks, litigation, partnerships, software dependence and everything else.

A revenue share is read only from a customer sentence that states one for C ("accounted for 10%
of our net revenue"); otherwise it is unknown (null), never imputed.
"""

import html
import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, final

import polars as pl

from research.fundamental_transmission import edgar as ed
from research.fundamental_transmission import universe as u

PASSAGE_CHARS = 700
VALID_DAYS = {"10-K": 400, "10-Q": 120}

# Words that make a sentence about something other than trade between the two companies.
NOT_TRADE = re.compile(
    r"trademark|registered mark|\blitigation\b|\blawsuit|\bcomplaint\b|\bsued\b|\bpatent|"
    r"\bacqui(?:re|red|sition)|\bmerger\b|tender offer|\barbitration|\bsettlement\b|"
    r"vice president|chief \w+ officer|\bserved as\b|\bcareer\b|board of directors|"
    r"current or potential|\bpotential customers",
    re.IGNORECASE,
)
COMPETE = re.compile(r"\bcompet(?:e|es|ed|ing|itor|itors|ition|itive)\b", re.IGNORECASE)


def _customer_patterns(alias: str) -> list[re.Pattern[str]]:
    a = rf"\b{re.escape(alias)}\b"
    return [
        re.compile(rf"(?:sales|revenues?|shipments)\s+(?:\w+\s+){{0,3}}to\s+(?:\w+\s+){{0,2}}{a}"),
        re.compile(rf"{a}[^.;]{{0,260}}\b(?:account(?:ed|s)\s+for|constitut(?:ed|es)|comprised)\b"),
        re.compile(
            rf"customers?\s+(?:accounting for|that accounted for|comprising)[^.]{{0,200}}{a}",
            re.IGNORECASE,
        ),
        re.compile(rf"\brevenues?\s+from\b[^.;]{{0,120}}{a}"),
        re.compile(
            rf"\b(?:dependent|depends|depend)\s+on\b[^.;]{{0,160}}\bsuccess of\b[^.;]{{0,160}}{a}"
        ),
        re.compile(
            rf"{a}[^.;]{{0,60}}\b(?:is|was|as|remains?|became|been)\s+(?:our|one of our|a)\s+"
            rf"(?:\w+\s+){{0,3}}customers?\b"
        ),
        re.compile(
            rf"customers?,?\s+(?:such as|including|like|include|includes)\b[^.;]{{0,160}}{a}"
        ),
        re.compile(rf"{a}[^.;]{{0,40}}\b(?:purchases|purchased|buys|bought)\b"),
        re.compile(rf"\b(?:largest|significant|major|key|top)\s+customers?\b[^.]{{0,200}}{a}"),
        re.compile(rf"{a}[^.;]{{0,60}}\b(?:largest|significant|major|key)\s+customers?\b"),
    ]


def _supplier_patterns(alias: str) -> list[re.Pattern[str]]:
    a = rf"\b{re.escape(alias)}\b"
    return [
        re.compile(
            rf"\b(?:purchase|purchases|purchased|buy|buys|source|sources|sourced|obtain|"
            rf"obtains|procure|procures)\b[^.;]{{0,100}}\bfrom\b[^.;]{{0,80}}{a}"
        ),
        re.compile(
            rf"{a}[^.;]{{0,60}}\b(?:supplies|supplied|supplier|suppliers|manufactures"
            rf" for us|provides us)\b"
        ),
        re.compile(
            rf"\bsuppliers?,?\s+(?:such as|including|like|include|includes)\b[^.;]{{0,160}}{a}"
        ),
        re.compile(rf"\b(?:memory|wafers?|components?|substrates?)\s+from\b[^.;]{{0,80}}{a}"),
        re.compile(
            rf"\b(?:rely|relies|depend|depends)\s+(?:\w+\s+){{0,3}}on\s+{a}[^.;]{{0,80}}"
            rf"\b(?:supply|supplies|manufactur\w*|wafers?|memory|components?)\b"
        ),
    ]


PATTERNS: dict[str, tuple[dict[str, list[re.Pattern[str]]], dict[str, list[re.Pattern[str]]]]] = {
    c.ticker: (
        {a: _customer_patterns(a) for a in c.aliases},
        {a: _supplier_patterns(a) for a in c.aliases},
    )
    for c in u.COMPANIES
}
PERCENT = re.compile(
    r"(?:(more than|greater than|over|at least|approximately|about|less than)\s+)?"
    r"(\d{1,3}(?:\.\d+)?\s?%|ten percent|five percent|twenty percent)",
    re.IGNORECASE,
)
WORD_PERCENT = {"ten percent": 0.10, "five percent": 0.05, "twenty percent": 0.20}
# A share must be stated as a share of revenue ("… 47% … of the Company's net revenue"), not
# a tax rate or a receivables share that happens to sit in the same sentence.
SHARE_OF_REVENUE = re.compile(
    r"(?:%|percent)(?: or more)? of (?:[\w\u2019']+\s+){0,3}(?:revenues?|net sales|sales)\b",
    re.IGNORECASE,
)
GROUPED = re.compile(r"\bcollectively\b|\btop (?:five|ten|5|10)\b", re.IGNORECASE)
# Company suffixes whose period is not a sentence end ("Apple Inc. accounted for …").
ABBREVIATIONS = re.compile(r"\b(Inc|Corp|Ltd|Co|L\.P|N\.V|S\.A|plc|Mr|Ms|Dr|No|U\.S)\.")


# ── text ────────────────────────────────────────────────────────────────────────────────────


def filing_text(raw: str) -> str:
    """A filing's visible text: tags dropped, block ends as line breaks, spaces collapsed."""
    s = re.sub(r"(?is)<(script|style|ix:header)[^>]*>.*?</\1>", " ", raw)
    s = re.sub(r"(?i)<br\s*/?>|</(?:p|div|tr|li|h\d|table)>", "\n", s)
    s = re.sub(r"(?i)</t[dh]>", " | ", s)
    s = re.sub(r"(?s)<[^>]+>", " ", s)
    s = html.unescape(s).replace("\xa0", " ").replace("​", "")
    s = re.sub(r"[ \t\r\f\v]+", " ", s)
    return re.sub(r"\n\s*\n+", "\n", s)


SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z(•])|\n")


def sentences(text: str) -> Iterator[str]:
    """Sentences, with company-suffix periods dropped first so they don't end one."""
    for part in SENTENCE_END.split(ABBREVIATIONS.sub(r"\1", text)):
        part = part.strip(" |")
        if part:
            yield part


# ── classification ──────────────────────────────────────────────────────────────────────────


def mentioned(sentence: str, filer: str) -> list[tuple[str, str]]:
    """(ticker, alias) of each other universe company the sentence names."""
    out: list[tuple[str, str]] = []
    for company in u.COMPANIES:
        if company.ticker == filer:
            continue
        for alias in company.aliases:
            if re.search(rf"\b{re.escape(alias)}\b", sentence):
                out.append((company.ticker, alias))
                break
    return out


def classify(sentence: str, counterparty: str, alias: str) -> str:
    """`customer`, `supplier`, `competitor` or `other` (module docstring)."""
    customer, supplier = PATTERNS[counterparty]
    if NOT_TRADE.search(sentence):
        return "other"
    if any(p.search(sentence) for p in customer[alias]):
        return "customer"
    if any(p.search(sentence) for p in supplier[alias]):
        return "supplier"
    if COMPETE.search(sentence):
        return "competitor"
    return "other"


def revenue_share(sentence: str, alias: str) -> tuple[float | None, str | None]:
    """The revenue share a customer sentence states for the alias: the first percentage after
    it, else the last before it ("customers accounting for greater than 10% … included Micron"),
    with its qualifier ("more than", …). (None, None) when none is stated, or when the figure is
    a group's ("collectively", "top five"), never the alias's own."""
    at = re.search(rf"\b{re.escape(alias)}\b", sentence)
    if at is None or GROUPED.search(sentence):
        return (None, None)
    if not SHARE_OF_REVENUE.search(sentence):
        return (None, None)
    after = PERCENT.search(sentence, at.end())
    before = list(PERCENT.finditer(sentence, 0, at.start()))
    m = after or (before[-1] if before else None)
    if m is None:
        return (None, None)
    figure = m.group(2).lower()
    share = WORD_PERCENT.get(figure) or float(figure.rstrip("% ")) / 100
    return (share, m.group(1).lower() if m.group(1) else None)


# ── evidence ─────────────────────────────────────────────────────────────────────────────────


@final
@dataclass(frozen=True, slots=True)
class Filing:
    ticker: str
    cik: str
    form: str
    accession: str
    accepted_utc: datetime
    report_date: str
    url: str
    path: Path


def periodic_filings() -> list[Filing]:
    out: list[Filing] = []
    for r in ed.periodic(ed.filings()).iter_rows(named=True):
        path = ed.document_path(r["ticker"], r["accessionNumber"])
        url = ed.document_url(r["cik"], r["accessionNumber"], r["primaryDocument"])
        out.append(
            Filing(
                r["ticker"],
                r["cik"],
                r["form"],
                r["accessionNumber"],
                r["accepted_utc"],
                r["reportDate"],
                url,
                path,
            )
        )
    return out


def mentions(filing: Filing) -> Iterator[dict[str, Any]]:
    """Every sentence of `filing` naming another universe company, classified."""
    text = filing_text(filing.path.read_text(encoding="utf-8", errors="replace"))
    for sentence in sentences(text):
        for ticker, alias in mentioned(sentence, filing.ticker):
            kind = classify(sentence, ticker, alias)
            share, qualifier = (
                revenue_share(sentence, alias) if kind == "customer" else (None, None)
            )
            yield {
                "filer": filing.ticker,
                "counterparty": ticker,
                "type": kind,
                "revenue_share": share,
                "share_qualifier": qualifier,
                "form": filing.form,
                "fiscal_period_end": filing.report_date,
                "accession": filing.accession,
                "url": filing.url,
                "accepted_utc": filing.accepted_utc,
                "passage": sentence[:PASSAGE_CHARS],
            }


def all_mentions(filings: list[Filing]) -> pl.DataFrame:
    rows = [m for f in filings if f.path.exists() for m in mentions(f)]
    return pl.DataFrame(rows).unique(
        subset=["accession", "counterparty", "type", "passage"], keep="first", maintain_order=True
    )


def missing_documents(filings: list[Filing]) -> list[str]:
    return [f.accession for f in filings if not f.path.exists()]


# ── validity ─────────────────────────────────────────────────────────────────────────────────


def _lapse(f: Filing, later: list[Filing]) -> datetime:
    """When `f`'s evidence lapses: F's next filing of the same kind (SPEC §3), else a cap."""
    kinds = ("10-K",) if f.form == "10-K" else ("10-Q", "10-K")
    nxt = [g.accepted_utc for g in later if g.form in kinds and g.accepted_utc > f.accepted_utc]
    return min(nxt) if nxt else f.accepted_utc + timedelta(days=VALID_DAYS[f.form])


def evidence(filings: list[Filing], found: pl.DataFrame) -> pl.DataFrame:
    """The customer and supplier mentions, one row per filing and pair, each with its validity
    interval [valid_from, valid_to) and the pair's roles (`supplier_ticker` sells to
    `customer_ticker`)."""
    by_filer: dict[str, list[Filing]] = {}
    for f in filings:
        by_filer.setdefault(f.ticker, []).append(f)
    lapse = {f.accession: _lapse(f, by_filer[f.ticker]) for f in filings}
    links = found.filter(pl.col("type").is_in(["customer", "supplier"]))
    if links.is_empty():
        return links
    links = links.with_columns(
        pl.col("accession")
        .replace_strict(lapse, return_dtype=pl.Datetime("us", "UTC"))
        .alias("valid_to"),
        pl.col("accepted_utc").alias("valid_from"),
        pl.when(pl.col("type") == "customer")
        .then(pl.col("filer"))
        .otherwise(pl.col("counterparty"))
        .alias("supplier_ticker"),
        pl.when(pl.col("type") == "customer")
        .then(pl.col("counterparty"))
        .otherwise(pl.col("filer"))
        .alias("customer_ticker"),
    )
    return (
        links.sort("revenue_share", descending=True, nulls_last=True)
        .group_by(["accession", "supplier_ticker", "customer_ticker"], maintain_order=True)
        .first()
        .sort("valid_from", "supplier_ticker", "customer_ticker")
    )
