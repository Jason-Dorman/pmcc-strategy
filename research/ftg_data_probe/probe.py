"""FTG-01's data-availability probe: what LSEG answers for ten technology names, 2018 to 2026.

Research only: no strategy, no parameters, no backtest. Each part asks the small, bounded requests
`trials.py` lists and keeps what came back:

- `supply_chain`: the six supply-chain fields now, one at a time, and as of past dates (do past
  dates change the answer, or is it today's list?);
- `estimates`: consensus as of past calculation dates and for fixed fiscal periods, actuals,
  revision, detail, guidance and surprise fields;
- `follow_up`: what the first answers raised (analyst detail in the past, a fixed quarter's
  path, unadjusted per-share values, retries of requests that timed out); `follow_up_2`:
  guidance's value fields and more revision names;
- `events`: report dates, the event fields, and candidate fields for a time of day;
- `documents`: organisation ids, news headlines (results and transcripts, now and in past
  windows), one story's size, and the filings store;
- `prices`: daily closes, bid and ask from 2018, and unadjusted closes across four splits;
- `option_splits`: NVDA's June 2024 contracts at their post-split strikes;
- `options`: at- and ~5%-out-of-the-money calls and puts ~30 days before five expiries, by name.

Writes `data_cache/probes/ftg_{part}_{time}.json` (gitignored, never overwritten): every row LSEG
sent, every error as LSEG worded it. The console prints counts only. An outage (a closed session)
aborts and writes nothing (CLAUDE.md › LSEG); a request LSEG refuses is an answer, recorded.
"""

import json
import logging
import os
from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from contextlib import AbstractContextManager
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any, cast

import polars as pl
import structlog
import typer

from pmcc.data.fetch import BarRequest, RicsResult, fetch_rics
from pmcc.data.lseg.explore import LsegExplore
from pmcc.data.provider import HistoryProvider, Interval, TransientError
from research.conditional_option_risk_pricing.data_acquisition import (
    OPTION_FIELDS,
    Caret,
    SessionKind,
    Spelling,
    option_ric,
    two_sided,
    wide,
)
from research.conditional_option_risk_pricing.spread_pricing import Right
from research.ftg_data_probe import trials as t

ROOT = Path(__file__).resolve().parents[2]
PROBES = ROOT / "data_cache" / "probes"
SECONDS_PER_REQUEST = (1, 4)
Report = dict[str, Any]


class Part(StrEnum):
    SUPPLY_CHAIN = "supply_chain"
    ESTIMATES = "estimates"
    FOLLOW_UP = "follow_up"
    FOLLOW_UP_2 = "follow_up_2"
    EVENTS = "events"
    DOCUMENTS = "documents"
    PRICES = "prices"
    OPTIONS = "options"
    OPTION_SPLITS = "option_splits"


# ── get_data trials ──────────────────────────────────────────────────────────────────────────


def records_row(explore: LsegExplore, trial: t.Records) -> Report:
    """One trial's answer: its columns and every row, or LSEG's error."""
    row: Report = {
        "trial": trial.name,
        "universe": list(trial.universe),
        "fields": list(trial.fields),
        "parameters": trial.parameters,
    }
    try:
        columns, rows = explore.records(trial.universe, trial.fields, trial.parameters or None)
    except TransientError as exc:
        return row | {"error": str(exc)[:600]}
    return row | {"columns": columns, "rows": rows} | summary(columns, rows)


def summary(columns: Sequence[str], rows: Sequence[Sequence[str | None]]) -> Report:
    """Counts: rows, non-empty cells by column, rows by instrument, and rows with any value
    beyond the instrument (LSEG answers a field it can't fill with an empty row)."""
    filled = [r for r in rows if any(v is not None for v in r[1:])]
    return {
        "n_rows": len(rows),
        "n_filled_rows": len(filled),
        "non_null": {c: sum(1 for r in rows if r[i] is not None) for i, c in enumerate(columns)},
        "by_instrument": dict(Counter(r[0] for r in filled if r)),
    }


def overlap(a: Sequence[Sequence[str | None]], b: Sequence[Sequence[str | None]]) -> Report:
    """How alike two answers are: rows in both, in either, and their ratio (1.0: identical)."""
    left, right = {tuple(r) for r in a}, {tuple(r) for r in b}
    union = left | right
    return {
        "in_both": len(left & right),
        "only_this": len(left - right),
        "only_other": len(right - left),
        "jaccard": round(len(left & right) / len(union), 4) if union else None,
    }


