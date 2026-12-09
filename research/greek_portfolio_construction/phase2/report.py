"""`results/summary.md`: the run's tables, generated from `results/` (never hand-edited).

Every table states the slice it shows. The full matrix (every level, timing, allocation,
sizing and cash rate) is in `runs.parquet`; nothing here is "the" result (§5.1).
"""

from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import polars as pl

RESULTS = Path(__file__).resolve().parent / "results"
HEAD_CAPITAL = 7_000.0  # M7, the middle allocation, for the headline tables
LEVELS = ("mid", "p25", "p50", "natural")


def _fmt(v: Any, kind: str) -> str:
    if v is None:
        return "-"
    if kind == "pct":
        return f"{v * 100:.1f}%"
    if kind == "num":
        return f"{v:,.2f}"
    if kind == "usd":
        return f"${v:,.0f}"
    return str(v)


def table(frame: pl.DataFrame, cols: Sequence[tuple[str, str, str]]) -> list[str]:
    """Markdown rows: (column, header, format) for each column."""
    if frame.is_empty():
        return ["(no rows)", ""]
    out = ["| " + " | ".join(h for _, h, _ in cols) + " |", "|" + " --- |" * len(cols)]
    for row in frame.iter_rows(named=True):
        out.append("| " + " | ".join(_fmt(row.get(c), k) for c, _, k in cols) + " |")
    return [*out, ""]


def _read(name: str) -> pl.DataFrame:
    p = RESULTS / name
    if not p.exists():
        return pl.DataFrame()
    return pl.read_parquet(p) if p.suffix == ".parquet" else pl.read_csv(p, try_parse_dates=True)


def headline(runs: pl.DataFrame, sizing: str, level: str) -> pl.DataFrame:
    return runs.filter(
        (pl.col("rate") == "tbill")
        & (pl.col("capital") == HEAD_CAPITAL)
        & (pl.col("sizing") == sizing)
        & ((pl.col("level") == level) | (pl.col("strategy") == "A0"))
        & ((pl.col("timing") == "next-session") | pl.col("strategy").is_in(["A0", "A1h", "A4h"]))
    ).sort("strategy", "name")


HEAD_COLS = (
    ("strategy", "Strategy", "str"),
    ("name", "Name", "str"),
    ("cagr", "CAGR", "pct"),
    ("max_drawdown", "Max DD", "pct"),
    ("calmar", "Calmar", "num"),
    ("sharpe", "Sharpe", "num"),
    ("profitable_months", "Months +", "pct"),
    ("win_rate", "Trades +", "pct"),
    ("roll12m_worst", "Worst 12m", "pct"),
    ("return_on_committed", "On committed", "pct"),
    ("capital_use_avg", "Capital used", "pct"),
    ("zero_unit_cycles", "No-fit cycles", "str"),
    ("bench_pit_cagr", "Bench (same name)", "pct"),
    ("acct_SPY_cagr", "Account CAGR", "pct"),
    ("acct_SPY_vs_P14", "Account vs P14", "usd"),
)


def levels_table(runs: pl.DataFrame, sizing: str) -> pl.DataFrame:
    """CAGR at each level and timing, side by side (§5.1: all four levels reported)."""
    f = runs.filter(
        (pl.col("rate") == "tbill")
        & (pl.col("capital") == HEAD_CAPITAL)
        & (pl.col("sizing") == sizing)
        & (pl.col("strategy") != "A0")
    )
    f = f.with_columns((pl.col("level") + " " + pl.col("timing").str.slice(0, 4)).alias("v"))
    return f.pivot(on="v", index=["strategy", "name"], values="cagr").sort("strategy", "name")


def attribution_table(attr: pl.DataFrame) -> pl.DataFrame:
    return attr.filter(
        (pl.col("level") == "natural")
        & ((pl.col("timing") == "next-session") | pl.col("strategy").is_in(["A0", "A1h", "A4h"]))
    ).sort("strategy", "name")


ATTR_COLS = (
    ("strategy", "Strategy", "str"),
    ("name", "Name", "str"),
    ("positions", "Positions", "str"),
    ("unit_pnl", "Unit P&L", "usd"),
    ("delta", "Delta", "usd"),
    ("gamma", "Gamma", "usd"),
    ("theta", "Theta", "usd"),
    ("vega", "Vega", "usd"),
    ("execution", "Execution", "usd"),
    ("commission", "Commission", "usd"),
    ("carry", "Carry", "usd"),
    ("residual", "Residual", "usd"),
    ("stale_share", "Stale days", "pct"),
)


