"""SPEC §7.2's exposure-matched passive portfolios (GP-19).

- **Point-in-time:** at each of the strategy's decisions (each cycle's start and end), hold the
  dollar delta the strategy shows then, in the underlying (no beta) or in SPY (× the name's
  trailing 252-session beta at that decision), the rest in cash at the T-bill; keep it until the
  next decision. Only what was observable at the decision is used. This is the comparison.
- **Full-period average:** the strategy's average dollar delta over the window, held throughout
  (rebalanced daily), the rest in cash. It uses the whole window's information: retrospective
  attribution only.

Holdings receive dividends (the underlying's from ORD; SPY's via its total-return series).
"""

import bisect
from collections.abc import Sequence
from datetime import date

import numpy as np

from research.greek_portfolio_construction.phase2 import core
from research.greek_portfolio_construction.phase2.account import interest
from research.greek_portfolio_construction.phase2.inputs import Inputs


def rebalance_days(owner: Sequence[int]) -> set[int]:
    """The sessions where the strategy's position changed hands: a cycle began or ended."""
    return {i for i in range(len(owner)) if i == 0 or owner[i] != owner[i - 1]}


def point_in_time(
    days: Sequence[date],
    x: Inputs,
    dollar_delta: Sequence[float],
    owner: Sequence[int],
    rates: Sequence[float],
    start: float,
) -> list[float]:
    """The same-underlying exposure-matched path."""
    when = rebalance_days(owner)
    cash, h, prev = start, 0.0, None
    out: list[float] = []
    for i, d in enumerate(days):
        cash += interest(cash, rates[i - 1] if i else 0.0, (d - prev).days if prev else 0)
        s = x.close[x.index(d)]
        cash += h * (x.dividends.get(d, 0.0) + x.spinoff.get(d, 0.0))
        if i in when:
            equity = cash + h * s
            h = dollar_delta[i] / s if s else 0.0
            cash = equity - h * s
        out.append(cash + h * s)
        prev = d
    return out


def in_spy(
    days: Sequence[date],
    x: Inputs,
    dollar_delta: Sequence[float],
    owner: Sequence[int],
    rates: Sequence[float],
    start: float,
) -> list[float]:
    """The broad-market exposure-matched path: beta-weighted dollar delta held in SPY (total
    return), beta measured at each decision from adjusted closes."""
    tr = core.total_return()
    when = rebalance_days(owner)
    cash, units, prev = start, 0.0, None
    out: list[float] = []
    for i, d in enumerate(days):
        cash += interest(cash, rates[i - 1] if i else 0.0, (d - prev).days if prev else 0)
        spy = tr.at(tr.spy, d)
        if i in when:
            equity = cash + units * spy
            units = dollar_delta[i] * name_beta(x, d) / spy
            cash = equity - units * spy
        out.append(cash + units * spy)
        prev = d
    return out


def hold(days: Sequence[date], x: Inputs, rates: Sequence[float], start: float) -> list[float]:
    """Buy-and-hold of the underlying on the same dates: the whole capital in shares at the first
    close, its dividends kept in cash at the T-bill (GP-26's passive comparison)."""
    return point_in_time(days, x, [start, *([0.0] * (len(days) - 1))], [0] * len(days), rates,
                         start)  # fmt: skip


def full_period(
    days: Sequence[date],
    x: Inputs,
    dollar_delta: Sequence[float],
    rates: Sequence[float],
    start: float,
) -> list[float]:
    avg = float(np.mean(dollar_delta)) if len(dollar_delta) else 0.0
    equity, prev = start, None
    out: list[float] = []
    for i, d in enumerate(days):
        if prev is not None:
            s0, s1 = x.close[x.index(prev)], x.close[x.index(d)]
            ret = (s1 + x.dividends.get(d, 0.0) + x.spinoff.get(d, 0.0)) / s0 - 1
            equity += avg * ret + interest(equity - avg, rates[i - 1], (d - prev).days)
        out.append(equity)
        prev = d
    return out


_BETAS: dict[tuple[str, date], float] = {}


def name_beta(x: Inputs, day: date) -> float:
    if x.name in ("SPY", "XSP"):
        return 1.0
    key = (x.name, day)
    if key not in _BETAS:
        _BETAS[key] = _beta(x, day)
    return _BETAS[key]


def _beta(x: Inputs, day: date) -> float:
    tr = core.total_return()
    j = bisect.bisect_right(tr.days, day) - 1
    i = x.index(day)
    lo = max(i - core.BETA_SESSIONS, 0)
    span = x.days[lo : i + 1]
    own = np.asarray([x.adjusted[x.index(d)] for d in span])
    spy = np.asarray([tr.at(tr.spy, d) for d in span])
    if own.size < 20 or j < 0:
        return 1.0
    a, b = np.diff(np.log(own)), np.diff(np.log(spy))
    return float(np.cov(a, b)[0, 1] / np.var(b, ddof=1)) if float(np.var(b)) > 0 else 1.0
