"""Black-Scholes-Merton with a continuous dividend yield (SPEC §6.1).

European pricing on mostly American contracts: early exercise is ignored, and the study labels
where that matters. Per share: delta, gamma (per $1), theta (per calendar day), vega (per vol
point). `t` is in years, calendar days ÷ 365.
"""

import math
from dataclasses import dataclass
from enum import StrEnum
from typing import final

SQRT2PI = math.sqrt(2 * math.pi)


def cdf(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def pdf(x: float) -> float:
    return math.exp(-0.5 * x * x) / SQRT2PI


class Right(StrEnum):
    CALL = "C"
    PUT = "P"


@final
@dataclass(frozen=True, slots=True)
class Greeks:
    delta: float
    gamma: float
    theta: float
    vega: float


def _d1d2(s: float, k: float, t: float, r: float, q: float, v: float) -> tuple[float, float]:
    sd = v * math.sqrt(t)
    d1 = (math.log(s / k) + (r - q + 0.5 * v * v) * t) / sd
    return d1, d1 - sd


def intrinsic(right: Right, s: float, k: float) -> float:
    return max(s - k, 0.0) if right is Right.CALL else max(k - s, 0.0)


def price(right: Right, s: float, k: float, t: float, r: float, q: float, v: float) -> float:
    if t <= 0 or v <= 0:
        return intrinsic(right, s, k)
    d1, d2 = _d1d2(s, k, t, r, q, v)
    fs, fk = s * math.exp(-q * t), k * math.exp(-r * t)
    if right is Right.CALL:
        return fs * cdf(d1) - fk * cdf(d2)
    return fk * cdf(-d2) - fs * cdf(-d1)


def greeks(right: Right, s: float, k: float, t: float, r: float, q: float, v: float) -> Greeks:
    if t <= 0 or v <= 0:
        itm = s > k if right is Right.CALL else s < k
        sign = 1.0 if right is Right.CALL else -1.0
        return Greeks(sign if itm else 0.0, 0.0, 0.0, 0.0)
    d1, d2 = _d1d2(s, k, t, r, q, v)
    eq, er = math.exp(-q * t), math.exp(-r * t)
    density = pdf(d1)
    gamma = eq * density / (s * v * math.sqrt(t))
    vega = s * eq * density * math.sqrt(t) / 100
    decay = -s * eq * density * v / (2 * math.sqrt(t))
    if right is Right.CALL:
        delta = eq * cdf(d1)
        theta = decay - r * k * er * cdf(d2) + q * s * eq * cdf(d1)
    else:
        delta = -eq * cdf(-d1)
        theta = decay + r * k * er * cdf(-d2) - q * s * eq * cdf(-d1)
    return Greeks(delta, gamma, theta / 365, vega)


def implied_vol(
    right: Right, mid: float, s: float, k: float, t: float, r: float, q: float
) -> float | None:
    """The vol in [0.1%, 500%] that prices `mid`, by bisection; None when no vol does."""
    lo, hi = 1e-3, 5.0
    if t <= 0 or mid <= 0:
        return None
    if not price(right, s, k, t, r, q, lo) <= mid <= price(right, s, k, t, r, q, hi):
        return None
    for _ in range(200):
        mid_v = 0.5 * (lo + hi)
        if price(right, s, k, t, r, q, mid_v) < mid:
            lo = mid_v
        else:
            hi = mid_v
        if hi - lo < 1e-9:
            break
    return 0.5 * (lo + hi)
