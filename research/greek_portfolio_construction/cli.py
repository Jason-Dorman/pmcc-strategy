"""GPC-01's commands (`just gpc-pull`, `just gpc run`).

- `pull`: the bounded LSEG snapshot (SPEC §4.2) into `data_cache/gpc/`; `--plan-only` first.
- `run`: from the caches only, no network: the screens, positions, scenarios and groups →
  `results/`.
"""

import logging
from datetime import datetime
from typing import Annotated
from zoneinfo import ZoneInfo

import structlog
import typer

from research.conditional_option_risk_pricing.data_acquisition import SessionKind

app = typer.Typer(add_completion=False, help="GPC-01: Greek-driven portfolio construction.")


@app.command("pull")
def pull_command(
    plan_only: Annotated[bool, typer.Option("--plan-only", help="Print the estimate.")] = False,
    session: Annotated[SessionKind, typer.Option(help="auto, platform or desktop.")] = (
        SessionKind.AUTO
    ),
) -> None:
    """Pull GPC-01's snapshot into data_cache/gpc/ (never overwriting; a rerun resumes)."""
    from research.greek_portfolio_construction import pull as p
    from research.greek_portfolio_construction.settings import load

    parts = p.plan(load())
    n = sum(parts.values())
    low, high = (n * s / 60 for s in p.SECONDS_PER_RIC)
    typer.echo(f"plan: about {n} RICs left {parts}; ~{low:.0f} to {high:.0f} min")
    if plan_only or n == 0:
        return
    structlog.configure(wrapper_class=structlog.make_filtering_bound_logger(logging.ERROR))
    from pmcc.data.lseg.reference import lseg_reference
    from research.ftg_data_probe.probe import open_session, session_kind

    today = datetime.now(ZoneInfo("America/New_York")).date()
    with open_session(session_kind(session)) as provider:
        p.pull(provider, lseg_reference(), today)
    typer.echo("pull complete")


@app.command()
def run() -> None:
    """Everything from the caches: underlyings, positions, scenarios, groups → results/."""
    from research.greek_portfolio_construction import report

    for line in report.write():
        typer.echo(line)


if __name__ == "__main__":
    app()
