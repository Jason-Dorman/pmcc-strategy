"""GPC-01 Phase 2's commands (`just gpc2 ...`), from the caches only; none contacts LSEG.

- `coverage`: what the existing caches cover (DATA_PLAN §1, §2) → `results/coverage_*.csv`.
- `plan`: the acquisition estimate for each pull stage (DATA_PLAN §3) →
  `results/acquisition_plan.csv`.
- `run [--only NAMES]`: every strategy, account, benchmark and bootstrap (GP-23 §7; GP-24) →
  `results/`.
- `pull --stage S`: the one command here that contacts LSEG, for the approved pulls only:
  `stage0` (DATA_PLAN §3.2; PO, GP-14), `hourly` (Group A's hourly window; GP-23 §3), `basis`
  (stage T: the cost-basis calls the original wheel's W-C3 needs in that window; GP-23 §3),
  `step1` (M30P, M30C, Q90, H90; GP-23 §4), `step2` (L180, LEAP; GP-26), `step3` (W7; GP-26)
  and `topup` (the band gaps' and cost-basis contracts the runs find missing, in rounds; GP-26).
  `--plan-only` first; for `hourly` it runs the bounded probe the estimate needs.
"""

from dataclasses import asdict
from datetime import date, datetime
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any
from zoneinfo import ZoneInfo

import polars as pl
import typer

from research.conditional_option_risk_pricing.data_acquisition import SessionKind

RESULTS = Path(__file__).resolve().parent / "results"
YEARS = range(2018, 2027)

app = typer.Typer(add_completion=False, help="GPC-01 Phase 2: systematic strategy comparison.")


def _write(frame: pl.DataFrame, name: str) -> None:
    path = RESULTS / name
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as f:
        frame.write_csv(f)
    typer.echo(f"wrote {path.relative_to(RESULTS.parents[3])} ({frame.height} rows)")


@app.command()
def coverage() -> None:
    """The caches' coverage: underlyings, ORD's panels, CORP's XSP spreads."""
    from research.greek_portfolio_construction.phase2 import coverage as cv
    from research.greek_portfolio_construction.phase2 import sources

    names = sorted({n for g in sources.config()["groups"].values() for n in g})
    _write(pl.DataFrame([asdict(u) for u in cv.underlyings(names)]), "coverage_underlyings.csv")
    _write(cv.ord_panels(sources.ord_index(n for n in names if n != "XSP")), "coverage_ord.csv")
    _write(cv.xsp_spreads(YEARS), "coverage_xsp.csv")


@app.command()
def plan() -> None:
    """The acquisition estimate per stage: contracts, reuse, RIC requests, API calls, rows,
    storage, time."""
    from research.greek_portfolio_construction.phase2 import plan as pn

    rows = [asdict(e) for e in pn.run()]
    frame = pl.DataFrame(rows).with_columns(pl.col(pl.Float64).round(1))
    _write(frame, "acquisition_plan.csv")
    total = frame.select(
        pl.col(
            "requests_low",
            "requests_high",
            "calls_low",
            "calls_high",
            "rows",
            "megabytes",
            "minutes_low",
            "minutes_high",
        )
    ).sum()
    typer.echo(f"total: {total.to_dicts()[0]}")


class PullStage(StrEnum):
    STAGE0 = "stage0"
    HOURLY = "hourly"
    STEP1 = "step1"
    STEP2 = "step2"
    STEP3 = "step3"
    BASIS = "basis"
    TOPUP = "topup"


