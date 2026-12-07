# pyright: reportUnknownMemberType=false
"""`results/REPORT.md` and the charts, read from the ledger, the selection and the final test."""

import json
import math
from pathlib import Path
from typing import Any

import matplotlib as mpl

mpl.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import polars as pl
from scipy import stats as sps

from research.option_return_discovery import stats
from research.option_return_discovery.benchmarks import putwrite_summary
from research.option_return_discovery.data import load_market
from research.option_return_discovery.discovery import DEV, FINAL, VAL
from research.option_return_discovery.run import FINAL_RESULTS, LEDGER, RESULTS, SELECTION, part

COLS = (
    "net",
    "cagr",
    "max_dd",
    "sharpe",
    "profit_factor",
    "trades",
    "expectancy",
    "win_rate",
    "ror_mean",
)


def _fmt(k: str, v: Any) -> str:
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return "n/a"
    if k in ("cagr", "max_dd", "win_rate", "ror_mean"):
        return f"{v:.1%}"
    if k in ("net", "expectancy"):
        return f"${v:,.0f}"
    if k in ("sharpe", "profit_factor"):
        return f"{v:.2f}"
    return str(v)


def table(rows: list[tuple[str, dict[str, Any]]], cols: tuple[str, ...] = COLS) -> list[str]:
    out = ["| | " + " | ".join(cols) + " |", "|---" * (len(cols) + 1) + "|"]
    for label, s in rows:
        out.append(f"| {label} | " + " | ".join(_fmt(c, (s or {}).get(c)) for c in cols) + " |")
    return out


