"""FTG-01's commands (`just ftg-pull`, `just ftg-edgar`, `just ftg CMD`).

- `pull`: LSEG (SPEC §3), parts `actuals`, `consensus`, `detail`, `prices`; `--plan-only` first.
- `edgar`: EDGAR's filing lists and XBRL facts; `--documents` adds the 10-K and 10-Q texts,
  `--releases` the restatement audit's sample of earnings releases.
- `relationships`, `build`, `analyze`, `audit`: from the caches only, no network.
"""

import logging
from enum import StrEnum
from typing import Annotated

import structlog
import typer

from research.conditional_option_risk_pricing.data_acquisition import SessionKind
from research.fundamental_transmission import lseg_pull as lp

app = typer.Typer(add_completion=False, help="FTG-01: fundamental transmission research.")

SECONDS_PER_REQUEST = {
    "actuals": (2, 6),
    "consensus": (3, 10),
    "detail": (4, 20),
    "prices": (5, 20),
}


class Part(StrEnum):
    ACTUALS = "actuals"
    CONSENSUS = "consensus"
    DETAIL = "detail"
    PRICES = "prices"


def _detail_asks() -> list[lp.Ask] | None:
    """The detail requests, or None until the actuals (which date each window) are kept."""
    from research.fundamental_transmission import normalize as nz

    if not any((lp.RAW / "actuals").glob("*.json")):
        return None
    return lp.detail_asks(lp.detail_windows(nz.report_dates(nz.actuals())))


def _asks(part: Part) -> list[lp.Ask]:
    if part is Part.ACTUALS:
        return lp.actuals_asks()
    if part is Part.CONSENSUS:
        return lp.consensus_asks()
    return _detail_asks() or []


def _plan(parts: list[Part]) -> None:
    low = high = 0.0
    for part in parts:
        if part is Part.PRICES:
            n, todo = 2, sum(not p.exists() for p in (lp.PRICES_ADJUSTED, lp.PRICES_UNADJUSTED))
        elif part is Part.DETAIL and _detail_asks() is None:
            n = todo = 230  # estimated: ~38 quarters x ~3 groups x 2 measures
        else:
            asks = _asks(part)
            n, todo = len(asks), sum(not a.path.exists() for a in asks)
        a, b = SECONDS_PER_REQUEST[part.value]
        low, high = low + todo * a, high + todo * b
        typer.echo(f"  {part.value}: {n} requests, {todo} not yet kept")
    typer.echo(f"plan: ~{low / 60:.0f} to {high / 60:.0f} min")


@app.command()
def pull(
    part: Annotated[list[Part] | None, typer.Option(help="Parts (default: all, in order).")] = None,
    plan_only: Annotated[bool, typer.Option("--plan-only", help="Print the estimate.")] = False,
    session: Annotated[SessionKind, typer.Option(help="auto, platform or desktop.")] = (
        SessionKind.AUTO
    ),
) -> None:
    """Pull FTG-01's LSEG data into data_cache/ftg/lseg/ (never overwriting)."""
    parts = part or list(Part)
    _plan(parts)
    if plan_only:
        return
    structlog.configure(wrapper_class=structlog.make_filtering_bound_logger(logging.ERROR))
    from pmcc.data.lseg.explore import lseg_explore
    from research.ftg_data_probe.probe import open_session, session_kind

    kind = session_kind(session)
    failed: list[str] = []
    with open_session(kind) as provider:
        explore = lseg_explore()
        for p in parts:
            if p is Part.PRICES:
                lp.pull_prices(explore, provider)
                continue
            failed += lp.run_asks(explore, _asks(p), kind.value)
    if failed:
        typer.echo(f"{len(failed)} requests failed (data_cache/ftg/lseg/errors/); rerun to retry")
        raise typer.Exit(1)


@app.command()
def edgar(
    documents: Annotated[bool, typer.Option(help="Also the 10-K and 10-Q documents.")] = False,
    releases: Annotated[bool, typer.Option(help="Also the audit's 20 earnings releases.")] = False,
    plan_only: Annotated[bool, typer.Option("--plan-only", help="Print the estimate.")] = False,
) -> None:
    """Pull EDGAR's filing lists, XBRL facts and (with --documents) the periodic filings."""
    from research.fundamental_transmission import edgar as ed

    if plan_only:
        counts = ed.plan() | ({"releases": 40} if releases else {})
        typer.echo(f"plan: {counts} requests (~{sum(counts.values()) * 0.6 / 60:.0f} min)")
        return
    typer.echo(f"fetched: {ed.pull(documents)}")
    if releases:
        from research.fundamental_transmission import audit as a

        typer.echo(f"releases: {a.releases(fetch=True).height} kept")


@app.command()
def relationships() -> None:
    """Classify every counterparty mention in the kept filings → results/relationships.csv."""
    from research.fundamental_transmission import build as b

    evidence, summary = b.relationships()
    typer.echo(f"{evidence.height} customer/supplier evidence rows; {summary.height} pair-types")


@app.command()
def build(
    detail: Annotated[
        bool, typer.Option(help="Use the broker estimates (--no-detail: skip).")
    ] = True,
) -> None:
    """Source events and pairs → results/local/ and the derived results/*.csv."""
    from research.fundamental_transmission import build as b

    events, pairs = b.build(with_detail=detail)
    typer.echo(f"{events.height} events, {pairs.height} pairs, {int(pairs['linked'].sum())} linked")


@app.command()
def analyze() -> None:
    """The frozen tests (SPEC §8) → results/summary.json and results/REPORT.md."""
    from research.fundamental_transmission import analysis, report

    summary = analysis.analyze()
    report.write()
    for name, h in summary["hypotheses"].items():
        typer.echo(f"{name}: {h['verdict']}")


@app.command()
def audit() -> None:
    """Restatement audit from kept files → results/restatement_audit.csv, release_audit.csv."""
    from research.fundamental_transmission import audit as a

    typer.echo(f"XBRL: {int(a.restatements()['flag'].sum())} quarters flagged")
    typer.echo(f"releases: {int(a.releases()['flag'].sum())} flagged")


@app.command()
def run(
    detail: Annotated[bool, typer.Option(help="Use the broker estimates.")] = True,
) -> None:
    """Everything from the caches: relationships, build, audit (XBRL), analyze."""
    build(detail)
    audit()
    analyze()


if __name__ == "__main__":
    app()
