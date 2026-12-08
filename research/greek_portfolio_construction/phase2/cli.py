"""GPC-01 Phase 2's commands (`just gpc2 ...`), from the caches only; none contacts LSEG.

- `coverage`: what the existing caches cover (DATA_PLAN §1, §2) → `results/coverage_*.csv`.
- `plan`: the acquisition estimate for each pull stage (DATA_PLAN §3) →
  `results/acquisition_plan.csv`.
- `stage0`: the one command here that contacts LSEG: stage 0's bounded probes and Phase 1's
  correction data (DATA_PLAN §3.2; PO, GP-14), `--plan-only` first.
"""

from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Annotated
from zoneinfo import ZoneInfo

import polars as pl
import typer

from research.conditional_option_risk_pricing.data_acquisition import SessionKind

RESULTS = Path(__file__).resolve().parent / "results"
YEARS = range(2018, 2027)

app = typer.Typer(add_completion=False, help="GPC-01 Phase 2: systematic strategy comparison.")


def _write(frame: pl.DataFrame, name: str) -> None:
    RESULTS.mkdir(exist_ok=True)
    path = RESULTS / name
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


@app.command()
def stage0(
    plan_only: Annotated[bool, typer.Option("--plan-only", help="Print the estimate.")] = False,
    session: Annotated[SessionKind, typer.Option(help="auto, platform or desktop.")] = (
        SessionKind.AUTO
    ),
) -> None:
    """Stage 0 into data_cache/gpc2/stage0/ and data_cache/gpc/ (never overwriting)."""
    import logging

    import structlog

    from research.greek_portfolio_construction.phase2 import stage0 as s0

    today = datetime.now(ZoneInfo("America/New_York")).date()
    parts = s0.estimate(today)
    n = sum(parts.values())
    typer.echo(f"plan: about {n} RICs left {parts}; ~{n * 0.06 / 60:.0f} to {n * 0.2 / 60:.0f} min")
    if plan_only or n == 0:
        return
    structlog.configure(wrapper_class=structlog.make_filtering_bound_logger(logging.ERROR))
    from research.ftg_data_probe.probe import open_session, session_kind

    with open_session(session_kind(session)) as provider:
        tally = s0.pull(provider, today, s0.STAGE0 / "tally.json")
    typer.echo(f"stage 0 complete: {tally.calls} API calls carrying {tally.rics} RICs")
    for part, got in tally.by_part.items():
        typer.echo(f"  {part}: {got}")


if __name__ == "__main__":
    app()
