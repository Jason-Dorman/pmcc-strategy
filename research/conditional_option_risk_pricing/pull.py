"""CORP's data pull (SPEC §2, CR-12 step 2): the underlyings, then each instrument a year at a time.

- **Underlyings** (`data_cache/corp/underlying.parquet`): daily closes of the S&P 500, XSP, VIX,
  VIX3M, SPY and the S&P 500 total-return index, and the 3-month T-bill's mid yield, from Dec 2007.
  The S&P 500's tape is the session calendar.
- **Options** (`data_cache/corp/{INSTRUMENT}/{year}.parquet`): for every week's first session `t`
  in the year, the expiry §5 asks for (a session 28 to 35 calendar days after `t`, nearest 30, a tie
  going earlier) that LSEG answers with a bar on `t`: the at-the-money call is asked at each
  candidate in that order. Then every strike in a band around §5's targets `S ± 0.75·M` for that
  expiry, puts from `K_p − width − pad` to `K_p + pad` and calls from `K_c − pad` to
  `K_c + width + pad`, on the instrument's strike step. Any strike LSEG lists nearer a target than
  the band's edge lies inside it, and so does its wing, so the band never changes §5's choice.
  Each contract's daily bars from `t` to its expiry are kept: the entry, the fill and every mark.

Raw quotes stay in the gitignored cache (CR-11). A year's file is written only once its pull
succeeds, never overwritten; an outage aborts with nothing written for that year (CLAUDE.md › LSEG).
"""

import json
import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, final

import numpy as np
import polars as pl

from pmcc.data.fetch import BarRequest, RicsResult, fetch_rics
from pmcc.data.provider import HistoryProvider, Interval
from research.conditional_option_risk_pricing.data_acquisition import (
    OPTION_FIELDS,
    ROOT,
    Caret,
    Spelling,
    option_ric,
    wide,
)
from research.conditional_option_risk_pricing.settings import Instrument, TradeSettings
from research.conditional_option_risk_pricing.spread_pricing import Right
from research.conditional_option_risk_pricing.volatility_forecast import (
    ewma_variance,
    horizon_sigma,
    log_returns,
)

CACHE = ROOT / "data_cache" / "corp"
UNDERLYING = CACHE / "underlying.parquet"
UNDERLYING_START = date(2007, 12, 1)
CLOSES = {
    "SPX": ".SPX",
    "XSP": ".XSP",
    "VIX": ".VIX",
    "VIX3M": ".VIX3M",
    "SPY": "SPY.P",
    "SPXTR": ".SPXTR",
}
REQUIRED = ("SPX", "XSP", "VIX", "VIX3M", "SPY")
RATE_RIC, RATE_FIELD = "US3MT=RR", "MID_YLD_1"
LIVE_DAYS = 10  # a contract this recently expired may answer only in the live form (LDG §3)
WINDOW_PAD = timedelta(days=7)
WINDOW_TAIL = timedelta(days=45)  # a December decision's expiry falls in the next February at most
SECONDS_PER_RIC = (0.1, 0.4)  # measured: the probe's ~900 RICs took 90 s
CONTRACT_SCHEMA = {
    "decision": pl.Date(),
    "expiry": pl.Date(),
    "right": pl.String(),
    "strike": pl.Float64(),
    "ric": pl.String(),
}


class PullError(Exception):
    """LSEG answered, but not with what the pull needs. Nothing is written."""


# --- the underlyings ---------------------------------------------------------------------------


def underlying_frame(closes: dict[str, dict[date, float]], rate: dict[date, float]) -> pl.DataFrame:
    """One row a session of the S&P 500's tape; None where a series has no value that day."""
    days = sorted(closes["SPX"])
    columns: dict[str, list[Any]] = {"day": days}
    for name in CLOSES:
        series = closes.get(name, {})
        columns[name] = [series.get(d) for d in days]
    columns["TBILL3M"] = [rate.get(d) for d in days]
    return pl.DataFrame(columns, schema_overrides={n: pl.Float64() for n in [*CLOSES, "TBILL3M"]})


