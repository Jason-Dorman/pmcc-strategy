"""SPEC §7.1's measures and GP-24's compounding measures, from an equity path.

Every measure is computed the same way for every run; none is a threshold (GP-23 §8). Returns
are daily simple returns of the equity path; excess returns are over the T-bill of the day.
"""

import math
from collections.abc import Mapping, Sequence
from datetime import date

import numpy as np
from numpy.typing import NDArray

TRADING_DAYS = 252
WEEK, MONTH = "week", "month"
ROLLING_MONTHS = (3, 6, 12)


CALMAR_FLOOR = 0.001  # below a 0.1% drawdown Calmar is noise, reported as None


def returns(equity: Sequence[float]) -> NDArray[np.float64]:
    e = np.asarray(equity, dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        r = e[1:] / e[:-1] - 1
    return np.where(np.isfinite(r), r, 0.0)


def _week(d: date) -> tuple[int, int]:
    iso = d.isocalendar()
    return iso.year, iso.week


def _month(d: date) -> tuple[int, int]:
    return d.year, d.month


def period_ends(days: Sequence[date], kind: str) -> list[int]:
    """The index of each week's or month's last session."""
    key = _week if kind == WEEK else _month
    return [i for i in range(len(days)) if i == len(days) - 1 or key(days[i]) != key(days[i + 1])]


def period_returns(equity: Sequence[float], days: Sequence[date], kind: str) -> NDArray[np.float64]:
    ends = period_ends(days, kind)
    return returns([equity[0], *(equity[i] for i in ends)])


def drawdown(equity: Sequence[float]) -> tuple[float, int | None, float, int]:
    """(max drawdown as a positive fraction, sessions to recover from it or None if open,
    share of sessions under water, the longest spell under water in sessions)."""
    e = np.asarray(equity, dtype=float)
    peak = np.maximum.accumulate(e)
    dd = np.where(peak > 0, 1 - e / peak, 0.0)
    if len(e) == 0:
        return 0.0, 0, 0.0, 0
    trough = int(np.argmax(dd))
    top = int(np.argmax(e[: trough + 1])) if trough else 0
    after = np.nonzero(e[trough:] >= e[top])[0]
    recovery = int(after[0] + trough - top) if after.size else None
    under = dd > 1e-12
    longest = run = 0
    for u in under:
        run = run + 1 if u else 0
        longest = max(longest, run)
    return float(dd.max()), recovery, float(under.mean()), longest


def expected_shortfall(r: NDArray[np.float64], level: float = 0.95) -> float:
    if r.size == 0:
        return 0.0
    cut = np.quantile(r, 1 - level)
    tail = r[r <= cut]
    return float(tail.mean()) if tail.size else 0.0


def ratio(mean: float, dev: float) -> float | None:
    return mean / dev * math.sqrt(TRADING_DAYS) if dev > 0 else None


def rolling(monthly: NDArray[np.float64], months: int) -> dict[str, float | None]:
    if monthly.size < months:
        return {"worst": None, "median": None, "best": None, "below_zero": None}
    growth = np.array(
        [np.prod(1 + monthly[i : i + months]) - 1 for i in range(monthly.size - months + 1)]
    )
    return {
        "worst": float(growth.min()),
        "median": float(np.median(growth)),
        "best": float(growth.max()),
        "below_zero": float((growth < 0).mean()),
    }


def summary(
    days: Sequence[date],
    equity: Sequence[float],
    rates: Sequence[float],
    committed: Sequence[float],
    cycle_pnl: Mapping[int, float],
    start: float,
) -> dict[str, object]:
    r = returns(equity)
    excess = r - np.asarray(rates[:-1], dtype=float) / TRADING_DAYS if r.size else r
    years = max((days[-1] - days[0]).days / 365.25, 1e-9)
    final = equity[-1]
    cagr = (final / start) ** (1 / years) - 1 if final > 0 and start > 0 else -1.0
    weekly = period_returns(equity, days, WEEK)
    monthly = period_returns(equity, days, MONTH)
    mdd, recovery, underwater, longest = drawdown(equity)
    downside = excess[excess < 0]
    closed = [v for v in cycle_pnl.values() if v != 0]
    wins = sum(v for v in closed if v > 0)
    losses = -sum(v for v in closed if v < 0)
    avg_committed = float(np.mean(committed)) if len(committed) else 0.0
    out: dict[str, object] = {
        "start": start,
        "final": final,
        "pnl": final - start,
        "net_return": final / start - 1,
        "cagr": cagr,
        "geo_monthly": float(np.exp(np.mean(np.log1p(monthly))) - 1)
        if monthly.size and bool((monthly > -1).all())
        else None,
        "profitable_days": float((r > 0).mean()) if r.size else None,
        "profitable_weeks": float((weekly > 0).mean()) if weekly.size else None,
        "profitable_months": float((monthly > 0).mean()) if monthly.size else None,
        "win_rate": sum(v > 0 for v in closed) / len(closed) if closed else None,
        "positions": len(closed),
        "profit_factor": wins / losses if losses > 0 else None,
        "sharpe": ratio(float(excess.mean()), float(excess.std(ddof=1))) if r.size > 1 else None,
        "sortino": ratio(
            float(excess.mean()), float(np.sqrt((downside**2).sum() / max(excess.size, 1)))
        )
        if r.size > 1
        else None,
        "max_drawdown": mdd,
        "recovery_sessions": recovery,
        "underwater_share": underwater,
        "longest_underwater": longest,
        "calmar": cagr / mdd if mdd >= CALMAR_FLOOR else None,
        "worst_day": float(r.min()) if r.size else None,
        "worst_week": float(weekly.min()) if weekly.size else None,
        "es95_day": expected_shortfall(r),
        "es95_week": expected_shortfall(weekly),
        "avg_committed": avg_committed,
        "peak_committed": float(np.max(committed)) if len(committed) else 0.0,
        "capital_use_avg": avg_committed / start if start else None,
        "return_on_committed": (final - start) / avg_committed / years
        if avg_committed > 0
        else None,
        "return_on_equity": cagr,
    }
    for m in ROLLING_MONTHS:
        for k, v in rolling(monthly, m).items():
            out[f"roll{m}m_{k}"] = v
    return out


def by_year(days: Sequence[date], equity: Sequence[float]) -> dict[int, float]:
    out: dict[int, float] = {}
    first: dict[int, float] = {}
    prev_end: float | None = None
    for d, e in zip(days, equity, strict=True):
        if d.year not in first:
            first[d.year] = prev_end if prev_end is not None else e
        out[d.year] = e / first[d.year] - 1
        prev_end = e
    return out


def window_return(
    days: Sequence[date], equity: Sequence[float], lo: date, hi: date
) -> float | None:
    idx = [i for i, d in enumerate(days) if lo <= d <= hi]
    if len(idx) < 2:
        return None
    i0 = max(idx[0] - 1, 0)
    return equity[idx[-1]] / equity[i0] - 1


def milestones(
    days: Sequence[date], equity: Sequence[float], levels: Sequence[float]
) -> dict[str, str | None]:
    out: dict[str, str | None] = {}
    for lv in levels:
        hit = next((d for d, e in zip(days, equity, strict=True) if e >= lv), None)
        out[f"hit_{int(lv)}"] = hit.isoformat() if hit else None
    return out