def records_part(explore: LsegExplore, batch: Sequence[t.Records]) -> list[Report]:
    out: list[Report] = []
    by_name: dict[str, Report] = {}
    for trial in batch:
        row = records_row(explore, trial)
        other = by_name.get(trial.compare_to or "")
        if other is not None and "rows" in row and "rows" in other:
            row["compared_with"] = {"trial": trial.compare_to} | overlap(row["rows"], other["rows"])
        by_name[trial.name] = row
        out.append(row)
    return out


# ── documents ─────────────────────────────────────────────────────────────────────────────────


def headlines_row(explore: LsegExplore, trial: t.Headlines) -> Report:
    row: Report = {
        "trial": trial.name,
        "query": trial.query,
        "start": trial.start.isoformat(),
        "end": trial.end.isoformat(),
        "count": trial.count,
    }
    try:
        rows = explore.headlines(trial.query, trial.start, trial.end, trial.count)
    except TransientError as exc:
        return row | {"error": str(exc)[:600]}
    stamps = sorted(r["versionCreated"] or "" for r in rows)
    return row | {
        "n_rows": len(rows),
        "first": stamps[0] if stamps else None,
        "last": stamps[-1] if stamps else None,
        "columns": list(rows[0]) if rows else [],
        "rows": rows,
    }


def story_row(explore: LsegExplore, headlines: Sequence[Report]) -> Report:
    """The first story of the first window that has one: its size and how it opens."""
    for window in headlines:
        for item in window.get("rows", []):
            story_id = item.get("storyId")
            if not story_id:
                continue
            row: Report = {"from": window["trial"], "storyId": story_id}
            try:
                body = explore.story(story_id)
            except TransientError as exc:
                return row | {"error": str(exc)[:600]}
            return row | {"chars": len(body), "opening": body[:600]}
    return {"error": "no headline with a story id to read"}


FILING_FIELDS = (
    "_metadata { totalCount hasMore } "
    "FilingDocument { Identifiers { OrganizationId Dcn } DocId "
    "DocumentSummary { DocumentTitle FeedName FormType HighLevelCategory MidLevelCategory "
    "FilingDate SecAccessionNumber SizeInBytes } FilesMetaData { FileName MimeType } }"
)


def filings_query(filters: Sequence[str], limit: int, keywords: str = "") -> str:
    joined = ", ".join(filters)
    where = f"filter: {{AND: [{joined}]}}," if len(filters) > 1 else f"filter: {joined},"
    words = (
        f'keywords: {{searchstring: "FinancialFiling.FilingDocument.DocumentText:{keywords}"}},'
        if keywords
        else ""
    )
    return (
        f"{{ FinancialFiling({where if filters else ''} {words} "
        "sort: {FilingDocument: {DocumentSummary: {FilingDate: DESC}}}, "
        f"limit: {limit}) {{ {FILING_FIELDS} }} }}"
    )


def org_filter(org_id: str) -> str:
    return f'{{FilingDocument: {{Identifiers: {{OrganizationId: {{EQ: "{org_id}"}}}}}}}}'


def date_filter(start: str, end: str) -> str:
    span = f'BETWN: {{FROM: "{start}T00:00:00Z", TO: "{end}T00:00:00Z"}}'
    return f"{{FilingDocument: {{DocumentSummary: {{FilingDate: {{{span}}}}}}}}}"


def form_filter(form: str) -> str:
    return f'{{FilingDocument: {{DocumentSummary: {{FormType: {{EQ: "{form}"}}}}}}}}'


def filings_rows(explore: LsegExplore, org_ids: dict[str, str]) -> list[Report]:
    asks: list[tuple[str, str]] = []
    for ric in ("AAPL.O", "NVDA.O"):
        org = org_ids.get(ric)
        if org is None:
            continue
        for start, end in t.FILING_WINDOWS:
            asks.append(
                (
                    f"filings_{ric}_8K_{start[:4]}",
                    filings_query(
                        [org_filter(org), form_filter("8-K"), date_filter(start, end)], 8
                    ),
                )
            )
        asks.append((f"filings_{ric}_any_recent", filings_query([org_filter(org)], 15)))
    for words in t.FILING_TEXT_QUERIES:
        asks.append((f"filings_text:{words}", filings_query([], 5, words)))
    out: list[Report] = []
    for name, query in asks:
        try:
            out.append({"trial": name, "query": query, "answer": explore.filings(query)})
        except TransientError as exc:
            out.append({"trial": name, "query": query, "error": str(exc)[:600]})
    return out


def documents_part(explore: LsegExplore) -> Report:
    ids = records_row(explore, t.IDS)
    org_ids = {r[0]: r[1] for r in ids.get("rows", []) if r[0] and r[1]}
    news = [headlines_row(explore, h) for h in t.NEWS]
    return {
        "ids": ids,
        "news": news,
        "story": story_row(explore, news),
        "filings": filings_rows(explore, org_ids),
    }