@app.command()
def pull(
    stage: Annotated[
        PullStage,
        typer.Option(help="stage0, hourly, basis (GP-23 §3), step1 (§4), step2, step3 or topup."),
    ],
    plan_only: Annotated[bool, typer.Option("--plan-only", help="Print the estimate.")] = False,
    session: Annotated[SessionKind, typer.Option(help="auto, platform or desktop.")] = (
        SessionKind.AUTO
    ),
    scope: Annotated[
        int, typer.Option(help="topup: ask scopes 1 to N (GP-26; 4, A1's and A4's, needs the PO).")
    ] = 3,
) -> None:
    """The approved LSEG pulls, into data_cache/gpc2/ (never overwriting; a rerun resumes)."""
    import logging

    import structlog

    from research.ftg_data_probe.probe import open_session, session_kind

    today = datetime.now(ZoneInfo("America/New_York")).date()
    structlog.configure(wrapper_class=structlog.make_filtering_bound_logger(logging.ERROR))
    if stage is PullStage.STAGE0:
        _stage0(today, plan_only, session)
        return
    if stage is PullStage.BASIS:
        _basis(today, plan_only, session)
        return
    if stage is PullStage.TOPUP:
        from research.greek_portfolio_construction.phase2 import topup

        topup.run_rounds(today, plan_only, lambda: open_session(session_kind(session)), scope)
        return
    if stage in (PullStage.STEP1, PullStage.STEP2, PullStage.STEP3):
        from research.greek_portfolio_construction.phase2 import step1

        est = step1.plan_now(today, stage.value)
        typer.echo(f"plan: {est}")
        if plan_only:
            return
        if not est.within_approved:
            typer.echo(f"{stage.value}: {est.asked} RICs exceeds the approval; ask the PO")
            raise typer.Exit(1)
        with open_session(session_kind(session)) as provider:
            tally = step1.pull(provider, today, stage.value)
        typer.echo(f"{stage.value}: {tally['api_calls']} API calls, {tally['seconds']} s")
        return
    from research.greek_portfolio_construction.phase2 import hourly

    with open_session(session_kind(session)) as provider:
        tally = hourly.pull(provider, today, plan_only)
    if not plan_only:
        typer.echo(f"hourly window: {tally['api_calls']} API calls, {tally['seconds']} s")


MAX_BASIS_ROUNDS = 3


def _basis(today: date, plan_only: bool, session: SessionKind) -> None:
    """Stage T: the cost-basis calls A1's and A1h's runs found missing, in rounds until none
    is new (GP-23 §3)."""
    from research.ftg_data_probe.probe import open_session, session_kind
    from research.greek_portfolio_construction.phase2 import hourly, hourlysim, sources

    cfg = sources.config()
    last = hourly.last_session(today)
    done = len(list(hourly.BASIS_DIR.glob("r*"))) if hourly.BASIS_DIR.exists() else 0

    def wanted_now() -> list[hourly.Need]:
        hourlysim.bars.cache_clear()
        gaps = [g for n in cfg["groups"]["A"] for g in hourlysim.call_gaps(n)]
        typer.echo(f"{len(gaps)} gap weeks across A1's and A1h's runs")
        return hourly.basis_needs(gaps, cfg, last)

    wanted = wanted_now()
    if plan_only or not wanted:
        hourly.pull_basis(None, wanted, today, f"r{done + 1}", plan_only=True)  # prints the plan
        return
    with open_session(session_kind(session)) as provider:
        for i in range(done + 1, done + 1 + MAX_BASIS_ROUNDS):
            tally = hourly.pull_basis(provider, wanted, today, f"r{i}", plan_only)
            typer.echo(f"round r{i}: {tally}")
            wanted = wanted_now()
            if not wanted:
                return


def _stage0(today: date, plan_only: bool, session: SessionKind) -> None:
    from research.ftg_data_probe.probe import open_session, session_kind
    from research.greek_portfolio_construction.phase2 import stage0 as s0

    parts = s0.estimate(today)
    n = sum(parts.values())
    typer.echo(f"plan: about {n} RICs left {parts}; ~{n * 0.06 / 60:.0f} to {n * 0.2 / 60:.0f} min")
    if plan_only or n == 0:
        return
    with open_session(session_kind(session)) as provider:
        tally = s0.pull(provider, today, s0.STAGE0 / "tally.json")
    typer.echo(f"stage 0 complete: {tally.calls} API calls carrying {tally.rics} RICs")
    for part, got in tally.by_part.items():
        typer.echo(f"  {part}: {got}")