def pull_underlying(provider: HistoryProvider, discovery: Any, end: date) -> pl.DataFrame:
    request = BarRequest(("TRDPRC_1",), UNDERLYING_START, end, Interval.DAILY)
    result = fetch_rics(provider, list(CLOSES.values()), request)
    closes = {
        name: {d: f["TRDPRC_1"] for d, f in wide(result.series(ric)).items() if "TRDPRC_1" in f}
        for name, ric in CLOSES.items()
    }
    missing = [n for n in REQUIRED if not closes[n]]
    if missing:
        raise PullError(f"no closes for {', '.join(missing)}; nothing written")
    rate = dict(discovery.table(RATE_RIC, UNDERLYING_START, end).column(RATE_FIELD))
    if not rate:
        raise PullError(f"{RATE_RIC} has no {RATE_FIELD}; nothing written")
    return underlying_frame(closes, rate)


# --- weeks and bands ---------------------------------------------------------------------------


def week_starts(sessions: Sequence[date], start: date, end: date) -> list[date]:
    """Each ISO week's first session from `start` to `end`."""
    firsts: list[date] = []
    for i, day in enumerate(sessions):
        new_week = i == 0 or day.isocalendar()[:2] != sessions[i - 1].isocalendar()[:2]
        if new_week and start <= day <= end:
            firsts.append(day)
    return firsts


def expiry_candidates(sessions: set[date], t: date, trade: TradeSettings) -> list[date]:
    """Sessions `dte_min` to `dte_max` calendar days after `t`, nearest `dte_target` first, a tie
    earlier. Sessions past the tape's end aren't candidates: a trade must settle inside the data."""
    days = [t + timedelta(days=n) for n in range(trade.dte_min, trade.dte_max + 1)]
    listed = [d for d in days if d in sessions]
    return sorted(listed, key=lambda d: (abs((d - t).days - trade.dte_target), d))


def band(low: float, high: float, step: float) -> tuple[float, ...]:
    """Every multiple of `step` from `low` rounded down to `high` rounded up."""
    first, last = math.floor(low / step + 1e-9), math.ceil(high / step - 1e-9)
    return tuple(round(i * step, 6) for i in range(first, last + 1))


@final
@dataclass(frozen=True, slots=True)
class WeekPlan:
    decision: date
    expiry: date
    sessions: int  # H: sessions after the decision, through the expiry
    spot: float
    sigma: float
    put_target: float
    call_target: float
    puts: tuple[float, ...]
    calls: tuple[float, ...]


def plan_week(
    inst: Instrument, trade: TradeSettings, days: Sequence[date], t: int, spot: float,
    variance: float, expiry: date,
) -> WeekPlan:  # fmt: skip
    h = sum(1 for d in days[t + 1 :] if d <= expiry)
    sigma = horizon_sigma(variance, h)
    move = trade.strike_move_multiple * spot * sigma
    put_target, call_target = spot - move, spot + move
    step, pad, width = inst.pull.strike_step, inst.pull.band_pad, inst.width
    puts = band(put_target - width - pad, put_target + pad, step)
    calls = band(call_target - pad, call_target + width + pad, step)
    return WeekPlan(days[t], expiry, h, spot, sigma, put_target, call_target, puts, calls)


def spellings(inst: Instrument, expiry: date, today: date) -> list[Spelling]:
    p = inst.pull
    forms = [Caret.UPPER] + ([Caret.NONE] if expiry >= today - timedelta(days=LIVE_DAYS) else [])
    return [Spelling(p.root, p.tenths, p.lower_month, f) for f in forms]


def rics_for(inst: Instrument, expiry: date, right: Right, strike: float, today: date) -> list[str]:
    return [option_ric(sp, expiry, right, strike) for sp in spellings(inst, expiry, today)]


# --- a year ------------------------------------------------------------------------------------


@final
@dataclass(frozen=True, slots=True)
class YearPull:
    rows: pl.DataFrame
    sidecar: dict[str, Any]


def _bar_days(result: RicsResult, ric: str) -> set[date]:
    return set(wide(result.series(ric)))


