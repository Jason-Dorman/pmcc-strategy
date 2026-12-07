"""ORD's commands: `pull` (LSEG, the PO's machine) and `run` (the research, from the cache only)."""

import logging
from datetime import UTC, date, datetime, timedelta
from typing import Annotated

import polars as pl
import structlog
import typer

from research.conditional_option_risk_pricing.data_acquisition import (
    SessionKind,
    _session,  # pyright: ignore[reportPrivateUsage]
)
from research.option_return_discovery import pull

app = typer.Typer(add_completion=False, help="Option-return discovery (ORD).")
FAMILIES = ("spx", "etf", "stocks", "events", "eventwings")


@app.callback()
def main() -> None:
    """Option-return discovery (ORD)."""


@app.command("pull")
def pull_command(
    family: Annotated[
        str, typer.Option(help="spx, etf, stocks, events, eventwings, or all.")
    ] = "all",
    first: Annotated[int, typer.Option(help="First year.")] = pull.FIRST_YEAR,
    last: Annotated[int, typer.Option(help="Last year.")] = pull.LAST_YEAR,
    plan_only: Annotated[bool, typer.Option("--plan-only", help="Print the estimate.")] = False,
    session: Annotated[SessionKind, typer.Option(help="As corp-probe's.")] = SessionKind.AUTO,
) -> None:
    """Underlyings and reference data first (if missing), then each panel a year a file."""
    today = datetime.now(UTC).date()
    families = FAMILIES if family == "all" else (family,)
    years = list(range(first, last + 1))
    for row in pull.plan(families, years, today):
        typer.echo(f"plan: {row}")
    if plan_only:
        return
    structlog.configure(wrapper_class=structlog.make_filtering_bound_logger(logging.ERROR))
    from pmcc.data.lseg.reference import lseg_reference

    with _session(session) as provider:
        reference = lseg_reference()
        _basics(provider, reference, today)
        for fam in families:
            for year in years:
                _year(provider, fam, year, today)


def _basics(provider: object, reference: object, today: date) -> None:
    if not pull.UNDERLYING.exists():
        frame = pull.pull_underlying(provider, reference, today + timedelta(days=1))  # type: ignore[arg-type]
        pull.write_new(frame, pull.UNDERLYING)
        typer.echo(f"underlying: {frame['ticker'].n_unique()} names, {frame.height} rows")
    rics = dict(pl.read_parquet(pull.UNDERLYING).select("ticker", "ric").unique().iter_rows())
    if not pull.DIVIDENDS.exists():
        div = pull.pull_dividends(reference, rics)
        pull.write_new(div, pull.DIVIDENDS)
        typer.echo(f"reference: {div.height} dividends")
    if not pull.EARNINGS.exists():
        ear = pull.pull_earnings(reference, rics)
        pull.write_new(ear, pull.EARNINGS)
        typer.echo(f"reference: {ear.height} earnings dates")


def _year(provider: object, family: str, year: int, today: date) -> None:
    path = pull.panel_path(family, year)
    if path.exists():
        return
    started = datetime.now(UTC)
    frame, side = pull.pull_panel(provider, family, year, today)  # type: ignore[arg-type]
    pull.write_new(frame, path, side)
    secs = (datetime.now(UTC) - started).total_seconds()
    typer.echo(
        f"{family} {year}: {side['found']}/{side['targets']} contracts, "
        f"{side['rics']['answered']}/{side['rics']['requested']} RICs answered, {secs:.0f} s"
    )


def _registry() -> dict[str, object]:
    from research.option_return_discovery.registry import BY_ID

    return BY_ID  # type: ignore[return-value]


@app.command("dev")
def dev_command(ids: list[str]) -> None:
    """Run configurations on the development period (records them in the ledger)."""
    from research.option_return_discovery import run

    for cid in ids:
        s = run.develop(_registry()[cid])  # type: ignore[arg-type]
        typer.echo(
            f"{cid} dev: net {s['net']:,.0f}  sharpe {s['sharpe']}  pf {s['profit_factor']}  "
            f"trades {s['trades']}  dd {s['max_dd']}  cagr {s['cagr']}  annual {s['annual']}"
        )


@app.command("validate")
def validate_command(ids: list[str]) -> None:
    """Run configurations on the validation period, once each."""
    from research.option_return_discovery import run

    for cid in ids:
        s = run.validate(_registry()[cid])  # type: ignore[arg-type]
        typer.echo(
            f"{cid} val: net {s['net']:,.0f}  sharpe {s['sharpe']}  pf {s['profit_factor']}  "
            f"trades {s['trades']}  dd {s['max_dd']}  cagr {s['cagr']}"
        )


@app.command("void-val")
def void_val_command(
    ids: list[str], reason: str = typer.Option(..., help="the fault, for the ledger")
) -> None:
    """Set aside validation runs that made no trade because of a fault (kept in the ledger)."""
    from research.option_return_discovery import run

    for cid in ids:
        run.void_validation(cid, reason)
        typer.echo(f"{cid}: validation voided ({reason})")


@app.command("ledger")
def ledger_command() -> None:
    from research.option_return_discovery import run

    pl.Config.set_tbl_rows(50)
    pl.Config.set_tbl_cols(20)
    pl.Config.set_tbl_width_chars(250)
    typer.echo(str(run.ledger_table()))


@app.command("select")
def select_command() -> None:
    from research.option_return_discovery import run

    typer.echo(str(run.select(_registry())))  # type: ignore[arg-type]


@app.command("final")
def final_command() -> None:
    from research.option_return_discovery import run

    out = run.final(_registry())  # type: ignore[arg-type]
    typer.echo(out["verdict"])


@app.command("friction")
def friction_command(families: Annotated[list[str] | None, typer.Argument()] = None) -> None:
    """Development unit returns at the quotes and at the mid → results/friction.md (no LSEG)."""
    from research.option_return_discovery.discovery import friction_report

    typer.echo(
        str(friction_report(tuple(families) if families else ("spx", "etf", "stocks", "events")))
    )


@app.command("discovery")
def discovery_command(families: Annotated[list[str] | None, typer.Argument()] = None) -> None:
    """Development unit returns and single-feature sorts → results/discovery.md (no LSEG)."""
    from research.option_return_discovery.discovery import discovery_report

    typer.echo(
        str(discovery_report(tuple(families) if families else ("spx", "etf", "stocks", "events")))
    )


@app.command("report")
def report_command() -> None:
    from research.option_return_discovery import report

    typer.echo(str(report.write()))


if __name__ == "__main__":
    app()
