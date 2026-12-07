"""IFA-01's measures (SPEC §5): one signal, target, horizon and period at a time.

Nothing here is tuned: every rule is SPEC §5's, and every number is returned, whatever it says.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any, final

import numpy as np

from research.institutional_flow_screen import features as fx
from research.institutional_flow_screen import stats as st
from research.institutional_flow_screen.data import Array, Mask, Panel

COSTS_BP = (5, 10, 25, 50)
QUANTILES = (0.01, 0.05, 0.25, 0.75, 0.95, 0.99)
SESSIONS_PER_YEAR = 252


def lag_for(h: int) -> int:
    """SPEC §5.3: L = h + 4."""
    return h + 4


@final
@dataclass(frozen=True, slots=True)
class Outcomes:
    """Forward returns by (target, h), and each horizon's period index, for one panel."""

    returns: dict[tuple[str, int], Array]
    periods: dict[int, fx.Ints]

    @classmethod
    def of(cls, panel: Panel) -> "Outcomes":
        returns = {
            (name, h): fx.forward_return(
                panel.open(name), panel.close(name), h, panel.series[name].unknown_ex
            )
            for name in fx.TARGETS
            for h in fx.HORIZONS
        }
        return cls(returns, {h: fx.period_index(panel.days, h) for h in fx.HORIZONS})


def controls(f: fx.Features) -> list[Array]:
    """§5.2's controls: momentum, one-session return, realized volatility, VIX."""
    return [f.mom, f.rev, f.sigma, f.vix / 100]


def valid_rows(f: fx.Features, r: Array, signal: Array, in_period: Mask) -> Mask:
    ok = in_period & ~np.isnan(r) & ~np.isnan(signal)
    for c in controls(f):
        ok &= ~np.isnan(c)
    return ok


def regression_b(f: fx.Features, r: Array, signal: Array, ok: Mask, h: int) -> st.Estimate:
    """§5.2: R = a + b·s + c₁ mom + c₂ rev + c₃ sigma + c₄ VIX + ε over the period's sessions."""
    x = np.column_stack([np.ones(int(ok.sum())), signal[ok], *(c[ok] for c in controls(f))])
    return st.coefficient(r[ok], x, 1, lag_for(h))


def distribution(signed: Array) -> dict[str, float]:
    if len(signed) == 0:
        return {}
    q = np.quantile(signed, QUANTILES)
    tail = signed[signed <= q[1]]
    out = {f"p{round(level * 100):02d}": float(v) for level, v in zip(QUANTILES, q, strict=True)}
    return out | {
        "std": float(np.std(signed, ddof=1)) if len(signed) > 1 else math.nan,
        "worst": float(np.min(signed)),
        "best": float(np.max(signed)),
        "es05": float(np.mean(tail)) if len(tail) else math.nan,
    }


def est(e: st.Estimate) -> dict[str, float]:
    low, high = e.interval
    return {"value": e.value, "se": e.se, "t": e.t, "p": e.p, "low": low, "high": high, "n": e.n}


def by_year(days: Sequence[date], idx: Array, signed: Array) -> dict[str, dict[str, float]]:
    """Per year of entry (the session after the signal): count, mean signed return, accuracy."""
    years = np.array([days[int(i) + 1].year for i in idx])
    out: dict[str, dict[str, float]] = {}
    for year in sorted(set(years.tolist())):
        m = years == year
        out[str(year)] = {
            "n": int(m.sum()),
            "mean": float(np.mean(signed[m])),
            "hit": float(np.mean(signed[m] > 0)),
        }
    return out


def sided(signal: Array, r: Array, side: float) -> dict[str, float]:
    m = signal == side
    signed = side * r[m]
    if not m.any():
        return {"n": 0}
    return {"n": int(m.sum()), "mean": float(np.mean(signed)), "median": float(np.median(signed)),
            "hit": float(np.mean(signed > 0))}  # fmt: skip


def accuracy(s: Array, r: Array, r_all: Array, lag: int) -> dict[str, float]:
    """Directional accuracy beside its baseline p_long·P(R>0) + p_short·P(R<0) (§5.1)."""
    up, down = float(np.mean(r_all > 0)), float(np.mean(r_all < 0))
    hits = (s * r > 0).astype(np.float64)
    base = np.where(s > 0, up, down)
    diff = st.mean(hits - base, lag)
    return {"hit": float(np.mean(hits)), "baseline": float(np.mean(base)), "p_vs_baseline": diff.p}


