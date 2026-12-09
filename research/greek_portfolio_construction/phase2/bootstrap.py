"""GP-24's milestone simulation: a stationary block bootstrap of a reinvesting run's daily
returns.

- Blocks have a geometric length with mean 21 sessions, so about a month of dependence
  (volatility clustering, an assignment's aftermath) survives the resampling.
- The returns resampled are the whole-contract, cost-inclusive, capital-constrained run's, so
  contract granularity, commissions, spreads and the allocation's limits are in them, at the
  historical equity levels. Granularity at much larger equity isn't modelled: a caveat.
- 10,000 paths of up to 20 years, fixed seed. Reported per milestone: the time to reach it
  (10th, 50th, 90th percentile among the paths that do), the probability of not reaching it
  within the horizon, and the probability of a 25% and a 50% fall from a running peak *before*
  reaching it (a path that never reaches it counts its whole horizon). Over the full horizon:
  the probability of ruin, of falling to 75% and to 50% of the start at any point, and of a 25%
  and a 50% fall from a running peak.
- The starting capital is each path's first observation, so the running peak starts there, and
  ruin absorbs (GP-26): a return at or below −100% ends the path at zero, which no later return
  can compound back.

What it is not (GP-26, the PO's review of 2026-12-09):

- It is a historical return-resampling diagnostic, not a compounding simulator. It multiplies
  the historical run's daily returns; it does not recompute affordability, contract quantities,
  collateral or risk budgets at each simulated capital level. A $50,000 path is the $3,000 or
  $7,000 run's returns scaled up, so its milestone probabilities are not evidence that the
  strategy is operationally scalable to that size. A state-aware simulator is deferred.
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


DRAWDOWNS = (0.25, 0.5)


def paths_of(r: NDArray[np.float64], start: float, idx: NDArray[np.int64]) -> NDArray[np.float64]:
    """Equity paths with ruin absorbing: a return at or below −100% sets the factor to zero."""
    return start * np.cumprod(np.maximum(1 + r[idx], 0.0), axis=1)


def drawdowns(eq: NDArray[np.float64], start: float) -> NDArray[np.float64]:
    """The worst fall from a running peak so far, the start being the first peak."""
    peak = np.maximum.accumulate(np.maximum(eq, start), axis=1)
    return np.maximum.accumulate(1 - eq / peak, axis=1)


def first_hits(eq: NDArray[np.float64], level: float) -> NDArray[np.int64]:
    """Each path's first session at or above `level`; −1 where it never is."""
    crossed = eq >= level
    return np.where(crossed.any(axis=1), crossed.argmax(axis=1), -1)


def _tally(
    eq: NDArray[np.float64], start: float, milestones: Sequence[float], counts: dict[str, int]
) -> NDArray[np.float64]:
    """Add one chunk's counts; return its first-hit years per milestone (NaN: never)."""
    dd = drawdowns(eq, start)
    rows: NDArray[np.int64] = np.arange(eq.shape[0], dtype=np.int64)
    counts["p_ruin"] += int((eq[:, -1] <= 0).sum())
    counts["below_75pct_start"] += int((eq.min(axis=1) <= 0.75 * start).sum())
    counts["below_50pct_start"] += int((eq.min(axis=1) <= 0.5 * start).sum())
    for x in DRAWDOWNS:
        counts[f"dd{int(x * 100)}_from_peak"] += int((dd[:, -1] >= x).sum())
    hits = np.full((eq.shape[0], len(milestones)), np.nan)
    for j, m in enumerate(milestones):
        h = first_hits(eq, m)
        hits[h >= 0, j] = h[h >= 0] / TRADING_DAYS
        upto = dd[rows, np.where(h >= 0, h, eq.shape[1] - 1)]
        for x in DRAWDOWNS:
            counts[f"m{int(m)}_dd{int(x * 100)}_before"] += int((upto >= x).sum())
    return hits


def simulate(
    daily: Sequence[float], start: float, milestones: Sequence[float] = MILESTONES
) -> dict[str, float | None]:
    r = np.asarray(daily, dtype=float)
    horizon = YEARS * TRADING_DAYS
    rng = np.random.default_rng(SEED)
    counts = {"p_ruin": 0, "below_75pct_start": 0, "below_50pct_start": 0}
    counts |= {f"dd{int(x * 100)}_from_peak": 0 for x in DRAWDOWNS}
    counts |= {f"m{int(m)}_dd{int(x * 100)}_before": 0 for m in milestones for x in DRAWDOWNS}
    first: list[NDArray[np.float64]] = []
    for lo in range(0, PATHS, CHUNK):
        p = min(CHUNK, PATHS - lo)
        eq = paths_of(r, start, indices(r.size, p, horizon, rng))
        first.append(_tally(eq, start, milestones, counts))
    years = np.vstack(first)
    out: dict[str, float | None] = {k: v / PATHS for k, v in counts.items()}
    for j, m in enumerate(milestones):
        col = years[:, j]
        reached = col[~np.isnan(col)]
        key = f"m{int(m)}"
        out[f"{key}_p_not_reached"] = 0.0 if start >= m else float(np.isnan(col).mean())
        for q in (10, 50, 90):
            out[f"{key}_years_p{q}"] = float(np.percentile(reached, q)) if reached.size else None
    return out
