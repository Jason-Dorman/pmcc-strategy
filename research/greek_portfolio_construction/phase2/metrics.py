"""SPEC §7.1's measures and GP-24's compounding measures, from an equity path.

Every measure is computed the same way for every run; none is a threshold (GP-23 §8). Returns
are daily simple returns of the equity path; excess returns are over the T-bill of the day.

Two conventions (GP-26):

- **The starting capital is the first observation.** Returns, drawdowns and the first period's
  return start from it, so a loss on the first session counts.
- **Ruin absorbs.** From the first session equity is at or below zero the account is insolvent,
  and every measure reads it as zero from then on: a return of −100% once, then nothing. Its
  debt (the negative equity a margin balance would carry) is reported beside, never compounded
  back into a recovery.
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


def absorb(equity: Sequence[float]) -> tuple[list[float], int | None]:
    """(the path with every session from the first at or below zero set to zero; that session's
    index, or None)."""
    for i, e in enumerate(equity):
        if e <= 0:
            return [*equity[:i], *([0.0] * (len(equity) - i))], i
    return list(equity), None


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


def period_returns(
    equity: Sequence[float], days: Sequence[date], kind: str, start: float | None = None
) -> NDArray[np.float64]:
    """Each week's or month's return; the first from `start` (else the first observation)."""
    ends = period_ends(days, kind)
    return returns([equity[0] if start is None else start, *(equity[i] for i in ends)])


def drawdown(
    equity: Sequence[float], start: float | None = None
) -> tuple[float, int | None, float, int]:
    """(max drawdown as a positive fraction, sessions to recover from it or None if open,
    share of sessions under water, the longest spell under water in sessions). With `start`, the
    starting capital is the first observation. Ruin absorbs: a fall to zero is 100%."""
    e = np.asarray(absorb([start, *equity] if start is not None else equity)[0], dtype=float)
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


def cagr_of(final: float, start: float, years: float) -> float:
    return (final / start) ** (1 / years) - 1 if final > 0 and start > 0 else -1.0


def cash_growth(days: Sequence[date], start: float, rates: Sequence[float]) -> float:
    """`start` left in cash at the day's T-bill over the same sessions (`account.interest`'s
    convention): the cash benchmark on identical dates."""
    cash = start
    for i in range(1, len(days)):
        cash *= 1 + rates[i - 1] * (days[i] - days[i - 1]).days / 365
    return cash


def trades(cycle_pnl: Mapping[int, float]) -> dict[str, float | int | None]:
    """Completed positions (cycles that held a unit): counts, average winner and loser, the
    payoff ratio and the profit factor. A win rate is never shown without its count."""
    closed = [v for v in cycle_pnl.values() if v != 0]
    won = [v for v in closed if v > 0]
    lost = [-v for v in closed if v < 0]
    avg_win = float(np.mean(won)) if won else None
    avg_loss = float(np.mean(lost)) if lost else None
    return {
        "positions": len(closed),
        "winners": len(won),
        "losers": len(lost),
        "win_rate": len(won) / len(closed) if closed else None,
        "avg_winner": avg_win,
        "avg_loser": -avg_loss if avg_loss is not None else None,
        "payoff_ratio": avg_win / avg_loss if avg_win is not None and avg_loss else None,
        "profit_factor": sum(won) / sum(lost) if lost else None,
    }


def summary(
    days: Sequence[date],
    equity: Sequence[float],
    rates: Sequence[float],
    committed: Sequence[float],
    cycle_pnl: Mapping[int, float],
    start: float,
    interest: Sequence[float] = (),
) -> dict[str, object]:
    """Every measure of one equity path. `interest` is the account's cash interest each session
    (negative while it borrows): what it earned is kept apart from what it traded (GP-26)."""
    eq, ruin = absorb(equity)
    r = returns([start, *eq])
    excess = r - np.asarray(rates, dtype=float) / TRADING_DAYS if r.size else r
    years = max((days[-1] - days[0]).days / 365.25, 1e-9)
    final = eq[-1]
    cagr = cagr_of(final, start, years)
    weekly = period_returns(eq, days, WEEK, start)
    monthly = period_returns(eq, days, MONTH, start)
    mdd, recovery, underwater, longest = drawdown(equity, start)
    downside = excess[excess < 0]
    avg_committed = float(np.mean(committed)) if len(committed) else 0.0
    earned = float(sum(i for i in interest if i > 0))
    cash_cagr = cagr_of(cash_growth(days, start, rates), start, years)
    out: dict[str, object] = {
        "start": start,
        "window_start": days[0].isoformat(),
        "window_end": days[-1].isoformat(),
        "final": final,
        "pnl": final - start,
        "net_return": final / start - 1,
        "cagr": cagr,
        "ruined": ruin is not None,
        "ruin_day": days[ruin].isoformat() if ruin is not None else None,
        "min_equity": float(min(equity)),
        "debt_at_end": float(-equity[-1]) if equity[-1] < 0 else 0.0,
        "interest_earned": earned,
        "margin_interest": float(sum(i for i in interest if i < 0)),
        "trading_pnl": final - start - earned,
        "cash_cagr": cash_cagr,
        "cagr_vs_cash": cagr - cash_cagr,
        "geo_monthly": float(np.exp(np.mean(np.log1p(monthly))) - 1)
        if monthly.size and bool((monthly > -1).all())
        else None,
        "profitable_days": float((r > 0).mean()) if r.size else None,
        "profitable_weeks": float((weekly > 0).mean()) if weekly.size else None,
        "profitable_months": float((monthly > 0).mean()) if monthly.size else None,
        "weeks": int(weekly.size),
        "months": int(monthly.size),
        **trades(cycle_pnl),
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


def by_year(
    days: Sequence[date], equity: Sequence[float], start: float | None = None
) -> dict[int, float]:
    """Each calendar year's return; the first from `start` (else its first observation)."""
    out: dict[int, float] = {}
    first: dict[int, float] = {}
    prev_end: float | None = start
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