def describe(f: fx.Features, r: Array, signal: Array, ok: Mask, h: int) -> dict[str, Any]:
    """§5.1 and §5.2 on the active observations of one cell."""
    active = ok & (signal != 0)
    idx = np.flatnonzero(active).astype(np.float64)
    s, ra, r_all = signal[active], r[active], r[ok]
    signed = s * ra
    lag = lag_for(h)
    n = len(signed)
    out: dict[str, Any] = {
        "n": n,
        "sessions": int(ok.sum()),
        "per_year": n / (ok.sum() / SESSIONS_PER_YEAR) if ok.any() else math.nan,
        "always_long_mean": float(np.mean(r_all)) if ok.any() else math.nan,
    }
    if n == 0:
        return out
    mu = float(np.mean(r_all))
    mom, rev = f.signals["momentum"][active], f.signals["reversal"][active]
    return out | {
        "mean": est(st.mean(signed, lag)),
        "median": float(np.median(signed)),
        "excess": est(st.mean(signed - s * mu, lag)),
        "accuracy": accuracy(s, ra, r_all, lag),
        "distribution": distribution(signed),
        "net_mean": {str(c): float(np.mean(signed)) - c / 1e4 for c in COSTS_BP},
        "long": sided(s, ra, 1.0),
        "short": sided(s, ra, -1.0),
        "by_year": by_year(f.days, idx, signed),
        "momentum_same_days": float(np.nanmean(mom * ra)),
        "reversal_same_days": float(np.nanmean(rev * ra)),
        "momentum_all_days": _all_days(f.signals["momentum"], r, ok),
        "reversal_all_days": _all_days(f.signals["reversal"], r, ok),
        "years_positive": _years_positive(by_year(f.days, idx, signed)),
    }


def _all_days(signal: Array, r: Array, ok: Mask) -> float:
    m = ok & ~np.isnan(signal)
    return float(np.mean(signal[m] * r[m]))


def _years_positive(years: dict[str, dict[str, float]]) -> float:
    return sum(v["mean"] > 0 for v in years.values()) / len(years) if years else math.nan


def cell(
    f: fx.Features, out: Outcomes, signal: Array, target: str, h: int, k: int
) -> dict[str, Any]:
    """Everything §5 asks for one signal on `target` at horizon `h` in period `k`."""
    r = out.returns[(target, h)]
    ok = valid_rows(f, r, signal, out.periods[h] == k)
    return {"b": est(regression_b(f, r, signal, ok, h))} | describe(f, r, signal, ok, h)


def continuous_b(
    f: fx.Features, out: Outcomes, x: Array, target: str, h: int, k: int
) -> st.Estimate:
    r = out.returns[(target, h)]
    ok = valid_rows(f, r, x, out.periods[h] == k)
    return regression_b(f, r, x, ok, h)


# ── IFA-C's calendar comparisons (§5.4) ──────────────────────────────────────────────────────


def deadline_vs_calendar(f: fx.Features, out: Outcomes, target: str) -> st.Estimate:
    """Open-to-close return on sessions ME−4 … ME: five offset dummies and a deadline dummy,
    fitted over the whole sample (IF-02). The return day q is the session after signal date t."""
    r = out.returns[(target, 1)]
    offset = fx.month_end_offset(f.days, -4, 0)
    q_off = np.full(len(r), math.nan)
    q_off[:-1] = offset[1:]
    is_deadline = np.zeros(len(r))
    is_deadline[:-1] = f.deadline[1:]
    ok = ~np.isnan(q_off) & ~np.isnan(r) & (out.periods[1] >= 0)
    dummies = [(q_off[ok] == k).astype(np.float64) for k in range(-4, 1)]
    x = np.column_stack([*dummies, is_deadline[ok]])
    return st.coefficient(r[ok], x, 5, lag_for(1))


def regime_name(day: date) -> str:
    return f"T+{fx.settlement_lag(day)}"


def offset_profile(f: fx.Features, out: Outcomes, target: str) -> dict[str, dict[str, Any]]:
    """Mean open-to-close return by offset ME−5 … ME+3 within each settlement regime (the
    regime of the month-end the offset counts from)."""
    r = out.returns[(target, 1)]
    ends = np.flatnonzero(fx.month_end_mask(f.days))
    cells: dict[str, dict[int, list[float]]] = {}
    for j in ends:
        regime = regime_name(f.days[j])
        for k in range(-5, 4):
            t = j + k - 1  # the signal date whose next session is ME+k
            if 0 <= t < len(r) and not math.isnan(r[t]) and out.periods[1][t] >= 0:
                cells.setdefault(regime, {}).setdefault(k, []).append(float(r[t]))
    return {
        regime: {str(k): {"n": len(v), "mean": float(np.mean(v))} for k, v in sorted(by.items())}
        for regime, by in sorted(cells.items())
    }


