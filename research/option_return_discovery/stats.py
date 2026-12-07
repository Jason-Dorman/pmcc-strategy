"""Performance and uncertainty (SPEC §7, §8): account metrics, block bootstraps, deflated Sharpe."""

import math
from collections.abc import Sequence
from datetime import date
from typing import Any

import numpy as np
from scipy import stats as sps

from research.option_return_discovery.portfolio import Account

TRADING_DAYS = 252
SEED = 535
DRAWS = 10_000
BLOCK = 21


def daily_returns(acct: Account) -> np.ndarray:
    values = np.array([acct.capital, *acct.equity.values()], dtype=float)
    return values[1:] / values[:-1] - 1.0


def max_drawdown(acct: Account) -> float:
    values = np.array([acct.capital, *acct.equity.values()], dtype=float)
    peaks = np.maximum.accumulate(values)
    return float(np.max(1.0 - values / peaks)) if len(values) else 0.0


def sharpe(r: np.ndarray) -> float:
    sd = float(np.std(r, ddof=1)) if len(r) > 1 else 0.0
    return float(np.mean(r) / sd * math.sqrt(TRADING_DAYS)) if sd > 0 else float("nan")


def sortino(r: np.ndarray) -> float:
    down = r[r < 0]
    dd = math.sqrt(float(np.mean(np.square(down)))) if len(down) else 0.0
    return float(np.mean(r) / dd * math.sqrt(TRADING_DAYS)) if dd > 0 else float("nan")


def cagr(acct: Account) -> float:
    if not acct.equity:
        return float("nan")
    end = list(acct.equity.values())[-1]
    days = list(acct.equity)
    years = max((days[-1] - days[0]).days, 1) / 365.25
    return (end / acct.capital) ** (1 / years) - 1 if end > 0 else -1.0


def trade_pnls(acct: Account) -> np.ndarray:
    return np.array([p.pnl for p in acct.positions], dtype=float)


def profit_factor(pnl: np.ndarray) -> float:
    gains, losses = pnl[pnl > 0].sum(), -pnl[pnl < 0].sum()
    return float(gains / losses) if losses > 0 else float("inf") if gains > 0 else float("nan")


def without_best(pnl: np.ndarray) -> float:
    n = max(5, math.ceil(0.05 * len(pnl)))
    return float(np.sort(pnl)[:-n].sum()) if len(pnl) > n else float("nan")


def circular_block_bootstrap(
    r: np.ndarray, stat: Any, block: int = BLOCK, draws: int = DRAWS, seed: int = SEED
) -> np.ndarray:
    n = len(r)
    if n < block * 2:
        return np.array([])
    rng = np.random.default_rng(seed)
    k = math.ceil(n / block)
    starts = rng.integers(0, n, size=(draws, k))
    idx = (starts[:, :, None] + np.arange(block)[None, None, :]).reshape(draws, -1)[:, :n] % n
    return np.array([stat(r[i]) for i in idx])


def bootstrap_mean_p(r: np.ndarray) -> tuple[float, float, float]:
    """One-sided p-value that the mean daily return is ≤ 0 (the bootstrap of the centred series),
    and the 95% interval of the annualized mean."""
    if len(r) < 2 * BLOCK:
        return float("nan"), float("nan"), float("nan")
    means = circular_block_bootstrap(r - r.mean(), np.mean)
    p = float(np.mean(means >= r.mean()))
    boots = circular_block_bootstrap(r, np.mean)
    lo, hi = np.percentile(boots, [2.5, 97.5]) * TRADING_DAYS
    return p, float(lo), float(hi)


def month_block_expectancy(acct: Account) -> tuple[float, float]:
    """95% interval of the mean trade P&L, resampling whole entry months."""
    by_month: dict[tuple[int, int], list[float]] = {}
    for p in acct.positions:
        assert p.unit.entry is not None
        by_month.setdefault((p.unit.entry.year, p.unit.entry.month), []).append(p.pnl)
    groups = list(by_month.values())
    if len(groups) < 6:
        return float("nan"), float("nan")
    rng = np.random.default_rng(SEED)
    means: list[float] = []
    for _ in range(DRAWS):
        pick = rng.integers(0, len(groups), size=len(groups))
        flat = [x for i in pick for x in groups[int(i)]]
        means.append(float(np.mean(flat)))
    lo, hi = np.percentile(means, [2.5, 97.5])
    return float(lo), float(hi)


def deflated_sharpe(
    sr_annual: float, n_obs: int, sr_trials_annual: Sequence[float], skew: float, kurt: float
) -> float:
    """Bailey and López de Prado's deflated Sharpe ratio: the probability the true Sharpe exceeds
    the best expected among `len(sr_trials)` unskilled trials, on daily observations."""
    trials = [s / math.sqrt(TRADING_DAYS) for s in sr_trials_annual if not math.isnan(s)]
    n = len(trials)
    if n < 2 or n_obs < 30 or math.isnan(sr_annual):
        return float("nan")
    sr = sr_annual / math.sqrt(TRADING_DAYS)
    var = float(np.var(trials, ddof=1))
    gamma = 0.5772156649
    z = sps.norm.ppf
    sr0 = math.sqrt(var) * ((1 - gamma) * z(1 - 1 / n) + gamma * z(1 - 1 / (n * math.e)))
    denom = math.sqrt(max(1 - skew * sr + (kurt - 1) / 4 * sr**2, 1e-12))
    return float(sps.norm.cdf((sr - sr0) * math.sqrt(n_obs - 1) / denom))


def summary(acct: Account) -> dict[str, Any]:
    r = daily_returns(acct)
    pnl = trade_pnls(acct)
    p, lo, hi = bootstrap_mean_p(r)
    risk_used = [p_.risk for p_ in acct.positions]
    years = {}
    eq = acct.equity
    prev = acct.capital
    for y in sorted({d.year for d in eq}):
        last = [v for d, v in eq.items() if d.year == y][-1]
        years[y] = last / prev - 1
        prev = last
    return {
        "start": min(eq) if eq else None,
        "end": max(eq) if eq else None,
        "net": (list(eq.values())[-1] - acct.capital) if eq else 0.0,
        "cagr": cagr(acct),
        "max_dd": max_drawdown(acct),
        "sharpe": sharpe(r),
        "sortino": sortino(r),
        "trades": len(pnl),
        "expectancy": float(pnl.mean()) if len(pnl) else float("nan"),
        "win_rate": float(np.mean(pnl > 0)) if len(pnl) else float("nan"),
        "profit_factor": profit_factor(pnl),
        "without_best": without_best(pnl),
        "ror_mean": float(np.mean([p_.unit.ror for p_ in acct.positions]))
        if pnl.size
        else float("nan"),
        "mean_risk": float(np.mean(risk_used)) if risk_used else 0.0,
        "skipped_capital": sum(1 for _, why in acct.skipped if why == "capital"),
        "unfilled": sum(1 for _, why in acct.skipped if why != "capital"),
        "boot_p": p,
        "ann_mean_lo": lo,
        "ann_mean_hi": hi,
        "skew": float(sps.skew(r)) if len(r) > 2 else float("nan"),
        "kurt": float(sps.kurtosis(r, fisher=False)) if len(r) > 3 else float("nan"),
        "n_days": len(r),
        "annual": years,
        "best_trade": float(pnl.max()) if len(pnl) else float("nan"),
        "worst_trade": float(pnl.min()) if len(pnl) else float("nan"),
    }


def year_fraction(a: date, b: date) -> float:
    return (b - a).days / 365.25
