"""CORP's research run (CR-12 steps 3 to 7) and every results file (SPEC §13).

In order, from the pulled cache only (it never contacts LSEG):

1. **Coverage** and the primary instrument, by CR-13's rule, before any result exists.
2. **Development and validation:** all six configurations on the primary instrument, at its base
   account and the conservative risk configuration (CR-08).
3. **Selection**, frozen to `results/selection.json`: the highest validation Sharpe among S1 to S3
   with a positive validation net profit, or NO VALIDATED STRATEGY. A later run that would select
   differently stops rather than overwrite it.
4. **The final test:** the selected strategy and B1 to B3, once.
5. **Robustness and capital sensitivity** on the final test (§11, CR-04), and the acceptance
   test (CR-09).
6. **The whole span**, 2018 to the last session, for the annual table and the charts.

Results: aggregate and derived tables are committed; `all_trades.csv`, which carries LSEG's
quotes, stays local (CR-11).
"""

import csv
import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Annotated, Any, final

import polars as pl
import typer

from research.conditional_option_risk_pricing import backtest as bt
from research.conditional_option_risk_pricing import data_validation as dv
from research.conditional_option_risk_pricing import metrics as mx
from research.conditional_option_risk_pricing import robustness_tests as rt
from research.conditional_option_risk_pricing.pull import CACHE, UNDERLYING
from research.conditional_option_risk_pricing.settings import Instrument, Period, Settings, load
from research.conditional_option_risk_pricing.strategy import Config

RESULTS = Path(__file__).with_name("results")
SELECTION = RESULTS / "selection.json"
NO_STRATEGY = "NO VALIDATED STRATEGY"
MODELS = (Config.S1, Config.S2, Config.S3)
BENCHMARKS = (Config.B1, Config.B2, Config.B3)


@final
@dataclass(slots=True)
class Lab:
    """The markets, chains and distribution caches, and every run made."""

    settings: Settings
    underlying: pl.DataFrame
    markets: dict[str, bt.Market] = field(default_factory=dict[str, bt.Market])
    chains: dict[str, Any] = field(default_factory=dict[str, Any])
    caches: dict[str, bt.DistributionCache] = field(default_factory=dict[str, bt.DistributionCache])
    runs: dict[str, tuple[bt.RunResult, dict[str, Any]]] = field(
        default_factory=dict[str, tuple[bt.RunResult, dict[str, Any]]]
    )

    def go(self, spec: bt.RunSpec) -> dict[str, Any]:
        name = spec.instrument.name
        result = bt.run(spec, self.markets[name], self.chains[name], self.settings,
                        self.caches[name])  # fmt: skip
        summary = mx.summary(result, self.settings.score_buckets)
        self.runs[spec.label] = (result, summary)
        return summary

    def spec(self, config: Config, period: Period, inst: Instrument) -> bt.RunSpec:
        risk = self.settings.risks[self.settings.selection_risk]
        label = f"{period.name} · {config.value} · {inst.name}"
        return bt.RunSpec(label, config, inst, inst.base_account, risk, period.start, period.end)


def build_lab(settings: Settings) -> Lab:
    lab = Lab(settings, pl.read_parquet(UNDERLYING))
    for name, inst in settings.instruments.items():
        market = bt.Market.build(lab.underlying, inst, settings)
        lab.markets[name] = market
        lab.chains[name] = bt.load_chains(CACHE / name)
        lab.caches[name] = bt.DistributionCache(market, settings)
    return lab


# --- 1. coverage -------------------------------------------------------------------------------


def coverage(lab: Lab) -> tuple[str, list[dict[str, Any]], dict[str, dict[str, float]]]:
    s = lab.settings
    start, end = s.periods[0].start, s.periods[-1].end
    rows: list[dict[str, Any]] = []
    shares: dict[str, dict[str, float]] = {}
    for name, inst in s.instruments.items():
        weekly = dv.coverage(inst, lab.markets[name], lab.chains[name], s, start, end)
        rows.extend(dv.by_year(weekly))
        shares[name] = dv.period_shares(weekly, s)
    return dv.primary(shares["XSP"]), rows, shares


# --- 3. selection ------------------------------------------------------------------------------


def select(validation: Sequence[dict[str, Any]]) -> str | None:
    """CR-08: the highest Sharpe among those with positive net profit."""
    eligible = [v for v in validation if v["net_profit"] > 0 and v["sharpe"] is not None]
    if not eligible:
        return None
    return max(eligible, key=lambda v: v["sharpe"])["config"]


