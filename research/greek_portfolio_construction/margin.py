"""SPEC §8's capital rules (GP-03): Reg T and CBOE minimum strategy requirements, Schwab's
common house maintenance on stock. Illustrative until the PO supplies the account's details.

A requirement is the cash or margin equity one unit ties up, net of premium received. `None`
means the scenario doesn't permit the position (an undefined-risk short in scenario A).

Beside it, an assignment's cash two ways (PO, Phase 2 SPEC GP-23 §1): gross, the strike × 100 of
every short put, and net of protection, what settling the assignments needs once the long puts
are exercised. Fit rests on the net figure; the gross one is an operational constraint.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from typing import final

from research.greek_portfolio_construction import risk
from research.greek_portfolio_construction.bsm import Right
from research.greek_portfolio_construction.risk import MULTIPLIER, Market
from research.greek_portfolio_construction.settings import Margin
from research.greek_portfolio_construction.structures import Family, Leg, Position

DEFINED = {
    Family.PMCC,
    Family.PMCC_WEEKLY,
    Family.LONG_CALL,
    Family.CALENDAR,
    Family.DIAGONAL,
    Family.DEBIT,
    Family.CREDIT,
    Family.CREDIT_NARROW,
    Family.CONDOR,
    Family.CONDOR_NARROW,
    Family.STRADDLE,
    Family.HEDGE,
}


@final
@dataclass(frozen=True, slots=True)
class Requirement:
    a: float | None  # cash-secured, no borrowing
    b: float | None  # Reg T margin, no debit
    c: float  # Reg T with borrowing
    loan_c: float  # the debit scenario C borrows
    assignment_cash: float  # gross: cash to take delivery on every short put at once; 0 if XSP
    net_settlement: float  # after exercising the protective long puts (GP-23 §1, measure 4)


def _q(leg: Leg) -> tuple[Right, float, date]:
    assert leg.option is not None
    q = leg.option.quote
    return q.right, q.strike, q.expiry


def naked(leg: Leg, spot: float, option_px: float, m: Margin, index: bool) -> float:
    """CBOE's uncovered requirement for one short contract, premium included."""
    right, k, _ = _q(leg)
    pct = m.naked_index if index else m.naked_equity
    otm = max(k - spot, 0.0) if right is Right.CALL else max(spot - k, 0.0)
    base = pct * spot - otm
    floor = m.naked_minimum * (spot if right is Right.CALL else k)
    return (option_px + max(base, floor)) * MULTIPLIER


def width(pos: Position, right: Right) -> float:
    ks = [
        leg.option.quote.strike
        for leg in pos.options
        if leg.option and leg.option.quote.right is right
    ]
    return (max(ks) - min(ks)) * MULTIPLIER if len(ks) == 2 else 0.0


def _long_months(leg: Leg, day: date) -> float:
    return (_q(leg)[2] - day).days / 30.4375


def _short_puts_cash(pos: Position) -> float:
    return sum(
        _q(leg)[1] * MULTIPLIER for leg in pos.options if leg.qty < 0 and _q(leg)[0] is Right.PUT
    )


def _short_put_cover(pos: Position) -> tuple[float, float]:
    """(the strike cash of short puts no same-expiry long put covers, the strike gaps × 100 where
    the covering long sits below its short). Each short takes the highest long put left at its
    expiry."""
    longs: defaultdict[date, list[float]] = defaultdict(list)
    shorts: list[tuple[float, date]] = []
    for leg in pos.options:
        right, k, expiry = _q(leg)
        if right is not Right.PUT:
            continue
        if leg.qty > 0:
            longs[expiry].append(k)
        else:
            shorts.append((k, expiry))
    naked_cash, gaps = 0.0, 0.0
    for k, expiry in sorted(shorts, reverse=True):
        pool = longs[expiry]
        if not pool:
            naked_cash += k * MULTIPLIER
            continue
        cover = max(pool)
        pool.remove(cover)
        gaps += max(k - cover, 0.0) * MULTIPLIER
    return naked_cash, gaps


def net_settlement(pos: Position, cost: float, index: bool) -> float:
    """GP-23 §1's measure 4: the cash settling every short put's assignment needs once its
    protection is exercised. A short put covered by a same-expiry long put at the same or a higher
    strike needs none; covered lower (an ordinary credit spread or condor), the position's maximum
    contractual loss; uncovered, its strike × 100. XSP settles in cash: nothing beyond its
    payoff."""
    if index:
        return 0.0
    naked_cash, gaps = _short_put_cover(pos)
    if naked_cash > 0 or gaps == 0:
        return naked_cash + gaps
    loss = risk.max_loss(pos, cost)
    return gaps if loss is None else loss  # None only with a naked call beside the spreads


def defined_risk(pos: Position, cost: float) -> float:
    """A defined-risk position's requirement: the debit (plus any inverted-diagonal strike gap),
    or a credit spread's or condor's widest width less the credit."""
    if pos.family in (Family.CREDIT, Family.CREDIT_NARROW):
        return width(pos, Right.PUT) - (-cost)
    if pos.family in (Family.CONDOR, Family.CONDOR_NARROW):
        return max(width(pos, Right.PUT), width(pos, Right.CALL)) - (-cost)
    if pos.family in (Family.CALENDAR, Family.DIAGONAL, Family.PMCC, Family.PMCC_WEEKLY):
        longs = [_q(leg)[1] for leg in pos.options if leg.qty > 0]
        shorts = [_q(leg)[1] for leg in pos.options if leg.qty < 0]
        gap = max(max(longs) - min(shorts), 0.0) * MULTIPLIER
        return cost + gap
    return cost


