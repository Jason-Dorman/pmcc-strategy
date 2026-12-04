"""SPEC §4 Steps B to D: the empirical terminal-price distribution, CORP-1 and CORP-2.

- **Step B:** `z_{i,H} = ln(S_{i+H} / S_i) / sqrt(H·v_i)` for every past session `i` whose forward
  window closed on or before the decision session `t` (`i + H ≤ t`), within a rolling ten-year
  lookback. A history spanning less than five years gives no distribution.
- **Step C:** `Ŝ_{T,i} = S_t · exp(z_{i,H} · sigma_H)`.
- **Step D:** CORP-1 weights every eligible outcome equally. CORP-2 mixes the outcomes observed in
  the current state (stressed: VIX > VIX3M and the close below its 100-session average; else
  normal) with all of them: `w = n / (n + 100)`, `P = w·P_conditional + (1 − w)·P_unconditional`.
  An outcome whose own state is unknown (a missing VIX3M) counts in the unconditional set only.
"""

from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from typing import final

import numpy as np
from numpy.typing import NDArray

type Floats = NDArray[np.float64]


class State(StrEnum):
    STRESSED = "stressed"
    NORMAL = "normal"
    UNKNOWN = "unknown"


class Model(StrEnum):
    CORP_1 = "CORP-1"
    CORP_2 = "CORP-2"


def moving_average(closes: Floats, window: int) -> Floats:
    """The trailing `window`-session mean, including the session itself; NaN before it's full."""
    out = np.full(len(closes), np.nan)
    if len(closes) >= window:
        sums = np.cumsum(np.insert(closes, 0, 0.0))
        out[window - 1 :] = (sums[window:] - sums[:-window]) / window
    return out


def market_states(closes: Floats, vix: Floats, vix3m: Floats, window: int) -> list[State]:
    """Each session's state; unknown where VIX, VIX3M or the moving average is missing."""
    average = moving_average(closes, window)
    states: list[State] = []
    for c, a, v, v3 in zip(closes, average, vix, vix3m, strict=True):
        if not (np.isfinite(a) and np.isfinite(v) and np.isfinite(v3)):
            states.append(State.UNKNOWN)
        else:
            states.append(State.STRESSED if v > v3 and c < a else State.NORMAL)
    return states


def _years_before(day: date, years: int) -> date:
    try:
        return day.replace(year=day.year - years)
    except ValueError:  # Feb 29
        return day.replace(year=day.year - years, day=28)


@final
@dataclass(frozen=True, slots=True)
class Distribution:
    """Scenarios of the terminal price, with weights summing to one."""

    model: Model
    terminal: Floats
    weights: Floats
    observations: int  # eligible outcomes (N)
    conditional: int  # of them, in the current state (n); 0 for CORP-1
    conditional_weight: float  # w; 0 for CORP-1
    state: State

    def expect(self, values: Floats) -> float:
        return float(np.dot(self.weights, values))

    def summary(self) -> dict[str, float | int | str]:
        order = np.argsort(self.terminal)
        cumulative = np.cumsum(self.weights[order])
        sorted_terminal = self.terminal[order]

        def quantile(q: float) -> float:
            return float(sorted_terminal[min(np.searchsorted(cumulative, q), len(order) - 1)])

        return {
            "model": self.model.value,
            "state": self.state.value,
            "observations": self.observations,
            "conditional": self.conditional,
            "conditional_weight": round(self.conditional_weight, 4),
            "mean": round(self.expect(self.terminal), 4),
            "p05": round(quantile(0.05), 4),
            "p50": round(quantile(0.50), 4),
            "p95": round(quantile(0.95), 4),
        }


def standardized_outcomes(
    days: list[date],
    closes: Floats,
    variance: Floats,
    t: int,
    horizon: int,
    lookback_years: int,
    minimum_years: int,
) -> tuple[NDArray[np.int64], Floats]:
    """Step B: the indexes `i` eligible at decision session `t`, and their `z_{i,H}`. Empty when
    the eligible history spans less than `minimum_years`."""
    start = _years_before(days[t], lookback_years)
    last = t - horizon
    index = np.array(
        [i for i in range(last + 1) if days[i] >= start and np.isfinite(variance[i])],
        dtype=np.int64,
    )
    if index.size == 0 or days[int(index[0])] > _years_before(days[t], minimum_years):
        return np.array([], dtype=np.int64), np.array([])
    z = np.log(closes[index + horizon] / closes[index]) / np.sqrt(horizon * variance[index])
    return index, z


def distribution(
    model: Model,
    spot: float,
    sigma_h: float,
    index: NDArray[np.int64],
    z: Floats,
    states: list[State],
    current: State,
    shrinkage: int,
) -> Distribution | None:
    """Steps C and D. None when there are no outcomes, or CORP-2's current state is unknown."""
    count = len(z)
    if count == 0 or (model is Model.CORP_2 and current is State.UNKNOWN):
        return None
    terminal = spot * np.exp(z * sigma_h)
    weights = np.full(count, 1.0 / count)
    if model is Model.CORP_1:
        return Distribution(model, terminal, weights, count, 0, 0.0, current)
    member = np.array([states[int(i)] is current for i in index])
    n = int(member.sum())
    w = n / (n + shrinkage)
    if n:
        weights = (1 - w) * weights + np.where(member, w / n, 0.0)
    return Distribution(model, terminal, weights, count, n, w, current)