def freeze(selected: str | None, primary: str, path: Path = SELECTION) -> dict[str, Any]:
    record: dict[str, Any] = {
        "selected": selected or NO_STRATEGY,
        "instrument": primary,
        "rule": "CR-08: highest validation Sharpe among S1-S3 with positive net profit",
    }
    if path.exists():
        frozen = json.loads(path.read_text(encoding="utf-8"))
        if (frozen["selected"], frozen["instrument"]) != (record["selected"], primary):
            raise SystemExit(
                f"the frozen selection is {frozen['selected']} on {frozen['instrument']}, but this "
                f"run selects {record['selected']} on {primary}; the selection is never changed "
                "after the final test (SPEC §9). Investigate; don't delete the file to rerun."
            )
        return frozen
    record["frozen_on"] = date.today().isoformat()
    _write_json(path, record)
    return record


# --- the whole run -----------------------------------------------------------------------------


def research(lab: Lab, results: Path = RESULTS) -> dict[str, Any]:
    s = lab.settings
    primary, cov_rows, shares = coverage(lab)
    inst = s.instruments[primary]
    alternative = next(i for n, i in s.instruments.items() if n != primary)
    out: dict[str, Any] = {"primary": primary, "coverage": cov_rows, "coverage_shares": shares}
    for period in s.periods[:2]:
        out[period.name] = [lab.go(lab.spec(c, period, inst)) for c in Config]
    selected = select([v for v in out["validation"] if v["config"] in MODELS])
    out["selection"] = freeze(selected, primary, results / SELECTION.name)
    final_period = s.period("final")
    finals = ([Config(selected)] if selected else []) + list(BENCHMARKS)
    out["final"] = [lab.go(lab.spec(c, final_period, inst)) for c in finals]
    if selected:
        out |= robustness(lab, Config(selected), final_period, inst, alternative, out["final"])
    out["capital"] = [lab.go(spec) for c in finals
                      for spec in rt.capital_specs(lab.spec(c, final_period, inst), s)]  # fmt: skip
    span = Period("full span", s.periods[0].start, s.periods[-1].end)
    out["span"] = [lab.go(lab.spec(c, span, inst)) for c in finals]
    out["holds"] = holds(lab, inst, [*s.periods, span])
    return out


def robustness(
    lab: Lab, selected: Config, period: Period, inst: Instrument, alternative: Instrument,
    finals: list[dict[str, Any]],
) -> dict[str, Any]:  # fmt: skip
    base = lab.spec(selected, period, inst)
    specs = rt.stress_specs(base, lab.settings, alternative)
    stress = {name: lab.go(spec) for name, spec in specs.items()}
    result, summary = lab.runs[base.label]
    b = lab.settings.bootstrap
    boot = mx.block_bootstrap(result.trades, b.draws, b.seed, b.confidence)
    benchmarks = [f for f in finals if f["config"] in {c.value for c in BENCHMARKS}]
    return {
        "stress": stress,
        "bootstrap": boot,
        "acceptance": rt.acceptance(summary, stress["doubled costs"], boot, benchmarks),
    }


def holds(lab: Lab, inst: Instrument, periods: Iterable[Period]) -> list[dict[str, Any]]:
    u = lab.underlying
    has_tr = u["SPXTR"].drop_nulls().len() > 0
    column, name = ("SPXTR", "S&P 500 total return") if has_tr else ("SPY", "SPY price only")
    rows: list[dict[str, Any]] = []
    for p in periods:
        end = min(p.end, lab.markets[inst.name].days[-1])
        for col, label in ((column, name), ("TBILL3M", "3-month T-bills")):
            m = mx.hold(u, col, p.start, end, float(inst.base_account))
            rows.append({"label": f"{p.name} · {label}", "period": p.name, "config": label, **m})
    return rows


# --- files -------------------------------------------------------------------------------------

FLAT = (
    "label", "config", "instrument", "account", "risk", "cost", "slippage", "start", "end",
    "net_profit", "total_return", "cagr", "max_drawdown", "sharpe", "sortino", "calmar",
    "trades", "trades_per_year", "trades_per_month", "expectancy", "win_rate", "profit_factor",
    "average_win", "average_loss", "win_loss_ratio", "worst_trade", "best_trade", "fees",
    "spread_cost", "capital_risked", "return_on_risk", "capital_utilization_avg",
    "capital_utilization_peak", "cash_avg", "idle_capital_avg", "stale_mark_share",
)  # fmt: skip


def flat(summary: dict[str, Any]) -> dict[str, Any]:
    row = {k: summary.get(k) for k in FLAT}
    for key in ("worst_month", "worst_year"):
        worst: dict[str, Any] = summary.get(key) or {}
        row[f"{key}"] = worst.get("period")
        row[f"{key}_pnl"] = worst.get("pnl")
    act: dict[str, Any] = summary.get("activity") or {}
    unfilled: dict[str, int] = act.get("unfilled") or {}
    row |= {"opportunities": act.get("opportunities"), "completed": act.get("completed_trades"),
            "skipped_capital": act.get("skipped_capital"), "skipped_edge": act.get("skipped_edge"),
            "unfilled": sum(unfilled.values()) if act else None}  # fmt: skip
    without: dict[str, Any] = summary.get("without_top") or {}
    row["net_without_top5"] = without.get("net")
    return row


