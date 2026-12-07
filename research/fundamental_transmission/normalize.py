"""Point-in-time tables from the raw LSEG answers (SPEC §4). Deterministic: same files, same tables.

Timestamps:
- report times (`TR.EPSActValue.date`) are US Eastern wall clock with no zone (FEASIBILITY §3):
  localised to America/New_York, then held in UTC;
- analyst estimate times (`TR.*EstValue.date`) are UTC (FEASIBILITY §2): held in UTC as given;
- consensus calculation dates are dates with no time of day: a calculation date is used only for
  events on a later date (SPEC §4: "strictly preceding").

Rows are matched by absolute fiscal period (`FY2019Q2`), never by position across field families.
"""

import json
from collections.abc import Iterable, Iterator, Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import polars as pl

from research.fundamental_transmission import universe as u
from research.fundamental_transmission.lseg_pull import (
    PRICES_ADJUSTED,
    PRICES_UNADJUSTED,
    RAW,
)

ET = ZoneInfo("America/New_York")


def raw_files(part: str) -> Iterator[dict[str, Any]]:
    """Every kept answer of `part`, in file-name order (deterministic)."""
    for path in sorted((RAW / part).glob("*.json")):
        with path.open(encoding="utf-8") as handle:
            yield json.load(handle)


def records(answer: dict[str, Any]) -> list[dict[str, str | None]]:
    """An answer's rows keyed by the fields asked (`Instrument` first), checked for shape."""
    fields: list[str] = ["Instrument", *answer["fields"]]
    if len(answer["columns"]) != len(fields):
        raise ValueError(f"{answer['key']}: {len(answer['columns'])} columns for {len(fields)}")
    return [dict(zip(fields, row, strict=True)) for row in answer["rows"]]


def et_to_utc(stamp: str) -> datetime:
    """A zone-less US Eastern wall-clock time as a UTC instant (DST-aware)."""
    naive = datetime.fromisoformat(stamp)
    if naive.tzinfo is not None:
        raise ValueError(f"expected a zone-less time, got {stamp!r}")
    return naive.replace(tzinfo=ET).astimezone(UTC)


def utc_stamp(stamp: str) -> datetime:
    """A zone-less UTC time (LSEG's analyst timestamps) as a UTC instant."""
    naive = datetime.fromisoformat(stamp)
    return naive.replace(tzinfo=UTC) if naive.tzinfo is None else naive.astimezone(UTC)


def is_quarter(label: str | None) -> bool:
    return label is not None and len(label) == 8 and label.startswith("FY") and label[6] == "Q"


def num(value: str | None) -> float | None:
    return None if value is None else float(value)


def ticker_of(ric: str | None) -> str | None:
    company = u.BY_RIC.get(ric or "")
    return company.ticker if company else None


# ── actuals ──────────────────────────────────────────────────────────────────────────────────