# ── prices and options ────────────────────────────────────────────────────────────────────────


def day_of(stamp: str | None) -> date | None:
    return date.fromisoformat(stamp[:10]) if stamp else None


def closes_by_ric(answer: Report) -> dict[str, dict[date, float]]:
    """`unadjusted_closes`' rows (`get_data`) as {ric: {day: close}}."""
    out: dict[str, dict[date, float]] = {}
    for ric, stamp, close in answer.get("rows", []):
        day = day_of(stamp)
        if ric and day and close is not None:
            out.setdefault(ric, {})[day] = float(close)
    return out


def unadjusted_closes(explore: LsegExplore) -> dict[str, dict[date, float]]:
    """Each name's close in the prices of its day (`get_history`, unadjusted), by day."""
    today = datetime.now(UTC).date()
    rows = explore.unadjusted(t.RICS, ("TRDPRC_1",), t.PRICE_START, today)
    return {
        ric: {d: f["TRDPRC_1"] for d, f in wide(rows.filter(pl.col("ric") == ric)).items()}
        for ric in t.RICS
    }


def series_summary(result: RicsResult, ric: str) -> Report:
    if ric not in result.answered:
        return {"ric": ric, "answered": False}
    table = wide(result.series(ric))
    days = sorted(table)
    return {
        "ric": ric,
        "answered": True,
        "first": days[0].isoformat(),
        "last": days[-1].isoformat(),
        "bars": len(days),
        "days_with_close": sum(1 for d in days if "TRDPRC_1" in table[d]),
        "days_two_sided": sum(1 for d in days if two_sided(table[d])),
    }


def split_rows(result: RicsResult, unadjusted: dict[str, dict[date, float]]) -> list[Report]:
    """Unadjusted close over the history's (adjusted) close across each split, day by day."""
    out: list[Report] = []
    for ric, start, end in t.SPLIT_CHECKS:
        adjusted = (
            {d: f["TRDPRC_1"] for d, f in wide(result.series(ric)).items() if "TRDPRC_1" in f}
            if ric in result.answered
            else {}
        )
        raw = unadjusted.get(ric, {})
        ratios = {
            d.isoformat(): round(raw[d] / adjusted[d], 3)
            for d in sorted(raw)
            if start <= d <= end and d in adjusted and adjusted[d]
        }
        out.append({"ric": ric, "window": [start.isoformat(), end.isoformat()], "ratios": ratios})
    return out


def prices_part(explore: LsegExplore, provider: HistoryProvider) -> Report:
    today = datetime.now(UTC).date()
    request = BarRequest(
        ("TRDPRC_1", "BID", "ASK", "ACVOL_UNS"), t.PRICE_START, today, Interval.DAILY
    )
    result = fetch_rics(provider, t.RICS, request)
    unadjusted = records_row(explore, t.UNADJUSTED_CLOSES)
    closes = closes_by_ric(unadjusted)
    history_unadjusted = unadjusted_closes(explore)
    unadjusted_brief = {k: v for k, v in unadjusted.items() if k != "rows"}
    unadjusted_brief["sample_rows"] = unadjusted.get("rows", [])[:5]
    return {
        "history": [series_summary(result, r) for r in t.RICS],
        "history_sample": {
            r: [[d.isoformat(), f] for d, f in sorted(wide(result.series(r)).items())[:3]]
            for r in t.RICS
            if r in result.answered
        },
        "unadjusted": unadjusted_brief,
        "unadjusted_span": {
            r: [min(c).isoformat(), max(c).isoformat(), len(c)] for r, c in closes.items()
        },
        "splits_get_data_adjusted_0": split_rows(result, closes),
        "splits_get_history_unadjusted": split_rows(result, history_unadjusted),
    }


def candidate_strikes(spot: float) -> dict[str, list[float]]:
    """At the money on each plausible listing step; ~5% out on a step that suits the price."""
    steps = (0.5, 1.0, 2.5, 5.0) if spot < 50 else (1.0, 2.5, 5.0, 10.0)
    grid = 1.0 if spot < 50 else (5.0 if spot < 500 else 10.0)
    return {
        "atm": sorted({round(spot / s) * s for s in steps}),
        "otm_put": [round(spot * 0.95 / grid) * grid],
        "otm_call": [round(spot * 1.05 / grid) * grid],
    }


