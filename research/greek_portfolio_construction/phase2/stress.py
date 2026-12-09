"""The entry stress estimate that risk-budgeted sizing reads (SPEC §6.4; GP-23 §5).

- Phase 1's grid (`../config.yaml` › stress): eight parallel (price move, vol-point) shocks, plus
  P1-6's front/back shocks for a position with legs in two expiries.
- Each leg is revalued with the American pricer (`../american.py`) at its own IV plus the shift,
  floored, a day after entry and at the first short expiry (30 days, or the last expiry if sooner,
  for long premium alone). An XSP leg is European and is valued with BSM.
- The loss is the worst P&L against the entry cost (the cash paid at the mid plus commissions),
  shown as a positive number. It is **not** clipped to the payoff bound (GP-23 §5): where the
  model loses more than the bound allows, the excess is reported as model uncertainty, beside
  the bound, from the same numbers.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from functools import cache
from typing import final

import numpy as np

from research.greek_portfolio_construction import american
from research.greek_portfolio_construction.phase2 import vbsm
from research.greek_portfolio_construction.phase2.engine import MULT, C
from research.greek_portfolio_construction.settings import load

EUROPEAN = frozenset({"XSP"})
LONG_ONLY_DAYS = 30


@final
@dataclass(frozen=True, slots=True)
class LegSpec:
    c: C
    qty: int
    iv: float


@final
@dataclass(frozen=True, slots=True)
class Shocks:
    parallel: tuple[tuple[float, float], ...]
    term: tuple[tuple[float, float, float], ...]
    floor: float


@cache
def shocks() -> Shocks:
    cfg = load()
    return Shocks(
        tuple((float(m), float(v)) for m, v in cfg.section("stress")["shocks"]),
        tuple((m, f, b) for _, m, f, b in cfg.term_shocks),
        float(cfg.section("stress")["vol_floor"]),
    )


def horizon(legs: Sequence[LegSpec], day: date) -> date:
    shorts = [leg.c.expiry for leg in legs if leg.qty < 0]
    if shorts:
        return min(shorts)
    return min(max(leg.c.expiry for leg in legs), day + timedelta(days=LONG_ONLY_DAYS))


def _value(
    legs: Sequence[LegSpec], s: float, at: date, r: float, q: float, front: float, back: float
) -> float:
    first = min(leg.c.expiry for leg in legs)
    floor = shocks().floor
    calls = np.array([leg.c.right == "C" for leg in legs])
    k = np.array([leg.c.strike for leg in legs])
    t = np.array([max((leg.c.expiry - at).days, 0) / 365 for leg in legs])
    v = np.array(
        [max(leg.iv + (front if leg.c.expiry == first else back) / 100, floor) for leg in legs]
    )
    euro = np.array([leg.c.root in EUROPEAN for leg in legs])
    px = np.where(
        euro,
        vbsm.price(
            calls, np.full(len(legs), s), k, t, np.full(len(legs), r), np.full(len(legs), q), v
        ),
        american.price(calls, s, k, t, r, q, v),
    )
    qty = np.array([leg.qty for leg in legs])
    return float((qty * px).sum() * MULT)


def stress_loss(
    legs: Sequence[LegSpec], s: float, day: date, r: float, q: float, cost: float
) -> float:
    """The worst loss over the grid and both horizons; 0 when no shock loses."""
    sh = shocks()
    grid = [(m, v, v) for m, v in sh.parallel]
    if len({leg.c.expiry for leg in legs}) > 1:
        grid += list(sh.term)
    worst = 0.0
    for at in (day + timedelta(days=1), horizon(legs, day)):
        for move, front, back in grid:
            pnl = _value(legs, s * (1 + move), at, r, q, front, back) - cost
            worst = min(worst, pnl)
    return -worst


def payoff_bound(legs: Sequence[LegSpec], cost: float) -> float | None:
    """The worst loss at the first expiry with every option at intrinsic, for a single-expiry
    position; for several expiries the long legs are floored at intrinsic, which bounds a
    calendar's loss by its debit. None when the payoff is unbounded below (a naked short call)."""
    calls = sum(leg.qty for leg in legs if leg.c.right == "C")
    if calls < 0:
        return None
    kinks = [0.0, *sorted({leg.c.strike for leg in legs}), 10 * max(leg.c.strike for leg in legs)]
    worst = min(sum(leg.qty * MULT * _intrinsic(leg.c, s) for leg in legs) for s in kinks)
    return max(cost - worst, 0.0)


def _intrinsic(c: C, s: float) -> float:
    return max(s - c.strike, 0.0) if c.right == "C" else max(c.strike - s, 0.0)
