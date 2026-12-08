"""Underlying measures from the caches (SPEC §4, §6.1): closes, realized vol, dividend yield,
the risk-free rate, beta. No network."""

import math
from collections.abc import Mapping, Sequence
from datetime import date, timedelta
from itertools import pairwise
from pathlib import Path

import numpy as np
import polars as pl

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / "data_cache" / "gpc"
CORP_UNDERLYING = ROOT / "data_cache" / "corp" / "underlying.parquet"
TRADING_DAYS = 252


def chosen_rics(bars: pl.DataFrame, spellings: Mapping[str, Sequence[str]]) -> dict[str, str]:
    """Each ticker's spelling with the most closes; absent when none answered."""
    counts = bars.filter(pl.col("field") == "TRDPRC_1").group_by("ric").len()
    by_ric = dict(zip(counts["ric"].to_list(), counts["len"].to_list(), strict=True))
    out: dict[str, str] = {}
    for ticker, rics in spellings.items():
        best = max(rics, key=lambda r: by_ric.get(r, 0))
        if by_ric.get(best, 0) > 0:
            out[ticker] = best
    return out


def series(bars: pl.DataFrame, ric: str, field: str = "TRDPRC_1") -> dict[date, float]:
    """`ric`'s `field` by day, nulls and NaNs dropped."""
    rows = bars.filter((pl.col("ric") == ric) & (pl.col("field") == field)).drop_nulls("value")
    out: dict[date, float] = {}
    for stamp, value in rows.select("bar_start", "value").iter_rows():
        day = stamp if isinstance(stamp, date) else stamp.date()
        if value is not None and not math.isnan(value):
            out[day] = float(value)
    return dict(sorted(out.items()))


def log_returns(closes: Sequence[float]) -> np.ndarray:
    x = np.asarray(closes, dtype=float)
    return np.diff(np.log(x))


def realized_vol(closes: Sequence[float], n: int) -> float | None:
    """Annualized sample stdev of the last `n` daily log returns; None with too few closes."""
    if len(closes) < n + 1:
        return None
    r = log_returns(closes[-(n + 1) :])
    return float(np.std(r, ddof=1) * math.sqrt(TRADING_DAYS))


def worst_move(closes: Sequence[float], horizon: int) -> float | None:
    """The most negative `horizon`-session simple return in the series."""
    if len(closes) <= horizon:
        return None
    x = np.asarray(closes, dtype=float)
    return float(np.min(x[horizon:] / x[:-horizon] - 1))


def beta(asset: dict[date, float], market: dict[date, float], days: int) -> tuple[float, float]:
    """(beta, correlation) of daily log returns over the last `days` common sessions."""
    common = sorted(set(asset) & set(market))[-(days + 1) :]
    a = log_returns([asset[d] for d in common])
    m = log_returns([market[d] for d in common])
    cov = float(np.cov(a, m, ddof=1)[0, 1])
    return cov / float(np.var(m, ddof=1)), float(np.corrcoef(a, m)[0, 1])


def dividend_yield(dividends: pl.DataFrame, ticker: str, day: date, spot: float) -> float:
    """Trailing 12-month gross dividends ÷ spot (SPEC §6.1)."""
    since = day - timedelta(days=365)
    rows = dividends.filter(
        (pl.col("ticker") == ticker) & (pl.col("ex_date") > since) & (pl.col("ex_date") <= day)
    )
    return float(rows["amount"].sum()) / spot if rows.height else 0.0


def next_ex_date(dividends: pl.DataFrame, ticker: str, day: date) -> date | None:
    """The next ex-date: a listed one after `day`, else the last one plus the median gap."""
    rows = dividends.filter(pl.col("ticker") == ticker).sort("ex_date")
    dates: list[date] = rows["ex_date"].to_list()
    ahead = [d for d in dates if d > day]
    if ahead:
        return ahead[0]
    if len(dates) < 2:
        return None
    gaps = sorted((b - a).days for a, b in pairwise(dates))
    step = timedelta(days=gaps[len(gaps) // 2])
    nxt = dates[-1] + step
    while nxt <= day:
        nxt += step
    return nxt


def risk_free(day: date, path: Path = CORP_UNDERLYING) -> tuple[float, date]:
    """The 3-month T-bill (a fraction) on the last cached day on or before `day`."""
    frame = pl.read_parquet(path).filter(pl.col("day") <= day).drop_nulls("TBILL3M")
    last = frame.sort("day").row(-1, named=True)
    return float(last["TBILL3M"]) / 100, last["day"]
