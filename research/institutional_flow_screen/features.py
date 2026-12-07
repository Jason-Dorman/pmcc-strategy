"""IFA-01's features, signals and outcomes (SPEC §3, §4), each from closes up to session t only.

Every array is aligned to the panel's sessions; NaN marks a value that can't be computed (a
warm-up, a missing bar), and a signal there is NaN too, so the observation is dropped rather than
read as inactive.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import final

import numpy as np
from numpy.typing import NDArray

from research.institutional_flow_screen.data import Array, Mask, Panel

Ints = NDArray[np.int64]

EQUITY_WEIGHT = 0.6
VOL_TARGET = 0.10
EXPOSURE_CAP = 1.5
VOL_WINDOW = 20
MOMENTUM_WINDOW = 20
THRESHOLD_QUANTILE = 0.80
WINDOW_SESSIONS = 5  # A-window: the last five sessions of a month (ME−4 … ME)
T2_FROM = date(2017, 9, 5)
T1_FROM = date(2024, 5, 28)
DEV = (date(2007, 1, 1), date(2017, 12, 31))
PERIODS: tuple[tuple[str, date, date], ...] = (
    ("development", date(2007, 1, 1), date(2017, 12, 31)),
    ("evaluation 2018-22", date(2018, 1, 1), date(2022, 12, 31)),
    ("evaluation 2023-24", date(2023, 1, 1), date(2024, 12, 31)),
    ("evaluation 2025-26", date(2025, 1, 1), date(2026, 12, 4)),
)
HORIZONS = (1, 3, 5)
TARGETS = ("SPY", "QQQ", "IWM")


# ── calendar ─────────────────────────────────────────────────────────────────────────────────


def month_end_mask(days: Sequence[date]) -> Mask:
    """True on the last session of each calendar month (the panel's last day is not one: its
    month may not be over)."""
    out = np.zeros(len(days), dtype=np.bool_)
    for i in range(len(days) - 1):
        out[i] = (days[i].year, days[i].month) != (days[i + 1].year, days[i + 1].month)
    return out


def previous_month_end(days: Sequence[date]) -> Ints:
    """m(t): the index of the last session of the month before t's month; −1 when unknown."""
    ends = month_end_mask(days)
    out = np.full(len(days), -1, dtype=np.int64)
    last = -1
    for i in range(len(days)):
        if i > 0 and ends[i - 1]:
            last = i - 1
        out[i] = last
    return out


def settlement_lag(day: date) -> int:
    """Business days to settle a trade made on `day` (SPEC §4, IFA-C)."""
    if day >= T1_FROM:
        return 1
    return 2 if day >= T2_FROM else 3


def deadline_mask(days: Sequence[date]) -> Mask:
    """True on each month's deadline D = ME − k sessions, k the cycle in force on D."""
    out = np.zeros(len(days), dtype=np.bool_)
    for j in (int(i) for i in np.flatnonzero(month_end_mask(days))):
        k = settlement_lag(days[j])
        if j - k >= 0 and settlement_lag(days[j - k]) != k:
            k = settlement_lag(days[j - k])
        if j - k >= 0:
            out[j - k] = True
    return out


def month_end_offset(days: Sequence[date], low: int = -5, high: int = 3) -> NDArray[np.float64]:
    """Each session's offset from the nearest month-end within [low, high]; NaN otherwise."""
    out = np.full(len(days), math.nan)
    for j in np.flatnonzero(month_end_mask(days)):
        for k in range(low, high + 1):
            if 0 <= j + k < len(days):
                out[j + k] = k
    return out


def last_sessions_of_month(days: Sequence[date], count: int = WINDOW_SESSIONS) -> Mask:
    """True on ME−(count−1) … ME."""
    off = month_end_offset(days, -(count - 1), 0)
    return ~np.isnan(off)


def in_range(days: Sequence[date], first: date, last: date) -> Mask:
    return np.array([first <= d <= last for d in days], dtype=np.bool_)


