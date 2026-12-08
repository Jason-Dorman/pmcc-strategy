"""A position's money and risk (SPEC §6.1, §7): entry, Greeks, model revaluation, theoretical
maximum loss and profit, and the stress grid.

Conventions: a position's value is Σ qty × 100 × option price + shares × S (what it would be
worth to its holder). Entry is the cash paid at the mid (a credit is negative) plus commissions
(PO, GP-07); the natural entry, buying at the ask and selling at the bid, is reported beside it.
P&L in a scenario is its value there less the entry. One unit throughout.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from typing import final

from research.greek_portfolio_construction import bsm
from research.greek_portfolio_construction.structures import Leg, Position

MULTIPLIER = 100


@final
@dataclass(frozen=True, slots=True)
class Market:
    day: date
    spot: float
    r: float
    q: float


@final
@dataclass(frozen=True, slots=True)
class Exposure:
    delta: float  # shares
    gamma: float  # shares per $1
    theta: float  # $ per calendar day
    vega: float  # $ per vol point


def _opt(leg: Leg) -> tuple[bsm.Right, float, date, float]:
    assert leg.option is not None
    assert leg.option.iv is not None
    q = leg.option.quote
    return q.right, q.strike, q.expiry, leg.option.iv


def entry(pos: Position, mkt: Market, per_contract: float) -> tuple[float, float]:
    """(cash paid at each leg's mid, commissions): SPEC §6.1's fill (PO, GP-07). A credit is a
    negative cash."""
    return mid_value(pos, mkt), pos.contracts * per_contract


def entry_natural(pos: Position, mkt: Market) -> float:
    """The cash paid buying at the ask and selling at the bid, for comparison."""
    cash = 0.0
    for leg in pos.legs:
        if leg.option is None:
            cash += leg.qty * mkt.spot
            continue
        q = leg.option.quote
        px = q.ask if leg.qty > 0 else q.bid
        assert px is not None
        cash += leg.qty * px * MULTIPLIER
    return cash


def mid_value(pos: Position, mkt: Market) -> float:
    total = 0.0
    for leg in pos.legs:
        if leg.option is None:
            total += leg.qty * mkt.spot
        else:
            mid = leg.option.quote.mid
            assert mid is not None
            total += leg.qty * mid * MULTIPLIER
    return total


def natural_spread(pos: Position) -> float:
    """Σ (ask − bid) × 100 over the option legs: one natural round trip's friction."""
    return sum(
        abs(leg.qty) * (leg.option.quote.spread or 0.0) * MULTIPLIER
        for leg in pos.options
        if leg.option
    )


def value(
    pos: Position, mkt: Market, spot: float, vol_shift: float, at: date, floor: float
) -> float:
    """The model value at `spot`, with every IV shifted by `vol_shift` points, on day `at`."""
    total = 0.0
    for leg in pos.legs:
        if leg.option is None:
            total += leg.qty * spot
            continue
        right, k, expiry, iv = _opt(leg)
        t = max((expiry - at).days, 0) / 365
        v = max(iv + vol_shift / 100, floor)
        total += leg.qty * bsm.price(right, spot, k, t, mkt.r, mkt.q, v) * MULTIPLIER
    return total


def exposure(
    pos: Position, mkt: Market, spot: float, vol_shift: float, at: date, floor: float
) -> Exposure:
    d = g = th = ve = 0.0
    for leg in pos.legs:
        if leg.option is None:
            d += leg.qty
            continue
        right, k, expiry, iv = _opt(leg)
        t = max((expiry - at).days, 0) / 365
        gr = bsm.greeks(right, spot, k, t, mkt.r, mkt.q, max(iv + vol_shift / 100, floor))
        n = leg.qty * MULTIPLIER
        d, g, th, ve = d + n * gr.delta, g + n * gr.gamma, th + n * gr.theta, ve + n * gr.vega
    return Exposure(d, g, th, ve)


# --- the payoff bound at the first short expiry -------------------------------------------------


def horizon(pos: Position, mkt: Market) -> date:
    """The first short expiry; for long premium only, 30 days or the last expiry if sooner."""
    first = pos.first_short_expiry
    if first is not None:
        return first
    return min(pos.last_expiry, mkt.day + timedelta(days=30))


def _bound(pos: Position, s: float) -> float:
    """The value at `s` with every option at intrinsic: exact at a single expiry, and a floor
    for longer-dated longs (worth at least intrinsic, rates aside) at the short expiry."""
    total = 0.0
    for leg in pos.legs:
        if leg.option is None:
            total += leg.qty * s
        else:
            q = leg.option.quote
            total += leg.qty * bsm.intrinsic(q.right, s, q.strike) * MULTIPLIER
    return total


def _slope_at_infinity(pos: Position) -> float:
    slope = 0.0
    for leg in pos.legs:
        if leg.option is None:
            slope += leg.qty
        elif leg.option.quote.right is bsm.Right.CALL:
            slope += leg.qty * MULTIPLIER
    return slope


def _kinks(pos: Position) -> list[float]:
    return [0.0, *sorted({leg.option.quote.strike for leg in pos.options if leg.option})]


def max_loss(pos: Position, cost: float) -> float | None:
    """The worst loss at the first short expiry with options at intrinsic; None if unbounded.
    `cost` is the entry cash plus commissions."""
    if _slope_at_infinity(pos) < 0:
        return None
    worst = min(_bound(pos, s) for s in _kinks(pos))
    return max(cost - worst, 0.0)


def single_expiry(pos: Position) -> bool:
    return len({leg.option.quote.expiry for leg in pos.options if leg.option}) == 1


def max_profit(pos: Position, mkt: Market, cost: float, floor: float) -> tuple[float | None, str]:
    """(the best profit, its basis): exact at a single expiry (None if unbounded); for longer-dated
    longs, the model's best over a price grid at the first short expiry."""
    if single_expiry(pos):
        if _slope_at_infinity(pos) > 0:
            return None, "unbounded"
        return max(_bound(pos, s) for s in _kinks(pos)) - cost, "payoff"
    at = horizon(pos, mkt)
    grid = [mkt.spot * (0.5 + i / 100) for i in range(101)]
    best = max(value(pos, mkt, s, 0.0, at, floor) for s in grid)
    return best - cost, "model"


# --- stress -------------------------------------------------------------------------------------


@final
@dataclass(frozen=True, slots=True)
class Stress:
    label: str
    move: float
    vol: float
    next_day: float
    at_horizon: float


def stress(
    pos: Position, mkt: Market, cost: float, shocks: list[tuple[str, float, float]], floor: float
) -> list[Stress]:
    """Each (label, move, vol points) shock's P&L a day after the snapshot and at the horizon."""
    day1, end = mkt.day + timedelta(days=1), horizon(pos, mkt)
    out: list[Stress] = []
    for lab, move, vol in shocks:
        s = mkt.spot * (1 + move)
        out.append(
            Stress(
                lab,
                move,
                vol,
                value(pos, mkt, s, vol, day1, floor) - cost,
                value(pos, mkt, s, vol, end, floor) - cost,
            )
        )
    return out


def shock_list(
    base: tuple[tuple[float, float], ...], worst5: float | None
) -> list[tuple[str, float, float]]:
    """SPEC §7's shocks, plus the name's own worst 5-session move with the nearest shock's vol."""
    out = [(f"{m:+.0%}", m, v) for m, v in base]
    if worst5 is not None:
        vol = min(base, key=lambda mv: abs(mv[0] - worst5))[1]
        out.append(("worst5", worst5, vol))
    return out