def requirement(pos: Position, mkt: Market, cost: float, m: Margin, index: bool) -> Requirement:
    strikes = _short_puts_cash(pos)
    assign = 0.0 if index else strikes  # XSP is cash-settled: no shares to pay for
    settle = net_settlement(pos, cost, index)
    if pos.family in DEFINED:
        req = defined_risk(pos, cost)
        loan = 0.0
        if pos.family is Family.LONG_CALL and _long_months(pos.legs[0], mkt.day) > m.leaps_months:
            loan = (1 - m.leaps_requirement) * cost
        return Requirement(req, req, req - loan, loan, assign, settle)
    if pos.family in (Family.CSP, Family.WHEEL, Family.WHEEL_WEEKLY):
        leg = pos.legs[0]
        px = -cost / MULTIPLIER  # the credit per share, after commissions
        return Requirement(
            strikes + cost,
            naked(leg, mkt.spot, px, m, index) - px * MULTIPLIER,
            naked(leg, mkt.spot, px, m, index) - px * MULTIPLIER,
            0.0,
            assign,
            settle,
        )
    if pos.family is Family.COVERED_CALL:
        stock = mkt.spot * MULTIPLIER
        loan = (1 - m.stock_initial) * stock
        return Requirement(cost, cost, cost - loan, loan, 0.0, 0.0)
    return _strangle(pos, mkt, cost, m, index, (assign, settle))


def _strangle(
    pos: Position, mkt: Market, cost: float, m: Margin, index: bool, cash: tuple[float, float]
) -> Requirement:
    """CBOE: the greater side's uncovered requirement plus the other side's premium, less the
    credit already received."""
    sides: list[tuple[float, float]] = []
    for leg in pos.options:
        assert leg.option is not None
        px = leg.option.quote.bid or 0.0
        sides.append((naked(leg, mkt.spot, px, m, index), px * MULTIPLIER))
    big = max(range(len(sides)), key=lambda i: sides[i][0])
    total = sides[big][0] + sum(p for i, (_, p) in enumerate(sides) if i != big)
    req = total + cost  # cost is negative: the credit offsets the requirement
    return Requirement(None, req, req, 0.0, *cash)


# --- scenario C: collateral deterioration (SPEC §8) ---------------------------------------------


@final
@dataclass(frozen=True, slots=True)
class Collateral:
    market_move: float
    units: int
    equity: float
    maintenance: float
    call: float  # the margin call: maintenance less equity, when positive
    sleeve_exhausted: bool  # losses exceed the $3,000 sleeve: the core portfolio carries them


def maintenance_after(
    pos: Position,
    mkt: Market,
    spot: float,
    vol: float,
    at: date,
    m: Margin,
    index: bool,
    floor: float,
) -> float:
    """One unit's maintenance after the shock: naked shorts at the new price, stock at the house
    rate, long LEAPS at 75%, defined risk at its width or zero (paid in full)."""
    if pos.family in (Family.CSP, Family.WHEEL, Family.WHEEL_WEEKLY, Family.STRANGLE):
        rows: list[tuple[Right, float, float, float, float]] = []
        for leg in pos.options:
            right, k, expiry = _q(leg)
            assert leg.option is not None
            assert leg.option.iv is not None
            t = max((expiry - at).days, 0) / 365
            rows.append((right, spot, k, t, max(leg.option.iv + vol / 100, floor)))
        px = risk.option_prices(mkt, rows)  # American, or BSM for XSP (GP-23 §5)
        return max(
            (naked(leg, spot, x, m, index) for leg, x in zip(pos.options, px, strict=True)),
            default=0.0,
        )
    if pos.family is Family.COVERED_CALL:
        return m.stock_maintenance * spot * MULTIPLIER
    if pos.family in (Family.CREDIT, Family.CREDIT_NARROW):
        return width(pos, Right.PUT)
    if pos.family in (Family.CONDOR, Family.CONDOR_NARROW):
        return max(width(pos, Right.PUT), width(pos, Right.CALL))
    if pos.family is Family.LONG_CALL:
        return m.leaps_requirement * max(risk.value(pos, mkt, spot, vol, at, floor), 0.0)
    return 0.0


def collateral(
    pos: Position,
    mkt: Market,
    cost: float,
    units: int,
    move: float,
    beta: float,
    vol: float,
    core: float,
    m: Margin,
    index: bool,
    floor: float,
    sleeve: float,
) -> Collateral:
    """The combined account a day after the market falls `move`: the core portfolio falls with it
    (beta 1, illustrative) and the structure's underlying falls `beta × move`."""
    at = mkt.day.fromordinal(mkt.day.toordinal() + 1)
    spot = mkt.spot * max(1 + beta * move, 0.05)
    pnl = units * (risk.value(pos, mkt, spot, vol, at, floor) - cost)
    core_after = core * (1 + move)
    equity = core_after + sleeve + pnl
    maint = m.stock_maintenance * core_after + units * maintenance_after(
        pos, mkt, spot, vol, at, m, index, floor
    )
    call = max(maint - equity, 0.0)
    return Collateral(move, units, equity, maint, call, sleeve + pnl < 0)
