"""CORP data acquisition (SPEC §2): the coverage probe first; the pull once the probe is read.

SPEC §2: "Do not assume the existing equity option RIC builder supports index options. Verify this
with a small data acquisition test first." The probe answers, before anything is built on them:

- **Underlyings:** how far back LSEG's daily bars go for the S&P 500, SPY, QQQ, IWM, VIX and VIX3M,
  and which Treasury-bill series it holds (2008 onward wanted).
- **Options:** for sample expiries in every year from 2018, which RIC spelling LSEG answers for
  XSP, SPXW, SPY, QQQ and IWM (live or caret form, month letter's case, strike in cents or tenths),
  and, in that spelling, whether the at-the-money pair and a SPEC §5-shaped put and call spread
  (~4% out, at the spec's width) have daily bid and ask from about 30 days out to expiry: the quotes
  a weekly entry and a daily mark-to-market need.

Only daily bars: LSEG's hourly history reaches back about a year (PMCC DEC-07). It reuses the
repo's session and batched fetch, so an outage aborts the probe and writes nothing, and a RIC LSEG
doesn't answer is reported as unanswered, never as a market with no quotes (CLAUDE.md › LSEG).
The report goes to `data_cache/probes/corp_probe_{time}.json` (gitignored, never overwritten); the
console prints counts and dates only.
"""

import json
import logging
import os
import statistics
from collections.abc import Iterator, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any, final

import polars as pl
import structlog
import typer

from pmcc.data.fetch import BarRequest, RicsResult, fetch_rics
from pmcc.data.provider import (
    HistoryProvider,
    Interval,
    TransientError,
    UnreadableAnswerError,
)
from research.conditional_option_risk_pricing.spread_pricing import Right

ROOT = Path(__file__).resolve().parents[2]
PROBES = ROOT / "data_cache" / "probes"

CALL_LETTERS = "ABCDEFGHIJKL"
PUT_LETTERS = "MNOPQRSTUVWX"
OPTION_FIELDS = ("BID", "ASK", "MID_PRICE", "TRDPRC_1", "OPINT_1", "IMP_VOLT", "DELTA")
OHLCV_FIELDS = ("TRDPRC_1", "OPEN_PRC", "HIGH_1", "LOW_1", "ACVOL_UNS")
# Series whose RIC or fields aren't known here: read with every column LSEG sends.
OTHER_SERIES = (".VIX", ".VIX3M", ".VXV", ".XSP", ".IRX", "US3MT=RR", "US1MT=RR")

UNDERLYING_START = date(2007, 12, 1)  # 2008 onward wanted (SPEC §2), a margin for the first days
OPTION_START = date(2017, 11, 1)  # the first sample's decision day is early Jan 2018
FIRST_YEAR = 2018
SAMPLE_MONTHS = (2, 8)
DECISION_DAYS_OUT = 30
OTM_FRACTION = 0.04  # ~0.75 × a 30-day expected move at a typical vol: where SPEC §5's strikes sit
SETTLE_DAYS = 3  # a sample's expiry must be this far past, so it's settled and in caret form
SECONDS_PER_REQUEST = (1.0, 4.0)  # low and high, from the PMCC pulls (LDG §4.15)


class Caret(StrEnum):
    NONE = "live"
    UPPER = "caret, upper-case letter"
    LOWER = "caret, lower-case letter"


@final
@dataclass(frozen=True, slots=True)
class Spelling:
    """One way to write an option's RIC (LDG §3, TD-19): `{ROOT}{M}{DD}{YY}{SSSSS}.U[^{M}{YY}]`.

    `tenths`: the strike field in tenths (SPXW: 7,730 → `77300`), else in cents (QQQ: 625 →
    `62500`). `lower_month`: the month letter in lower case, LSEG's spelling for strikes of 1,000
    or more. The caret's letter is always the call's month letter, for puts too (LDG §3).
    """

    root: str
    tenths: bool
    lower_month: bool
    caret: Caret

    @property
    def name(self) -> str:
        unit = "tenths" if self.tenths else "cents"
        case = "lower" if self.lower_month else "upper"
        return f"{self.root}, strike in {unit}, {case}-case month, {self.caret.value}"


