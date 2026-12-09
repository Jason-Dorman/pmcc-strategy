"""Phase 2's runs (SPEC §3 to §7; GP-23 §7; GP-24), from the caches only.

For each (strategy, name), each execution level and fill timing, the unit ledger is simulated
once; each allocation, sizing and cash-rate scenario then sizes it (`account.py`). A process
per name. Everything written is generated; nothing is hand-edited.
"""

from collections.abc import Iterable, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any, final

import polars as pl

from research.greek_portfolio_construction.phase2 import (
    account,
    benchmarks,
    bootstrap,
    core,
    engine,
    inputs,
    metrics,
    panel,
    sources,
)
from research.greek_portfolio_construction.phase2.account import Sizing
from research.greek_portfolio_construction.phase2.engine import Book, Ledger, Level, Timing
from research.greek_portfolio_construction.phase2.sim import Sim
from research.greek_portfolio_construction.phase2.strategies import STRATEGIES

CAPITALS = (3_000.0, 5_000.0, 7_000.0, 9_000.0, 11_000.0)  # §6.1's options allocations
RATE_KINDS = ("tbill", "zero")  # GP-16


def suites(cfg: Mapping[str, Any]) -> dict[str, tuple[str, ...]]:
    g = cfg["groups"]
    every = tuple(sorted({n for k in "ABCD" for n in g[k]}))
    return {
        "A0": every,
        "A1": tuple(g["A"]),
        "A1w": tuple(g["A"]),
        "A1h": tuple(g["A"]),
        "A4": tuple(g["A"]),
        "A4w": tuple(g["A"]),
        "A4h": tuple(g["A"]),
        "A2": tuple(g["A"]),
        "A3": tuple(g["A"]),
        "A5": tuple(g["A"]),
        "A6": tuple(g["A"]),
        "B1": tuple(g["B"]),
        "B1r": tuple(g["B"]),
        "B2": tuple(g["B"]),
        "C1": tuple(g["C"]),
        "C2": tuple(g["C"]),
        "D1": tuple(g["D"]),
    }


def window(cfg: Mapping[str, Any], name: str) -> tuple[date, date]:
    """The window, from the name's listing where later (SOFI: SPEC §4)."""
    w = cfg["window"]
    return max(w["start"], cfg.get("listed_from", {}).get(name, w["start"])), w["end"]


CORES = ("SPY", "6040")
ACCOUNT_TOTAL = 14_000.0  # §6.1


def quick(days: Sequence[date], equity: Sequence[float], start: float) -> dict[str, float | None]:
    """CAGR, maximum drawdown and final value: the account and benchmark columns."""
    years = max((days[-1] - days[0]).days / 365.25, 1e-9)
    final = metrics.absorb(equity)[0][-1]
    mdd = metrics.drawdown(equity, start)[0]
    cagr = metrics.cagr_of(final, start, years)
    return {
        "cagr": cagr,
        "max_drawdown": mdd,
        "final": final,
        "calmar": cagr / mdd if mdd >= metrics.CALMAR_FLOOR else None,
    }


def account_columns(
    path: account.Path, capital: float, cores: Mapping[str, list[float]]
) -> dict[str, Any]:
    """The whole account: the core of (14,000 − the sleeve) beside the sleeve (§6.2)."""
    out: dict[str, Any] = {}
    for kind, base in cores.items():
        scale = (ACCOUNT_TOTAL - capital) / ACCOUNT_TOTAL
        total = [scale * c + e for c, e in zip(base, path.equity, strict=True)]
        for k, v in quick(path.days, total, ACCOUNT_TOTAL).items():
            out[f"acct_{kind}_{k}"] = v
        out[f"acct_{kind}_vs_P14"] = total[-1] - base[-1]
    return out


def benchmark_columns(
    path: account.Path, ledger: Ledger, book: Book, rates: list[float], capital: float
) -> dict[str, Any]:
    x = book.x
    dd = [n * x.close[x.index(d)] for n, d in zip(path.delta_shares, path.days, strict=True)]
    pit = benchmarks.point_in_time(path.days, x, dd, ledger.owner, rates, capital)
    spy = benchmarks.in_spy(path.days, x, dd, ledger.owner, rates, capital)
    full = benchmarks.full_period(path.days, x, dd, rates, capital)
    held = benchmarks.hold(path.days, x, rates, capital)
    out: dict[str, Any] = {
        "avg_dollar_delta_per_equity": float(
            sum(a / e for a, e in zip(dd, path.equity, strict=True) if e > 0) / len(dd)
        )
    }
    for tag, series in (("pit", pit), ("pit_spy", spy), ("full", full), ("hold", held)):
        for k, v in quick(path.days, series, capital).items():
            out[f"bench_{tag}_{k}"] = v
    return out