def ledger_section(ledger: dict[str, Any]) -> list[str]:
    lines = [
        "## Experiment ledger (every configuration run)",
        "",
        "| id | family | hypothesis | dev net | dev Sharpe | dev PF | dev trades | val net | val "
        "Sharpe | val PF | val trades | gate |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in ledger.values():
        d, v = part(r, "dev"), part(r, "val")
        lines.append(
            f"| {r['id']} | {r['research_family']} | {r['hypothesis']} | "
            f"{_fmt('net', d.get('net'))} | "
            f"{_fmt('sharpe', d.get('sharpe'))} | {_fmt('profit_factor', d.get('profit_factor'))} "
            "| "
            f"{d.get('trades', 'n/a')} | {_fmt('net', v.get('net'))} | "
            f"{_fmt('sharpe', v.get('sharpe'))} | "
            f"{_fmt('profit_factor', v.get('profit_factor'))} | {v.get('trades', 'n/a')} | "
            f"{'yes' if r.get('gate') else ('no' if v else 'not validated')} |"
        )
    voided = [(r["id"], x) for r in ledger.values() for x in r.get("val_void", [])]
    if voided:
        lines += [
            "",
            "**Voided validation runs** (kept; the run saw no data because of a fault, then ran "
            "once more):",
            "",
        ]
        lines += [
            f"- {cid}, run {x['val_at']}: {x['val'].get('trades')} trades. {x['reason']}."
            for cid, x in voided
        ]
    return lines


PERIODS = {"development 2018-2022": DEV, "validation 2023-2024": VAL, "final 2025-Nov 2026": FINAL}


def benchmark_section() -> list[str]:
    """Buy-and-hold the S&P 500 (total return) and 3-month T-bills over each period."""
    m = load_market()
    tr, tb = m.index_series["SPXTR"], m.index_series["TBILL3M"]
    lines = [
        "## Benchmarks",
        "",
        "| period | S&P 500 TR CAGR | S&P 500 TR Sharpe | S&P 500 TR max DD | T-bill CAGR "
        "| SPY put-write CAGR | put-write Sharpe | put-write max DD | rolls |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for label, (a, b) in PERIODS.items():
        days = [d for d in sorted(tr) if a <= d <= b]
        px = np.array([tr[d] for d in days])
        r = px[1:] / px[:-1] - 1
        years = (days[-1] - days[0]).days / 365.25
        dd = float(np.max(1 - px / np.maximum.accumulate(px)))
        bills = float(np.prod([1 + tb[d] / 100 / 252 for d in days if d in tb]) ** (1 / years) - 1)
        pw = putwrite_summary(a, b)
        lines.append(
            f"| {label} | {(px[-1] / px[0]) ** (1 / years) - 1:.1%} | {stats.sharpe(r):.2f} | "
            f"{dd:.1%} | {bills:.1%} | {pw['cagr']:.1%} | {pw['sharpe']:.2f} | {pw['max_dd']:.1%} "
            "| "
            f"{pw['rolls']} |"
        )
    return [
        *lines,
        "",
        "Strategy and S&P 500 Sharpe ratios are on raw daily returns; the put-write's on its rolls "
        "(exit to exit), its collateral earning nothing, like the strategies' cash "
        "(`benchmarks.py`).",
        "",
    ]


def deflated(cid: str, trials: list[float]) -> float:
    path = RESULTS / f"equity_{cid}_final.csv"
    if not path.exists():
        return float("nan")
    eq = pl.read_csv(path)["equity"].to_numpy()
    r = eq[1:] / eq[:-1] - 1
    if len(r) < 30 or np.std(r) == 0:
        return float("nan")
    return stats.deflated_sharpe(
        stats.sharpe(r), len(r), trials, float(sps.skew(r)), float(sps.kurtosis(r, fisher=False))
    )


def final_section(fin: dict[str, Any], trials: list[float]) -> list[str]:
    lines = ["## Final test (frozen finalists, run once)", ""]
    for r in fin["finalists"]:
        lines += [f"### {r['id']} (scaled multiple {r['multiple']}×)", ""]
        dsr = deflated(r["id"], trials)
        lines += [
            f"Deflated Sharpe (final daily returns against {len(trials)} validation trials): "
            f"{'n/a' if math.isnan(dsr) else f'{dsr:.3f}'}",
            "",
        ]
        rows = [("base risk", r["base"]), ("scaled risk", r["scaled"])]
        rows += [(f"stress: {k}", v) for k, v in r["stress"].items()]
        rows += [(f"${k} account", v) for k, v in r["capital"].items()]
        if r.get("benchmark"):
            rows.append((f"benchmark {r['benchmark']['id']}", r["benchmark"]))
        lines += [*table(rows), ""]
        lines += ["| criterion | value | target | |", "|---|---|---|---|"]
        for k, c in r["acceptance"].items():
            lines.append(
                f"| {k} | {c['value']} | {c['target']} | {'pass' if c['pass'] else 'FAIL'} |"
            )
        lines += [
            "",
            f"Annual returns (scaled): {r['scaled'].get('annual')}",
            f"Trade expectancy 95% interval (entry-month bootstrap): {r['expectancy_ci']}",
            "",
        ]
        _charts(r["id"])
        lines += [f"![equity](equity_{r['id']}_final.png)", ""]
    return lines


def _charts(cid: str) -> None:
    path = RESULTS / f"equity_{cid}_final.csv"
    if not path.exists():
        return
    eq = pl.read_csv(path, try_parse_dates=True)
    fig, (a, b) = plt.subplots(2, 1, figsize=(10, 6), dpi=130, sharex=True)
    a.plot(eq["day"].to_list(), eq["equity"].to_list(), color="C0", linewidth=1.3)
    a.set_title(f"{cid}: marked equity, final test", loc="left")
    b.fill_between(
        eq["day"].to_list(), [x * 100 for x in eq["drawdown"].to_list()], 0, color="C3", alpha=0.4
    )
    b.set_ylabel("Drawdown (%)")
    for ax in (a, b):
        ax.grid(visible=True, alpha=0.25, linewidth=0.5)
    fig.tight_layout()
    fig.savefig(RESULTS / f"equity_{cid}_final.png")
    plt.close(fig)


def write(extra: list[str] | None = None) -> Path:
    ledger: dict[str, dict[str, Any]] = (
        json.loads(LEDGER.read_text(encoding="utf-8")) if LEDGER.exists() else {}
    )
    sel = json.loads(SELECTION.read_text(encoding="utf-8")) if SELECTION.exists() else None
    fin = json.loads(FINAL_RESULTS.read_text(encoding="utf-8")) if FINAL_RESULTS.exists() else None
    verdict = (
        fin["verdict"]
        if fin
        else "NO VALIDATED STRATEGY FOUND"
        if sel and not sel["finalists"]
        else "pending"
    )
    lines = [
        "# Option-return discovery: report",
        "",
        f"**Verdict: {verdict}**",
        "",
        "Generated by `report.py` from `ledger.json`, `selection.json` and `final.json`. "
        "Hypothetical results from historical quotes; not a forecast and not an authorization to "
        "trade.",
        "",
    ]
    lines += extra or []
    lines += [*ledger_section(ledger), "", *benchmark_section()]
    if sel is not None:
        lines += [
            "## Selection (frozen before the final test)",
            "",
            f"Frozen {sel['frozen_at']}; {sel['validated']} configurations validated; finalists: "
            + (", ".join(f"{f['id']} ({f['multiple']}×)" for f in sel["finalists"]) or "none"),
            "",
        ]
    if fin is not None:
        lines += final_section(fin, sel["val_sharpes"] if sel else [])
    out = RESULTS / "REPORT.md"
    out.write_text("\n".join(lines).rstrip("\n") + "\n", encoding="utf-8", newline="\n")
    return out
