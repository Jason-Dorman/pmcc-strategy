"""The account (SPEC §5): unit trades sized into integer contracts, marked daily.

Each intent's unit trade is priced once by `execution.simulate_unit`; the account then decides how
many units to hold from its equity at the previous close: the most whose maximum loss fits the
intent's per-trade budget, the open-interest rule and the aggregate cap, never rounded up. Cash is
integer cents. Equity is cash plus each open position's liquidation value.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any, final

from research.option_return_discovery.data import Market
from research.option_return_discovery.execution import (
    BASE,
    Costs,
    ExitRule,
    Structure,
    UnitTrade,
    simulate_unit,
)


@final
@dataclass(frozen=True, slots=True)
class Intent:
    """A configuration's order: trade `structure` from `decision`, sized at `risk` × equity of
    maximum loss. Intents on the same entry day are filled in the order given (strongest first)."""

    decision: date
    name: str
    structure: Structure
    rule: ExitRule
    risk: float
    kind: str = ""
    meta: dict[str, Any] = field(default_factory=dict[str, Any], hash=False, compare=False)


@final
@dataclass(slots=True)
class Position:
    intent: Intent
    unit: UnitTrade
    units: int

    @property
    def pnl(self) -> float:
        return self.units * self.unit.pnl

    @property
    def risk(self) -> float:
        return self.units * self.unit.max_loss


@final
@dataclass(slots=True)
class Account:
    start: date
    end: date
    capital: float
    equity: dict[date, float] = field(default_factory=dict[date, float])
    positions: list[Position] = field(default_factory=list[Position])
    skipped: list[tuple[Intent, str]] = field(default_factory=list[tuple[Intent, str]])
    open_risk: dict[date, float] = field(default_factory=dict[date, float])


def price_intents(
    intents: Sequence[Intent], market: Market, costs: Costs = BASE
) -> list[tuple[Intent, UnitTrade]]:
    return [(i, simulate_unit(i.structure, i.decision, i.rule, market, costs)) for i in intents]


def run_account(
    priced: Sequence[tuple[Intent, UnitTrade]],
    market: Market,
    start: date,
    end: date,
    capital: float,
    cap: float,
    risk_mult: float = 1.0,
) -> Account:
    """Trades whose decision is on or after `start` and whose exit is on or before `end` (the
    purge, SPEC §3); `cap` limits aggregate open maximum loss as a fraction of equity."""
    acct = Account(start, end, capital)
    entries = _entries(priced, acct)
    cash = round(capital * 100)
    open_: list[Position] = []
    last_mark: dict[int, float] = {}
    prev_equity = capital
    for day in (d for d in market.sessions if start <= d <= end):
        for p in [p for p in open_ if p.unit.exit == day]:
            cash += p.units * p.unit.exit_cents
            open_.remove(p)
        for intent, unit in entries.get(day, []):
            units = _size(intent, unit, prev_equity, open_, cap, risk_mult)
            if units < 1:
                acct.skipped.append((intent, "capital"))
                continue
            cash += units * unit.entry_cents
            pos = Position(intent, unit, units)
            open_.append(pos)
            acct.positions.append(pos)
        value = 0.0
        for p in open_:
            mark = p.unit.marks.get(day, last_mark.get(id(p), 0.0))
            last_mark[id(p)] = mark
            value += p.units * mark
        prev_equity = cash / 100.0 + value
        acct.equity[day] = prev_equity
        acct.open_risk[day] = sum(p.risk for p in open_)
    return acct


def _entries(
    priced: Sequence[tuple[Intent, UnitTrade]], acct: Account
) -> dict[date, list[tuple[Intent, UnitTrade]]]:
    """The period's filled trades by entry day; unfilled ones are recorded as skipped."""
    entries: dict[date, list[tuple[Intent, UnitTrade]]] = {}
    for intent, unit in priced:
        if intent.decision < acct.start:
            continue
        if unit.status != "filled" or unit.exit is None or unit.entry is None:
            if intent.decision <= acct.end:
                acct.skipped.append((intent, unit.status))
            continue
        if unit.exit <= acct.end:
            entries.setdefault(unit.entry, []).append((intent, unit))
    return entries


def _size(
    intent: Intent, unit: UnitTrade, equity: float, open_: list[Position], cap: float, mult: float
) -> int:
    if unit.max_loss <= 0 or equity <= 0:
        return 0
    budget = intent.risk * mult * equity
    room = cap * mult * equity - sum(p.risk for p in open_)
    units = min(
        int(budget // unit.max_loss), int(max(room, 0.0) // unit.max_loss), unit.liquidity_units
    )
    return max(units, 0)
