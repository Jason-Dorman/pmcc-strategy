"""SPEC §6.2's representative structures, one unit each, from a snapshot chain (GP-04).

A builder returns a `Position`, or a `Missing` that says which leg the snapshot couldn't supply
(kept in the record as "no executable quote", never dropped).
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from typing import final

from research.greek_portfolio_construction.bsm import Right
from research.greek_portfolio_construction.chain import Chain, Priced, nearest_delta, nearest_strike
from research.greek_portfolio_construction.settings import Targets


class Family(StrEnum):
    CSP = "cash-secured put"
    COVERED_CALL = "covered call"
    WHEEL = "30-day wheel"
    WHEEL_WEEKLY = "weekly wheel"
    PMCC = "30-day PMCC"
    PMCC_WEEKLY = "weekly PMCC"
    LONG_CALL = "long ITM call"
    CALENDAR = "calendar spread"
    DIAGONAL = "diagonal spread"
    DEBIT = "debit spread"
    CREDIT = "credit spread"
    CREDIT_NARROW = "credit spread (narrow)"
    CONDOR = "iron condor"
    CONDOR_NARROW = "iron condor (narrow)"
    STRANGLE = "short strangle"
    STRADDLE = "long straddle"
    HEDGE = "portfolio hedge (put spread)"


STOCK_SHARES = 100


@final
@dataclass(frozen=True, slots=True)
class Leg:
    """`qty` contracts (+ long, − short) of `option`, or `qty` shares when `option` is None."""

    qty: int
    option: Priced | None = None

    @property
    def is_stock(self) -> bool:
        return self.option is None

    def describe(self) -> str:
        if self.option is None:
            return f"{self.qty:+d} sh"
        q = self.option.quote
        return f"{self.qty:+d} {q.right.value} {q.expiry} {q.strike:g}"


@final
@dataclass(frozen=True, slots=True)
class Position:
    sid: str
    family: Family
    name: str
    legs: tuple[Leg, ...]
    note: str = ""

    @property
    def options(self) -> list[Leg]:
        return [leg for leg in self.legs if leg.option is not None]

    @property
    def contracts(self) -> int:
        return sum(abs(leg.qty) for leg in self.options)

    @property
    def first_short_expiry(self) -> date | None:
        shorts = [leg.option.quote.expiry for leg in self.options if leg.qty < 0 and leg.option]
        return min(shorts, default=None)

    @property
    def last_expiry(self) -> date:
        return max(leg.option.quote.expiry for leg in self.options if leg.option)


@final
@dataclass(frozen=True, slots=True)
class Missing:
    sid: str
    family: Family
    name: str
    reason: str


Built = Position | Missing


def _side(chain: Chain, tenor: str, right: Right) -> list[Priced]:
    expiry = chain.tenor(tenor)
    return [] if expiry is None else chain.at(expiry, right)


def _leap_tenor(chain: Chain) -> str:
    return "LEAP" if chain.tenor("LEAP") is not None else "T180"


def _otm_short(chain: Chain, tenor: str, right: Right, delta: float) -> Priced | None:
    return nearest_delta(_side(chain, tenor, right), delta, otm_spot=chain.spot)


def _next_out(rows: list[Priced], short: Priced, *, grid_only: bool) -> Priced | None:
    """The nearest quoted strike beyond `short`, away from the money. `grid_only` skips the
    wings, so the standard width is the next z-level, not the nearest listed strike."""
    k, right = short.quote.strike, short.quote.right
    beyond = [
        p
        for p in rows
        if p.quote.two_sided
        and p.greeks is not None
        and (p.quote.strike < k if right is Right.PUT else p.quote.strike > k)
    ]
    if grid_only:
        beyond = [p for p in beyond if p.quote.in_grid]
    if not beyond:
        return None
    return min(beyond, key=lambda p: abs(p.quote.strike - k))


def _missing(sid: str, family: Family, chain: Chain, what: str) -> Missing:
    return Missing(sid, family, chain.name, f"no quoted {what} on the snapshot day")


def csp(chain: Chain, tgt: Targets) -> Built:
    put = _otm_short(chain, "T30", Right.PUT, tgt.short_delta)
    if put is None:
        return _missing("S01", Family.CSP, chain, "T30 put near the target delta")
    return Position("S01", Family.CSP, chain.name, (Leg(-1, put),))


def covered_call(chain: Chain, tgt: Targets) -> Built:
    call = _otm_short(chain, "T30", Right.CALL, tgt.short_delta)
    if call is None:
        return _missing("S02", Family.COVERED_CALL, chain, "T30 call near the target delta")
    return Position("S02", Family.COVERED_CALL, chain.name, (Leg(STOCK_SHARES), Leg(-1, call)))


def wheel(chain: Chain, tgt: Targets) -> Built:
    put = _otm_short(chain, "T30", Right.PUT, tgt.short_delta)
    call = _otm_short(chain, "T30", Right.CALL, tgt.short_delta)
    if put is None or call is None:
        return _missing("S03", Family.WHEEL, chain, "T30 put or call near the target delta")
    note = f"call phase: 100 sh at {put.quote.strike:g}, short {call.quote.strike:g} call"
    return Position("S03", Family.WHEEL, chain.name, (Leg(-1, put),), note)


def wheel_weekly(chain: Chain, tgt: Targets) -> Built:
    """The original weekly wheel's opening leg (W-P3), its call phase (W-C3) in the note: Phase 2
    SPEC §2, P1-5."""
    put = _otm_short(chain, "T7", Right.PUT, tgt.short_delta)
    call = _otm_short(chain, "T7", Right.CALL, tgt.short_delta)
    if put is None or call is None:
        return _missing("S03w", Family.WHEEL_WEEKLY, chain, "T7 put or call near the target delta")
    note = f"call phase: 100 sh at {put.quote.strike:g}, short {call.quote.strike:g} T7 call"
    return Position("S03w", Family.WHEEL_WEEKLY, chain.name, (Leg(-1, put),), note)


def _leap_call(chain: Chain, tgt: Targets) -> Priced | None:
    return nearest_delta(_side(chain, _leap_tenor(chain), Right.CALL), tgt.leap_delta)


def pmcc(chain: Chain, tgt: Targets) -> Built:
    long = _leap_call(chain, tgt)
    short = _otm_short(chain, "T30", Right.CALL, tgt.short_delta)
    if long is None or short is None or short.quote.strike <= long.quote.strike:
        return _missing("S04", Family.PMCC, chain, "LEAP Δ≈0.80 call or T30 Δ≈0.30 call")
    note = "" if chain.tenor("LEAP") else "no LEAP listed: long leg at T180"
    return Position("S04", Family.PMCC, chain.name, (Leg(1, long), Leg(-1, short)), note)


def pmcc_weekly(chain: Chain, tgt: Targets) -> Built:
    """The original weekly PMCC (E-L2, E-L3, E-S3): a T180 Δ≈0.80 call under a T7 Δ≈0.30 call
    (Phase 2 SPEC §2, P1-5)."""
    long = nearest_delta(_side(chain, "T180", Right.CALL), tgt.leap_delta)
    short = _otm_short(chain, "T7", Right.CALL, tgt.short_delta)
    if long is None or short is None or short.quote.strike <= long.quote.strike:
        return _missing("S04w", Family.PMCC_WEEKLY, chain, "T180 Δ≈0.80 call or T7 Δ≈0.30 call")
    return Position("S04w", Family.PMCC_WEEKLY, chain.name, (Leg(1, long), Leg(-1, short)))


def long_call(chain: Chain, tgt: Targets) -> Built:
    long = _leap_call(chain, tgt)
    if long is None:
        return _missing("S05", Family.LONG_CALL, chain, "LEAP Δ≈0.80 call")
    note = "" if chain.tenor("LEAP") else "no LEAP listed: T180"
    return Position("S05", Family.LONG_CALL, chain.name, (Leg(1, long),), note)


def _common_atm(chain: Chain, near: str, far: str, right: Right) -> tuple[Priced, Priced] | None:
    a, b = _side(chain, near, right), _side(chain, far, right)
    by_k = {p.quote.strike: p for p in b if p.quote.two_sided and p.greeks is not None}
    pool = [p for p in a if p.quote.strike in by_k and p.quote.two_sided and p.greeks]
    best = nearest_strike(pool, chain.spot)
    return None if best is None else (best, by_k[best.quote.strike])


def calendar(chain: Chain, tgt: Targets) -> Built:
    pair = _common_atm(chain, "T30", "T90", Right.CALL)
    if pair is None:
        return _missing("S06", Family.CALENDAR, chain, "common T30/T90 call strike")
    return Position("S06", Family.CALENDAR, chain.name, (Leg(-1, pair[0]), Leg(1, pair[1])))


def diagonal(chain: Chain, tgt: Targets) -> Built:
    long = nearest_delta(_side(chain, "T90", Right.CALL), tgt.diagonal_long_delta)
    short = _otm_short(chain, "T30", Right.CALL, tgt.short_delta)
    if long is None or short is None or short.quote.strike <= long.quote.strike:
        return _missing("S07", Family.DIAGONAL, chain, "T90 Δ≈0.70 or T30 Δ≈0.30 call")
    return Position("S07", Family.DIAGONAL, chain.name, (Leg(1, long), Leg(-1, short)))


def debit_spread(chain: Chain, tgt: Targets) -> Built:
    calls = _side(chain, "T30", Right.CALL)
    long = nearest_delta(calls, tgt.debit_long_delta)
    short = _otm_short(chain, "T30", Right.CALL, tgt.short_delta)
    if long is None or short is None or short.quote.strike <= long.quote.strike:
        return _missing("S08", Family.DEBIT, chain, "T30 Δ≈0.50/0.30 calls")
    return Position("S08", Family.DEBIT, chain.name, (Leg(1, long), Leg(-1, short)))


def _put_spread(
    chain: Chain, short_delta: float, long_delta: float | None
) -> tuple[Priced, Priced] | None:
    puts = _side(chain, "T30", Right.PUT)
    short = _otm_short(chain, "T30", Right.PUT, short_delta)
    if short is None:
        return None
    if long_delta is None:
        long = _next_out(puts, short, grid_only=False)
    else:
        further = [p for p in puts if p.quote.strike < short.quote.strike]
        long = nearest_delta(further, long_delta)
    return None if long is None else (short, long)


def credit_spread(chain: Chain, tgt: Targets) -> Built:
    pair = _put_spread(chain, tgt.short_delta, tgt.wing_delta)
    if pair is None:
        return _missing("S09", Family.CREDIT, chain, "T30 Δ≈0.30/0.16 puts")
    return Position("S09", Family.CREDIT, chain.name, (Leg(-1, pair[0]), Leg(1, pair[1])))


def credit_narrow(chain: Chain, tgt: Targets) -> Built:
    pair = _put_spread(chain, tgt.short_delta, None)
    if pair is None:
        return _missing("S10", Family.CREDIT_NARROW, chain, "T30 put and its next lower strike")
    return Position("S10", Family.CREDIT_NARROW, chain.name, (Leg(-1, pair[0]), Leg(1, pair[1])))


def _winged_short(rows: list[Priced], spot: float, delta: float) -> Priced | None:
    """The OTM short nearest `delta` among strikes with a z-level strike beyond them, so S11 and
    S12 share their shorts and S11 always has a wing (SPEC §6.2)."""
    pool = [p for p in rows if _next_out(rows, p, grid_only=True) is not None]
    return nearest_delta(pool, delta, otm_spot=spot)


def _condor(chain: Chain, tgt: Targets, sid: str, family: Family, narrow: bool) -> Built:
    puts, calls = _side(chain, "T30", Right.PUT), _side(chain, "T30", Right.CALL)
    sp = _winged_short(puts, chain.spot, tgt.condor_delta)
    sc = _winged_short(calls, chain.spot, tgt.condor_delta)
    if sp is None or sc is None:
        return _missing(sid, family, chain, "T30 Δ≈0.20 put or call with a strike beyond it")
    if narrow:  # the first listed strike beyond each short, from the adjacent wings (P1-7)
        expiry = sp.quote.expiry
        lp = _next_out(chain.at(expiry, Right.PUT, adjacent=True), sp, grid_only=False)
        lc = _next_out(chain.at(expiry, Right.CALL, adjacent=True), sc, grid_only=False)
    else:
        lp = _next_out(puts, sp, grid_only=True)
        lc = _next_out(calls, sc, grid_only=True)
    if lp is None or lc is None:
        return _missing(sid, family, chain, "T30 wing beyond a short strike")
    legs = (Leg(-1, sp), Leg(1, lp), Leg(-1, sc), Leg(1, lc))
    return Position(sid, family, chain.name, legs)


def condor(chain: Chain, tgt: Targets) -> Built:
    return _condor(chain, tgt, "S11", Family.CONDOR, narrow=False)


def condor_narrow(chain: Chain, tgt: Targets) -> Built:
    return _condor(chain, tgt, "S12", Family.CONDOR_NARROW, narrow=True)


def strangle(chain: Chain, tgt: Targets) -> Built:
    sp = _otm_short(chain, "T30", Right.PUT, tgt.condor_delta)
    sc = _otm_short(chain, "T30", Right.CALL, tgt.condor_delta)
    if sp is None or sc is None:
        return _missing("S13", Family.STRANGLE, chain, "T30 Δ≈0.20 put or call")
    return Position("S13", Family.STRANGLE, chain.name, (Leg(-1, sp), Leg(-1, sc)))


def straddle(chain: Chain, tgt: Targets) -> Built:
    calls = {p.quote.strike: p for p in _side(chain, "T30", Right.CALL)}
    puts = [p for p in _side(chain, "T30", Right.PUT) if p.quote.strike in calls]
    put = nearest_strike([p for p in puts if calls[p.quote.strike].quote.two_sided], chain.spot)
    if put is None:
        return _missing("S14", Family.STRADDLE, chain, "common T30 ATM strike")
    return Position(
        "S14", Family.STRADDLE, chain.name, (Leg(1, calls[put.quote.strike]), Leg(1, put))
    )


def hedge(chain: Chain, tgt: Targets) -> Built | None:
    if chain.name not in tgt.hedge_names:
        return None
    puts = _side(chain, "T90", Right.PUT)
    long = nearest_delta(puts, tgt.hedge_long_delta, otm_spot=chain.spot)
    if long is None:
        return _missing("S15", Family.HEDGE, chain, "T90 Δ≈0.30 put")
    further = [p for p in puts if p.quote.strike < long.quote.strike]
    short = nearest_delta(further, tgt.hedge_short_delta)
    if short is None:
        return _missing("S15", Family.HEDGE, chain, "T90 Δ≈0.16 put")
    return Position("S15", Family.HEDGE, chain.name, (Leg(1, long), Leg(-1, short)))


BUILDERS: tuple[Callable[[Chain, Targets], Built | None], ...] = (
    csp,
    covered_call,
    wheel,
    wheel_weekly,
    pmcc,
    pmcc_weekly,
    long_call,
    calendar,
    diagonal,
    debit_spread,
    credit_spread,
    credit_narrow,
    condor,
    condor_narrow,
    strangle,
    straddle,
    hedge,
)


def build_all(chain: Chain, tgt: Targets) -> list[Built]:
    return [b for f in BUILDERS if (b := f(chain, tgt)) is not None]
