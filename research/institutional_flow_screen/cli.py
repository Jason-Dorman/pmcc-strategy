"""IFA-01's commands (`just ifa-pull`, `just ifa run`).

- `pull`: LSEG (SPEC §2): daily bars, unadjusted closes, distributions, launch dates;
  `--plan-only` first.
- `run`: from the cache only, no network: coverage, signals, every measure → results/.
"""

import logging
from typing import Annotated

import structlog
import typer

from research.conditional_option_risk_pricing.data_acquisition import SessionKind
from research.institutional_flow_screen import pull as p

app = typer.Typer(add_completion=False, help="IFA-01: institutional flow alignment screen.")
SECONDS_PER_REQUEST = (3, 15)


@app.command("pull")
def pull_command(
    plan_only: Annotated[bool, typer.Option("--plan-only", help="Print the estimate.")] = False,
    session: Annotated[SessionKind, typer.Option(help="auto, platform or desktop.")] = (
        SessionKind.AUTO
    ),
) -> None:
    """Pull IFA-01's LSEG data into data_cache/ifa/ (never overwriting)."""
    left = p.requests_left()
    n = sum(left.values())
    low, high = (n * s / 60 for s in SECONDS_PER_REQUEST)
    typer.echo(f"plan: {left} requests; ~{low:.1f} to {high:.1f} min")
    if plan_only or n == 0:
        return
    structlog.configure(wrapper_class=structlog.make_filtering_bound_logger(logging.ERROR))
    from pmcc.data.lseg.explore import lseg_explore
    from research.ftg_data_probe.probe import open_session, session_kind

    with open_session(session_kind(session)) as provider:
        failed = p.pull(provider, lseg_explore())
    if failed:
        typer.echo(f"informational parts failed (data_cache/ifa/errors/): {failed}")


@app.command()
def run() -> None:
    """Everything from the cache: coverage, signals, measures → results/."""
    from research.institutional_flow_screen import report

    verdicts = report.write()
    for name, verdict in verdicts.items():
        typer.echo(f"{name}: {verdict}")


if __name__ == "__main__":
    app()