def episodes_table(runs: pl.DataFrame) -> pl.DataFrame:
    eps = [c for c in runs.columns if c.startswith("ep_")]
    return headline(runs, "risk-reinvest", "natural").select("strategy", "name", *eps)


def gaps_table(gaps: pl.DataFrame) -> pl.DataFrame:
    if gaps.is_empty():
        return gaps
    f = gaps.filter((pl.col("level") == "natural") & (pl.col("timing") == "next-session"))
    return f.pivot(on="year", index=["strategy", "kind"], values="count", aggregate_function="sum")


def _section(title: str, note: str, body: list[str]) -> list[str]:
    return [f"## {title}", "", note, "", *body]


def build() -> str:
    runs = _read("local/runs.parquet")
    sections: list[Callable[[], list[str]]] = [
        lambda: _section(
            "1. Headline: next-session, p50, risk-budgeted and reinvesting",
            f"${HEAD_CAPITAL:,.0f} allocation (M7), T-bill cash. A0 holds shares; A1h fills on its "
            "hourly bar. 'Bench (same name)' is the point-in-time exposure-matched benchmark; "
            "'Account' adds the SPY core of $7,000; 'vs P14' is its final value less P14's.",
            table(headline(runs, "risk-reinvest", "p50"), HEAD_COLS),
        ),
        lambda: _section(
            "2. The same at natural fills",
            "As §1, at the natural level (buy at the ask, sell at the bid).",
            table(headline(runs, "risk-reinvest", "natural"), HEAD_COLS),
        ),
        lambda: _section(
            "3. One unit at natural fills",
            "One contract (100 shares for A0), where the allocation affords it.",
            table(headline(runs, "one", "natural"), HEAD_COLS),
        ),
        lambda: _section(
            "4. Capacity, reinvesting, at natural fills",
            "The most whole units the allocation supports, re-sized on current equity.",
            table(headline(runs, "capacity-reinvest", "natural"), HEAD_COLS),
        ),
        lambda: _section(
            "5. CAGR by execution level and timing",
            "Risk-budgeted, reinvesting, $7,000, T-bill.",
            _pivot(levels_table(runs, "risk-reinvest")),
        ),
        lambda: _section(
            "6. Greek attribution per unit",
            "One unit per cycle over the run, natural fills, next-session (A1h on its bar).",
            table(attribution_table(_read("attribution.csv")), ATTR_COLS),
        ),
        lambda: _section(
            "7. Episodes",
            "Return over each named episode (SPEC §4; config), as §2's runs.",
            _pivot(episodes_table(runs)),
        ),
        lambda: _section(
            "8. Data gaps by year",
            "Gap events by strategy and kind, natural and next-session runs (GP-23 §6); all "
            "variants are in gaps.csv.",
            _pivot(gaps_table(_read("local/gaps.csv"))),
        ),
        *ACCOUNT_SECTIONS,
    ]
    lines = [
        "# GPC-01 Phase 2: summary",
        "",
        "Generated by `just gpc2 run` from `results/`; never hand-edited. The full matrix and "
        "the trade-level files are in the gitignored `results/local/` (SPEC GP-25).",
        "",
    ]
    for s in sections:
        lines += s()
    return "\n".join(lines)


def _pivot(frame: pl.DataFrame) -> list[str]:
    if frame.is_empty():
        return ["(no rows)", ""]
    cols: list[tuple[str, str, str]] = []
    for c in frame.columns:
        kind = "pct" if frame[c].dtype.is_float() else "str"
        cols.append((c, c, kind))
    return table(frame, cols)


def write() -> Path:
    path = RESULTS / "summary.md"
    with path.open("w", encoding="utf-8", newline="\n") as f:
        f.write(build().rstrip("\n") + "\n")  # exactly one final newline (end-of-file-fixer)
    return path


NAT_NEXT = (pl.col("level") == "natural") & (pl.col("timing") == "next-session")


def passive_table() -> list[str]:
    cols = (("account", "Account", "str"), ("core", "Core", "str"), ("rate", "Cash", "str"),
            ("cagr", "CAGR", "pct"), ("max_drawdown", "Max DD", "pct"),
            ("calmar", "Calmar", "num"), ("final", "Final", "usd"))  # fmt: skip
    return table(_read("passive.csv"), cols)


