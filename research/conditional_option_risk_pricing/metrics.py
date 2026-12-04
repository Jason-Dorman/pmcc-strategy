"""SPEC §10 and CR-10: a run's financial report, and the monthly block bootstrap (§11).

- Returns are daily, on marked equity (the day before the first is the starting cash).
  Annualized with 252 sessions. Sharpe and Sortino are on the options' returns alone; cash earns
  nothing in the run, so this equals an excess-return ratio for an account whose cash earns
  T-bills (CR-14).
- Drawdown is on daily marked equity (§10: never settlement-only); the share of open
  position-days marked stale is reported beside it.
- Return on risk (CR-10's return on capital actually risked): the trades' net P&L over the sum of
  their maximum losses at entry.
- Expected against realized (CR-10): the model's EV at the decision against the trade's P&L,
  grouped by opportunity score.
"""

import math
from collections import defaultdict
from collections.abc import Sequence
from datetime import date
from itertools import pairwise
from typing import Any

import numpy as np
import polars as pl

from research.conditional_option_risk_pricing.backtest import RunResult

SESSIONS_A_YEAR = 252
SKIP_REASONS = ("no chain", "no candidate", "no distribution", "edge", "capital",
                "position limit", "purged")  # fmt: skip


def _ratio(a: float, b: float) -> float | None:
    return a / b if b else None


def equity_metrics(equity: pl.DataFrame, initial: float) -> dict[str, Any]:
    values = np.concatenate([[initial], equity["equity"].to_numpy()])
    days: list[date] = equity["day"].to_list()
    returns = values[1:] / values[:-1] - 1
    years = max((days[-1] - days[0]).days, 1) / 365.25
    final = float(values[-1])
    cagr = (final / initial) ** (1 / years) - 1 if final > 0 else -1.0
    peak = np.maximum.accumulate(values)
    max_dd = max(0.0, float(-np.min(values / peak - 1)))  # 0.0, never -0.0
    sd = float(np.std(returns, ddof=1)) if len(returns) > 1 else 0.0
    downside = float(np.sqrt(np.mean(np.minimum(returns, 0) ** 2)))
    mean = float(np.mean(returns))
    root = math.sqrt(SESSIONS_A_YEAR)
    return {
        "start": days[0].isoformat(),
        "end": days[-1].isoformat(),
        "initial": initial,
        "final": final,
        "net_profit": final - initial,
        "total_return": final / initial - 1,
        "cagr": cagr,
        "max_drawdown": max_dd,
        "sharpe": mean / sd * root if sd else None,
        "sortino": mean / downside * root if downside else None,
        "calmar": _ratio(cagr, max_dd),
        "worst_month": _worst(equity, initial, "%Y-%m"),
        "worst_year": _worst(equity, initial, "%Y"),
        **_utilization(equity),
    }


def _worst(equity: pl.DataFrame, initial: float, fmt: str) -> dict[str, Any] | None:
    ends = (
        equity.with_columns(period=pl.col("day").dt.strftime(fmt))
        .group_by("period", maintain_order=True)
        .agg(pl.col("equity").last())
    )
    if ends.is_empty():
        return None
    values = [initial, *ends["equity"].to_list()]
    changes = [(p, values[i + 1] - values[i]) for i, p in enumerate(ends["period"].to_list())]
    period, change = min(changes, key=lambda pc: pc[1])
    return {"period": period, "pnl": change}


def _utilization(equity: pl.DataFrame) -> dict[str, Any]:
    use = (equity["open_risk"] / equity["equity"]).to_numpy()
    position_days = int(equity["open_positions"].sum())
    return {
        "capital_utilization_avg": float(np.mean(use)),
        "capital_utilization_peak": float(np.max(use)),
        "cash_avg": float(equity["cash"].mean() or 0.0),  # type: ignore[arg-type]
        "idle_capital_avg": float(np.mean(1 - use)),
        "stale_mark_share": _ratio(float(equity["stale_marks"].sum()), position_days),
    }


