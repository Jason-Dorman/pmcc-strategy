"""What the snapshot asks for (SPEC §4.3 to §5): strike candidates, z-level strikes, tenor choice,
wing strikes, and the RIC spellings. Pure: no network."""

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from typing import final

from research.conditional_option_risk_pricing.data_acquisition import Caret, Spelling, option_ric
from research.conditional_option_risk_pricing.spread_pricing import Right as CorpRight
from research.greek_portfolio_construction.bsm import Right


@final
@dataclass(frozen=True, slots=True)
class Target:
    """One contract wanted: the first of `strikes` with a bar on the snapshot day is kept."""

    part: str
    name: str
    tenor: str
    label: str
    expiry: date
    right: Right
    strikes: tuple[float, ...]
    expired: bool = False


def grids(spot: float, coarse: bool) -> tuple[float, ...]:
    """The listing grids a strike near `spot` is most likely on, most likely first (§4.3)."""
    if spot < 25:
        fine = (0.5, 1.0, 2.5)
    elif spot < 100:
        fine = (1.0, 2.5, 5.0, 0.5)
    elif spot < 250:
        fine = (2.5, 5.0, 1.0, 10.0)
    else:
        fine = (5.0, 10.0, 2.5, 25.0)
    return tuple(sorted(fine, reverse=True)) if coarse else fine


def round_to(value: float, step: float) -> float:
    return round(round(value / step) * step, 4)


def candidates(target: float, spot: float, coarse: bool) -> tuple[float, ...]:
    """`target` rounded to each grid in order, duplicates dropped, non-positive dropped."""
    out = (round_to(target, g) for g in grids(spot, coarse))
    return tuple(dict.fromkeys(k for k in out if k > 0))


def z_strike(spot: float, z: float, sigma: float, days: int) -> float:
    """`S · exp(z · sigma · sqrt(t))`, t in years of calendar days (§4.3)."""
    return spot * math.exp(z * sigma * math.sqrt(days / 365))


def label(right: Right, z: float) -> str:
    return f"{right.value}{z:+.2f}"


def choose_tenors(
    listed: Iterable[date], day: date, tenors: dict[str, int], leap_min: int
) -> dict[str, date]:
    """Each tenor's expiry (§5): the listed expiry nearest its target days, a tie to the later;
    LEAP only from expiries at least `leap_min` days out."""
    dated = sorted((e - day).days for e in listed if e > day)
    out: dict[str, date] = {}
    for tenor, aim in tenors.items():
        pool = [d for d in dated if tenor != "LEAP" or d >= leap_min]
        if pool:
            best = min(pool, key=lambda d: (abs(d - aim), -d))
            out[tenor] = date.fromordinal(day.toordinal() + best)
    return out


def wing_strikes(
    strike: float, outward: int, spot: float, offsets: Sequence[float], lo: float, hi: float
) -> tuple[float, ...]:
    """Strikes `offsets` away from `strike`, outward (−1 below, +1 above), each between `lo` and
    `hi` of spot and a whole cent (§4.3)."""
    out: list[float] = []
    for off in offsets:
        if not lo * spot <= off <= hi * spot:
            continue
        k = round(strike + outward * off, 2)
        if k > 0 and abs(k * 100 - round(k * 100)) < 1e-6:
            out.append(k)
    return tuple(out)


def ric(root: str, expiry: date, right: Right, strike: float, expired: bool) -> str | None:
    """The contract's RIC: the live form, or the caret form once expired (LDG §3); None when the
    strike doesn't fit five digits of cents."""
    caret = Caret.UPPER if expired else Caret.NONE
    try:
        spelling = Spelling(root, False, False, caret)
        return option_ric(spelling, expiry, CorpRight(right.value), strike)
    except ValueError:
        return None