def legs_for(root: str, spot: float, expiry: date) -> list[tuple[str, str, float, str]]:
    legs: list[tuple[str, str, float, str]] = []
    for label, strikes in candidate_strikes(spot).items():
        rights = {"atm": (Right.CALL, Right.PUT), "otm_put": (Right.PUT,)}.get(label, (Right.CALL,))
        for k in strikes:
            big = k >= 1000
            spelling = Spelling(root, big, big, Caret.UPPER)
            for right in rights:
                try:
                    legs.append((label, right.value, k, option_ric(spelling, expiry, right, k)))
                except ValueError:
                    continue
    return legs


def decision_day(closes: dict[date, float], expiry: date) -> date | None:
    earlier = [d for d in closes if d <= expiry - timedelta(days=t.DAYS_OUT)]
    return max(earlier) if earlier else None


def leg_row(result: RicsResult, leg: tuple[str, str, float, str], decision: date, expiry: date):
    label, right, strike, ric = leg
    row: Report = {"label": label, "right": right, "strike": strike, "ric": ric}
    if ric not in result.answered:
        return row | {"answered": False}
    table = wide(result.series(ric))
    life = [d for d in sorted(table) if decision <= d <= expiry]
    sides = [two_sided(table[d]) for d in life]
    entry = table.get(decision, {})
    return row | {
        "answered": True,
        "bars": len(life),
        "entry_two_sided": two_sided(entry),
        "entry_quote": {k: entry.get(k) for k in ("BID", "ASK", "IMP_VOLT", "DELTA", "OPINT_1")},
        "life_two_sided_share": round(sum(sides) / len(sides), 3) if sides else None,
        "sample": [[d.isoformat(), table[d]] for d in life[:3]],
    }


def options_for_expiry(
    provider: HistoryProvider, closes: dict[str, dict[date, float]], expiry: date
) -> list[Report]:
    asks: list[tuple[str, date, float, list[tuple[str, str, float, str]]]] = []
    for ric in t.RICS:
        decision = decision_day(closes.get(ric, {}), expiry)
        if decision is None:
            continue
        spot = closes[ric][decision]
        asks.append((ric, decision, spot, legs_for(ric.split(".")[0], spot, expiry)))
    request = BarRequest(
        OPTION_FIELDS,
        min((a[1] for a in asks), default=expiry) - timedelta(days=3),
        expiry + timedelta(days=1),
        Interval.DAILY,
    )
    result = fetch_rics(provider, [leg[3] for a in asks for leg in a[3]], request)
    return [
        {
            "name": ric,
            "expiry": expiry.isoformat(),
            "decision": decision.isoformat(),
            "spot_unadjusted": spot,
            "legs": [leg_row(result, leg, decision, expiry) for leg in legs],
        }
        for ric, decision, spot, legs in asks
    ]


def options_part(explore: LsegExplore, provider: HistoryProvider) -> Report:
    closes = unadjusted_closes(explore)
    return {
        "spot_rics": sorted(closes),
        "rows": [row for e in t.OPTION_EXPIRIES for row in options_for_expiry(provider, closes, e)],
    }


def option_splits_part(provider: HistoryProvider) -> Report:
    """Each of `SPLIT_OPTION_RICS`' daily quotes over the window, as LSEG sent them."""
    start, end = t.SPLIT_OPTION_WINDOW
    result = fetch_rics(
        provider, t.SPLIT_OPTION_RICS, BarRequest(OPTION_FIELDS, start, end, Interval.DAILY)
    )
    return {
        ric: [[d.isoformat(), f] for d, f in sorted(wide(result.series(ric)).items())]
        if ric in result.answered
        else None
        for ric in t.SPLIT_OPTION_RICS
    }


# ── plan, run, write ──────────────────────────────────────────────────────────────────────────


