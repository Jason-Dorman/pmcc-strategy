"""One unit of a structure, traded at historical quotes (SPEC §4).

`simulate_unit` enters a structure the session after its decision (or later, for the delay
stress), marks it each session at liquidation value, and exits by its rule, all from the pulled
quotes. The discovery analysis and the portfolio both use it, so a trade has one price
everywhere. Cash is integer cents per unit; marks are dollars per unit.

Prices: a leg bought pays `mid + k·half-spread` rounded up to the cent, one sold receives
`mid − k·half-spread` rounded down (k = 1: the ask and the bid). Settlement and expiry are at
intrinsic value from the underlying's close; an equity or ETF leg settled that way also pays one
stock trade at `STOCK_COST` (it would be exercised or assigned).
"""

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum
from typing import final

from research.option_return_discovery.data import Contract, Market, Panel, Quote

MULT = 100
STOCK_COST = 0.0002  # 2 bp of the underlying per share, for exercise or assignment
OI_SHARE = 0.10
NO_OI_CAP = 10


@final
@dataclass(frozen=True, slots=True)
class Costs:
    k: float = 1.0  # half-spreads from the mid
    fee_equity: float = 1.00  # per contract per leg per transaction
    fee_index: float = 1.70
    delay: int = 1  # sessions from decision to entry

    def fee(self, c: Contract) -> float:
        base = self.fee_index if c.family == "spx" else self.fee_equity
        return base * (2.0 if self.k >= 2.0 else 1.0)


BASE = Costs()
DOUBLED = Costs(k=2.0)
OPTIMISTIC = Costs(k=0.5)
DELAYED = Costs(delay=2)


@final
@dataclass(frozen=True, slots=True)
class Leg:
    slot: int
    qty: int  # contracts per unit: + long, − short


class ExitKind(StrEnum):
    BEFORE_EXPIRY = "before_expiry"  # the session before the earliest leg's expiry
    SETTLE = "settle"  # hold to expiry; cash settlement (SPXW)
    ON_DAY = "on_day"  # a given session (capped at before_expiry for American legs)
    AFTER_SESSIONS = "after_sessions"  # n sessions after entry (capped as ON_DAY)


@final
@dataclass(frozen=True, slots=True)
class ExitRule:
    kind: ExitKind
    day: date | None = None
    sessions: int = 0
    # Optional early exit, checked on each close after entry; the exit is at the next session:
    # take profit when the unit's P&L reaches `take` × max loss, stop at −`stop` × max loss.
    take: float | None = None
    stop: float | None = None


@final
@dataclass(frozen=True, slots=True)
class Structure:
    panel: Panel
    legs: tuple[Leg, ...]

    def contracts(self) -> list[Contract]:
        return [self.panel.contracts[g.slot] for g in self.legs]


@final
@dataclass(slots=True)
class UnitTrade:
    """One unit's trade; `status` is "filled" or the reason it wasn't."""

    status: str
    decision: date
    entry: date | None = None
    exit: date | None = None
    entry_cents: int = 0  # cash at entry per unit (negative for a debit), fees included
    exit_cents: int = 0  # cash at exit per unit, fees included
    max_loss: float = 0.0  # dollars per unit, fees included
    marks: dict[date, float] = field(
        default_factory=dict[date, float]
    )  # liquidation value per unit, dollars
    liquidity_units: int = 0  # most units the open-interest rule allows
    exit_reason: str = ""
    stale_marks: int = 0

    @property
    def pnl(self) -> float:
        return (self.entry_cents + self.exit_cents) / 100.0

    @property
    def ror(self) -> float:
        return self.pnl / self.max_loss if self.max_loss > 0 else float("nan")


def leg_price(q: Quote, buy: bool, k: float) -> float:
    half, mid = (q.ask - q.bid) / 2.0, (q.ask + q.bid) / 2.0
    if buy:
        return math.ceil(round((mid + k * half) * 100, 6)) / 100.0
    return max(0.0, math.floor(round((mid - k * half) * 100, 6)) / 100.0)


def intrinsic(c: Contract, spot: float) -> float:
    return max(spot - c.strike, 0.0) if c.right == "C" else max(c.strike - spot, 0.0)


def max_loss_per_share(
    contracts: Sequence[Contract], qtys: Sequence[int], net_debit: float
) -> float | None:
    """Worst outcome per share at the legs' expiry, or None when unbounded or not checkable."""
    expiries = {c.expiry for c in contracts}
    if len(expiries) > 1:
        return _calendar_loss(contracts, qtys, net_debit)
    calls_slope = sum(q for c, q in zip(contracts, qtys, strict=True) if c.right == "C")
    if calls_slope < 0:
        return None
    points = [0.0, *(c.strike for c in contracts)]
    payoffs = [
        sum(q * intrinsic(c, s) for c, q in zip(contracts, qtys, strict=True)) for s in points
    ]
    return max(net_debit - min(payoffs), 0.0)


