"""Phase 2's account-level runs, from the unit ledgers `run.py` returns: P14 and P11 (§6.1),
D0 and D1 (§3.5; GP-18), K1 and K1-SOFI (§6.5), the gaps by year, name and strategy (GP-23 §6),
the capital ladder and GP-24's bootstrap. From the caches only.
"""

import math
from collections.abc import Mapping, Sequence
from datetime import date
from functools import cache
from itertools import pairwise
from typing import Any

import numpy as np

from research.greek_portfolio_construction.phase2 import (
    account,
    bootstrap,
    core,
    inputs,
    metrics,
    panel,
    sources,
)
from research.greek_portfolio_construction.phase2.account import Path, Sizing
from research.greek_portfolio_construction.phase2.engine import Book, Ledger, Level, Timing
from research.greek_portfolio_construction.phase2.run import (
    ACCOUNT_TOTAL,
    CAPITALS,
    CORES,
    RATE_KINDS,
    NameResult,
    account_columns,
    quick,
    window,
)
from research.greek_portfolio_construction.phase2.strategies import STRATEGIES

HEDGE_SHARES = (0.5, 1.0)  # D1-50, D1-100 (GP-18)
K1 = (("A2", "F"), ("B1", "TLT"), ("C1", "XSP"))  # §6.5, chosen before any result
K1_SOFI = (("A2", "SOFI"), ("B1", "TLT"), ("C1", "XSP"))
GAP_KINDS = (
    "data gap",
    "beyond the band",
    "no executable quote",
    "entry dropped",
    "liquidated stale",
    "quote rejected",
    "exit at natural",
    "exit not executable",
    "mark rejected",
)
# GP-25: the runs GP-24's bootstrap resamples, fixed before any result was read.
BOOT_TIMING = Timing.NEXT
BOOT_LEVELS = (Level.P50, Level.NATURAL)
BOOT_SIZINGS = (Sizing.CAPACITY, Sizing.RISK)
BOOT_CAPITALS = (3_000.0, 7_000.0)

Ledgers = Mapping[tuple[str, str, str, str], Ledger]  # (strategy, name, level, timing)


def episodes() -> dict[str, tuple[date, date]]:
    """§4's named episodes, fixed in config before any result (GP-25)."""
    return {k: (v[0], v[1]) for k, v in sources.config()["episodes"].items()}


def rates_on(days: Sequence[date], kind: str) -> list[float]:
    return [inputs.rate_on(d) if kind == "tbill" else 0.0 for d in days]


def _metrics(path: Path, start: float, days: Sequence[date]) -> dict[str, object]:
    return metrics.summary(
        path.days,
        path.equity,
        rates_on(days, "tbill"),
        path.committed,
        path.cycle_pnl,
        start,
        path.interest,
    )


def _plain(days: Sequence[date], equity: Sequence[float]) -> Path:
    p = Path()
    p.days, p.equity = list(days), list(equity)
    p.committed = [0.0] * len(days)
    return p


def passive(days: Sequence[date]) -> list[dict[str, Any]]:
    """P14 (all core) and P11 (core and $3,000 in cash), for each core and cash rate."""
    rows: list[dict[str, Any]] = []
    for kind in CORES:
        p14 = core.core_value(days, ACCOUNT_TOTAL, kind)
        for rate in RATE_KINDS:
            cash = core.cash_path(days, 3_000.0, rates_on(days, rate))
            p11 = [a + b for a, b in zip(core.core_value(days, 11_000.0, kind), cash, strict=True)]
            for acct, eq in (("P14", p14), ("P11", p11)):
                m = _metrics(_plain(days, eq), ACCOUNT_TOTAL, days)
                rows.append({"account": acct, "core": kind, "rate": rate, **m})
    return rows


def yearly_change(days: Sequence[date], values: Sequence[float]) -> dict[int, float]:
    """Each calendar year's change in dollars, from the previous year's last value."""
    out: dict[int, float] = {}
    prev: float | None = None
    base: dict[int, float] = {}
    for d, v in zip(days, values, strict=True):
        base.setdefault(d.year, prev if prev is not None else v)
        out[d.year] = v - base[d.year]
        prev = v
    return out


@cache
def _spots(name: str, days: tuple[date, ...]) -> tuple[float, ...]:
    x = inputs.load(name)
    out: list[float] = []
    last = math.nan
    for d in days:
        s = x.close_on(d)
        last = s if s is not None else last
        out.append(last)
    return tuple(out)


