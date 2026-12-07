"""OLS with one- or two-way cluster-robust standard errors (SPEC §8).

Two-way (Cameron, Gelbach and Miller 2011): V = V₁ + V₂ − V₁₂, V₁₂ clustered on the
intersection. Each one-way piece carries the usual small-sample factor G/(G−1)·(N−1)/(N−K). When
the combination isn't positive on the diagonal, the larger one-way variance is used. Intervals
use Student's t with (fewest clusters − 1) degrees of freedom.
"""

# scipy.stats.t has no type stubs here (as pandas, DEC-83).
# pyright: reportUnknownMemberType=false, reportUnknownArgumentType=false
# pyright: reportAttributeAccessIssue=false

from collections.abc import Sequence
from dataclasses import dataclass
from typing import final

import numpy as np
from numpy.typing import NDArray
from scipy import stats as sps

Array = NDArray[np.float64]


@final
@dataclass(frozen=True, slots=True)
class Fit:
    coef: Array
    se: Array
    df: int
    clusters: int  # the fewest clusters of any clustering
    n: int

    def interval(self, i: int, level: float = 0.95) -> tuple[float, float]:
        if self.df < 1 or not np.isfinite(self.se[i]):
            return (float("nan"), float("nan"))
        half = float(sps.t.ppf(0.5 + level / 2, self.df)) * float(self.se[i])
        return (float(self.coef[i]) - half, float(self.coef[i]) + half)

    def p_value(self, i: int) -> float:
        if self.df < 1 or not np.isfinite(self.se[i]) or self.se[i] == 0:
            return float("nan")
        return float(2 * sps.t.sf(abs(self.coef[i] / self.se[i]), self.df))


@final
@dataclass(frozen=True, slots=True)
class Mean:
    estimate: float
    low: float
    high: float
    p: float
    clusters: int
    n: int


def _codes(labels: NDArray[np.generic]) -> NDArray[np.int64]:
    _, codes = np.unique(labels, return_inverse=True)
    return codes.astype(np.int64)


def _one_way(x: Array, resid: Array, bread: Array, codes: NDArray[np.int64]) -> Array:
    n, k = x.shape
    groups = int(codes.max()) + 1
    scores = np.zeros((groups, k))
    np.add.at(scores, codes, x * resid[:, None])
    meat = scores.T @ scores
    scale = groups / max(groups - 1, 1) * (n - 1) / max(n - k, 1)
    return scale * bread @ meat @ bread


def fit(y: Array, x: Array, clusterings: Sequence[NDArray[np.generic]]) -> Fit:
    """OLS of `y` on `x` (include the constant yourself), clustered one or two ways."""
    n, _k = x.shape
    bread = np.linalg.pinv(x.T @ x)
    coef = bread @ x.T @ y
    resid = y - x @ coef
    codes = [_codes(c) for c in clusterings]
    pieces = [_one_way(x, resid, bread, c) for c in codes]
    var = pieces[0]
    if len(codes) == 2:
        both = _codes(np.array([f"{a}|{b}" for a, b in zip(codes[0], codes[1], strict=True)]))
        var = pieces[0] + pieces[1] - _one_way(x, resid, bread, both)
        if np.any(np.diag(var) <= 0):
            var = max(pieces[:2], key=lambda v: float(np.trace(v)))
    fewest = min(int(c.max()) + 1 for c in codes) if n else 0
    se = np.sqrt(np.clip(np.diag(var), 0, None))
    return Fit(coef, se, fewest - 1, fewest, n)


def mean_ci(values: Array, clusterings: Sequence[NDArray[np.generic]]) -> Mean:
    """The mean of `values` with its clustered 95% interval and two-sided p-value."""
    n = len(values)
    if n == 0:
        nan = float("nan")
        return Mean(nan, nan, nan, nan, 0, 0)
    out = fit(values, np.ones((n, 1)), clusterings)
    low, high = out.interval(0)
    return Mean(float(out.coef[0]), low, high, out.p_value(0), out.clusters, n)
