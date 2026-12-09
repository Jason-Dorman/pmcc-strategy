"""An allocation running one strategy's unit ledger: sizing, cash, interest (SPEC §6.3, §6.4;
GP-16, GP-17, GP-24).

Sizing happens once a cycle, from the decision's information (its equity, its free cash, the
cycle's per-unit requirement and stress estimate), in whole units:

- `one`: one unit when the free cash covers its requirement, else none;
- `capacity`: the most whole units the free cash covers;
- `risk`: the most whole units whose stress loss is at most 10% of the equity, within capacity.

`capacity` and `risk` come in two forms (GP-24). *Reinvesting* sizes from the equity at the
decision, so profits compound (§6.4 as written). *Fixed* sizes from the starting allocation,
capped by what the free cash covers, so profits are not reinvested. `one` is fixed by nature.

Cash is one balance: free cash and reserved collateral are the same dollars, earmarked, and earn
the cash rate once; capital spent on debits isn't cash and earns nothing (§6.3). A negative
balance (a temporary debit) pays 11.5% (GP-03).
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum
from typing import final

from research.greek_portfolio_construction.phase2.engine import Cycle, Ledger
from research.greek_portfolio_construction.phase2.sim import MARGIN_RATE

RISK_BUDGET = 0.10  # §6.4
A0_LOT = 100  # A0's unit is a share; its "one unit" is a 100-share lot (§6.4)


class Sizing(StrEnum):
    ONE = "one"
    CAPACITY_FIXED = "capacity-fixed"
    CAPACITY = "capacity-reinvest"
    RISK_FIXED = "risk-fixed"
    RISK = "risk-reinvest"


@final
@dataclass(slots=True)
class Path:
    days: list[date] = field(default_factory=list[date])
    equity: list[float] = field(default_factory=list[float])
    cash: list[float] = field(default_factory=list[float])
    units: list[int] = field(default_factory=list[int])
    committed: list[float] = field(default_factory=list[float])
    delta_shares: list[float] = field(default_factory=list[float])
    interest: list[float] = field(default_factory=list[float])
    cycle_units: dict[int, int] = field(default_factory=dict[int, int])
    cycle_pnl: dict[int, float] = field(default_factory=dict[int, float])
    zero_units: int = 0  # cycles the allocation couldn't fit (a result, §6.4)


def units(sizing: Sizing, cycle: Cycle, equity: float, free: float, start: float) -> int:
    req = max(cycle.requirement, 1e-9)
    cap = max(math.floor(free / req), 0)
    if sizing is Sizing.ONE:
        return min(A0_LOT if cycle.strategy == "A0" else 1, cap)
    if sizing is Sizing.CAPACITY:
        return cap
    if sizing is Sizing.CAPACITY_FIXED:
        return min(max(math.floor(start / req), 0), cap)
    base = equity if sizing is Sizing.RISK else start
    if cycle.stress <= 0:
        return cap
    return min(max(math.floor(RISK_BUDGET * base / cycle.stress), 0), cap)


def run(
    ledger: Ledger,
    capital: float,
    sizing: Sizing,
    rates: Sequence[float],
) -> Path:
    """`rates[i]` is the cash rate on day i (zeros for the zero-rate scenario)."""
    out = Path()
    cash, prev = capital, None
    n_of: dict[int, int] = {}
    equity_on: dict[date, float] = {}
    for i, day in enumerate(ledger.days):
        earned = interest(cash, rates[i - 1] if i else 0.0, (day - prev).days if prev else 0)
        cash += earned
        for c, amount in sorted(ledger.flow[i].items()):
            if c >= 0 and c not in n_of:
                n_of[c] = _size(ledger.cycles[c], sizing, equity_on, cash, capital, out)
                prior = ledger.cycles[c].continues
                if prior is not None:  # a retained leg: never more units than were held
                    n_of[c] = min(n_of[c], n_of.get(prior, 0))
            n = n_of.get(c, 0)
            cash += n * amount
            out.cycle_pnl[c] = out.cycle_pnl.get(c, 0.0) + n * amount
        owner = ledger.owner[i]
        n = n_of.get(owner, 0) if owner >= 0 else 0
        equity = cash + n * ledger.value[i]
        equity_on[day] = equity
        out.days.append(day)
        out.equity.append(equity)
        out.cash.append(cash)
        out.units.append(n)
        out.committed.append(n * ledger.committed[i])
        out.delta_shares.append(n * ledger.delta[i])
        out.interest.append(earned)
        prev = day
    out.cycle_units = n_of
    return out


def _size(
    cycle: Cycle,
    sizing: Sizing,
    equity_on: dict[date, float],
    cash: float,
    capital: float,
    out: Path,
) -> int:
    equity = equity_on.get(cycle.decided, cash)
    n = units(sizing, cycle, equity, cash, capital)
    if n == 0:
        out.zero_units += 1
    return n


def interest(cash: float, rate: float, days: int) -> float:
    if days <= 0:
        return 0.0
    return cash * (rate if cash >= 0 else MARGIN_RATE) * days / 365
