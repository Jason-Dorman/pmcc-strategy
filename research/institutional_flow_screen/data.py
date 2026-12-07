"""IFA-01's data (SPEC §2): aligned, total-return-adjusted daily bars and their coverage.

Reads only `data_cache/ifa/` (and, for cross-checks, CORP's S&P 500 closes and the NYSE holiday
tables). Every series is aligned to SPY's tape (§2.2); a missing bar is NaN, never filled.
"""

import json
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, final

import numpy as np
import polars as pl
from numpy.typing import NDArray

from research.institutional_flow_screen import pull as p

Array = NDArray[np.float64]
Mask = NDArray[np.bool_]

CORP_UNDERLYING = p.ROOT / "data_cache" / "corp" / "underlying.parquet"
FIELDS = {"open": "OPEN_PRC", "high": "HIGH_1", "low": "LOW_1", "close": "TRDPRC_1",
          "volume": "ACVOL_UNS"}  # fmt: skip
STEP_TOLERANCE = 1e-4  # a ratio change larger than this is a capital change in LSEG's bars
OPEN_CHECK_TOLERANCE = 0.005  # SPEC §2.3
INCEPTION = {  # the issuers' documented inception (fund launch) dates; VIX: Cboe's launch
    "SPY": "1993-01-22",
    "QQQ": "1999-03-10",
    "IWM": "2000-05-22",
    "AGG": "2003-09-22",
    "TLT": "2002-07-22",
    "IEF": "2002-07-22",
    "VIX": "1993-01-19",
    "SPX": "1957-03-04",
}


@final
@dataclass(frozen=True, slots=True)
class Distribution:
    ex_date: date
    amount: float | None  # None: LSEG gave no amount (SPEC §2.1, IF-02)


@final
@dataclass(frozen=True, slots=True)
class Series:
    """One instrument on SPY's tape: total-return-adjusted prices (NaN where no bar)."""

    name: str
    ric: str
    open: Array
    high: Array
    low: Array
    close: Array
    volume: Array
    unknown_ex: Mask  # sessions that are the ex-date of a distribution with no amount
    skipped_in_bars: tuple[date, ...]  # distributions LSEG's bars already hold
    applied: int  # distributions applied by §2.1


@final
@dataclass(frozen=True, slots=True)
class Panel:
    days: tuple[date, ...]
    series: Mapping[str, Series]

    def close(self, name: str) -> Array:
        return self.series[name].close

    def open(self, name: str) -> Array:
        return self.series[name].open


# ── reading ──────────────────────────────────────────────────────────────────────────────────


def wide_bars(bars: pl.DataFrame, ric: str) -> pl.DataFrame:
    """`ric`'s long rows as one row per day: day, open, high, low, close, volume."""
    rows = bars.filter(pl.col("ric") == ric).pivot(
        on="field", index="bar_start", values="value", aggregate_function="first"
    )
    for name, field in FIELDS.items():
        rows = rows.with_columns(
            (pl.col(field) if field in rows.columns else pl.lit(None, pl.Float64)).alias(name)
        )
    return rows.select(pl.col("bar_start").alias("day"), *FIELDS).sort("day")