def choose_expiries(
    provider: HistoryProvider, inst: Instrument, trade: TradeSettings, weeks: list[date],
    sessions: set[date], spots: dict[date, float], request: BarRequest, today: date,
) -> tuple[dict[date, date | None], dict[date, list[str]], RicsResult]:  # fmt: skip
    """Each week's expiry: the first candidate whose at-the-money call has a bar on the decision."""
    asks: dict[date, list[tuple[date, list[str]]]] = {}
    for t in weeks:
        atm = round(spots[t] / inst.pull.atm_round) * inst.pull.atm_round
        asks[t] = [
            (e, rics_for(inst, e, Right.CALL, atm, today))
            for e in expiry_candidates(sessions, t, trade)
        ]
    flat = [r for per in asks.values() for _, rics in per for r in rics]
    result = fetch_rics(provider, flat, request)
    chosen: dict[date, date | None] = {}
    asked: dict[date, list[str]] = {}
    for t, per in asks.items():
        asked[t] = [e.isoformat() for e, _ in per]
        chosen[t] = next(
            (e for e, rics in per if any(t in _bar_days(result, r) for r in rics)), None
        )
    return chosen, asked, result


def contract_table(inst: Instrument, plans: Sequence[WeekPlan], today: date) -> pl.DataFrame:
    rows: list[tuple[date, date, str, float, str]] = []
    for p in plans:
        for right, strikes in ((Right.PUT, p.puts), (Right.CALL, p.calls)):
            for k in strikes:
                rows.extend(
                    (p.decision, p.expiry, right.value, k, ric)
                    for ric in rics_for(inst, p.expiry, right, k, today)
                )
    return pl.DataFrame(rows, schema=CONTRACT_SCHEMA, orient="row")


def contract_rows(history: pl.DataFrame, contracts: pl.DataFrame) -> pl.DataFrame:
    """Each answered contract's bars from its decision to its expiry, one RIC form per contract
    (the caret form when both answer)."""
    joined = (
        history.rename({"bar_start": "day"})
        .join(contracts, on="ric", how="inner")
        .filter((pl.col("day") >= pl.col("decision")) & (pl.col("day") <= pl.col("expiry")))
    )
    forms = (
        joined.select("decision", "expiry", "right", "strike", "ric")
        .unique()
        .with_columns(live=~pl.col("ric").str.contains(r"\^"))
        .sort("live")
        .unique(subset=["decision", "expiry", "right", "strike"], keep="first")
        .select("ric", "decision")
    )
    return joined.join(forms, on=["ric", "decision"], how="inner").select(
        "decision", "expiry", "right", "strike", "ric", "day", "field", "value"
    ).sort("decision", "right", "strike", "day", "field")  # fmt: skip


def pull_year(
    provider: HistoryProvider, inst: Instrument, trade: TradeSettings, underlying: pl.DataFrame,
    year: int, today: date, model_lambda: float, model_init: int,
) -> YearPull:  # fmt: skip
    days: list[date] = underlying["day"].to_list()
    spot_col = "SPX" if inst.spot_ric == ".SPX" else "XSP"
    closes = underlying[spot_col].to_numpy().astype(np.float64)
    if not np.all(np.isfinite(closes)):
        raise PullError(f"{spot_col} has sessions without a close")
    variance = ewma_variance(log_returns(closes), model_lambda, model_init)
    index = {d: i for i, d in enumerate(days)}
    weeks = week_starts(days, date(year, 1, 1), date(year, 12, 31))
    request = BarRequest(
        OPTION_FIELDS, date(year, 1, 1) - WINDOW_PAD, date(year, 12, 31) + WINDOW_TAIL,
        Interval.DAILY,
    )  # fmt: skip
    spots = {t: float(closes[index[t]]) for t in weeks}
    chosen, asked, stage_a = choose_expiries(
        provider, inst, trade, weeks, set(days), spots, request, today
    )
    plans = [
        plan_week(inst, trade, days, index[t], spots[t], float(variance[index[t]]), e)
        for t, e in chosen.items()
        if e is not None
    ]
    contracts = contract_table(inst, plans, today)
    stage_b = fetch_rics(provider, contracts["ric"].to_list(), request)
    rows = contract_rows(stage_b.history.rows, contracts)
    return YearPull(rows, _sidecar(inst, year, weeks, chosen, asked, plans, stage_a, stage_b, rows))