def hedge_table() -> list[str]:
    f = _read("hedge.csv")
    if f.is_empty():
        return ["(no rows)", ""]
    costs = [c for c in f.columns if c.startswith("cost_")]
    f = f.filter(NAT_NEXT & (pl.col("rate") == "tbill")).with_columns(
        pl.mean_horizontal(costs).alias("cost_a_year") if costs else pl.lit(None).alias("x")
    )
    cols = (("portfolio", "Portfolio", "str"), ("core", "Core", "str"),
            ("capital", "Allocation", "usd"), ("cagr", "CAGR", "pct"),
            ("max_drawdown", "Max DD", "pct"), ("recovery_sessions", "Recovery (sessions)", "str"),
            ("cagr_vs_D0", "CAGR vs D0", "pct"), ("mdd_vs_D0", "Max DD vs D0", "pct"),
            ("ratio_mean", "Mean ratio", "num"), ("renewals_unhedged", "Unhedged renewals", "str"),
            ("cost_a_year", "Protection cost a year", "usd"))  # fmt: skip
    return table(f.sort("core", "capital", "portfolio"), cols)


def combo_table(label: str) -> list[str]:
    f = _read(f"local/{label}_rows.csv")
    if f.is_empty():
        return ["(no rows)", ""]
    f = f.filter(NAT_NEXT & (pl.col("rate") == "tbill") & (pl.col("capital") == HEAD_CAPITAL))
    cols = (("sizing", "Sizing", "str"), ("component", "Component", "str"),
            ("cagr", "CAGR", "pct"), ("max_drawdown", "Max DD", "pct"),
            ("calmar", "Calmar", "num"), ("profitable_months", "Months +", "pct"),
            ("dollar_delta_mean", "Mean $ delta", "usd"), ("pnl_vega", "Vega P&L", "usd"),
            ("stress_combined_max", "Stress (sum, max)", "usd"),
            ("acct_SPY_cagr", "Account CAGR", "pct"))  # fmt: skip
    return table(f.sort("sizing", "component"), cols)


def corr_table(label: str) -> list[str]:
    f = _read(f"local/{label}_corr.csv")
    if f.is_empty():
        return ["(no rows)", ""]
    f = f.filter(
        NAT_NEXT & (pl.col("capital") == HEAD_CAPITAL) & (pl.col("sizing") == "risk-reinvest")
    )
    cols = (("a", "A", "str"), ("b", "B", "str"), ("regime", "Regime", "str"),
            ("daily", "Daily corr", "num"), ("weekly", "Weekly corr", "num"),
            ("sessions", "Sessions", "str"))  # fmt: skip
    return table(f, cols)


def boot_table() -> list[str]:
    f = _read("bootstrap.csv")
    if f.is_empty():
        return ["(no rows)", ""]
    f = f.filter((pl.col("level") == "natural") | (pl.col("strategy") == "A0"))
    cols = [("strategy", "Strategy", "str"), ("name", "Name", "str"),
            ("capital", "Start", "usd"), ("sizing", "Sizing", "str"),
            ("eligible", "Eligible", "str")]  # fmt: skip
    for m in (10_000, 25_000, 50_000, 100_000):
        cols += [(f"m{m}_p_not_reached", f"P(no ${m // 1000}k)", "pct"),
                 (f"m{m}_years_p50", f"${m // 1000}k median yrs", "num")]  # fmt: skip
    cols += [("dd25_from_peak", "P(−25% from peak)", "pct"),
             ("dd50_from_peak", "P(−50% from peak)", "pct"),
             ("below_50pct_start", "P(< half the start)", "pct")]  # fmt: skip
    return table(f.sort("strategy", "name", "capital", "sizing"), cols)


def ladder_table() -> list[str]:
    f = _read("local/capital_ladder.csv")
    if f.is_empty():
        return ["(no rows)", ""]
    f = f.filter(NAT_NEXT & (pl.col("sizing") == "risk-reinvest"))
    f = f.with_columns(pl.format("{}→{}", pl.col("from"), pl.col("to")).alias("step"))
    return _pivot(f.pivot(on="step", index=["strategy", "name"], values="return_on_added"))


def a1_table(runs: pl.DataFrame) -> list[str]:
    f = runs.filter(
        pl.col("strategy").is_in(["A1", "A1h", "A4", "A4h"])
        & (pl.col("rate") == "tbill")
        & (pl.col("capital") == HEAD_CAPITAL)
        & (pl.col("sizing") == "one")
        & (pl.col("timing") == "same-close")
    )
    cols = (("strategy", "Strategy", "str"), ("name", "Name", "str"),
            ("level", "Level", "str"), ("pnl", "P&L", "usd"), ("positions", "Positions", "str"),
            ("win_rate", "Trades +", "pct"), ("max_drawdown", "Max DD", "pct"))  # fmt: skip
    return table(f.sort("name", "level", "strategy"), cols)