def trade_metrics(trades: Sequence[dict[str, Any]], years: float) -> dict[str, Any]:
    pnl = np.array([t["pnl"] for t in trades], dtype=np.float64)
    if pnl.size == 0:
        return {"trades": 0}
    wins, losses = pnl[pnl > 0], pnl[pnl <= 0]
    avg_win = float(wins.mean()) if wins.size else None
    avg_loss = float(losses.mean()) if losses.size else None
    risked = sum(t["max_loss"] for t in trades)
    return {
        "trades": int(pnl.size),
        "trades_per_year": pnl.size / years,
        "trades_per_month": pnl.size / years / 12,
        "trade_pnl": float(pnl.sum()),
        "expectancy": float(pnl.mean()),
        "win_rate": float(wins.size / pnl.size),
        "profit_factor": _ratio(float(wins.sum()), float(-losses.sum())),
        "average_win": avg_win,
        "average_loss": avg_loss,
        "win_loss_ratio": _ratio(avg_win or 0.0, -(avg_loss or 0.0)) if avg_loss else None,
        "worst_trade": float(pnl.min()),
        "best_trade": float(pnl.max()),
        "fees": float(sum(t["fees"] for t in trades)),
        "spread_cost": float(sum(t["spread_cost"] for t in trades)),
        "capital_risked": float(risked),
        "return_on_risk": _ratio(float(pnl.sum()), risked),
        "without_top": _without_top(pnl),
    }


def _without_top(pnl: np.ndarray[Any, np.dtype[np.float64]], n: int = 5) -> dict[str, Any]:
    kept = np.sort(pnl)[: max(pnl.size - n, 0)]
    return {"removed": min(n, int(pnl.size)), "net": float(kept.sum()),
            "expectancy": float(kept.mean()) if kept.size else None}  # fmt: skip


def activity(result: RunResult) -> dict[str, Any]:
    """CR-10: opportunities against completed trades, skips by reason, unfilled orders."""
    skips: dict[str, int] = defaultdict(int)
    for d in result.decisions:
        if d["action"] == "skip":
            skips[d["reason"]] += 1
    unfilled: dict[str, int] = defaultdict(int)
    for o in result.orders:
        if not o["filled"]:
            unfilled[o["reason"]] += 1
    orders = len(result.orders)
    opportunities = orders + skips["capital"] + skips["position limit"]
    return {
        "evaluations": len(result.decisions),
        "opportunities": opportunities,
        "orders": orders,
        "filled": orders - sum(unfilled.values()),
        "completed_trades": len(result.trades),
        "skipped": dict(skips),
        "skipped_capital": skips["capital"] + skips["position limit"],
        "skipped_edge": skips["edge"],
        "unfilled": dict(unfilled),
    }


def by_group(trades: Sequence[dict[str, Any]], key: str) -> list[dict[str, Any]]:
    groups: dict[str, list[float]] = defaultdict(list)
    for t in trades:
        groups[str(t[key])].append(t["pnl"])
    return [
        {key: k, "trades": len(v), "net": sum(v), "expectancy": sum(v) / len(v),
         "win_rate": sum(1 for x in v if x > 0) / len(v)}
        for k, v in sorted(groups.items())
    ]  # fmt: skip


def expected_vs_realized(
    trades: Sequence[dict[str, Any]], edges: Sequence[float]
) -> list[dict[str, Any]]:
    """The model's EV at the decision against the realized P&L, by score bucket (CR-10)."""
    scored = [t for t in trades if t["score"] is not None]
    rows: list[dict[str, Any]] = []
    bounds = [*edges, math.inf]
    for low, high in pairwise(bounds):
        inside = [t for t in scored if low <= t["score"] < high]
        if not inside:
            continue
        expected = sum(t["expected_value"] for t in inside)
        realized = sum(t["pnl"] for t in inside)
        rows.append({
            "score_from": low, "score_to": None if math.isinf(high) else high,
            "trades": len(inside), "expected": expected, "realized": realized,
            "expected_per_trade": expected / len(inside),
            "realized_per_trade": realized / len(inside),
            "realized_return_on_risk": realized / sum(t["max_loss"] for t in inside),
        })  # fmt: skip
    return rows