def spots(name: str, days: Sequence[date]) -> tuple[float, ...]:
    return _spots(name, tuple(days))


def hedge_runs(spy: NameResult) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """D0 against D1-50 and D1-100, for each fill variant, allocation, core and cash rate."""
    rows: list[dict[str, Any]] = []
    renewals: list[dict[str, Any]] = []
    for (sid, level, timing), ledger in spy.ledgers.items():
        if sid != "D1":
            continue
        spot = spots("SPY", ledger.days)
        for capital in CAPITALS:
            for kind in CORES:
                for rate in RATE_KINDS:
                    tag = {
                        "level": level,
                        "timing": timing,
                        "capital": capital,
                        "core": kind,
                        "rate": rate,
                    }
                    r, n = _hedge(ledger, spot, capital, kind, rate, tag)
                    rows += r
                    renewals += n
    return rows, renewals


def _hedge(
    ledger: Ledger, spot: Sequence[float], capital: float, kind: str, rate: str, tag: dict[str, Any]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    days = ledger.days
    rates = rates_on(days, rate)
    base = core.core_value(days, ACCOUNT_TOTAL - capital, kind)
    reserve = core.cash_path(days, capital, rates)
    d0 = [a + b for a, b in zip(base, reserve, strict=True)]
    d0m = quick(days, d0, ACCOUNT_TOTAL)
    d0_years = yearly_change(days, reserve)
    rows = [{"portfolio": "D0", **tag, **_prefixed(d0m, ""), **_drawdown(d0)}]
    renewals: list[dict[str, Any]] = []
    for share in HEDGE_SHARES:
        sleeve, ratios = core.hedged(ledger, base, capital, share, rates, kind, spot)
        acct = [a + b for a, b in zip(base, sleeve.equity, strict=True)]
        m = quick(days, acct, ACCOUNT_TOTAL)
        years = yearly_change(days, sleeve.equity)
        cost = {f"cost_{y}": d0_years[y] - years.get(y, 0.0) for y in d0_years}
        name = f"D1-{int(share * 100)}"
        rows.append(
            {"portfolio": name, **tag, **_prefixed(m, ""), **_drawdown(acct)}
            | {
                "cagr_vs_D0": _diff(m["cagr"], d0m["cagr"]),
                "mdd_vs_D0": _diff(m["max_drawdown"], d0m["max_drawdown"]),
            }
            | _ratio_stats(ratios)
            | cost
        )
        decided = [c.decided for c in ledger.cycles]
        renewals += [
            {
                "portfolio": name,
                **tag,
                "renewal": i,
                "decided": decided[i] if i < len(decided) else None,
                "achieved_ratio": r,
            }
            for i, r in enumerate(ratios)
        ]
    return rows, renewals


def _diff(a: float | None, b: float | None) -> float | None:
    return a - b if a is not None and b is not None else None


def _prefixed(m: Mapping[str, Any], prefix: str) -> dict[str, Any]:
    return {f"{prefix}{k}": v for k, v in m.items()}


def _drawdown(equity: Sequence[float]) -> dict[str, Any]:
    _, recovery, underwater, longest = metrics.drawdown(equity, equity[0])
    return {"recovery_sessions": recovery, "underwater_share": underwater, "longest": longest}


def _ratio_stats(ratios: Sequence[float]) -> dict[str, float | None]:
    if not ratios:
        return {"ratio_mean": None, "ratio_min": None, "ratio_max": None, "renewals_unhedged": 0}
    a = np.asarray(ratios)
    return {
        "ratio_mean": float(a.mean()),
        "ratio_min": float(a.min()),
        "ratio_max": float(a.max()),
        "renewals_unhedged": int((a == 0).sum()),
    }


# K1 and K1-SOFI (§6.5)


def component_ledgers(
    parts: Sequence[tuple[str, str]], start: date | None, ledgers: Ledgers
) -> dict[tuple[str, str, str, str], Ledger]:
    """Each component's ledgers: from `run.py`'s results, or rerun from `start` (K1-SOFI)."""
    cfg = sources.config()
    out: dict[tuple[str, str, str, str], Ledger] = {}
    for sid, name in parts:
        w = window(cfg, name)
        lo = max(w[0], start) if start else w[0]
        if lo == w[0]:
            out |= {k: v for k, v in ledgers.items() if k[0] == sid and k[1] == name}
            continue
        book = Book(name, panel.load(name), inputs.load(name), (lo, w[1]))
        for level in Level:
            for timing in Timing:
                led = STRATEGIES[sid](book, level, timing).run()
                out[(sid, name, level.value, timing.value)] = led
    return out


def combination(
    label: str, parts: Sequence[tuple[str, str]], ledgers: Ledgers
) -> dict[str, list[dict[str, Any]]]:
    """K1's rows (each component and the aggregate), its correlations, drawdown overlap and
    GP-24's bootstrap of the aggregate."""
    start = max(window(sources.config(), n)[0] for _, n in parts)
    comp = component_ledgers(parts, start, ledgers)
    out: dict[str, list[dict[str, Any]]] = {"rows": [], "corr": [], "overlap": [], "boot": []}
    cores: dict[str, list[float]] = {}
    for level in Level:
        for timing in Timing:
            legs = [comp[(sid, name, level.value, timing.value)] for sid, name in parts]
            days = _common_days(legs, start)
            if not cores:
                cores = {k: core.core_value(days, ACCOUNT_TOTAL, k) for k in CORES}
            for capital in CAPITALS:
                for sizing in Sizing:
                    for rate in RATE_KINDS:
                        tag = {
                            "combination": label,
                            "level": level.value,
                            "timing": timing.value,
                            "capital": capital,
                            "sizing": sizing.value,
                            "rate": rate,
                        }
                        paths = [
                            _clip(
                                account.run(led, capital / 3, sizing, rates_on(led.days, rate)),
                                days,
                            )
                            for led in legs
                        ]
                        r, c, o = _combine(tag, parts, paths, legs, days, capital, cores, rate)
                        out["rows"] += r
                        out["corr"] += c
                        out["overlap"] += o
                        if _boot_tag(tag):
                            agg = _aggregate(paths, days)
                            out["boot"].append(boot_path(tag, agg, capital))
    return out


def _common_days(legs: Sequence[Ledger], start: date) -> list[date]:
    common = set(legs[0].days)
    for led in legs[1:]:
        common &= set(led.days)
    return sorted(d for d in common if d >= start)


def _clip(path: Path, days: Sequence[date]) -> Path:
    keep = set(days)
    idx = [i for i, d in enumerate(path.days) if d in keep]
    out = Path()
    out.days = [path.days[i] for i in idx]
    out.equity = [path.equity[i] for i in idx]
    out.committed = [path.committed[i] for i in idx]
    out.units = [path.units[i] for i in idx]
    out.delta_shares = [path.delta_shares[i] for i in idx]
    # a dropped session's interest was still earned: it carries into the next kept session
    out.interest = [
        sum(path.interest[(idx[n - 1] + 1 if n else i) : i + 1]) for n, i in enumerate(idx)
    ]
    out.cycle_pnl, out.cycle_units, out.zero_units = (
        path.cycle_pnl,
        path.cycle_units,
        path.zero_units,
    )
    return out


def _combine(
    tag: dict[str, Any],
    parts: Sequence[tuple[str, str]],
    paths: Sequence[Path],
    legs: Sequence[Ledger],
    days: Sequence[date],
    capital: float,
    cores: Mapping[str, list[float]],
    rate: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    agg = _aggregate(paths, days)
    rows: list[dict[str, Any]] = []
    for (sid, name), p, led in zip(parts, paths, legs, strict=True):
        m = _metrics(p, capital / 3, days)
        rows.append({**tag, "component": f"{sid} {name}", **m} | _exposure(sid, name, p, led))
    m = _metrics(agg, capital, days)
    extra = account_columns(agg, capital, cores) if rate == "tbill" else {}
    rows.append({**tag, "component": "aggregate", **m, **extra} | _stress_overlap(paths, legs))
    if rate != "tbill":
        return rows, [], []
    return rows, _correlations(tag, parts, paths), _overlap(tag, parts, paths)


def _aggregate(paths: Sequence[Path], days: Sequence[date]) -> Path:
    out = Path()
    out.days = list(days)
    out.equity = [sum(p.equity[i] for p in paths) for i in range(len(days))]
    out.committed = [sum(p.committed[i] for p in paths) for i in range(len(days))]
    for j, p in enumerate(paths):
        out.cycle_pnl |= {j * 1_000_000 + k: v for k, v in p.cycle_pnl.items()}
    out.zero_units = sum(p.zero_units for p in paths)
    return out


def _exposure(sid: str, name: str, path: Path, ledger: Ledger) -> dict[str, float]:
    """The component's dollar delta and its Greek P&L, at the sized units."""
    spot = spots(name, path.days)
    dd = [n * s for n, s in zip(path.delta_shares, spot, strict=True) if math.isfinite(s)]
    index = {d: i for i, d in enumerate(ledger.days)}
    rows = [index[d] for d in path.days]
    out = {
        "dollar_delta_mean": float(np.mean(dd)) if dd else 0.0,
        "dollar_delta_min": float(np.min(dd)) if dd else 0.0,
        "dollar_delta_max": float(np.max(dd)) if dd else 0.0,
    }
    for greek in ("delta", "gamma", "theta", "vega"):
        series = getattr(ledger, f"a_{greek}")
        out[f"pnl_{greek}"] = sum(series[i] * n for i, n in zip(rows, path.units, strict=True))
    return out


def _stress_overlap(paths: Sequence[Path], legs: Sequence[Ledger]) -> dict[str, float]:
    """The open positions' entry stress losses, summed across components each day: an upper
    bound on the same-scenario loss, since each is its own worst case on the grid."""
    per: list[list[float]] = []
    for p, led in zip(paths, legs, strict=True):
        index = {d: i for i, d in enumerate(led.days)}
        s: list[float] = []
        for d, n in zip(p.days, p.units, strict=True):
            o = led.owner[index[d]]
            s.append(n * led.cycles[o].stress if o >= 0 else 0.0)
        per.append(s)
    total = [sum(x) for x in zip(*per, strict=True)]
    return {
        "stress_combined_max": max(total) if total else 0.0,
        "stress_sum_of_maxima": sum(max(s) if s else 0.0 for s in per),
    }


def _correlations(
    tag: dict[str, Any], parts: Sequence[tuple[str, str]], paths: Sequence[Path]
) -> list[dict[str, Any]]:
    days = paths[0].days
    windows = {"overall": (days[0], days[-1]), **episodes()}
    out: list[dict[str, Any]] = []
    for i in range(len(paths)):
        for j in range(i + 1, len(paths)):
            for regime, (lo, hi) in windows.items():
                pair = {**tag, "a": " ".join(parts[i]), "b": " ".join(parts[j]), "regime": regime}
                out.append(pair | _corr(paths[i], paths[j], lo, hi))
    return out


def _ex_cash(path: Path, idx: Sequence[int]) -> list[float]:
    """The equity less the cash interest earned since the window's start: two sleeves idle in
    cash would otherwise correlate perfectly on the interest alone."""
    out: list[float] = []
    earned = 0.0
    for n, k in enumerate(idx):
        if n:
            earned += path.interest[k] if k < len(path.interest) else 0.0
        out.append(path.equity[k] - earned)
    return out


def _corr(a: Path, b: Path, lo: date, hi: date) -> dict[str, float | None]:
    """§6.5's correlations, of returns in excess of the cash rate (an idle sleeve has none)."""
    idx = [k for k, d in enumerate(a.days) if lo <= d <= hi]
    if len(idx) < 3:
        return {"daily": None, "weekly": None, "sessions": len(idx)}
    ea, eb = _ex_cash(a, idx), _ex_cash(b, idx)
    ds = [a.days[k] for k in idx]
    return {
        "daily": _pearson(metrics.returns(ea), metrics.returns(eb)),
        "weekly": _pearson(
            metrics.period_returns(ea, ds, metrics.WEEK),
            metrics.period_returns(eb, ds, metrics.WEEK),
        ),
        "sessions": len(idx),
    }


FLAT = 1e-12  # a return series this flat is rounding noise (an idle sleeve), not a return


def _pearson(x: np.ndarray, y: np.ndarray) -> float | None:  # pyright: ignore[reportMissingTypeArgument, reportUnknownParameterType]
    if x.size < 3 or float(np.std(x)) < FLAT or float(np.std(y)) < FLAT:
        return None
    return float(np.corrcoef(x, y)[0, 1])


def _underwater(equity: Sequence[float]) -> list[bool]:
    peak, out = -math.inf, list[bool]()
    for e in equity:
        peak = max(peak, e)
        out.append(e < peak - 1e-9)
    return out


def _overlap(
    tag: dict[str, Any], parts: Sequence[tuple[str, str]], paths: Sequence[Path]
) -> list[dict[str, Any]]:
    """The share of each component's drawdown days another component spent in drawdown too."""
    under = [_underwater(p.equity) for p in paths]
    out: list[dict[str, Any]] = []
    for i, ui in enumerate(under):
        days_i = sum(ui)
        for j, uj in enumerate(under):
            if i == j:
                continue
            both = sum(1 for a, b in zip(ui, uj, strict=True) if a and b)
            out.append(
                {
                    **tag,
                    "component": " ".join(parts[i]),
                    "other": " ".join(parts[j]),
                    "drawdown_days": days_i,
                    "share_also_down": both / days_i if days_i else None,
                }
            )
    return out


# Gaps (GP-23 §6)


def gaps(events: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Gap events counted by strategy, name, year, kind and fill variant, with each episode's."""
    eps = episodes()
    counts: dict[tuple[Any, ...], int] = {}
    for e in events:
        if e["kind"] not in GAP_KINDS:
            continue
        d: date = e["day"]
        ep = next((k for k, (lo, hi) in eps.items() if lo <= d <= hi), "")
        key = (e["strategy"], e["name"], e["level"], e["timing"], d.year, ep, e["kind"])
        counts[key] = counts.get(key, 0) + 1
    cols = ("strategy", "name", "level", "timing", "year", "episode", "kind")
    return [dict(zip(cols, k, strict=True)) | {"count": n} for k, n in sorted(counts.items())]


# The capital ladder and GP-24's bootstrap


def ladder(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """The incremental return and risk of each step up in the allocation (GP-24)."""
    by: dict[tuple[Any, ...], dict[float, Mapping[str, Any]]] = {}
    for r in rows:
        if r["rate"] != "tbill":
            continue
        key = (r["strategy"], r["name"], r["level"], r["timing"], r["sizing"])
        by.setdefault(key, {})[r["capital"]] = r
    out: list[dict[str, Any]] = []
    for key, caps in sorted(by.items()):
        steps = sorted(caps)
        for lo, hi in pairwise(steps):
            a, b = caps[lo], caps[hi]
            out.append(
                dict(zip(("strategy", "name", "level", "timing", "sizing"), key, strict=True))
                | {
                    "from": lo,
                    "to": hi,
                    "added_pnl": b["pnl"] - a["pnl"],
                    "return_on_added": (b["pnl"] - a["pnl"]) / (hi - lo),
                    "cagr_change": b["cagr"] - a["cagr"],
                    "mdd_change": b["max_drawdown"] - a["max_drawdown"],
                    "worst_week_dollars_change": b["worst_week"] * hi - a["worst_week"] * lo,
                }
            )
    return out


def eligible(days: Sequence[date]) -> bool:
    """GP-24: at least 36 months that include a whole stress episode."""
    months = (days[-1].year - days[0].year) * 12 + days[-1].month - days[0].month
    spans = any(days[0] <= lo and hi <= days[-1] for lo, hi in episodes().values())
    return months >= bootstrap.MIN_MONTHS and spans


def boot_path(tag: Mapping[str, Any], path: Path, start: float) -> dict[str, Any]:
    """The run's daily returns from its starting capital, ended at its ruin if it was ruined
    (the −100% return is kept, so the resampling can draw it; GP-26)."""
    row = {**tag, "eligible": eligible(path.days)}
    hist = metrics.milestones(path.days, path.equity, bootstrap.MILESTONES)
    if not row["eligible"]:
        return row | hist
    eq, ruin = metrics.absorb(path.equity)
    daily = metrics.returns([start, *(eq if ruin is None else eq[: ruin + 1])]).tolist()
    return row | hist | {"history_ruined": ruin is not None} | bootstrap.simulate(daily, start)


def _boot_variant(sid: str, level: str, timing: str) -> bool:
    if sid == "A0":
        return True  # A0 has one variant: shares at the close
    return timing == BOOT_TIMING.value and level in {lv.value for lv in BOOT_LEVELS}


def _boot_tag(tag: Mapping[str, Any]) -> bool:
    return (
        tag["rate"] == "tbill"
        and _boot_variant("", tag["level"], tag["timing"])
        and tag["capital"] in BOOT_CAPITALS
        and tag["sizing"] in {z.value for z in BOOT_SIZINGS}
    )


def bootstrap_rows(ledgers: Ledgers) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for (sid, name, level, timing), led in sorted(ledgers.items()):
        if sid == "D1" or not _boot_variant(sid, level, timing):
            continue
        rates = rates_on(led.days, "tbill")
        for capital in BOOT_CAPITALS:
            for sizing in BOOT_SIZINGS:
                path = account.run(led, capital, sizing, rates)
                tag = {
                    "strategy": sid,
                    "name": name,
                    "level": level,
                    "timing": timing,
                    "capital": capital,
                    "sizing": sizing.value,
                }
                out.append(boot_path(tag, path, capital))
    return out