def option_ric(spelling: Spelling, expiry: date, right: Right, strike: float) -> str:
    """`strike`'s RIC in `spelling`. Raises `ValueError` for a strike that doesn't fit five digits
    or isn't a whole number of the field's units."""
    letters = CALL_LETTERS if right is Right.CALL else PUT_LETTERS
    letter = letters[expiry.month - 1]
    letter = letter.lower() if spelling.lower_month else letter
    scaled = strike * (10 if spelling.tenths else 100)
    units = round(scaled)
    if abs(scaled - units) > 1e-6 or not 0 < units <= 99_999:
        raise ValueError(f"strike {strike} doesn't fit a five-digit RIC strike in {spelling.name}")
    ric = f"{spelling.root}{letter}{expiry:%d}{expiry:%y}{units:05d}.U"
    if spelling.caret is Caret.NONE:
        return ric
    caret = CALL_LETTERS[expiry.month - 1]
    caret = caret.lower() if spelling.caret is Caret.LOWER else caret
    return f"{ric}^{caret}{expiry:%y}"


@final
@dataclass(frozen=True, slots=True)
class Underlying:
    """An option family to probe. `spot_ric`'s close × `scale` is the options' underlying level
    (XSP is a tenth of the S&P 500). Strikes are rounded to `strike_round`; `width` is SPEC §5's
    spread width. `spellings` are asked in order; the first that answers is used for the legs."""

    name: str
    spot_ric: str
    scale: float
    strike_round: float
    width: float
    third_fridays: bool
    spellings: tuple[Spelling, ...]


def _equity(root: str, spot_ric: str) -> Underlying:
    spellings = tuple(Spelling(root, False, False, c) for c in (Caret.UPPER, Caret.NONE))
    return Underlying(root, spot_ric, 1.0, 5.0, 5.0, False, spellings)


UNDERLYINGS = (
    Underlying(
        "XSP",
        ".SPX",
        0.1,
        5.0,
        5.0,
        True,
        tuple(
            Spelling("XSP", False, lower, caret)
            for lower in (False, True)
            for caret in (Caret.UPPER, Caret.NONE)
        ),
    ),
    Underlying(
        "SPXW",
        ".SPX",
        1.0,
        25.0,
        50.0,
        False,
        (
            Spelling("SPXW", True, True, Caret.UPPER),
            Spelling("SPXW", True, True, Caret.LOWER),
            Spelling("SPXW", True, True, Caret.NONE),
            Spelling("SPXW", True, False, Caret.UPPER),
        ),
    ),
    _equity("SPY", "SPY.P"),
    _equity("QQQ", "QQQ.O"),
    _equity("IWM", "IWM.P"),
)


def nth_friday(year: int, month: int, n: int) -> date:
    first = date(year, month, 1)
    return first + timedelta(days=(4 - first.weekday()) % 7 + 7 * (n - 1))


def sample_expiries(underlying: Underlying, today: date) -> tuple[date, ...]:
    """The first Friday of each sample month from 2018 (a weekly, never a monthly), and, for an
    underlying whose early listings may be monthlies only, the third Friday too; only those
    settled at least `SETTLE_DAYS` before `today`."""
    nths = (1, 3) if underlying.third_fridays else (1,)
    days = (
        nth_friday(year, month, n)
        for year in range(FIRST_YEAR, today.year + 1)
        for month in SAMPLE_MONTHS
        for n in nths
    )
    return tuple(sorted(d for d in days if d <= today - timedelta(days=SETTLE_DAYS)))


def round_to(value: float, step: float) -> float:
    return round(value / step) * step


@final
@dataclass(frozen=True, slots=True)
class Leg:
    label: str
    right: Right
    strike: float


def sample_legs(underlying: Underlying, spot: float) -> tuple[Leg, ...]:
    """The at-the-money call (asked first, in every spelling), then the at-the-money put and a
    SPEC §5-shaped put spread and call spread `OTM_FRACTION` out, at the spec's width."""
    step, width = underlying.strike_round, underlying.width
    atm = round_to(spot, step)
    put = round_to(spot * (1 - OTM_FRACTION), step)
    call = round_to(spot * (1 + OTM_FRACTION), step)
    return (
        Leg("atm_call", Right.CALL, atm),
        Leg("atm_put", Right.PUT, atm),
        Leg("short_put", Right.PUT, put),
        Leg("long_put", Right.PUT, put - width),
        Leg("short_call", Right.CALL, call),
        Leg("long_call", Right.CALL, call + width),
    )