def versus(
    m: Mapping[str, Any], extra: Mapping[str, Any], spy: Sequence[float], capital: float
) -> dict[str, Any]:
    """The strategy's CAGR less each comparison's, all on the run's own dates (GP-26): cash at
    the T-bill, the point-in-time exposure-matched path, buy-and-hold of the underlying, and SPY
    (total return) held throughout."""
    if "bench_pit_cagr" not in extra:
        return {}
    lo, hi = date.fromisoformat(str(m["window_start"])), date.fromisoformat(str(m["window_end"]))
    years = max((hi - lo).days / 365.25, 1e-9)
    bench = {
        "pit": extra["bench_pit_cagr"],
        "hold": extra["bench_hold_cagr"],
        "spy": metrics.cagr_of(spy[-1] * capital / spy[0], capital, years),
    }
    out: dict[str, Any] = {"bench_spy_cagr": bench["spy"]}
    for tag, v in bench.items():
        out[f"cagr_vs_{tag}"] = float(m["cagr"]) - float(v)  # pyright: ignore[reportArgumentType]
    return out


def rates_for(book: Book, kind: str) -> list[float]:
    return [book.rate(d) if kind == "tbill" else 0.0 for d in book.sessions]


@final
@dataclass(slots=True)
class NameResult:
    name: str
    rows: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])
    cycles: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])
    events: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])
    attribution: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])
    curves: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])
    boot: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])
    resolutions: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])
    reconcile: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])
    ledgers: dict[tuple[str, str, str], Ledger] = field(
        default_factory=dict[tuple[str, str, str], Ledger]
    )


def attribution(ledger: Ledger) -> dict[str, float]:
    """Per-unit P&L split over the run (§7.1): each cycle held one unit."""
    total = sum(sum(f.values()) for f in ledger.flow) + ledger.value[-1]
    parts = {
        "delta": sum(ledger.a_delta),
        "gamma": sum(ledger.a_gamma),
        "theta": sum(ledger.a_theta),
        "vega": sum(ledger.a_vega),
        "execution": sum(ledger.execution),
        "commission": sum(ledger.commission),
        "carry": sum(ledger.carry),
    }
    held = sum(1 for o in ledger.owner if o >= 0)
    return {
        "unit_pnl": total,
        **parts,
        "residual": total - sum(parts.values()),
        "premium": sum(ledger.premium),
        "stale_share": sum(1 for s in ledger.stale if s) / held if held else 0.0,
        "positions": len(ledger.cycles),
    }


def month_ends(days: Sequence[date], equity: Sequence[float]) -> list[tuple[date, float]]:
    return [(days[i], equity[i]) for i in metrics.period_ends(days, metrics.MONTH)]


def sized_rows(
    sid: str, name: str, level: Level, timing: Timing, ledger: Ledger, book: Book, out: NameResult
) -> None:
    cores = {k: core.core_value(book.sessions, ACCOUNT_TOTAL, k) for k in CORES}
    episodes = {k: (v[0], v[1]) for k, v in sources.config()["episodes"].items()}
    for kind in RATE_KINDS:
        rates = rates_for(book, kind)
        for capital in CAPITALS:
            for sizing in Sizing:
                path = account.run(ledger, capital, sizing, rates)
                extra = account_columns(path, capital, cores) if kind == "tbill" else {}
                if kind == "tbill":
                    extra |= benchmark_columns(path, ledger, book, rates, capital)
                m = metrics.summary(
                    path.days,
                    path.equity,
                    rates_for(book, "tbill"),
                    path.committed,
                    path.cycle_pnl,
                    capital,
                    path.interest,
                )
                m |= extra | versus(m, extra, cores["SPY"], capital)
                key = {"strategy": sid, "name": name, "level": level.value, "timing": timing.value,
                       "rate": kind, "capital": capital, "sizing": sizing.value}  # fmt: skip
                years = metrics.by_year(path.days, path.equity, capital)
                eps = {
                    f"ep_{k}": metrics.window_return(path.days, path.equity, lo, hi)
                    for k, (lo, hi) in episodes.items()
                }
                out.rows.append(
                    {**key, **m, "zero_unit_cycles": path.zero_units}
                    | metrics.milestones(path.days, path.equity, bootstrap.MILESTONES)
                    | {f"y{y}": v for y, v in years.items()}
                    | eps
                )
                if kind == "tbill":
                    for d, e in month_ends(path.days, path.equity):
                        out.curves.append({**key, "day": d, "equity": e})