def _sidecar(
    inst: Instrument, year: int, weeks: list[date], chosen: dict[date, date | None],
    asked: dict[date, list[str]], plans: list[WeekPlan], stage_a: RicsResult, stage_b: RicsResult,
    rows: pl.DataFrame,
) -> dict[str, Any]:  # fmt: skip
    by_decision = {p.decision: p for p in plans}
    answered = rows.select("decision", "right", "strike").unique()
    per_week: list[dict[str, Any]] = []
    for t in weeks:
        plan = by_decision.get(t)
        entry: dict[str, Any] = {"decision": t.isoformat(), "candidates": asked[t]}
        if plan is None:
            entry["expiry"] = None
            entry["reason"] = "no candidate expiry answered with a bar on the decision"
        else:
            listed = answered.filter(pl.col("decision") == t)
            entry |= {
                "expiry": plan.expiry.isoformat(),
                "sessions": plan.sessions,
                "spot": plan.spot,
                "sigma": round(plan.sigma, 6),
                "put_target": round(plan.put_target, 4),
                "call_target": round(plan.call_target, 4),
                "puts_asked": [plan.puts[0], plan.puts[-1], len(plan.puts)],
                "calls_asked": [plan.calls[0], plan.calls[-1], len(plan.calls)],
                "puts_answered": listed.filter(pl.col("right") == "P").height,
                "calls_answered": listed.filter(pl.col("right") == "C").height,
            }
        per_week.append(entry)
    return {
        "instrument": inst.name,
        "year": year,
        "pulled_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "interval": "daily",
        "fields": list(OPTION_FIELDS),
        "spot_ric": inst.spot_ric,
        "pull": {
            "root": inst.pull.root,
            "strike_step": inst.pull.strike_step,
            "band_pad": inst.pull.band_pad,
            "width": inst.width,
        },
        "weeks": per_week,
        "expiry_rics": {"requested": len(stage_a.requested), "answered": len(stage_a.answered)},
        "contract_rics": {
            "requested": len(stage_b.requested),
            "answered": len(stage_b.answered),
            "unanswered": len(stage_b.unanswered),
        },
        "errors": [
            {"rics": list(e.rics[:3]), "class": e.error_class, "codes": list(e.codes)}
            for e in [*stage_a.errors, *stage_b.errors]
        ][:50],
        "rows": rows.height,
    }


# --- files -------------------------------------------------------------------------------------


def year_path(name: str, year: int) -> Path:
    return CACHE / name / f"{year}.parquet"


def write_new(frame: pl.DataFrame, path: Path, sidecar: dict[str, Any] | None = None) -> None:
    """Write `frame` (and its sidecar beside it) only if neither exists; via a staged file, so a
    failed write leaves nothing a later run mistakes for a finished pull (LDG §5)."""
    side = path.with_suffix(".json")
    if path.exists() or side.exists():
        raise FileExistsError(f"{path.as_posix()} exists; a re-pull needs it renamed first")
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = path.with_name(path.name + ".partial")
    frame.write_parquet(staged)
    if sidecar is not None:
        with side.open("x", encoding="utf-8", newline="\n") as handle:
            json.dump(sidecar, handle, indent=2)
            handle.write("\n")
    staged.replace(path)


def estimate(inst: Instrument, years: Sequence[int], trade: TradeSettings) -> dict[str, Any]:
    """RICs the pull asks, roughly: ~6 candidate expiries and the two bands a week."""
    p = inst.pull
    span = trade.dte_max - trade.dte_min + 1
    per_band = (inst.width + 2 * p.band_pad) / p.strike_step + 2
    rics = len(years) * 52 * (span * 5 / 7 + 2 * per_band)
    low, high = (rics * s / 60 for s in SECONDS_PER_RIC)
    return {"instrument": inst.name, "years": list(years), "rics": round(rics),
            "minutes": [round(low), round(high)]}  # fmt: skip