def _calendar_loss(
    contracts: Sequence[Contract], qtys: Sequence[int], net_debit: float
) -> float | None:
    """A long calendar (each short covered by a long of the same right and strike that expires no
    sooner) loses at most its debit."""
    longs = [(c, q) for c, q in zip(contracts, qtys, strict=True) if q > 0]
    for c, q in zip(contracts, qtys, strict=True):
        if q >= 0:
            continue
        cover = sum(
            lq
            for lc, lq in longs
            if lc.right == c.right and lc.strike == c.strike and lc.expiry >= c.expiry
        )
        if cover < -q:
            return None
    return max(net_debit, 0.0)


def _next_sessions(market: Market, day: date, n: int) -> date | None:
    idx = market.session_index()
    i = idx.get(day)
    if i is None or i + n >= len(market.sessions):
        return None
    return market.sessions[i + n]


def _target_exit(s: Structure, rule: ExitRule, entry: date, market: Market) -> date | None:
    cs = s.contracts()
    first_expiry = min(c.expiry for c in cs)
    american = any(c.american for c in cs)
    before = _next_sessions(market, first_expiry, -1)
    cap = before if american else first_expiry
    if rule.kind is ExitKind.SETTLE:
        target = first_expiry
    elif rule.kind is ExitKind.BEFORE_EXPIRY:
        target = before
    elif rule.kind is ExitKind.ON_DAY:
        target = rule.day
    else:
        target = _next_sessions(market, entry, rule.sessions)
    if target is None or cap is None:
        return None
    return min(target, cap)


def simulate_unit(
    s: Structure, decision: date, rule: ExitRule, market: Market, costs: Costs = BASE
) -> UnitTrade:
    entry = _next_sessions(market, decision, costs.delay)
    if entry is None:
        return UnitTrade("no entry session", decision)
    cs = s.contracts()
    if any(entry >= c.expiry for c in cs):
        return UnitTrade("entry at or after expiry", decision)
    quotes = [s.panel.quote(g.slot, entry) for g in s.legs]
    if any(q is None or not q.two_sided for q in quotes):
        return UnitTrade("no two-sided quote at entry", decision, entry)
    qs = [q for q in quotes if q is not None]
    qtys = [g.qty for g in s.legs]
    prices = [leg_price(q, g.qty > 0, costs.k) for q, g in zip(qs, s.legs, strict=True)]
    net_debit = sum(g.qty * p for g, p in zip(s.legs, prices, strict=True))
    fees = sum(abs(g.qty) * costs.fee(c) for g, c in zip(s.legs, cs, strict=True))
    worst = max_loss_per_share(cs, qtys, net_debit)
    if worst is None:
        return UnitTrade("unbounded risk", decision, entry)
    target = _target_exit(s, rule, entry, market)
    if target is None or target <= entry:
        return UnitTrade("no exit session", decision, entry)
    trade = UnitTrade(
        "filled",
        decision,
        entry,
        entry_cents=-round(net_debit * MULT * 100) - round(fees * 100),
        max_loss=worst * MULT + 2 * fees,
        liquidity_units=_liquidity(s, decision),
    )
    if trade.liquidity_units < 1:
        trade.status = "open interest too low"
        return trade
    _walk(s, trade, rule, target, market, costs, fees)
    return trade


