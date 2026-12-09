"""A position's money and risk (SPEC §6.1, §7): entry, Greeks, model revaluation, theoretical
maximum loss and profit, and the stress grid.

Conventions: a position's value is Σ qty × 100 × option price + shares × S (what it would be
worth to its holder). Entry is the cash paid at the mid (a credit is negative) plus commissions
(PO, GP-07); the natural entry, buying at the ask and selling at the bid, is reported beside it.
P&L in a scenario is its value there less the entry. One unit throughout.

Revaluation (stress, the model's best profit, scenario C's collateral and the scenario grid) prices
American legs with `american.py`'s tree, so a deep-ITM call on a high-yield name is never worth
less than its intrinsic value; XSP's legs, cash-settled and European, stay on BSM (Phase 2 SPEC
GP-23 §5). Greeks stay on BSM.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import final

import numpy as np

from research.greek_portfolio_construction import american, bsm
from research.greek_portfolio_construction.structures import Leg, Position

MULTIPLIER = 100


@final
@dataclass(frozen=True, slots=True)
class Market:
    day: date
    spot: float
    r: float
    q: float
    european: bool = False  # XSP: cash-settled European; every other name's legs are American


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


def front_expiry(pos: Position) -> date:
    """The position's shortest option expiry: the front of its term structure."""
    return min(leg.option.quote.expiry for leg in pos.options if leg.option)


@final
@dataclass(frozen=True, slots=True)
class Point:
    """Where to value a position: a spot, a vol shift in points and a day; with `back_shift`, only
    the front expiry's legs take `vol_shift` and the later ones `back_shift` (P1-6)."""

    spot: float
    vol_shift: float
    at: date
    back_shift: float | None = None


def option_prices(
    mkt: Market, rows: Sequence[tuple[bsm.Right, float, float, float, float]]
) -> list[float]:
    """Per-share model prices of (right, spot, strike, years, vol) rows: American by the tree, or
    European by BSM when `mkt.european` (GP-23 §5)."""
    if not rows:
        return []
    if mkt.european:
        return [bsm.price(right, s, k, t, mkt.r, mkt.q, v) for right, s, k, t, v in rows]
    call = np.array([right is bsm.Right.CALL for right, *_ in rows])
    s, k, t, v = (
        np.array(col, dtype=float) for col in zip(*(row[1:] for row in rows), strict=True)
    )
    return [float(x) for x in american.price(call, s, k, t, mkt.r, mkt.q, v)]


def values(pos: Position, mkt: Market, points: Sequence[Point], floor: float) -> list[float]:
    """The model value at each point, every IV shifted and floored at `floor`; one pricing call
    for every point and leg."""
    front = front_expiry(pos) if pos.options else None
    shares = sum(leg.qty for leg in pos.legs if leg.option is None)
    rows: list[tuple[bsm.Right, float, float, float, float]] = []
    for pt in points:
        for leg in pos.options:
            right, k, expiry, iv = _opt(leg)
            t = max((expiry - pt.at).days, 0) / 365
            shift = pt.vol_shift if pt.back_shift is None or expiry == front else pt.back_shift
            rows.append((right, pt.spot, k, t, max(iv + shift / 100, floor)))
    px = option_prices(mkt, rows)
    qty = [leg.qty for leg in pos.options]
    n = len(qty)
    return [
        shares * pt.spot
        + sum(q * x for q, x in zip(qty, px[i * n : (i + 1) * n], strict=True)) * MULTIPLIER
        for i, pt in enumerate(points)
    ]


def value(
    pos: Position,
    mkt: Market,
    spot: float,
    vol_shift: float,
    at: date,
    floor: float,
    back_shift: float | None = None,
) -> float:
    """The model value at `spot` on day `at`, with every IV shifted by `vol_shift` points; with
    `back_shift`, only the front expiry's legs take `vol_shift` and the later ones `back_shift`
    (Phase 2 SPEC §2, P1-6)."""
    return values(pos, mkt, [Point(spot, vol_shift, at, back_shift)], floor)[0]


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
    grid = [Point(mkt.spot * (0.5 + i / 100), 0.0, at) for i in range(101)]
    return max(values(pos, mkt, grid, floor)) - cost, "model"


# --- stress -------------------------------------------------------------------------------------


@final
@dataclass(frozen=True, slots=True)
class Shock:
    """A price move with a vol shift in points: parallel when `back` is None, else `vol` on the
    front expiry and `back` on the later ones (P1-6)."""

    label: str
    move: float
    vol: float
    back: float | None = None


@final
@dataclass(frozen=True, slots=True)
class Stress:
    shock: Shock
    next_day: float
    at_horizon: float

    @property
    def label(self) -> str:
        return self.shock.label


def stress(
    pos: Position, mkt: Market, cost: float, shocks: list[Shock], floor: float
) -> list[Stress]:
    """Each shock's P&L a day after the snapshot and at the horizon."""
    day1, end = mkt.day + timedelta(days=1), horizon(pos, mkt)
    pts = [
        Point(mkt.spot * (1 + sh.move), sh.vol, at, sh.back) for sh in shocks for at in (day1, end)
    ]
    v = values(pos, mkt, pts, floor)
    return [Stress(sh, v[2 * i] - cost, v[2 * i + 1] - cost) for i, sh in enumerate(shocks)]


def multi_expiry(pos: Position) -> bool:
    return len({leg.option.quote.expiry for leg in pos.options if leg.option}) > 1


def shock_list(
    base: tuple[tuple[float, float], ...],
    worst5: float | None,
    term: tuple[tuple[str, float, float, float], ...] = (),
    pos: Position | None = None,
) -> list[Shock]:
    """SPEC §7's shocks, plus the name's own worst 5-session move with the nearest shock's vol,
    plus P1-6's front and back shocks when `pos` has legs in more than one expiry."""
    out = [Shock(f"{m:+.0%}", m, v) for m, v in base]
    if worst5 is not None:
        vol = min(base, key=lambda mv: abs(mv[0] - worst5))[1]
        out.append(Shock("worst5", worst5, vol))
    if pos is not None and multi_expiry(pos):
        out += [Shock(lab, m, f, b) for lab, m, f, b in term]
    return out
