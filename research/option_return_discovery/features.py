"""Point-in-time features at a decision's close (SPEC §3): nothing after the decision is read.

Implied volatilities are LSEG's (`IMP_VOLT`, in percent) on the decision day; realized
volatilities come from split-adjusted closes up to and including the decision day.
"""

import math
from datetime import date, timedelta
from functools import cache
from typing import Any

import numpy as np

from research.option_return_discovery.data import Market, Panel, load_market

ANN = math.sqrt(252)


@cache
def _aligned(name: str) -> np.ndarray:
    """Split-adjusted closes on the session calendar (nan where missing)."""
    m = load_market()
    close, factor = m.close.get(name, {}), m.factor.get(name, {})
    return np.array([close[d] / factor.get(d, 1.0) if d in close else np.nan for d in m.sessions])


def _rets(name: str, i: int, n: int) -> np.ndarray:
    px = _aligned(name)[max(i - n, 0) : i + 1]
    px = px[~np.isnan(px)]
    return np.diff(np.log(px)) if len(px) > 2 else np.array([])


def rv(name: str, i: int, n: int) -> float:
    r = _rets(name, i, n)
    return float(np.std(r, ddof=1) * ANN) if len(r) >= max(5, n // 2) else math.nan


def ret(name: str, i: int, n: int) -> float:
    px = _aligned(name)
    if i - n < 0 or math.isnan(px[i]) or math.isnan(px[i - n]):
        return math.nan
    return float(px[i] / px[i - n] - 1)


def drawdown(name: str, i: int, n: int) -> float:
    px = _aligned(name)[max(i - n, 0) : i + 1]
    return float(px[-1] / np.nanmax(px) - 1) if len(px) and not math.isnan(px[-1]) else math.nan


def ma_gap(name: str, i: int, n: int) -> float:
    px = _aligned(name)[max(i - n + 1, 0) : i + 1]
    return float(px[-1] / np.nanmean(px) - 1) if len(px) >= n // 2 else math.nan


def iv_of(panel: Panel, name: str, decision: date, tenor: str, label: str) -> float:
    slot = panel.slot((name, decision, tenor, label))
    if slot is None:
        return math.nan
    q = panel.quote(slot, decision)
    return q.iv / 100.0 if q is not None and q.iv > 0 else math.nan


def spread_of(
    panel: Panel, name: str, decision: date, tenor: str, labels: tuple[str, ...]
) -> tuple[float, float]:
    """(total mid, total quoted spread) of the labels' contracts on the decision day."""
    mid = spr = 0.0
    for label in labels:
        slot = panel.slot((name, decision, tenor, label))
        q = panel.quote(slot, decision) if slot is not None else None
        if q is None or not q.two_sided:
            return math.nan, math.nan
        mid += (q.bid + q.ask) / 2
        spr += q.ask - q.bid
    return mid, spr


def _mean(*xs: float) -> float:
    v = [x for x in xs if not math.isnan(x)]
    return sum(v) / len(v) if v else math.nan


def option_block(panel: Panel, name: str, decision: date, spot: float) -> dict[str, float]:
    ivc, ivp = iv_of(panel, name, decision, "m1", "C+0"), iv_of(panel, name, decision, "m1", "P+0")
    iv1 = _mean(ivc, ivp)
    iv2 = _mean(
        iv_of(panel, name, decision, "m2", "C+0"), iv_of(panel, name, decision, "m2", "P+0")
    )
    ivp5 = iv_of(panel, name, decision, "m1", "P-5")
    ivc5 = iv_of(panel, name, decision, "m1", "C+5")
    mid, spr = spread_of(panel, name, decision, "m1", ("C+0", "P+0"))
    return {
        "iv": iv1,
        "iv_m2": iv2,
        "term": iv2 - iv1,
        "term_ratio": iv1 / iv2 if iv2 > 0 else math.nan,
        "skew": ivp5 - ivc5,
        "put_skew": ivp5 - iv1,
        "call_skew": ivc5 - iv1,
        "straddle_pct": mid / spot if spot else math.nan,
        "straddle_spread": spr / mid if mid and mid > 0 else math.nan,
    }


def equity_features(panel: Panel, market: Market, name: str, decision: date) -> dict[str, Any]:
    i = market.session_index()[decision]
    spot = market.close.get(name, {}).get(decision, math.nan)
    f = option_block(panel, name, decision, spot)
    for n in (10, 21, 63, 252):
        f[f"rv{n}"] = rv(name, i, n)
    f["iv_rv"] = f["iv"] - f["rv21"]
    f["iv_rv63"] = f["iv"] - f["rv63"]
    f["iv_over_rv"] = f["iv"] / f["rv21"] if f["rv21"] > 0 else math.nan
    f["vrp_var"] = f["iv"] ** 2 - f["rv21"] ** 2
    f["mom21"] = ret(name, i, 21)
    f["mom252"] = ret(name, i, 252)
    f["rev5"] = ret(name, i, 5)
    f["dd252"] = drawdown(name, i, 252)
    f["log_price"] = math.log(spot) if spot > 0 else math.nan
    f["vix"] = market.index_series["VIX"].get(decision, math.nan)
    f["vix_term"] = _ratio(market, decision)
    ahead = [
        d for d in market.earnings.get(name, []) if decision < d <= decision + timedelta(days=35)
    ]
    f["earn_in"] = 1.0 if ahead else 0.0
    f["days_to_earn"] = float((ahead[0] - decision).days) if ahead else math.nan
    return f


def _ratio(market: Market, d: date) -> float:
    vix, v3m = market.index_series["VIX"].get(d), market.index_series["VIX3M"].get(d)
    return vix / v3m if vix and v3m else math.nan


def spx_features(panel: Panel, market: Market, decision: date) -> dict[str, Any]:
    i = market.session_index()[decision]
    spot = market.close["SPX"][decision]
    f = option_block(panel, "SPX", decision, spot)
    ivw = _mean(
        iv_of(panel, "SPX", decision, "w2", "C+0"), iv_of(panel, "SPX", decision, "w2", "P+0")
    )
    f["iv_w2"] = ivw
    f["term_w2"] = f["iv"] - ivw
    for n in (5, 10, 21, 63):
        f[f"rv{n}"] = rv("SPX", i, n)
    vix = market.index_series["VIX"].get(decision, math.nan)
    f["vix"] = vix
    f["vix_term"] = _ratio(market, decision)
    f["vrp"] = vix / 100 - f["rv21"]
    f["vrp10"] = vix / 100 - f["rv10"]
    f["iv_rv"] = f["iv"] - f["rv21"]
    f["mom21"] = ret("SPX", i, 21)
    f["mom63"] = ret("SPX", i, 63)
    f["rev5"] = ret("SPX", i, 5)
    f["dd252"] = drawdown("SPX", i, 252)
    f["ma100"] = ma_gap("SPX", i, 100)
    f["ma200"] = ma_gap("SPX", i, 200)
    f["vix_chg5"] = vix - market.index_series["VIX"].get(market.sessions[i - 5], math.nan)
    return f