@final
@dataclass(frozen=True, slots=True)
class Sample:
    underlying: Underlying
    expiry: date
    decision: date  # the last session with a close at least DECISION_DAYS_OUT before expiry
    spot: float
    legs: tuple[Leg, ...]


def decision_day(sessions: Sequence[date], expiry: date) -> date | None:
    """The last session on or before `DECISION_DAYS_OUT` days ahead of `expiry`."""
    target = expiry - timedelta(days=DECISION_DAYS_OUT)
    earlier = [d for d in sessions if d <= target]
    return max(earlier) if earlier else None


def build_samples(
    underlying: Underlying, closes: dict[date, float], today: date
) -> tuple[tuple[Sample, ...], tuple[date, ...]]:
    """Each sample expiry's sample, and the expiries without a spot close to anchor one."""
    sessions = sorted(closes)
    samples: list[Sample] = []
    unanchored: list[date] = []
    for expiry in sample_expiries(underlying, today):
        day = decision_day(sessions, expiry)
        if day is None:
            unanchored.append(expiry)
            continue
        spot = closes[day] * underlying.scale
        samples.append(Sample(underlying, expiry, day, spot, sample_legs(underlying, spot)))
    return tuple(samples), tuple(unanchored)


# --- reading the bars --------------------------------------------------------------------------


def wide(rows: pl.DataFrame) -> dict[date, dict[str, float]]:
    """One RIC's long rows as {day: {field: value}}."""
    table: dict[date, dict[str, float]] = {}
    for stamp, field, value in rows.select("bar_start", "field", "value").iter_rows():
        day = stamp if isinstance(stamp, date) else stamp.date()
        table.setdefault(day, {})[field] = value
    return table


def two_sided(fields: dict[str, float]) -> bool:
    """A bid above zero and an ask at or above it: a quote both legs of a spread can trade."""
    bid, ask = fields.get("BID"), fields.get("ASK")
    return bid is not None and ask is not None and 0 < bid <= ask


def contract_summary(
    ric: str, rows: pl.DataFrame, sessions: Sequence[date], decision: date, expiry: date
) -> dict[str, Any]:
    """What a contract's daily bars hold: counts per field, and the share of the sessions from the
    decision day up to expiry with a two-sided quote (the daily mark a held spread needs)."""
    table = wide(rows)
    life = [d for d in sessions if decision <= d < expiry]
    quoted = [d for d in life if d in table and two_sided(table[d])]
    fields: dict[str, int] = {}
    for values in table.values():
        for name in values:
            fields[name] = fields.get(name, 0) + 1
    entry = next((d for d in life if d > decision), None)
    return {
        "ric": ric,
        "bars": len(table),
        "first": min(table).isoformat() if table else None,
        "last": max(table).isoformat() if table else None,
        "fields": dict(sorted(fields.items())),
        "life_sessions": len(life),
        "life_two_sided": len(quoted),
        "decision_two_sided": decision in table and two_sided(table[decision]),
        "entry_day": entry.isoformat() if entry else None,
        "entry_two_sided": entry is not None and entry in table and two_sided(table[entry]),
        "decision_quote": _quote(table.get(decision)),
    }


def _quote(fields: dict[str, float] | None) -> dict[str, float | None] | None:
    if fields is None:
        return None
    return {name: fields.get(name) for name in ("BID", "ASK", "IMP_VOLT", "DELTA", "OPINT_1")}


def closes_of(result: RicsResult, ric: str) -> dict[date, float]:
    return {d: f["TRDPRC_1"] for d, f in wide(result.series(ric)).items() if "TRDPRC_1" in f}