def distributions(path: Path = p.DIVIDENDS) -> dict[str, list[Distribution]]:
    """Each RIC's distributions, those sharing an ex-date summed (any missing amount → None)."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    by_key: dict[tuple[str, date], list[float | None]] = {}
    for ric, ex, amount in raw["rows"]:
        if ex is None:
            continue
        value = None if amount is None else float(amount)
        by_key.setdefault((ric, date.fromisoformat(ex[:10])), []).append(value)
    out: dict[str, list[Distribution]] = {}
    for (ric, ex), amounts in sorted(by_key.items()):
        total = None if any(a is None for a in amounts) else sum(a for a in amounts if a)
        out.setdefault(ric, []).append(Distribution(ex, total))
    return out


def aligned(frame: pl.DataFrame, days: Sequence[date], column: str) -> Array:
    lookup = dict(zip(frame["day"].to_list(), frame[column].to_list(), strict=True))
    return np.array([_num(lookup.get(d)) for d in days], dtype=np.float64)


def _num(value: object) -> float:
    return float(value) if isinstance(value, int | float) else math.nan


# ── the total-return adjustment (SPEC §2.1) ──────────────────────────────────────────────────


def first_session_on_or_after(days: Sequence[date], day: date) -> int | None:
    i = int(np.searchsorted(np.array(days, dtype="datetime64[D]"), np.datetime64(day)))
    return i if i < len(days) else None


def back_factors(
    days: Sequence[date], unadjusted: Array, adjusted: Array, events: Sequence[Distribution]
) -> tuple[Array, Mask, tuple[date, ...], int]:
    """F_t = Π_{e > t} f_e on `days`, the unknown-amount ex sessions, the skipped and the
    count applied."""
    f = np.ones(len(days))
    unknown = np.zeros(len(days), dtype=np.bool_)
    skipped: list[date] = []
    applied = 0
    ratio = unadjusted / adjusted
    for ev in events:
        i = first_session_on_or_after(days, ev.ex_date)
        if i is None or i == 0:
            continue
        if ev.amount is None:
            unknown[i] = True
            continue
        before = _last_finite(ratio, i)
        if before is None or math.isnan(ratio[i]):
            unknown[i] = True  # no price either side to scale or test it by
            continue
        if abs(ratio[before] / ratio[i] - 1) > STEP_TOLERANCE:
            skipped.append(ev.ex_date)
            continue
        f[i] *= 1 - ev.amount / unadjusted[before]
        applied += 1
    # factor for session t is the product of f over sessions after t
    after = np.concatenate([np.cumprod(f[::-1])[::-1][1:], [1.0]])
    return after, unknown, tuple(skipped), applied


def _last_finite(values: Array, i: int) -> int | None:
    for j in range(i - 1, -1, -1):
        if not math.isnan(values[j]):
            return j
    return None


# ── the panel ────────────────────────────────────────────────────────────────────────────────


def load_panel() -> Panel:
    bars = pl.read_parquet(p.BARS)
    pick = p.chosen(bars)
    unadjusted = pl.read_parquet(p.UNADJUSTED)
    events = distributions()
    days = tuple(wide_bars(bars, pick["SPY"])["day"].to_list())
    series: dict[str, Series] = {}
    for name, ric in pick.items():
        frame = wide_bars(bars, ric)
        cols = {c: aligned(frame, days, c) for c in FIELDS}
        factor = np.ones(len(days))
        unknown = np.zeros(len(days), dtype=np.bool_)
        skipped: tuple[date, ...] = ()
        applied = 0
        if name in p.FUNDS:
            un = wide_bars(unadjusted, ric)
            raw_close = aligned(un, days, "close")
            factor, unknown, skipped, applied = back_factors(
                days, raw_close, cols["close"], events.get(ric, [])
            )
        series[name] = Series(
            name, ric,
            cols["open"] * factor, cols["high"] * factor, cols["low"] * factor,
            cols["close"] * factor, cols["volume"], unknown, skipped, applied,
        )  # fmt: skip
    return Panel(days, series)


# ── coverage (SPEC §2, §2.2, §2.3) ───────────────────────────────────────────────────────────


def coverage(panel: Panel, bars: pl.DataFrame | None = None) -> pl.DataFrame:
    """One row per instrument: inception, first and last bar, counts, gaps and bad bars."""
    bars = pl.read_parquet(p.BARS) if bars is None else bars
    rows: list[dict[str, Any]] = []
    spy_days = set(panel.days)
    for name, s in panel.series.items():
        own = wide_bars(bars, s.ric)
        own_days: list[date] = own["day"].to_list()
        span = [d for d in panel.days if own_days[0] <= d <= own_days[-1]]
        rows.append({
            "instrument": name,
            "ric": s.ric,
            "inception_documented": INCEPTION[name],
            "first_bar": own_days[0].isoformat(),
            "last_bar": own_days[-1].isoformat(),
            "bars": len(own_days),
            "spy_sessions_without_bar": sum(math.isnan(c) for c in aligned(own, span, "close")),
            "bars_on_non_spy_days": len(set(own_days) - spy_days),
            "missing_open": int(np.isnan(s.open[~np.isnan(s.close)]).sum()),
            "missing_volume": int(np.isnan(s.volume[~np.isnan(s.close)]).sum())
            if name not in ("VIX", "SPX") else None,
            "open_outside_range": _outside(s),
            "distributions_applied": s.applied,
            "distributions_in_lseg_bars": ", ".join(d.isoformat() for d in s.skipped_in_bars),
            "distributions_without_amount": int(s.unknown_ex.sum()),
        })  # fmt: skip
    return pl.DataFrame(rows)


def _outside(s: Series) -> int:
    ok = ~(np.isnan(s.open) | np.isnan(s.high) | np.isnan(s.low))
    tol = 1e-9 * np.abs(s.open[ok])
    return int(((s.open[ok] > s.high[ok] + tol) | (s.open[ok] < s.low[ok] - tol)).sum())


def calendar_check(panel: Panel) -> dict[str, Any]:
    """SPY's tape against the NYSE tables (2014 on) and CORP's S&P 500 closes (Dec 2007 on)."""
    from pmcc.thesis.calendar import load_thesis_calendar

    cal = load_thesis_calendar()
    start, end = max(cal.first_day, panel.days[0]), panel.days[-1]
    table = {s.day for s in cal.sessions(start, end)}
    tape = {d for d in panel.days if start <= d <= end}
    corp: list[date] = pl.read_parquet(CORP_UNDERLYING)["day"].cast(pl.Date).to_list()
    corp_set = set(corp)
    ours = {d for d in panel.days if corp[0] <= d <= corp[-1]}
    return {
        "table_span": [start.isoformat(), end.isoformat()],
        "tape_not_in_table": sorted(d.isoformat() for d in tape - table),
        "table_not_in_tape": sorted(d.isoformat() for d in table - tape),
        "corp_span": [corp[0].isoformat(), corp[-1].isoformat()],
        "tape_not_in_corp": sorted(d.isoformat() for d in ours - corp_set),
        "corp_not_in_tape": sorted(d.isoformat() for d in corp_set - ours),
    }


def open_check(panel: Panel) -> dict[str, Any]:
    """SPEC §2.3: SPY open / SPX open against SPY close / SPX close."""
    spy, spx = panel.series["SPY"], panel.series["SPX"]
    ok = ~(np.isnan(spy.open) | np.isnan(spx.open) | np.isnan(spy.close) | np.isnan(spx.close))
    ratio_open = spy.open[ok] / spx.open[ok]
    ratio_close = spy.close[ok] / spx.close[ok]
    gap = np.abs(ratio_open / ratio_close - 1)
    days = np.array(panel.days)[ok]
    flagged = days[gap > OPEN_CHECK_TOLERANCE]
    # Each one's overnight move (open against the previous close): a stale index open barely moves.
    spy_move = np.abs(spy.open[1:] / spy.close[:-1] - 1)
    spx_move = np.abs(spx.open[1:] / spx.close[:-1] - 1)
    years = np.array([d.year for d in panel.days[1:]])
    by_year: dict[str, dict[str, float]] = {}
    for year in sorted(set(years.tolist())):
        m = (years == year) & ~(np.isnan(spy_move) | np.isnan(spx_move))
        by_year[str(year)] = {
            "flagged": sum(1 for d in flagged if d.year == year),
            "median_spy_overnight": float(np.median(spy_move[m])),
            "median_spx_overnight": float(np.median(spx_move[m])),
        }
    return {
        "sessions": int(ok.sum()),
        "flagged": len(flagged),
        "median_gap": float(np.median(gap)),
        "p99_gap": float(np.quantile(gap, 0.99)),
        "by_year": by_year,
    }
