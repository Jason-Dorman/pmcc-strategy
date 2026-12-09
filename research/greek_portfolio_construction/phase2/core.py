"""The illustrative core (GP-15) and the accounts built on it (SPEC §6.1, §3.5, §7.2).

- **Cores:** SPY with distributions reinvested (primary), and 60/40 SPY/AGG rebalanced on each
  year's first session (secondary): IFA's total-return series. Fractional units; never the
  owner's holdings.
- **Accounts:** a core of `core` dollars beside an options sleeve; the account's equity is the
  sum. P14 and P11 are the passive references; D0 is the core beside the sleeve held as cash.
- **D1's hedge count** (GP-18): at each renewal, the whole number of SPY put spreads whose
  hedge is nearest the target share of the core's positive beta-weighted dollar delta,
  affordable from the sleeve's free cash; none when one spread would hedge more than twice the
  target.
"""

import bisect
import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from functools import cache
from typing import final

import numpy as np

from research.greek_portfolio_construction.phase2.account import Path, interest
from research.greek_portfolio_construction.phase2.engine import Ledger

BETA_SESSIONS = 252
SECONDARY_WEIGHTS = (0.6, 0.4)
OVER_HEDGE = 2.0  # §3.5: one spread hedging more than twice the target is "materially over-hedged"


@final
@dataclass(frozen=True, slots=True)
class TotalReturn:
    days: tuple[date, ...]
    spy: tuple[float, ...]
    agg: tuple[float, ...]

    def at(self, series: tuple[float, ...], day: date) -> float:
        i = bisect.bisect_right(self.days, day) - 1
        return series[max(i, 0)]


@cache
def total_return() -> TotalReturn:
    from research.institutional_flow_screen.data import load_panel

    p = load_panel()
    spy, agg = p.series["SPY"].close, p.series["AGG"].close
    keep = [i for i in range(len(p.days)) if math.isfinite(spy[i]) and math.isfinite(agg[i])]
    return TotalReturn(
        tuple(p.days[i] for i in keep),
        tuple(float(spy[i]) for i in keep),
        tuple(float(agg[i]) for i in keep),
    )


def core_value(days: Sequence[date], capital: float, kind: str) -> list[float]:
    """The core's value each session, starting at `capital` on `days[0]`."""
    tr = total_return()
    s0, a0 = tr.at(tr.spy, days[0]), tr.at(tr.agg, days[0])
    if kind == "SPY":
        return [capital * tr.at(tr.spy, d) / s0 for d in days]
    w_s, w_a = SECONDARY_WEIGHTS
    units_s, units_a = capital * w_s / s0, capital * w_a / a0
    out: list[float] = []
    year = days[0].year
    for d in days:
        s, a = tr.at(tr.spy, d), tr.at(tr.agg, d)
        if d.year != year:
            total = units_s * s + units_a * a
            units_s, units_a, year = total * w_s / s, total * w_a / a, d.year
        out.append(units_s * s + units_a * a)
    return out


def beta(series: tuple[float, ...], spy: tuple[float, ...], i: int) -> float:
    """The trailing 252-session beta of `series` to SPY at index `i` (1.0 for SPY itself)."""
    lo = max(i - BETA_SESSIONS, 0)
    x = np.diff(np.log(np.asarray(spy[lo : i + 1])))
    y = np.diff(np.log(np.asarray(series[lo : i + 1])))
    if x.size < 20 or float(np.var(x)) == 0:
        return 1.0
    return float(np.cov(y, x)[0, 1] / np.var(x, ddof=1))


def core_dollar_delta(day: date, value: float, kind: str) -> float:
    """The core's beta-weighted dollar delta in SPY terms, from the decision's data only."""
    if kind == "SPY":
        return value
    tr = total_return()
    i = bisect.bisect_right(tr.days, day) - 1
    w_s, w_a = SECONDARY_WEIGHTS  # the weights drift within a year; the decision reads them
    return value * (w_s + w_a * beta(tr.agg, tr.spy, i))


def cash_path(days: Sequence[date], capital: float, rates: Sequence[float]) -> list[float]:
    out: list[float] = []
    cash, prev = capital, None
    for i, d in enumerate(days):
        cash += interest(cash, rates[i - 1] if i else 0.0, (d - prev).days if prev else 0)
        out.append(cash)
        prev = d
    return out


def hedge_count(target: float, per_spread: float, free: float, debit: float) -> int:
    """GP-18: the whole count nearest `target`, affordable; zero if one spread over-hedges."""
    if target <= 0 or per_spread <= 0 or per_spread > OVER_HEDGE * target:
        return 0
    cap = max(math.floor(free / max(debit, 1e-9)), 0)
    best = min(range(cap + 1), key=lambda n: (abs(n * per_spread - target), n))
    return best


def hedged(
    ledger: Ledger,
    core: Sequence[float],
    sleeve: float,
    share: float,
    rates: Sequence[float],
    kind: str,
    spot: Sequence[float],
) -> tuple[Path, list[float]]:
    """D1: the sleeve's cash and SPY spreads sized at each renewal; returns the sleeve's path and
    each renewal's achieved hedge ratio."""
    out, ratios = Path(), list[float]()
    cash, prev = sleeve, None
    n_of: dict[int, int] = {}
    for i, day in enumerate(ledger.days):
        cash += interest(cash, rates[i - 1] if i else 0.0, (day - prev).days if prev else 0)
        for c, amount in sorted(ledger.flow[i].items()):
            if c >= 0 and c not in n_of:
                cyc = ledger.cycles[c]
                target = share * max(core_dollar_delta(day, core[i], kind), 0.0)
                per = abs(cyc.delta) * spot[i]
                n_of[c] = hedge_count(target, per, cash, cyc.requirement)
                ratios.append(n_of[c] * per / target if target > 0 else 0.0)
            cash += n_of.get(c, 0) * amount
        owner = ledger.owner[i]
        n = n_of.get(owner, 0) if owner >= 0 else 0
        out.days.append(day)
        out.equity.append(cash + n * ledger.value[i])
        out.cash.append(cash)
        out.units.append(n)
        out.committed.append(n * ledger.committed[i])
        out.delta_shares.append(n * ledger.delta[i])
        prev = day
    out.cycle_units = n_of
    return out, ratios