def series_summary(result: RicsResult, ric: str) -> dict[str, Any]:
    table = wide(result.series(ric))
    if not table:
        miss = result.misses.get(ric)
        return {"ric": ric, "answered": False, "reason": miss.reason.value if miss else None}
    counts: dict[str, int] = {}
    for values in table.values():
        for name in values:
            counts[name] = counts.get(name, 0) + 1
    return {
        "ric": ric,
        "answered": True,
        "first": min(table).isoformat(),
        "last": max(table).isoformat(),
        "bars": len(table),
        "fields": dict(sorted(counts.items())),
    }


# --- the probe ---------------------------------------------------------------------------------


def other_series(discovery: Any, end: date) -> list[dict[str, Any]]:
    """Each of `OTHER_SERIES` read with every column LSEG sends. A RIC LSEG refuses is recorded
    with its error; an outage (`ProviderOutageError`) propagates and aborts the probe."""
    found: list[dict[str, Any]] = []
    for ric in OTHER_SERIES:
        try:
            table = discovery.table(ric, UNDERLYING_START, end)
        except (TransientError, UnreadableAnswerError) as exc:
            found.append({"ric": ric, "answered": False, "error": str(exc)[:300]})
            continue
        found.append(_table_summary(ric, table))
    return found


def _table_summary(ric: str, table: Any) -> dict[str, Any]:
    if not table.rows:
        return {"ric": ric, "answered": False, "columns": list(table.columns)}
    counts = {
        name: sum(1 for _, cells in table.rows if cells[i] is not None)
        for i, name in enumerate(table.columns)
    }
    return {
        "ric": ric,
        "answered": True,
        "first": table.rows[0][0].isoformat(),
        "last": table.rows[-1][0].isoformat(),
        "bars": len(table.rows),
        "columns": counts,
    }


def probe_underlying(
    provider: HistoryProvider, underlying: Underlying, spots: RicsResult, end: date
) -> dict[str, Any]:
    """Stage 1, the at-the-money call in every spelling; stage 2, the other legs in the first
    spelling that answered, per sample."""
    closes = closes_of(spots, underlying.spot_ric)
    sessions = sorted(closes)
    samples, unanchored = build_samples(underlying, closes, end - timedelta(days=1))
    request = BarRequest(OPTION_FIELDS, OPTION_START, end, Interval.DAILY)
    first_asks = {
        (s.expiry, sp): option_ric(sp, s.expiry, s.legs[0].right, s.legs[0].strike)
        for s in samples
        for sp in underlying.spellings
    }
    stage1 = fetch_rics(provider, list(first_asks.values()), request)
    chosen = {
        s.expiry: next((sp for sp in underlying.spellings if first_asks[(s.expiry, sp)]
                        in stage1.answered), None)
        for s in samples
    }  # fmt: skip
    later = {
        (s.expiry, leg.label): option_ric(sp, s.expiry, leg.right, leg.strike)
        for s in samples
        if (sp := chosen[s.expiry]) is not None
        for leg in s.legs[1:]
    }
    stage2 = fetch_rics(provider, list(later.values()), request)
    rows = [
        _sample_row(s, chosen[s.expiry], first_asks, later, stage1, stage2, sessions)
        for s in samples
    ]
    return {
        "underlying": underlying.name,
        "spot_ric": underlying.spot_ric,
        "scale": underlying.scale,
        "spellings_asked": [sp.name for sp in underlying.spellings],
        "unanchored_expiries": [d.isoformat() for d in unanchored],
        "samples": rows,
        "requested": len(stage1.requested) + len(stage2.requested),
        "errors": len(stage1.errors) + len(stage2.errors),
    }


