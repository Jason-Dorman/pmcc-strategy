"""SPEC §5's option benchmark: SPY's cash-secured at-the-money put-write, rolled monthly.

One put, ~30 days out (the ETF panel's `m1` `P+0`), sold at the next session's close under the
research's execution model (sold at the bid, bought back at the ask, fees, out the session before
expiry). The next is sold at the first weekly decision after it closes. Its return is the P&L over
the collateral (strike × 100). The collateral earns nothing here, as the strategies' cash doesn't;
T-bills are shown beside it.
"""

import math
from datetime import date

import numpy as np

from research.option_return_discovery.data import load_market, load_panel
from research.option_return_discovery.execution import (
    BASE,
    ExitKind,
    ExitRule,
    Leg,
    Structure,
    simulate_unit,
)

BEFORE = ExitRule(ExitKind.BEFORE_EXPIRY)


def putwrite_returns(start: date, end: date) -> list[tuple[date, float]]:
    """(exit day, return on collateral) for each roll whose decision and exit fall in
    [start, end]."""
    panel, market = load_panel("etf"), load_market()
    out: list[tuple[date, float]] = []
    free = start
    for decision in panel.decisions():
        if decision < free or decision > end:
            continue
        slot = panel.slot(("SPY", decision, "m1", "P+0"))
        if slot is None:
            continue
        unit = simulate_unit(Structure(panel, (Leg(slot, -1),)), decision, BEFORE, market, BASE)
        if unit.status != "filled" or unit.exit is None or unit.exit > end:
            continue
        out.append((unit.exit, unit.pnl / (panel.contracts[slot].strike * 100)))
        free = unit.exit
    return out


def putwrite_summary(start: date, end: date) -> dict[str, float]:
    rolls = putwrite_returns(start, end)
    if not rolls:
        return {"cagr": math.nan, "sharpe": math.nan, "max_dd": math.nan, "rolls": 0}
    r = np.array([x for _, x in rolls])
    path = np.cumprod(1 + r)
    years = (rolls[-1][0] - start).days / 365.25
    sd = float(np.std(r, ddof=1)) if len(r) > 1 else 0.0
    per_year = len(r) / years
    return {
        "cagr": float(path[-1] ** (1 / years) - 1),
        "sharpe": float(np.mean(r) / sd * math.sqrt(per_year)) if sd > 0 else math.nan,
        "max_dd": float(
            np.max(1 - path / np.maximum.accumulate(np.concatenate([[1.0], path]))[1:])
        ),
        "rolls": len(r),
    }