def _actual_rows(measure: str, prefix: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for answer in raw_files("actuals"):
        if answer["key"] != measure:
            continue
        for r in records(answer):
            ticker, label, stamp = (
                ticker_of(r["Instrument"]),
                r[f"{prefix}.fperiod"],
                r[f"{prefix}.date"],
            )
            if ticker is None or not is_quarter(label) or stamp is None:
                continue
            out.append(
                {
                    "ticker": ticker,
                    "fperiod": label,
                    "value": num(r[prefix]),
                    "report_et": stamp,
                    "period_end": (r[f"{prefix}.periodenddate"] or "")[:10] or None,
                }
            )
    return out


def actuals() -> pl.DataFrame:
    """One row per name and fiscal quarter: report time (ET as given, and UTC), EPS and revenue
    actuals. A quarter whose rows disagree (two values or two times) is flagged `conflict`."""
    eps = _dedupe(_actual_rows("eps", "TR.EPSActValue"))
    rev = _dedupe(_actual_rows("revenue", "TR.RevenueActValue"))
    keys = sorted(set(eps) | set(rev))
    rows: list[dict[str, Any]] = []
    for key in keys:
        e, r = eps.get(key), rev.get(key)
        stamps = {x["report_et"] for x in (e, r) if x is not None}
        report_et = min(stamps)
        rows.append(
            {
                "ticker": key[0],
                "fperiod": key[1],
                "period_end": (e or r or {}).get("period_end"),
                "report_et": report_et,
                "report_utc": et_to_utc(report_et),
                "eps_actual": e["value"] if e else None,
                "revenue_actual": r["value"] if r else None,
                "conflict": bool((e and e["conflict"]) or (r and r["conflict"])) or len(stamps) > 1,
            }
        )
    return pl.DataFrame(rows).sort("ticker", "report_utc")


def _dedupe(rows: Sequence[dict[str, Any]]) -> dict[tuple[str, str], dict[str, Any]]:
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in rows:
        grouped.setdefault((row["ticker"], row["fperiod"]), []).append(row)
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for key, group in grouped.items():
        distinct = {(g["value"], g["report_et"]) for g in group}
        out[key] = group[0] | {"conflict": len(distinct) > 1}
    return out


def report_dates(table: pl.DataFrame) -> dict[str, list[tuple[str, date]]]:
    """Each name's (fiscal quarter, report date in ET), in report order."""
    out: dict[str, list[tuple[str, date]]] = {}
    for ticker, label, stamp in table.select("ticker", "fperiod", "report_et").iter_rows():
        out.setdefault(ticker, []).append((label, datetime.fromisoformat(stamp).date()))
    return out


# ── consensus ────────────────────────────────────────────────────────────────────────────────


def consensus() -> tuple[pl.DataFrame, dict[str, int]]:
    """One row per name, calculation date and fiscal quarter; rows whose EPS and revenue halves
    disagree on date or period are dropped and counted (`misaligned`), as are disagreements
    between the FQ1 and FQ2 answers for the same key (`conflicting`)."""
    seen: dict[tuple[str, date, str], dict[str, Any]] = {}
    counts = {"rows": 0, "misaligned": 0, "conflicting": 0, "not_quarter": 0}
    conflicted: set[tuple[str, date, str]] = set()
    for answer in raw_files("consensus"):
        for r in records(answer):
            counts["rows"] += 1
            row = _consensus_row(r, counts)
            if row is None:
                continue
            key = (row["ticker"], row["calc_date"], row["fperiod"])
            if key in seen and seen[key] != row:
                conflicted.add(key)
            seen.setdefault(key, row)
    counts["conflicting"] = len(conflicted)
    rows = [v for k, v in seen.items() if k not in conflicted]
    return pl.DataFrame(rows).sort("ticker", "fperiod", "calc_date"), counts


def _consensus_row(r: dict[str, str | None], counts: dict[str, int]) -> dict[str, Any] | None:
    ticker = ticker_of(r["Instrument"])
    label, calc = r["TR.EPSMean.fperiod"], r["TR.EPSMean.calcdate"]
    if (label, calc) != (r["TR.RevenueMean.fperiod"], r["TR.RevenueMean.calcdate"]):
        counts["misaligned"] += 1
        return None
    if ticker is None or calc is None or not is_quarter(label):
        counts["not_quarter"] += 1
        return None
    return {
        "ticker": ticker,
        "calc_date": date.fromisoformat(calc[:10]),
        "fperiod": label,
        "eps_mean": num(r["TR.EPSMean"]),
        "eps_sd": num(r["TR.EPSStdDev"]),
        "eps_n": num(r["TR.EPSNumOfEst"]),
        "rev_mean": num(r["TR.RevenueMean"]),
        "rev_sd": num(r["TR.RevenueStdDev"]),
        "rev_n": num(r["TR.RevenueNumOfEst"]),
    }


# ── analyst detail ───────────────────────────────────────────────────────────────────────────


HIDDEN = "Permission Denied"
# The detail is used only if at most this share of named analysts appears under more than one
# broker within one answer (FT-05): an analyst rarely changes firm inside one ~6-month window.
MISALIGNED_LIMIT = 0.05


def misaligned_analysts(rows: Iterable[tuple[str, str, str | None, str | None]]) -> tuple[int, int]:
    """(named analysts, those under more than one broker) from (answer key, ticker, analyst,
    broker) rows, each analyst counted once per answer and name. Hidden analysts are ignored."""
    brokers: dict[tuple[str, str, str], set[str]] = {}
    for key, ticker, analyst, broker in rows:
        if analyst is None or broker is None or analyst.startswith(HIDDEN):
            continue
        brokers.setdefault((key, ticker, analyst), set()).add(broker)
    return len(brokers), sum(len(b) > 1 for b in brokers.values())


def detail_aligned(counts: dict[str, int]) -> bool:
    """Whether the broker estimates' sub-fields line up row by row (FT-05)."""
    analysts = counts["analysts"]
    return analysts > 0 and counts["analysts_misaligned"] <= MISALIGNED_LIMIT * analysts


def detail() -> tuple[pl.DataFrame, dict[str, int]]:
    """Distinct broker estimates (measure, name, quarter, broker, UTC time, value). The window
    answers repeat live estimates, so identical rows collapse to one. A broker with two different
    values at the same minute can't be ordered: every row of that (broker, minute) is flagged
    `ambiguous` and the revision logic skips it (SPEC §4). A row with no value is kept (`value`
    null): LSEG's mark of a stopped or excluded estimate. The counts include the alignment check
    (`detail_aligned`): the caller must not use a misaligned table."""
    distinct: set[tuple[str, str, str, str, datetime, float | None]] = set()
    who: set[tuple[str, str, str | None, str | None]] = set()
    counts = {"rows": 0, "not_quarter": 0}
    for answer in raw_files("detail"):
        measure = str(answer["key"]).split("_", 1)[0]
        prefix = "TR.EPSEstValue" if measure == "eps" else "TR.RevenueEstValue"
        for r in records(answer):
            counts["rows"] += 1
            ticker, label, stamp = (
                ticker_of(r["Instrument"]),
                r[f"{prefix}.fperiod"],
                r[f"{prefix}.date"],
            )
            broker = r[f"{prefix}.brokername"]
            if ticker is None or not is_quarter(label) or stamp is None or broker is None:
                counts["not_quarter"] += 1
                continue
            distinct.add((measure, ticker, str(label), broker, utc_stamp(stamp), num(r[prefix])))
            who.add((str(answer["key"]), ticker, r[f"{prefix}.analystname"], broker))
    frame = pl.DataFrame(
        sorted(distinct, key=lambda x: (x[0], x[1], x[2], x[3], x[4], x[5] is None, x[5] or 0)),
        schema={
            "measure": pl.String,
            "ticker": pl.String,
            "fperiod": pl.String,
            "broker": pl.String,
            "stamp_utc": pl.Datetime("us", "UTC"),
            "value": pl.Float64,
        },
        orient="row",
    )
    keys = ["measure", "ticker", "fperiod", "broker", "stamp_utc"]
    frame = frame.with_columns((pl.len().over(keys) > 1).alias("ambiguous"))
    counts["distinct"] = frame.height
    counts["ambiguous"] = int(frame["ambiguous"].sum())
    counts["analysts"], counts["analysts_misaligned"] = misaligned_analysts(who)
    return frame, counts


# ── prices ───────────────────────────────────────────────────────────────────────────────────


def _bars(path: Path) -> pl.DataFrame:
    rows = pl.read_parquet(path)
    return (
        rows.with_columns(pl.col("bar_start").cast(pl.Date).alias("day"))
        .pivot(on="field", index=["ric", "day"], values="value", aggregate_function="first")
        .sort("ric", "day")
    )


def etf_spelling(answered: set[str], name: str) -> str | None:
    """The first of an ETF's RIC spellings that answered."""
    return next((r for r in u.ETF_RICS[name] if r in answered), None)


def prices() -> pl.DataFrame:
    """Daily split-adjusted bars by ticker (the ten names and SPY, SOXX, XLK), with each name's
    unadjusted close and split factor (unadjusted ÷ adjusted)."""
    bars = _bars(PRICES_ADJUSTED)
    answered = set(bars["ric"].unique().to_list())
    names = {c.ric: c.ticker for c in u.COMPANIES}
    for etf in u.ETF_RICS:
        ric = etf_spelling(answered, etf)
        if ric is not None:
            names[ric] = etf
    frame = (
        bars.filter(pl.col("ric").is_in(list(names)))
        .with_columns(pl.col("ric").replace_strict(names).alias("ticker"))
        .rename(
            {"TRDPRC_1": "close", "OPEN_PRC": "open", "HIGH_1": "high", "LOW_1": "low"},
            strict=False,
        )
    )
    raw = _bars(PRICES_UNADJUSTED).select(
        pl.col("ric").replace_strict(names, default=None).alias("ticker"),
        "day",
        pl.col("TRDPRC_1").alias("close_unadjusted"),
    )
    frame = frame.join(raw, on=["ticker", "day"], how="left")
    return frame.with_columns(
        (pl.col("close_unadjusted") / pl.col("close")).alias("split_factor")
    ).sort("ticker", "day")


def sessions(table: pl.DataFrame) -> list[date]:
    """The trading sessions: every day the market ETF has a close."""
    spy = table.filter((pl.col("ticker") == u.MARKET) & pl.col("close").is_not_null())
    return spy["day"].sort().to_list()