def _sample_row(
    sample: Sample,
    spelling: Spelling | None,
    first_asks: dict[tuple[date, Spelling], str],
    later: dict[tuple[date, str], str],
    stage1: RicsResult,
    stage2: RicsResult,
    sessions: Sequence[date],
) -> dict[str, Any]:
    answering = [
        sp.name for sp in sample.underlying.spellings
        if first_asks[(sample.expiry, sp)] in stage1.answered
    ]  # fmt: skip
    legs: dict[str, Any] = {}
    for leg in sample.legs:
        if spelling is None:
            break
        is_first = leg is sample.legs[0]
        key = (sample.expiry, leg.label)
        ric = first_asks[(sample.expiry, spelling)] if is_first else later[key]
        result = stage1 if is_first else stage2
        if ric in result.answered:
            summary = contract_summary(
                ric, result.series(ric), sessions, sample.decision, sample.expiry
            )
        else:
            summary = {"ric": ric, "answered": False}
        legs[leg.label] = {"right": leg.right.value, "strike": leg.strike, **summary}
    return {
        "expiry": sample.expiry.isoformat(),
        "decision": sample.decision.isoformat(),
        "spot": round(sample.spot, 2),
        "spellings_answering": answering,
        "spelling_used": spelling.name if spelling else None,
        "legs": legs,
    }


def plan() -> dict[str, int]:
    """Requests the probe can make, at most: a RIC unanswered in a batch is asked again alone."""
    today = datetime.now(UTC).date()
    first = sum(len(sample_expiries(u, today)) * len(u.spellings) for u in UNDERLYINGS)
    later = sum(len(sample_expiries(u, today)) * 5 for u in UNDERLYINGS)
    spots = len({u.spot_ric for u in UNDERLYINGS}) + 1
    batches = (first + later) // 25 + 2 * len(UNDERLYINGS) + 1
    return {
        "option_rics_first_stage": first,
        "option_rics_second_stage_at_most": later,
        "series": spots + len(OTHER_SERIES),
        "requests_at_most": batches + first + later + len(OTHER_SERIES),
    }


def run_probe(provider: HistoryProvider, discovery: Any) -> dict[str, Any]:
    end = datetime.now(UTC).date() + timedelta(days=1)
    spot_rics = list(dict.fromkeys([".SPX", *(u.spot_ric for u in UNDERLYINGS)]))
    spots = fetch_rics(
        provider, spot_rics, BarRequest(OHLCV_FIELDS, UNDERLYING_START, end, Interval.DAILY)
    )
    return {
        "probed_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "interval": "daily",
        "underlyings": [series_summary(spots, ric) for ric in spot_rics],
        "other_series": other_series(discovery, end),
        "options": [probe_underlying(provider, u, spots, end) for u in UNDERLYINGS],
    }


# --- console -----------------------------------------------------------------------------------


def console_lines(report: dict[str, Any]) -> Iterator[str]:
    """Counts and dates only, never quotes."""
    for row in [*report["underlyings"], *report["other_series"]]:
        if row["answered"]:
            yield f"{row['ric']:<10} {row['first']} to {row['last']}  {row['bars']} bars"
        else:
            yield f"{row['ric']:<10} not answered"
    for family in report["options"]:
        yield f"\n{family['underlying']}: {family['requested']} RICs asked"
        for sample in family["samples"]:
            yield "  " + _sample_line(sample)


def _sample_line(sample: dict[str, Any]) -> str:
    legs = sample["legs"]
    if not legs:
        return f"{sample['expiry']}  no spelling answered"
    answered = [v for v in legs.values() if v.get("bars")]
    shares = [v["life_two_sided"] / v["life_sessions"] for v in answered if v["life_sessions"]]
    median = f"{statistics.median(shares):.0%}" if shares else "n/a"
    entry = sum(1 for v in answered if v.get("entry_two_sided"))
    return (
        f"{sample['expiry']}  legs {len(answered)}/{len(legs)}  entry two-sided {entry}  "
        f"median life two-sided {median}  [{sample['spelling_used']}]"
    )


def write_report(report: dict[str, Any], directory: Path = PROBES) -> Path:
    """A new file only; refuses to overwrite (LDG §5)."""
    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
    path = directory / f"corp_probe_{stamp}.json"
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(report, handle, indent=2)
        handle.write("\n")
    return path


# --- command -----------------------------------------------------------------------------------

app = typer.Typer(add_completion=False, help="CORP data acquisition (SPEC §2).")


@app.callback()
def main() -> None:
    """CORP data acquisition (SPEC §2)."""


class SessionKind(StrEnum):
    AUTO = "auto"
    PLATFORM = "platform"
    DESKTOP = "desktop"