def variants(sid: str) -> list[tuple[Level, Timing]]:
    """A0 trades shares at the close only, so one variant; A1h fills on its bar (same-close
    stands for the bar's own quote); options run all eight."""
    if sid == "A0":
        return [(Level.MID, Timing.SAME)]
    if sid in BAR_FILLED:
        return [(level, Timing.SAME) for level in Level]
    return [(level, timing) for level in Level for timing in Timing]


# GP-23 §3: the hourly forms, and the daily forms beside them, over the hourly window only. A1
# and A4 themselves run over the whole window since step 3 (GP-26).
HOURLY_WINDOW = frozenset({"A1w", "A1h", "A4w", "A4h"})


BAR_FILLED = frozenset({"A1h", "A4h"})


def book_for(sid: str, name: str, base: Book, cfg: Mapping[str, Any]) -> Book | None:
    """The run's book: the whole window, or the hourly window for A1h, A4h and their daily
    counterparts A1w and A4w (None without hourly bars)."""
    if sid not in HOURLY_WINDOW:
        return base
    from research.greek_portfolio_construction.phase2 import hourlysim

    first = hourlysim.bars(name).first()
    if first is None:
        return None
    return base.narrowed((first, cfg["window"]["end"]))


def run_name(name: str) -> NameResult:
    cfg = sources.config()
    out = NameResult(name)
    book = Book(name, panel.load(name), inputs.load(name), window(cfg, name))
    for sid, names in suites(cfg).items():
        b = book_for(sid, name, book, cfg) if name in names else None
        if b is None:
            continue
        for level, timing in variants(sid):
            ledger = registry()[sid](b, level, timing).run()
            out.ledgers[(sid, level.value, timing.value)] = ledger
            tag = {"strategy": sid, "name": name, "level": level.value, "timing": timing.value}
            out.attribution.append({**tag, **attribution(ledger)})
            out.cycles += [{**tag, **_cycle(c)} for c in ledger.cycles]
            out.events += [{**tag, **e} for e in ledger.events]
            out.resolutions += [{**tag, **e} for e in ledger.resolutions]
            if sid != "D1":
                sized_rows(sid, name, level, timing, ledger, b, out)
    from research.greek_portfolio_construction.phase2 import portfolios

    if name in cfg["groups"]["A"]:
        from research.greek_portfolio_construction.phase2 import hourlysim

        out.reconcile = hourlysim.reconcile(name, book.q)
    keyed = {(s, name, lv, t): led for (s, lv, t), led in out.ledgers.items()}
    out.boot = portfolios.bootstrap_rows(keyed)
    return out


def registry() -> dict[str, type[Sim]]:
    from research.greek_portfolio_construction.phase2.hourlysim import (
        HourlyPMCC,
        HourlyWeeklyWheel,
    )

    return STRATEGIES | {"A1h": HourlyWeeklyWheel, "A4h": HourlyPMCC}


def _cycle(c: engine.Cycle) -> dict[str, Any]:
    d = asdict(c)
    d["flags"] = "; ".join(c.flags)
    return d


def names(cfg: Mapping[str, Any]) -> list[str]:
    return sorted({n for ns in suites(cfg).values() for n in ns})


def run_all(workers: int = 4, only: Iterable[str] | None = None) -> list[NameResult]:
    cfg = sources.config()
    todo = list(only) if only else names(cfg)
    for n in todo:
        panel.load(n, rebuild=True)
    with ProcessPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(run_name, todo))


def frame(rows: list[dict[str, Any]]) -> pl.DataFrame:
    return pl.DataFrame(rows, infer_schema_length=None) if rows else pl.DataFrame()