# ── features (SPEC §3) ───────────────────────────────────────────────────────────────────────


def lagged_ratio(close: Array, lag: int) -> Array:
    out = np.full(len(close), math.nan)
    out[lag:] = close[lag:] / close[:-lag] - 1
    return out


def realized_vol(close: Array, window: int = VOL_WINDOW) -> Array:
    """√252 · sample stdev of the last `window` log returns ending at t."""
    logs = np.full(len(close), math.nan)
    logs[1:] = np.log(close[1:] / close[:-1])
    out = np.full(len(close), math.nan)
    for t in range(window, len(close)):
        chunk = logs[t - window + 1 : t + 1]
        out[t] = math.sqrt(252) * float(np.std(chunk, ddof=1))
    return out


def allocation_deviation(days: Sequence[date], equity: Array, bond: Array) -> Array:
    """IFA-A's d_t: the 60/40 portfolio's equity weight minus 0.6 since the last month-end."""
    anchor = previous_month_end(days)
    out = np.full(len(days), math.nan)
    ok = anchor >= 0
    idx = np.flatnonzero(ok)
    ge = equity[idx] / equity[anchor[idx]]
    gb = bond[idx] / bond[anchor[idx]]
    w = EQUITY_WEIGHT * ge / (EQUITY_WEIGHT * ge + (1 - EQUITY_WEIGHT) * gb)
    out[idx] = w - EQUITY_WEIGHT
    return out


def exposure(sigma: Array) -> Array:
    """IFA-B's E_t = min(target / sigma_t, cap)."""
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.minimum(VOL_TARGET / sigma, EXPOSURE_CAP)


def exposure_change(sigma: Array) -> Array:
    e = exposure(sigma)
    out = np.full(len(e), math.nan)
    out[1:] = e[1:] - e[:-1]
    return out


# ── signals (SPEC §4) ────────────────────────────────────────────────────────────────────────


def threshold(feature: Array, dev: Mask) -> float:
    """τ: the 80th percentile of |feature| over development signal dates (feature only)."""
    values = np.abs(feature[dev & ~np.isnan(feature)])
    return float(np.quantile(values, THRESHOLD_QUANTILE))


def thresholded(direction: Array, magnitude: Array, tau: float) -> Array:
    """`sign(direction)` where |magnitude| ≥ τ, else 0; NaN where the feature is."""
    out = np.where(np.abs(magnitude) >= tau, np.sign(direction), 0.0)
    return np.where(np.isnan(magnitude), math.nan, out)


def aligned_vote(votes: Sequence[Array]) -> Array:
    """IFA-D: the common sign when at least two votes are active and none disagrees, else 0."""
    stack = np.vstack(votes)
    active: Array = (stack != 0).sum(axis=0).astype(np.float64)
    total: Array = stack.sum(axis=0)
    agree: Mask = np.abs(total) == active
    out = np.where((active >= 2) & agree, np.sign(total), 0.0)
    return np.where(np.any(np.isnan(stack), axis=0), math.nan, out)


@final
@dataclass(frozen=True, slots=True)
class Features:
    days: tuple[date, ...]
    rev: Array
    mom: Array
    sigma: Array
    vix: Array
    d: dict[str, Array]  # IFA-A's deviation, by bond sleeve (AGG, IEF, TLT)
    de: Array  # IFA-B's ΔE
    deadline: Mask
    taus: dict[str, float]
    signals: dict[str, Array]  # primary: A, B, C, D; secondary and benchmarks
    continuous: dict[str, Array]  # A-continuous, B-continuous (standardized by dev stdev)