def _session(kind: SessionKind) -> AbstractContextManager[HistoryProvider]:
    from pmcc.data.lseg import PlatformCredentials, lseg_session, platform_session

    names = ("LSEG_APP_KEY", "LSEG_USERNAME", "LSEG_PASSWORD")
    use_platform = kind is SessionKind.PLATFORM or (
        kind is SessionKind.AUTO and all(os.environ.get(n, "").strip() for n in names)
    )
    if use_platform:
        return platform_session(PlatformCredentials.from_env(os.environ))
    return lseg_session()


@app.command("probe")
def probe_command(
    plan_only: Annotated[bool, typer.Option("--plan-only", help="Print the estimate.")] = False,
    session: Annotated[
        SessionKind,
        typer.Option(help="auto: platform if the three LSEG_* variables are set, else desktop."),
    ] = SessionKind.AUTO,
) -> None:
    """Probe LSEG's daily coverage for CORP's underlyings and options."""
    estimate = plan()
    low, high = (estimate["requests_at_most"] * s / 60 for s in SECONDS_PER_REQUEST)
    typer.echo(f"plan: {estimate}; at most ~{low:.0f} to {high:.0f} min")
    if plan_only:
        return
    structlog.configure(wrapper_class=structlog.make_filtering_bound_logger(logging.ERROR))
    from pmcc.data.lseg.discovery import lseg_discovery

    with _session(session) as provider:
        report = run_probe(provider, lseg_discovery())
    path = write_report(report)  # before printing: a console that can't print loses nothing
    for line in console_lines(report):
        typer.echo(line.encode("ascii", "replace").decode("ascii"))
    typer.echo(f"\nreport: {path.relative_to(ROOT).as_posix()}")


@app.command("pull")
def pull_command(
    instrument: Annotated[str, typer.Option(help="XSP, SPXW, or all.")] = "all",
    first: Annotated[int, typer.Option(help="First year.")] = FIRST_YEAR,
    last: Annotated[int, typer.Option(help="Last year.")] = 2026,
    plan_only: Annotated[bool, typer.Option("--plan-only", help="Print the estimate.")] = False,
    session: Annotated[SessionKind, typer.Option(help="As probe's.")] = SessionKind.AUTO,
) -> None:
    """Pull the underlyings and each instrument's weekly chains, a year a file (SPEC §2)."""
    from research.conditional_option_risk_pricing import pull, settings

    config = settings.load()
    names = list(config.instruments) if instrument == "all" else [instrument]
    years = list(range(first, last + 1))
    for name in names:
        todo = [y for y in years if not pull.year_path(name, y).exists()]
        typer.echo(f"plan: {pull.estimate(config.instruments[name], todo, config.trade)}")
    if plan_only:
        return
    structlog.configure(wrapper_class=structlog.make_filtering_bound_logger(logging.ERROR))
    from pmcc.data.lseg.discovery import lseg_discovery

    today = datetime.now(UTC).date()
    with _session(session) as provider:
        if not pull.UNDERLYING.exists():
            frame = pull.pull_underlying(provider, lseg_discovery(), today + timedelta(days=1))
            pull.write_new(frame, pull.UNDERLYING)
            typer.echo(f"underlying: {frame.height} sessions")
        underlying = pl.read_parquet(pull.UNDERLYING)
        for name in names:
            inst = config.instruments[name]
            for year in years:
                path = pull.year_path(name, year)
                if path.exists():
                    continue
                started = datetime.now(UTC)
                done = pull.pull_year(
                    provider, inst, config.trade, underlying, year, today,
                    config.model.ewma_lambda, config.model.ewma_init_returns,
                )  # fmt: skip
                pull.write_new(done.rows, path, done.sidecar)
                weeks = done.sidecar["weeks"]
                found = sum(1 for w in weeks if w["expiry"])
                rics = done.sidecar["contract_rics"]
                secs = (datetime.now(UTC) - started).total_seconds()
                typer.echo(
                    f"{name} {year}: {found}/{len(weeks)} weeks with an expiry, "
                    f"{rics['answered']}/{rics['requested']} contract RICs answered, "
                    f"{done.rows.height} rows, {secs:.0f} s"
                )


if __name__ == "__main__":
    app()