def turn_of_month(f: fx.Features, out: Outcomes, target: str, k: int) -> dict[str, float]:
    """Mean open-to-close return on ME … ME+3 against every other session, period k."""
    r = out.returns[(target, 1)]
    off = fx.month_end_offset(f.days, 0, 3)
    q_in = np.zeros(len(r), dtype=np.bool_)
    q_in[:-1] = ~np.isnan(off[1:])
    ok = (out.periods[1] == k) & ~np.isnan(r)
    inside, outside = r[ok & q_in], r[ok & ~q_in]
    return {"turn_mean": float(np.mean(inside)), "turn_n": len(inside),
            "other_mean": float(np.mean(outside)), "other_n": len(outside)}  # fmt: skip


# ── IFA-D's increment and the correlations (§5.4, §5.5) ──────────────────────────────────────


def confirmation(
    f: fx.Features, out: Outcomes, proxy: str, target: str, h: int, k: int
) -> dict[str, Any]:
    """`proxy`'s active observations split by whether IFA-D is active (confirmed) or not."""
    r = out.returns[(target, h)]
    s, d = f.signals[proxy], f.signals["D"]
    ok = valid_rows(f, r, s, out.periods[h] == k) & ~np.isnan(d)
    result: dict[str, Any] = {}
    for name, m in (("confirmed", ok & (s != 0) & (d != 0)), ("alone", ok & (s != 0) & (d == 0))):
        signed = s[m] * r[m]
        result[name] = {"n": int(m.sum())} | (
            {"mean": float(np.mean(signed)), "hit": float(np.mean(signed > 0))} if m.any() else {}
        )
    return result


def ranks(x: Array) -> Array:
    """Ranks from 0, ties sharing their average rank (Spearman's convention)."""
    _, inverse, counts = np.unique(x, return_inverse=True, return_counts=True)
    starts = np.cumsum(counts) - counts
    return (starts + (counts - 1) / 2)[inverse].astype(np.float64)


def correlations(f: fx.Features) -> list[dict[str, Any]]:
    """§5.5: Pearson and Spearman over development sessions, features and signals."""
    dev = fx.in_range(f.days, *fx.DEV)
    c_next = np.where(np.isnan(f.signals["C"]), math.nan, f.signals["C"] != 0)
    cols: dict[str, Array] = {
        "A: -d": -f.d["AGG"], "B: dE": f.de, "C: deadline next": c_next.astype(np.float64),
        "mom": f.mom, "rev": f.rev, "sigma": f.sigma, "VIX": f.vix,
        "s_A": f.signals["A"], "s_B": f.signals["B"], "s_C": f.signals["C"],
    }  # fmt: skip
    ok = dev.copy()
    for v in cols.values():
        ok &= ~np.isnan(v)
    names = list(cols)
    rows: list[dict[str, Any]] = []
    for i, a in enumerate(names):
        for b in names[i + 1 :]:
            x, y = cols[a][ok], cols[b][ok]
            rows.append({"a": a, "b": b, "pearson": float(np.corrcoef(x, y)[0, 1]),
                         "spearman": float(np.corrcoef(ranks(x), ranks(y))[0, 1])})  # fmt: skip
    return rows


def coactivity(f: fx.Features) -> list[dict[str, Any]]:
    """§5.5: how often two proxies are active together and agree, against independence."""
    dev = fx.in_range(f.days, *fx.DEV)
    sig = {k: f.signals[k] for k in ("A", "B", "C")}
    ok = dev.copy()
    for v in sig.values():
        ok &= ~np.isnan(v)
    rows: list[dict[str, Any]] = []
    for a, b in (("A", "B"), ("A", "C"), ("B", "C")):
        x: Array = sig[a][ok]
        y: Array = sig[b][ok]
        both: Mask = (x != 0) & (y != 0)
        pa = {v: _share(x == v) for v in (-1.0, 1.0)}
        pb = {v: _share(y == v) for v in (-1.0, 1.0)}
        rows.append({
            "pair": f"{a}-{b}",
            "both_active": _share(both),
            "both_active_if_independent": _share(x != 0) * _share(y != 0),
            "agree_given_both": _share(x[both] == y[both]) if both.any() else math.nan,
            "agree_given_both_if_independent": _independent_agreement(pa, pb),
        })  # fmt: skip
    return rows


def _share(m: Mask) -> float:
    return float(m.mean())


def _independent_agreement(pa: dict[float, float], pb: dict[float, float]) -> float:
    both = (pa[-1.0] + pa[1.0]) * (pb[-1.0] + pb[1.0])
    same = pa[-1.0] * pb[-1.0] + pa[1.0] * pb[1.0]
    return same / both if both > 0 else math.nan
