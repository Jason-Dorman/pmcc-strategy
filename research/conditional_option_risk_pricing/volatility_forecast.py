"""SPEC §4 Step A: the EWMA volatility forecast.

`r_t = ln(S_t / S_{t−1})`; `v_t = λ·v_{t−1} + (1 − λ)·r_t²` with λ = 0.94, never tuned. The first
value is the mean of the first `init` squared returns (zero-mean, as the recursion assumes),
stamped on the session of the last of them. `sigma_H = sqrt(H·v_t)` for an expiry `H` sessions away.

Arrays are aligned with the closes: index `t` is session `t`; `r[0]` and every `v` before the
initialization are NaN. `v_t` uses `r_t`, which is known at session `t`'s close.
"""

import numpy as np
from numpy.typing import NDArray

type Floats = NDArray[np.float64]


def log_returns(closes: Floats) -> Floats:
    """`r_t` aligned with `closes`; `r[0]` is NaN."""
    if closes.ndim != 1 or len(closes) < 2:
        raise ValueError("closes must be a 1-D series of at least two values")
    if not np.all(np.isfinite(closes)) or np.any(closes <= 0):
        raise ValueError("closes must be finite and positive")
    returns = np.full(len(closes), np.nan)
    returns[1:] = np.log(closes[1:] / closes[:-1])
    return returns


def ewma_variance(returns: Floats, lam: float, init: int) -> Floats:
    """`v_t` aligned with `returns` (whose index 0 is NaN). NaN until `init` returns exist."""
    variance = np.full(len(returns), np.nan)
    if len(returns) <= init:
        return variance
    variance[init] = float(np.mean(returns[1 : init + 1] ** 2))
    for t in range(init + 1, len(returns)):
        variance[t] = lam * variance[t - 1] + (1 - lam) * returns[t] ** 2
    return variance


def horizon_sigma(variance: float, sessions: int) -> float:
    """`sigma_H = sqrt(H·v_t)`: the forecast standard deviation of the H-session log return."""
    if sessions < 1:
        raise ValueError(f"a horizon needs at least one session, got {sessions}")
    return float(np.sqrt(sessions * variance))
