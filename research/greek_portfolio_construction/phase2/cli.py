"""GPC-01 Phase 2's commands (`just gpc2 ...`), from the caches only; none contacts LSEG.

- `coverage`: what the existing caches cover (DATA_PLAN §1, §2) → `results/coverage_*.csv`.
- `plan`: the acquisition estimate for each pull stage (DATA_PLAN §3) →
  `results/acquisition_plan.csv`.
"""

from dataclasses import asdict
from pathlib import Path

import polars as pl
import typer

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
    """The acquisition estimate per stage: contracts, reuse, requests, rows, storage, time."""
    from research.greek_portfolio_construction.phase2 import plan as pn

    rows = [asdict(e) for e in pn.run()]
    frame = pl.DataFrame(rows).with_columns(pl.col(pl.Float64).round(1))
    _write(frame, "acquisition_plan.csv")
    total = frame.select(
        pl.col("requests_low", "requests_high", "rows", "megabytes", "minutes_low", "minutes_high")
    ).sum()
    typer.echo(f"total: {total.to_dicts()[0]}")


if __name__ == "__main__":
    app()