@app.command("run")
def run_cmd(
    only: Annotated[str, typer.Option(help="Comma-separated names; default every name.")] = "",
    workers: Annotated[int, typer.Option(help="Processes, a name each.")] = 4,
) -> None:
    """Every strategy on every name, the accounts, the benchmarks and the bootstrap (GP-23 §7;
    GP-24) → results/. From the caches only."""
    from research.greek_portfolio_construction.phase2 import run as rn

    names = [n.strip() for n in only.split(",") if n.strip()] or None
    results = rn.run_all(workers, names)
    _results(results)


@app.command("audit")
def audit_cmd(
    workers: Annotated[int, typer.Option(help="Processes, a name each.")] = 4,
) -> None:
    """GP-26 §4: B1r's state, sizing and accounting audit → results/b1r_audit.csv and
    results/local/b1r_paths.csv, then rewrites summary.md so its §23 reads them. From the
    caches only."""
    from research.greek_portfolio_construction.phase2 import audit, report

    counts, worst = audit.audit(workers=workers)
    _write(_frame(counts), "b1r_audit.csv")
    _write(_frame(worst), "local/b1r_paths.csv")
    typer.echo(f"wrote {report.write().relative_to(RESULTS.parents[3])}")


def _results(results: "list[Any]") -> None:
    from research.greek_portfolio_construction.phase2 import portfolios as pf

    def frame(attr: str) -> pl.DataFrame:
        return _frame([r for x in results for r in getattr(x, attr)])

    rows = [r for x in results for r in x.rows]
    _write_parquet(_frame(rows), "local/runs.parquet")
    _write(frame("attribution"), "attribution.csv")
    _write(frame("boot"), "bootstrap.csv")
    _write(frame("resolutions"), "local/assignment_resolution.csv")
    from research.greek_portfolio_construction.phase2 import hourlysim

    rec = [r for x in results for r in x.reconcile]
    _write_parquet(_frame(rec), "local/hourly_reconciliation.parquet")
    _write(_frame(hourlysim.reconcile_summary(rec)), "hourly_reconciliation.csv")
    _write_parquet(frame("curves"), "local/curves.parquet")
    _write_parquet(frame("cycles"), "local/cycles.parquet")
    events = [e for x in results for e in x.events]
    _write_parquet(_frame(events), "local/events.parquet")
    _write(_frame(pf.gaps(events)), "local/gaps.csv")
    _write(_frame(pf.ladder(rows)), "local/capital_ladder.csv")
    by = {x.name: x for x in results}
    ledgers = {(s, x.name, lv, t): led for x in results for (s, lv, t), led in x.ledgers.items()}
    days = next(iter(results[0].ledgers.values())).days
    _write(_frame(pf.passive(days)), "passive.csv")
    if "SPY" in by:
        hedge, renewals = pf.hedge_runs(by["SPY"])
        _write(_frame(hedge), "hedge.csv")
        _write(_frame(renewals), "local/hedge_renewals.csv")
    for label, parts in (("K1", pf.K1), ("K1-SOFI", pf.K1_SOFI)):
        if all(n in by for _, n in parts):
            out = pf.combination(label, parts, ledgers)
            for part, rows_ in out.items():
                _write(_frame(rows_), f"local/{label.lower()}_{part}.csv")
    from research.greek_portfolio_construction.phase2 import report

    typer.echo(f"wrote {report.write().relative_to(RESULTS.parents[3])}")


def _frame(rows: "list[dict[str, Any]]") -> pl.DataFrame:
    return pl.DataFrame(rows, infer_schema_length=None) if rows else pl.DataFrame()


def _write_parquet(frame: pl.DataFrame, name: str) -> None:
    path = RESULTS / name
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.write_parquet(path)
    typer.echo(f"wrote {path.relative_to(RESULTS.parents[3])} ({frame.height} rows)")


if __name__ == "__main__":
    app()