def build(panel: Panel) -> Features:
    days = panel.days
    spy = panel.close("SPY")
    sigma = realized_vol(spy)
    dev = in_range(days, *DEV)
    d = {b: allocation_deviation(days, spy, panel.close(b)) for b in ("AGG", "IEF", "TLT")}
    de = exposure_change(sigma)
    deadline = deadline_mask(days)
    taus = {f"A-{b}": threshold(d[b], dev) for b in d} | {"B": threshold(de, dev)}
    s = {
        "A": thresholded(-d["AGG"], d["AGG"], taus["A-AGG"]),
        "B": thresholded(de, de, taus["B"]),
        "C": _next_is(deadline, -1.0),
    }
    s["D"] = aligned_vote([s["A"], s["B"], s["C"]])
    s["A-window"] = np.where(last_sessions_of_month(days), s["A"], 0.0)
    s["A-window"] = np.where(np.isnan(s["A"]), math.nan, s["A-window"])
    s["C-relief"] = np.where(deadline, 1.0, 0.0)
    s["A-IEF"] = thresholded(-d["IEF"], d["IEF"], taus["A-IEF"])
    s["A-TLT"] = thresholded(-d["TLT"], d["TLT"], taus["A-TLT"])
    rev, mom = lagged_ratio(spy, 1), lagged_ratio(spy, MOMENTUM_WINDOW)
    s["momentum"] = np.sign(mom)
    s["reversal"] = -np.sign(rev)
    s["long"] = np.where(np.isnan(spy), math.nan, 1.0)
    cont = {"A-continuous": _standardized(-d["AGG"], dev), "B-continuous": _standardized(de, dev)}
    return Features(days, rev, mom, sigma, panel.close("VIX"), d, de, deadline, taus, s, cont)


def _next_is(mask: Mask, value: float) -> Array:
    """`value` on sessions whose next session is marked, else 0 (the last session: NaN)."""
    out = np.zeros(len(mask))
    out[:-1] = np.where(mask[1:], value, 0.0)
    out[-1] = math.nan
    return out


def _standardized(x: Array, dev: Mask) -> Array:
    sd = float(np.nanstd(x[dev], ddof=1))
    return x / sd


# ── outcomes (SPEC §3, §6) ───────────────────────────────────────────────────────────────────


def forward_return(open_: Array, close: Array, h: int, unknown_ex: Mask) -> Array:
    """R_{t,h} = C_{t+h} / O_{t+1} − 1; NaN past the data, on a missing bar, or when an ex-date
    with no amount falls in (t+1, t+h] (SPEC §2.1)."""
    n = len(close)
    out = np.full(n, math.nan)
    for t in range(n - h):
        if np.any(unknown_ex[t + 2 : t + h + 1]):
            continue
        out[t] = close[t + h] / open_[t + 1] - 1
    return out


def period_index(days: Sequence[date], h: int) -> Ints:
    """Each signal date's period (0 to 3), when its entry and exit sessions both fall in it; −1
    otherwise (SPEC §6)."""
    out = np.full(len(days), -1, dtype=np.int64)
    for t in range(len(days) - h):
        entry, exit_ = days[t + 1], days[t + h]
        for k, (_, first, last) in enumerate(PERIODS):
            if first <= entry and exit_ <= last:
                out[t] = k
    return out


def affected_by_unknown(panel: Panel, days: Sequence[date]) -> dict[str, int]:
    """Sessions whose features cross an ex-date with no amount (SPEC §2.1): SPY's 20-session
    window, and the month-to-date span of IFA-A's SPY and AGG legs."""
    anchor = previous_month_end(days)
    out: dict[str, int] = {}
    for name in ("SPY", "AGG"):
        ex = np.flatnonzero(panel.series[name].unknown_ex)
        vol = {t for e in ex for t in range(e, min(e + VOL_WINDOW, len(days)))}
        mtd = {t for t in range(len(days)) for e in ex if anchor[t] >= 0 and anchor[t] < e <= t}
        out[f"{name}_ex_dates"] = len(ex)
        out[f"{name}_vol_window_sessions"] = len(vol) if name == "SPY" else 0
        out[f"{name}_month_to_date_sessions"] = len(mtd)
    return out