def block_bootstrap(
    trades: Sequence[dict[str, Any]], draws: int, seed: int, confidence: float
) -> dict[str, Any] | None:
    """§11: whole entry months resampled with replacement; the statistic is net expectancy, the
    mean P&L a trade. Months keep overlapping, correlated positions together."""
    months: dict[str, list[float]] = defaultdict(list)
    for t in trades:
        months[t["entry"].strftime("%Y-%m")].append(t["pnl"])
    blocks = list(months.values())
    if len(blocks) < 2:
        return None
    rng = np.random.default_rng(seed)
    sums = np.array([sum(b) for b in blocks])
    counts = np.array([len(b) for b in blocks])
    picks = rng.integers(0, len(blocks), size=(draws, len(blocks)))
    stats = sums[picks].sum(axis=1) / counts[picks].sum(axis=1)
    tail = (1 - confidence) / 2
    return {
        "months": len(blocks),
        "draws": draws,
        "expectancy": float(sums.sum() / counts.sum()),
        "low": float(np.quantile(stats, tail)),
        "high": float(np.quantile(stats, 1 - tail)),
    }


def annual(equity: pl.DataFrame, initial: float) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    start = initial
    for (year,), part in equity.group_by(pl.col("day").dt.year(), maintain_order=True):
        metrics = equity_metrics(part, start)
        rows.append({"year": int(year), "start_equity": start,  # type: ignore[arg-type]
                     "end_equity": metrics["final"], "pnl": metrics["final"] - start,
                     "return": metrics["total_return"], "max_drawdown": metrics["max_drawdown"],
                     "sharpe": metrics["sharpe"]})  # fmt: skip
        start = metrics["final"]
    return rows


def summary(result: RunResult, edges: Sequence[float]) -> dict[str, Any]:
    spec = result.spec
    equity = equity_metrics(result.equity, float(spec.account))
    days: list[date] = result.equity["day"].to_list()
    years = max((days[-1] - days[0]).days, 1) / 365.25
    return {
        "label": spec.label,
        "config": spec.config.value,
        "instrument": spec.instrument.name,
        "account": spec.account,
        "risk": spec.risk.name,
        "cost": spec.cost,
        "slippage": spec.slippage,
        **equity,
        **trade_metrics(result.trades, years),
        "activity": activity(result),
        "by_kind": by_group(result.trades, "kind"),
        "by_direction": by_group(result.trades, "direction"),
        "by_credit": by_group(result.trades, "credit"),
        "expected_vs_realized": expected_vs_realized(result.trades, edges),
    }


def hold(
    series: pl.DataFrame, column: str, start: date, end: date, initial: float
) -> dict[str, Any]:
    """A buy-and-hold of `column` (or T-bills, when `column` is TBILL3M) over the window."""
    part = series.filter((pl.col("day") >= start) & (pl.col("day") <= end))
    if column == "TBILL3M":
        values = _tbill_growth(part, initial)
    else:
        prices = part[column].fill_null(strategy="forward").to_numpy()
        values = initial * prices / prices[0]
    metrics = equity_metrics(pl.DataFrame({"day": part["day"], "equity": values,
                                           "open_risk": 0.0, "cash": values, "open_positions": 0,
                                           "stale_marks": 0}), initial)  # fmt: skip
    if column == "TBILL3M":  # the hurdle itself: a riskless series has no meaningful ratio
        metrics |= {"sharpe": None, "sortino": None, "calmar": None}
    return metrics


def _tbill_growth(part: pl.DataFrame, initial: float) -> np.ndarray[Any, np.dtype[np.float64]]:
    days: list[date] = part["day"].to_list()
    yields = part["TBILL3M"].fill_null(strategy="forward").fill_null(0.0).to_numpy()
    values = [initial]
    for i in range(1, len(days)):
        accrual = yields[i - 1] / 100 * (days[i] - days[i - 1]).days / 365
        values.append(values[-1] * (1 + accrual))
    return np.array(values)