def _liquidity(s: Structure, decision: date) -> int:
    """Units the open-interest rule allows (ORD-05): per leg, the larger of `NO_OI_CAP` contracts
    and 10% of the decision day's open interest."""
    caps: list[int] = []
    for g in s.legs:
        q = s.panel.quote(g.slot, decision)
        oi = q.oi if q is not None and not math.isnan(q.oi) else 0.0
        caps.append(max(NO_OI_CAP, int(OI_SHARE * oi)) // abs(g.qty))
    return min(caps)


def _walk(
    s: Structure,
    t: UnitTrade,
    rule: ExitRule,
    target: date,
    market: Market,
    costs: Costs,
    entry_fees: float,
) -> None:
    """Mark each session from entry to exit; exit at the target, at an early-exit signal (next
    session), or at an assignment."""
    cs = s.contracts()
    last: list[float] = [math.nan] * len(s.legs)
    idx = market.session_index()
    assert t.entry is not None
    day_i = idx[t.entry]
    pending_exit: date | None = None
    while True:
        day = market.sessions[day_i]
        values, stale = _leg_values(s, cs, day, market, last)
        t.stale_marks += stale
        t.marks[day] = MULT * sum(v for v in values)
        exit_now = day >= target or (pending_exit is not None and day >= pending_exit)
        assigned = _assignment(s, cs, day, market) if day > t.entry else None
        if exit_now or assigned is not None:
            reason = assigned or ("target" if day >= target else "early exit")
            _close(s, cs, t, day, market, costs, reason)
            return
        if pending_exit is None and _early_signal(t, rule, entry_fees):
            pending_exit = market.sessions[min(day_i + 1, len(market.sessions) - 1)]
        day_i += 1
        if day_i >= len(market.sessions):
            t.status = "ran past the data"
            return


def _leg_values(
    s: Structure, cs: list[Contract], day: date, market: Market, last: list[float]
) -> tuple[list[float], int]:
    """Liquidation value per share of each leg × its quantity (longs at the bid, shorts at the
    ask); intrinsic on and after expiry; the last value when the day has no two-sided quote."""
    values: list[float] = []
    stale = 0
    for i, (g, c) in enumerate(zip(s.legs, cs, strict=True)):
        if day >= c.expiry:
            spot = market.close[c.underlying].get(c.expiry)
            v = intrinsic(c, spot) if spot is not None else last[i]
        else:
            q = s.panel.quote(g.slot, day)
            if q is not None and q.two_sided:
                v = q.bid if g.qty > 0 else q.ask
            else:
                v = last[i]
                stale += 1
        last[i] = v
        values.append(g.qty * v)
    return values, stale


def _early_signal(t: UnitTrade, rule: ExitRule, entry_fees: float) -> bool:
    if rule.take is None and rule.stop is None:
        return False
    day = max(t.marks)
    open_pnl = t.marks[day] + t.entry_cents / 100.0 - entry_fees  # exit fees ~ entry fees
    if rule.take is not None and open_pnl >= rule.take * t.max_loss:
        return True
    return rule.stop is not None and open_pnl <= -rule.stop * t.max_loss


def _assignment(s: Structure, cs: list[Contract], day: date, market: Market) -> str | None:
    """SPEC §4's early exercise of a short American leg, judged at `day`'s close."""
    for g, c in zip(s.legs, cs, strict=True):
        if g.qty >= 0 or not c.american or day >= c.expiry:
            continue
        q = s.panel.quote(g.slot, day)
        spot = market.close[c.underlying].get(day)
        if q is None or not q.two_sided or spot is None:
            continue
        value = intrinsic(c, spot)
        if value <= 0:
            continue
        if c.right == "P" and q.ask - value <= 0.01:
            return "assigned (put)"
        if c.right == "C" and value + _dividend_tomorrow(market, c.name, day) > q.ask:
            return "assigned (call, dividend)"
    return None


def _dividend_tomorrow(market: Market, name: str, day: date) -> float:
    nxt = _next_sessions(market, day, 1)
    if nxt is None:
        return 0.0
    return sum(a for d, a in market.dividends.get(name, []) if day < d <= nxt)


def _close(
    s: Structure,
    cs: list[Contract],
    t: UnitTrade,
    day: date,
    market: Market,
    costs: Costs,
    reason: str,
) -> None:
    """Every leg out on `day`: at its quote if two-sided, else the next day that has one, else
    intrinsic at expiry (with a stock trade for an American leg)."""
    cents = 0
    last_day = day
    for g, c in zip(s.legs, cs, strict=True):
        value, fee, when = _leg_exit(s, g, c, day, market, costs, reason)
        cents += round(g.qty * value * MULT * 100) - round(fee * 100)
        last_day = max(last_day, when)
    t.exit = last_day
    t.exit_cents = cents
    t.exit_reason = reason


def _leg_exit(
    s: Structure, g: Leg, c: Contract, day: date, market: Market, costs: Costs, reason: str
) -> tuple[float, float, date]:
    """(value per share, fees, day) for closing one leg."""
    idx = market.session_index()
    i = idx[day]
    assigned_leg = reason.startswith("assigned") and g.qty < 0 and c.american
    while not assigned_leg and i < len(market.sessions) and market.sessions[i] < c.expiry:
        q = s.panel.quote(g.slot, market.sessions[i])
        if q is not None and q.two_sided:
            return leg_price(q, g.qty < 0, costs.k), abs(g.qty) * costs.fee(c), market.sessions[i]
        i += 1
    when = day if assigned_leg else c.expiry
    spot = market.close[c.underlying].get(when, math.nan)
    value = intrinsic(c, spot)
    fee = abs(g.qty) * costs.fee(c) if assigned_leg else 0.0
    if c.american and value > 0:
        # exercise or assignment: one stock trade, against us whichever side we're on
        value = value - STOCK_COST * spot if g.qty > 0 else value + STOCK_COST * spot
    return value, fee, when


UnitFn = Callable[[Structure, date, ExitRule, Market, Costs], UnitTrade]