def _write_csv(path: Path, rows: Sequence[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    columns: list[str] = []
    for r in rows:
        columns.extend(k for k in r if k not in columns)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows([{k: _cell(r.get(k)) for k in columns} for r in rows])


def _cell(value: Any) -> Any:
    if isinstance(value, float):
        return round(value, 6)
    if isinstance(value, date):
        return value.isoformat()
    return value


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(data, handle, indent=2, default=_cell)
        handle.write("\n")


def write_results(lab: Lab, out: dict[str, Any], results: Path = RESULTS) -> None:
    span = {s["config"]: lab.runs[s["label"]][0] for s in out["span"]}
    comparison = [*out["development"], *out["validation"], *out["final"], *out["span"],
                  *out["holds"]]  # fmt: skip
    _write_csv(results / "strategy_comparison.csv",
               [{"period": c["label"].split(" · ")[0], **flat(c)} for c in comparison])  # fmt: skip
    stress: dict[str, dict[str, Any]] = out.get("stress") or {}
    robust: list[dict[str, Any]] = [*stress.values(), *out["capital"]]
    _write_csv(results / "robustness_results.csv", [flat(r) for r in robust])
    _write_csv(results / "data_coverage.csv", out["coverage"])
    annual = annual_rows(lab, out, span)
    _write_csv(results / "annual_performance.csv", annual)
    _write_csv(results / "daily_equity.csv", daily_rows(span))
    trades = [t for result, _ in lab.runs.values() for t in result.trades]
    _write_csv(results / "all_trades.csv", trades)  # gitignored: LSEG quotes (CR-11)
    from research.conditional_option_risk_pricing import charts

    charts.equity_and_drawdown(span, lab.underlying, results)
    _write_json(results / "results.json", public(out))
    from research.conditional_option_risk_pricing import page

    _write_json(results / "corp.json", page.build(out, span, annual, lab.settings))


def annual_rows(
    lab: Lab, out: dict[str, Any], span: dict[str, bt.RunResult]
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for config, result in span.items():
        rows.extend({"config": config, **r}
                    for r in mx.annual(result.equity, float(result.spec.account)))  # fmt: skip
    inst = lab.settings.instruments[out["primary"]]
    u = lab.underlying.filter(pl.col("day") >= lab.settings.periods[0].start)
    for col, label in (("SPXTR", "S&P 500 total return"), ("TBILL3M", "3-month T-bills")):
        start = float(inst.base_account)
        for (year,), part in u.group_by(pl.col("day").dt.year(), maintain_order=True):
            m = mx.hold(part, col, part["day"][0], part["day"][-1], start)
            rows.append({"config": label, "year": int(year),  # type: ignore[arg-type]
                         "start_equity": start, "end_equity": m["final"],
                         "pnl": m["final"] - start, "return": m["total_return"],
                         "max_drawdown": m["max_drawdown"], "sharpe": m["sharpe"]})  # fmt: skip
            start = m["final"]
    return rows


def daily_rows(span: dict[str, bt.RunResult]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for config, result in span.items():
        eq = result.equity.with_columns(drawdown=pl.col("equity") / pl.col("equity").cum_max() - 1)
        rows.extend({"config": config, **r} for r in eq.iter_rows(named=True))
    return rows


def public(out: dict[str, Any]) -> dict[str, Any]:
    """The aggregate results the site's page reads: no quotes, no contracts (CR-11)."""
    keep = ("primary", "coverage", "coverage_shares", "selection", "development", "validation",
            "final", "stress", "bootstrap", "acceptance", "capital", "span", "holds")  # fmt: skip
    return {k: out[k] for k in keep if k in out}


app = typer.Typer(add_completion=False, help="CORP's research run (CR-12 steps 3 to 7).")


@app.callback()
def main() -> None:
    """CORP's research run."""


@app.command("run")
def run_command(
    results: Annotated[Path, typer.Option(help="Where to write; a scratch folder for trials.")] = (
        RESULTS
    ),
) -> None:
    """Every run, from the cache only, then every results file."""
    lab = build_lab(load())
    out = research(lab, results)
    write_results(lab, out, results)
    from research.conditional_option_risk_pricing import report_markdown

    (results / "REPORT.md").write_text(report_markdown.render(out), encoding="utf-8",
                                       newline="\n")  # fmt: skip
    typer.echo(f"primary {out['primary']}; selected {out['selection']['selected']}")


if __name__ == "__main__":
    app()