def requests_in(part: Part) -> int:
    """At most how many requests a part sends (fetch_rics asks 25 RICs a request)."""
    legs_per_expiry = len(t.RICS) * 10
    return {
        Part.SUPPLY_CHAIN: len(t.SUPPLY_CHAIN),
        Part.ESTIMATES: len(t.ESTIMATES),
        Part.FOLLOW_UP: len(t.FOLLOW_UP),
        Part.FOLLOW_UP_2: len(t.FOLLOW_UP_2),
        Part.EVENTS: len(t.EVENTS),
        Part.DOCUMENTS: 1 + len(t.NEWS) + 1 + 2 * (len(t.FILING_WINDOWS) + 1) + 1,
        Part.PRICES: 3,
        Part.OPTION_SPLITS: 1,
        Part.OPTIONS: 1 + len(t.OPTION_EXPIRIES) * -(-legs_per_expiry // 25),
    }[part]


def run_part(part: Part, explore: LsegExplore, provider: HistoryProvider) -> Report:
    runners: dict[Part, Callable[[], object]] = {
        Part.SUPPLY_CHAIN: lambda: records_part(explore, t.SUPPLY_CHAIN),
        Part.ESTIMATES: lambda: records_part(explore, t.ESTIMATES),
        Part.FOLLOW_UP: lambda: records_part(explore, t.FOLLOW_UP),
        Part.FOLLOW_UP_2: lambda: records_part(explore, t.FOLLOW_UP_2),
        Part.EVENTS: lambda: records_part(explore, t.EVENTS),
        Part.DOCUMENTS: lambda: documents_part(explore),
        Part.PRICES: lambda: prices_part(explore, provider),
        Part.OPTIONS: lambda: options_part(explore, provider),
        Part.OPTION_SPLITS: lambda: option_splits_part(provider),
    }
    return {
        "part": part.value,
        "probed_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "answer": runners[part](),
    }


def trial_line(row: Report) -> str:
    if "error" in row:
        return f"  {row['trial']}: ERROR {str(row['error'])[:200]}"
    return f"  {row['trial']}: rows {row.get('n_rows', '-')} filled {row.get('n_filled_rows', '-')}"


def console_lines(report: Report) -> Iterator[str]:
    """Counts and refusals only: no values on screen."""
    answer: Any = report["answer"]
    if isinstance(answer, list):
        rows = cast(list[Report], answer)
        yield from (trial_line(r) for r in rows)
        return
    parts: Report = answer
    if "news" in parts:
        listed: list[Report] = [parts["ids"], *parts["news"], *parts["filings"]]
        yield from (trial_line(r) for r in listed)
    history: list[Report] = parts.get("history", [])
    for h in history:
        yield f"  {h['ric']}: {h.get('first')} to {h.get('last')} bars {h.get('bars')}"
    options: list[Report] = parts.get("rows", []) if "spot_rics" in parts else []
    for row in options:
        legs: list[Report] = row["legs"]
        answered = sum(1 for g in legs if g.get("answered"))
        yield f"  {row['name']} {row['expiry']}: answered {answered}/{len(legs)}"


def write_report(report: Report) -> Path:
    PROBES.mkdir(parents=True, exist_ok=True)
    path = PROBES / f"ftg_{report['part']}_{datetime.now(UTC):%Y%m%dT%H%M%S}.json"
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(report, handle, indent=2, default=str)
        handle.write("\n")
    return path


def session_kind(kind: SessionKind) -> SessionKind:
    """`auto` resolved: platform if the three LSEG_* variables are set, else desktop."""
    names = ("LSEG_APP_KEY", "LSEG_USERNAME", "LSEG_PASSWORD")
    if kind is not SessionKind.AUTO:
        return kind
    has_all = all(os.environ.get(n, "").strip() for n in names)
    return SessionKind.PLATFORM if has_all else SessionKind.DESKTOP


def open_session(kind: SessionKind) -> AbstractContextManager[HistoryProvider]:
    from pmcc.data.lseg import PlatformCredentials, lseg_session, platform_session

    if kind is SessionKind.PLATFORM:
        return platform_session(PlatformCredentials.from_env(os.environ))
    return lseg_session()


app = typer.Typer(add_completion=False, help="FTG-01 data-availability probe.")


@app.command()
def main(
    part: Annotated[list[Part] | None, typer.Option(help="Parts to run (default: all).")] = None,
    plan_only: Annotated[bool, typer.Option("--plan-only", help="Print the estimate.")] = False,
    session: Annotated[
        SessionKind,
        typer.Option(help="auto: platform if the three LSEG_* variables are set, else desktop."),
    ] = SessionKind.AUTO,
) -> None:
    parts = part or list(Part)
    n = sum(requests_in(p) for p in parts)
    low, high = (n * s / 60 for s in SECONDS_PER_REQUEST)
    typer.echo(f"plan: {n} requests over {[p.value for p in parts]}; ~{low:.0f} to {high:.0f} min")
    if plan_only:
        return
    structlog.configure(wrapper_class=structlog.make_filtering_bound_logger(logging.ERROR))
    from pmcc.data.lseg.explore import lseg_explore

    kind = session_kind(session)
    with open_session(kind) as provider:
        explore = lseg_explore()
        reports = [run_part(p, explore, provider) | {"session": kind.value} for p in parts]
    paths = [write_report(r) for r in reports]
    for report, path in zip(reports, paths, strict=True):
        lines = [f"{report['part']}: {path.relative_to(ROOT).as_posix()}", *console_lines(report)]
        for line in lines:
            typer.echo(line.encode("ascii", "replace").decode("ascii"))


if __name__ == "__main__":
    app()
