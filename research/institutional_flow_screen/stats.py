"""Uncertainty (SPEC §5.3): Newey-West OLS and means, Benjamini-Hochberg and Holm.

Newey-West (Bartlett weights 1 - l/(L+1)) with the small-sample factor n/(n-k); two-sided
p-values from Student's t with n - k degrees of freedom. Rows are taken in time order; dropped
rows close up (a gap is treated as adjacent, which only lengthens the effective lag).
"""

# scipy.stats.t has no type stubs here (as pandas, DEC-83).
# pyright: reportUnknownMemberType=false, reportUnknownArgumentType=false
# pyright: reportAttributeAccessIssue=false

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import final

import numpy as np
from numpy.typing import NDArray
from scipy import stats as sps

Array = NDArray[np.float64]


@final
@dataclass(frozen=True, slots=True)
class Estimate:
    value: float
    se: float
    t: float
    p: float
    n: int

    @property
    def interval(self) -> tuple[float, float]:
        """The 95% interval (normal half-width 1.96·se; n is large wherever it's reported)."""
        return (self.value - 1.96 * self.se, self.value + 1.96 * self.se)


NAN_ESTIMATE = Estimate(math.nan, math.nan, math.nan, math.nan, 0)


def newey_west(x: Array, resid: Array, lag: int) -> Array:
    """The HAC "meat": Σ_l w_l (Γ_l + Γ_l'), Γ_l = Σ_t (x_t u_t)(x_{t−l} u_{t−l})'."""
    scores = x * resid[:, None]
    meat = scores.T @ scores
    for ell in range(1, min(lag, len(resid) - 1) + 1):
        w = 1 - ell / (lag + 1)
        gamma = scores[ell:].T @ scores[:-ell]
        meat += w * (gamma + gamma.T)
    return meat


def ols(y: Array, x: Array, lag: int) -> tuple[Array, Array, int]:
    """OLS coefficients, Newey-West standard errors and the degrees of freedom."""
    n, k = x.shape
    bread = np.linalg.pinv(x.T @ x)
    coef = bread @ x.T @ y
    resid = y - x @ coef
    var = bread @ newey_west(x, resid, lag) @ bread * (n / max(n - k, 1))
    return coef, np.sqrt(np.clip(np.diag(var), 0, None)), n - k


def coefficient(y: Array, x: Array, i: int, lag: int) -> Estimate:
    n, k = x.shape
    if n <= k + 1:
        return NAN_ESTIMATE
    coef, se, df = ols(y, x, lag)
    return _estimate(float(coef[i]), float(se[i]), df, n)


def mean(values: Array, lag: int) -> Estimate:
    """The mean, its Newey-West standard error and two-sided p-value against zero."""
    n = len(values)
    if n == 0:
        return NAN_ESTIMATE
    if n < 3:
        return Estimate(float(np.mean(values)), math.nan, math.nan, math.nan, n)
    return coefficient(values, np.ones((n, 1)), 0, lag)


def _estimate(value: float, se: float, df: int, n: int) -> Estimate:
    if not se > 0 or df < 1:
        return Estimate(value, se, math.nan, math.nan, n)
    t = value / se
    return Estimate(value, se, t, float(2 * sps.t.sf(abs(t), df)), n)


def benjamini_hochberg(p: Sequence[float]) -> list[float]:
    """BH q-values, in the input's order; NaN p-values stay NaN and don't count."""
    idx = [i for i, v in enumerate(p) if not math.isnan(v)]
    m = len(idx)
    order = sorted(idx, key=lambda i: p[i])
    q = [math.nan] * len(p)
    running = 1.0
    for rank in range(m, 0, -1):
        i = order[rank - 1]
        running = min(running, p[i] * m / rank)
        q[i] = running
    return q


def holm(p: Sequence[float]) -> list[float]:
    """Holm-adjusted p-values, in the input's order; NaN stays NaN and doesn't count."""
    idx = sorted((i for i, v in enumerate(p) if not math.isnan(v)), key=lambda i: p[i])
    m = len(idx)
    out = [math.nan] * len(p)
    running = 0.0
    for rank, i in enumerate(idx):
        running = max(running, min(1.0, (m - rank) * p[i]))
        out[i] = running
    return out