def resolution_table() -> list[str]:
    f = _read("local/assignment_resolution.csv")
    if f.is_empty():
        return ["(no rows)", ""]
    g = f.group_by("strategy", "name", "same_expiry").agg(
        pl.len().alias("n"),
        (pl.col("close_minus_exercise") > 0).mean().alias("close_better"),
        pl.col("close_minus_exercise").mean().alias("mean_edge"),
        pl.col("lost_extrinsic").mean().alias("lost_extrinsic"),
        pl.col("financing_day").mean().alias("financing_day"),
    )
    cols = (("strategy", "Strategy", "str"), ("name", "Name", "str"),
            ("same_expiry", "Same expiry", "str"), ("n", "Assignments", "str"),
            ("close_better", "Close beats exercise", "pct"),
            ("mean_edge", "Mean edge of closing", "usd"),
            ("lost_extrinsic", "Extrinsic lost by exercising", "usd"),
            ("financing_day", "A day's financing", "usd"))  # fmt: skip
    return table(g.sort("strategy", "name"), cols)


def reconcile_table() -> list[str]:
    cols = (("name", "Name", "str"), ("last_bar_end", "Last bar ends", "str"),
            ("contract_sessions", "Contract-sessions", "str"),
            ("median_abs_mid_diff", "Median |mid diff|", "pct"),
            ("p90_abs_mid_diff", "90th pct", "pct"),
            ("inside_daily_spread", "Inside daily spread", "pct"))  # fmt: skip
    return table(_read("hourly_reconciliation.csv"), cols)


def bound_table() -> list[str]:
    """GP-23 §5: the American stress model against the payoff bound, never clipped."""
    f = _read("local/cycles.parquet")
    if f.is_empty():
        return ["(no rows)", ""]
    f = f.filter(NAT_NEXT & pl.col("max_loss").is_not_null())
    g = (
        f.with_columns((pl.col("stress") - pl.col("max_loss")).alias("excess"))
        .group_by("strategy")
        .agg(
            pl.len().alias("cycles"),
            (pl.col("excess") > 0.01).mean().alias("over"),
            pl.col("excess").max().alias("worst"),
            (pl.col("stress") / pl.col("max_loss")).median().alias("ratio"),
        )
    )
    cols = (("strategy", "Strategy", "str"), ("cycles", "Cycles", "str"),
            ("over", "Stress above the bound", "pct"),
            ("worst", "Largest excess per unit", "usd"),
            ("ratio", "Median stress ÷ bound", "num"))  # fmt: skip
    return table(g.sort("strategy"), cols)


ACCOUNT_SECTIONS: list[Callable[[], list[str]]] = [
    lambda: _section(
        "9. Passive accounts", "P14 and P11 (§6.1), each core and cash rate.", passive_table()
    ),
    lambda: _section(
        "10. D0 against D1",
        "Natural fills, next-session, T-bill; cost a year is "
        "D0's cash reserve less D1's sleeve, averaged over the years.",
        hedge_table(),
    ),
    lambda: _section(
        "11. K1", "Natural fills, next-session, $7,000 in thirds, T-bill.", combo_table("k1")
    ),
    lambda: _section(
        "12. K1's correlations", "Risk-budgeted, reinvesting; by regime.", corr_table("k1")
    ),
    lambda: _section("13. K1-SOFI", "As §11, from June 2021.", combo_table("k1-sofi")),
    lambda: _section(
        "14. Milestones: the block bootstrap (GP-24)",
        "Natural fills, "
        "next-session (A0: its one variant). A resampling of one history, not a "
        "forecast; ineligible runs show their historical path only.",
        boot_table(),
    ),
    lambda: _section(
        "15. The capital ladder",
        "Return on each added dollar, risk-budgeted, reinvesting, natural, next-session.",
        ladder_table(),
    ),
    lambda: _section(
        "16. A1 against A1h (the hourly window)",
        "One contract, $7,000, T-bill; A1 on the daily close, A1h on the first passing hourly bar.",
        a1_table(_read("local/runs.parquet")),
    ),
    lambda: _section(
        "17. Hourly against daily quotes",
        "The last hourly bar against the daily bar on the same contract and session.",
        reconcile_table(),
    ),
    lambda: _section(
        "18. Assignment resolution (GP-23 §1)",
        "At each early assignment of a "
        "protected short: closing the stock and selling the long, against "
        "exercising the long.",
        resolution_table(),
    ),
]
