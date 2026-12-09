"""GP-24's milestone simulation: a stationary block bootstrap of a reinvesting run's daily
returns.

- Blocks have a geometric length with mean 21 sessions, so about a month of dependence
  (volatility clustering, an assignment's aftermath) survives the resampling.
- The returns resampled are the whole-contract, cost-inclusive, capital-constrained run's, so
  contract granularity, commissions, spreads and the allocation's limits are in them, at the
  historical equity levels. Granularity at much larger equity isn't modelled: a caveat.
- 10,000 paths of up to 20 years, fixed seed. Reported per milestone: the time to reach it
  (10th, 50th, 90th percentile among the paths that do) and the probability of not reaching it
  within the horizon; and the probability of capital impairment: falling to 75% and to 50% of
  the start at any point, and a 25% and a 50% fall from a running peak.
- It resamples one historical period. It is not a forecast; a strategy with under 36 months of
  history, or none that spans a stress episode, gets no simulation (GP-24).
"""

from collections.abc import Sequence

import numpy as np
from numpy.typing import NDArray

SEED = 20261208
PATHS = 10_000
YEARS = 20
MEAN_BLOCK = 21
CHUNK = 1_000
TRADING_DAYS = 252
MILESTONES = (10_000.0, 25_000.0, 50_000.0, 100_000.0)  # GP-24
MIN_MONTHS = 36


def indices(n: int, paths: int, horizon: int, rng: np.random.Generator) -> NDArray[np.int64]:
    """Stationary-bootstrap positions into a series of length `n`, shape (paths, horizon)."""
    out = np.empty((paths, horizon), dtype=np.int64)
    out[:, 0] = rng.integers(0, n, paths)
    restart = rng.random((paths, horizon)) < 1 / MEAN_BLOCK
    fresh = rng.integers(0, n, (paths, horizon))
    for t in range(1, horizon):
        out[:, t] = np.where(restart[:, t], fresh[:, t], (out[:, t - 1] + 1) % n)
    return out


def simulate(
    daily: Sequence[float], start: float, milestones: Sequence[float] = MILESTONES
) -> dict[str, float | None]:
    r = np.asarray(daily, dtype=float)
    horizon = YEARS * TRADING_DAYS
    rng = np.random.default_rng(SEED)
    first: list[NDArray[np.float64]] = []
    floors = {
        "below_75pct_start": 0,
        "below_50pct_start": 0,
        "dd25_from_peak": 0,
        "dd50_from_peak": 0,
    }
    for lo in range(0, PATHS, CHUNK):
        p = min(CHUNK, PATHS - lo)
        eq = start * np.cumprod(1 + r[indices(r.size, p, horizon, rng)], axis=1)
        hits = np.full((p, len(milestones)), np.nan)
        for j, m in enumerate(milestones):
            crossed = eq >= m
            any_ = crossed.any(axis=1)
            hits[any_, j] = crossed[any_].argmax(axis=1) / TRADING_DAYS
        first.append(hits)
        peak = np.maximum.accumulate(eq, axis=1)
        dd = 1 - eq / peak
        floors["below_75pct_start"] += int((eq.min(axis=1) <= 0.75 * start).sum())
        floors["below_50pct_start"] += int((eq.min(axis=1) <= 0.5 * start).sum())
        floors["dd25_from_peak"] += int((dd.max(axis=1) >= 0.25).sum())
        floors["dd50_from_peak"] += int((dd.max(axis=1) >= 0.5).sum())
    years = np.vstack(first)
    out: dict[str, float | None] = {k: v / PATHS for k, v in floors.items()}
    for j, m in enumerate(milestones):
        col = years[:, j]
        reached = col[~np.isnan(col)]
        key = f"m{int(m)}"
        out[f"{key}_p_not_reached"] = float(np.isnan(col).mean())
        for q in (10, 50, 90):
            out[f"{key}_years_p{q}"] = float(np.percentile(reached, q)) if reached.size else None
        if start >= m:
            out[f"{key}_p_not_reached"] = 0.0
    return out
