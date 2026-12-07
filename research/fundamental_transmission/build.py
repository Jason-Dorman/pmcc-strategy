"""From the caches to the study's tables, no network (SPEC §3 to §7).

- `relationships`: every classified mention and the customer/supplier evidence with validity →
  `results/relationships.csv` (public SEC passages) and `results/mentions_by_pair.csv`;
- `build`: source events and source-target pairs → `results/local/*.parquet` (with LSEG
  levels; gitignored) and the derived `results/events.csv` and `results/pairs.csv` (FT-04);
  the broker detail's alignment check → `results/detail_check.json` (FT-05).
"""

import json
from pathlib import Path
from typing import Any

import polars as pl

from research.fundamental_transmission import edgar as ed
from research.fundamental_transmission import events as ev
from research.fundamental_transmission import normalize as nz
from research.fundamental_transmission import relationships as rs

HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results"
LOCAL = RESULTS / "local"

EVIDENCE_COLUMNS = [
    "supplier_ticker",
    "customer_ticker",
    "filer",
    "type",
    "revenue_share",
    "share_qualifier",
    "form",
    "fiscal_period_end",
    "accession",
    "url",
    "accepted_utc",
    "valid_from",
    "valid_to",
    "passage",
]
EVENT_COLUMNS = [
    "event_id",
    "source",
    "fperiod",
    "event_date",
    "period",
    "consensus_date",
    "z_rev",
    "z_eps",
    "rev_surprise_pct",
    "linked_targets",
]
# Raw LSEG levels never leave results/local/ (FT-04).
PAIR_PRIVATE = {"target_base_date"}


def write_csv(frame: pl.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        frame.write_csv(handle, float_precision=6, datetime_format="%Y-%m-%dT%H:%M:%SZ")


def relationships() -> tuple[pl.DataFrame, pl.DataFrame]:
    filings = rs.periodic_filings()
    missing = rs.missing_documents(filings)
    if missing:
        raise FileNotFoundError(f"{len(missing)} filings not downloaded; run just ftg-edgar")
    found = rs.all_mentions(filings)
    evidence = rs.evidence(filings, found)
    write_csv(evidence.select(EVIDENCE_COLUMNS), RESULTS / "relationships.csv")
    summary = (
        found.group_by("filer", "counterparty", "type")
        .agg(pl.len().alias("sentences"), pl.col("accession").n_unique().alias("filings"))
        .sort("filer", "counterparty", "type")
    )
    write_csv(summary, RESULTS / "mentions_by_pair.csv")
    LOCAL.mkdir(parents=True, exist_ok=True)
    found.write_parquet(LOCAL / "mentions.parquet")
    return evidence, summary


def eight_ks(filings: pl.DataFrame) -> dict[str, list[Any]]:
    k = filings.filter(pl.col("form").is_in(["8-K", "8-K/A"])).sort("accepted_utc")
    out: dict[str, list[Any]] = {}
    for t, stamp in k.select("ticker", "accepted_utc").iter_rows():
        out.setdefault(t, []).append(stamp)
    return out


def context(evidence: pl.DataFrame, with_detail: bool = True) -> tuple[ev.Context, pl.DataFrame]:
    actuals = nz.actuals()
    consensus, _ = nz.consensus()
    prices = nz.prices()
    calendar = ev.Calendar.of(nz.sessions(prices))
    ctx = ev.Context(
        calendar,
        ev.Consensus.of(consensus),
        ev.Reports.of(actuals),
        ev.Brokers.of(broker_detail(with_detail)),
        ev.Prices.of(prices, calendar),
        ev.Links(evidence.to_dicts()),
        eight_ks(ed.filings()),
    )
    return ctx, actuals


NO_DETAIL = {
    "measure": pl.String,
    "ticker": pl.String,
    "fperiod": pl.String,
    "broker": pl.String,
    "stamp_utc": pl.Datetime("us", "UTC"),
    "value": pl.Float64,
    "ambiguous": pl.Boolean,
}


def broker_detail(with_detail: bool) -> pl.DataFrame:
    """The broker estimates, or none when skipped or when their sub-fields don't line up row by
    row (FT-05). The check's counts → `results/detail_check.json` (counts only, FT-04)."""
    if not with_detail:
        check: dict[str, Any] = {"used": False, "reason": "skipped (--no-detail)"}
        frame = pl.DataFrame(schema=NO_DETAIL)
    else:
        frame, counts = nz.detail()
        used = nz.detail_aligned(counts)
        check = {**counts, "used": used, "reason": "aligned" if used else "misaligned (FT-05)"}
        frame = frame if used else pl.DataFrame(schema=NO_DETAIL)
    RESULTS.mkdir(parents=True, exist_ok=True)
    with (RESULTS / "detail_check.json").open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(check, handle, indent=1)
        handle.write("\n")
    return frame


def build(with_detail: bool = True) -> tuple[pl.DataFrame, pl.DataFrame]:
    evidence, _ = relationships()
    ctx, actuals = context(evidence, with_detail)
    events = ev.source_events(actuals, ctx.consensus)
    pairs = ev.pairs(ctx, events)
    linked = pairs.group_by("event_id").agg(pl.col("linked").sum().alias("linked_targets"))
    events = events.join(linked, on="event_id", how="left")
    LOCAL.mkdir(parents=True, exist_ok=True)
    events.write_parquet(LOCAL / "events.parquet")
    pairs.write_parquet(LOCAL / "pairs.parquet")
    write_csv(events.select(EVENT_COLUMNS), RESULTS / "events.csv")
    write_csv(pairs.drop([c for c in PAIR_PRIVATE if c in pairs.columns]), RESULTS / "pairs.csv")
    return events, pairs
