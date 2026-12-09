"""Black-Scholes-Merton over arrays (SPEC §3.1's Greeks for a whole panel at once).

The same model and units as Phase 1's `bsm.py`: per share; delta, gamma per $1, theta per
calendar day, vega per vol point; `t` in years (calendar days ÷ 365); a continuous dividend
yield. The IV is solved by bisection on [0.1%, 500%]; a mid outside the model's range gets NaN,
and such a contract can't be selected that day (§3.1).
"""

import numpy as np
from numpy.typing import NDArray
from scipy.special import ndtr

F64 = NDArray[np.float64]
LO, HI = 1e-3, 5.0
ITERATIONS = 60


def _d1(s: F64, k: F64, t: F64, r: F64, q: F64, v: F64) -> F64:
    return (np.log(s / k) + (r - q + 0.5 * v * v) * t) / (v * np.sqrt(t))


def price(call: NDArray[np.bool_], s: F64, k: F64, t: F64, r: F64, q: F64, v: F64) -> F64:
    with np.errstate(divide="ignore", invalid="ignore"):
        d1 = _d1(s, k, t, r, q, v)
        d2 = d1 - v * np.sqrt(t)
        fs, fk = s * np.exp(-q * t), k * np.exp(-r * t)
        c = fs * ndtr(d1) - fk * ndtr(d2)
        p = fk * ndtr(-d2) - fs * ndtr(-d1)
    out: F64 = np.where(call, c, p)
    intrinsic = np.where(call, np.maximum(s - k, 0.0), np.maximum(k - s, 0.0))
    return np.where((t > 0) & (v > 0), out, intrinsic)


def implied_vol(call: NDArray[np.bool_], mid: F64, s: F64, k: F64, t: F64, r: F64, q: F64) -> F64:
    lo = np.full(mid.shape, LO)
    hi = np.full(mid.shape, HI)
    ok = (t > 0) & (mid > 0)
    p_lo, p_hi = price(call, s, k, t, r, q, lo), price(call, s, k, t, r, q, hi)
    ok &= (p_lo <= mid) & (mid <= p_hi)
    for _ in range(ITERATIONS):
        m = 0.5 * (lo + hi)
        below = price(call, s, k, t, r, q, m) < mid
        lo = np.where(below, m, lo)
        hi = np.where(below, hi, m)
    return np.where(ok, 0.5 * (lo + hi), np.nan)


def greeks(
    call: NDArray[np.bool_], s: F64, k: F64, t: F64, r: F64, q: F64, v: F64
) -> tuple[F64, F64, F64, F64]:
    """(delta, gamma, theta per day, vega per point); NaN where `v` is NaN or `t` ≤ 0."""
    with np.errstate(divide="ignore", invalid="ignore"):
        d1 = _d1(s, k, t, r, q, v)
        d2 = d1 - v * np.sqrt(t)
        eq, er = np.exp(-q * t), np.exp(-r * t)
        dens = np.exp(-0.5 * d1 * d1) / np.sqrt(2 * np.pi)
        gamma = eq * dens / (s * v * np.sqrt(t))
        vega = s * eq * dens * np.sqrt(t) / 100
        decay = -s * eq * dens * v / (2 * np.sqrt(t))
        delta: F64 = np.where(call, eq * ndtr(d1), -eq * ndtr(-d1))
        up: F64 = np.asarray(decay - r * k * er * ndtr(d2) + q * s * eq * ndtr(d1), dtype=float)
        down: F64 = np.asarray(decay + r * k * er * ndtr(-d2) - q * s * eq * ndtr(-d1), dtype=float)
        theta: F64 = np.where(call, up, down)
    return delta, gamma, theta / 365, vega
