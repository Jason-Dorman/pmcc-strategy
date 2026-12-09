"""American option values for the stress model (Phase 2 SPEC GP-23 §5).

A Cox-Ross-Rubinstein binomial tree with early exercise at every node, vectorised over many
contracts at once. Dividends enter as a continuous yield `q`, the convention `bsm.py` uses: an
explicitly documented approximation. A discrete dividend's early-exercise premium is smeared over
the year, so a deep-ITM call just before a large ex-date is valued a little low, but never below
intrinsic: every node takes the larger of continuation and exercise, which is what removes the
European model's below-intrinsic values on high-yield names (DATA_QUALITY §2).

Prices per share. `t` in years. `call` is a boolean array.
"""

import numpy as np
from numpy.typing import ArrayLike, NDArray

STEPS = 200


def price(
    call: ArrayLike,
    s: ArrayLike,
    k: ArrayLike,
    t: ArrayLike,
    r: ArrayLike,
    q: ArrayLike,
    v: ArrayLike,
    steps: int = STEPS,
) -> NDArray[np.float64]:
    """Each contract's American value; intrinsic where `t` or `v` is not positive."""
    c, s_, k_, t_, r_, q_, v_ = np.broadcast_arrays(
        np.asarray(call, dtype=bool),
        *(np.asarray(x, dtype=float) for x in (s, k, t, r, q, v)),
    )
    shape = c.shape
    c, s_, k_, t_, r_, q_, v_ = (x.ravel() for x in (c, s_, k_, t_, r_, q_, v_))
    sign = np.where(c, 1.0, -1.0)
    out = np.maximum(sign * (s_ - k_), 0.0)
    live = (t_ > 0) & (v_ > 0)
    if live.any():
        out[live] = _tree(
            sign[live], s_[live], k_[live], t_[live], r_[live], q_[live], v_[live], steps
        )
    return out.reshape(shape)


def _tree(
    sign: NDArray[np.float64],
    s: NDArray[np.float64],
    k: NDArray[np.float64],
    t: NDArray[np.float64],
    r: NDArray[np.float64],
    q: NDArray[np.float64],
    v: NDArray[np.float64],
    steps: int,
) -> NDArray[np.float64]:
    dt = t / steps
    u = np.exp(v * np.sqrt(dt))
    d = 1.0 / u
    growth = np.exp((r - q) * dt)
    p = np.clip((growth - d) / (u - d), 0.0, 1.0)
    disc = np.exp(-r * dt)
    j = np.arange(steps + 1)
    # Prices at the last step: s · u^j · d^(steps − j), one row per contract.
    spot = s[:, None] * u[:, None] ** j[None, :] * d[:, None] ** (steps - j)[None, :]
    value = np.maximum(sign[:, None] * (spot - k[:, None]), 0.0)
    for n in range(steps - 1, -1, -1):
        spot = spot[:, 1 : n + 2] * d[:, None]
        cont = disc[:, None] * (
            p[:, None] * value[:, 1 : n + 2] + (1 - p[:, None]) * value[:, : n + 1]
        )
        value = np.maximum(cont, np.maximum(sign[:, None] * (spot - k[:, None]), 0.0))
    return value[:, 0]
