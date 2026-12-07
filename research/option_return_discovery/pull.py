"""ORD's data pull (SPEC §4): underlyings, reference data, and four option panels.

Everything lands in the gitignored `data_cache/ord/`, a file per panel and year, never overwritten;
an outage aborts with nothing written for the year it was pulling (CLAUDE.md › LSEG).

- **underlying** (`underlying.parquet`): each stock's and ETF's daily close, unadjusted (the
  prices options were struck in) and split-adjusted, from mid-2017.
- **reference** (`dividends.parquet`, `earnings.parquet`): ex-dividend dates and amounts; actual
  earnings report dates (`TR.EPSActReportDate`).
- **spx** (weekly): SPXW at three tenors (the Fridays nearest 9 and 30 days after the week's first
  session, and the monthly nearest 60) on a moneyness grid, puts −10% to 0 and calls 0 to +5%.
- **etf** (weekly): each ETF's at-the-money call and put and ±5% put and call ~30 days out, and the
  at-the-money pair ~60 days out.
- **stocks** (monthly): on the first session after each monthly expiry, the next monthly's
  at-the-money call and put and ±5% put and call, and the following monthly's at-the-money pair.
- **events**: five sessions before each earnings report date, the at-the-money call and put of
  the first expiry after the report (the nearest Friday, else the monthly).

A target asks its strike candidates in order, one round each, and keeps the first contract with a
bar on the decision day: guessing costs a request per miss (LDG §4.1), so candidates are few.
"""

import math
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, final

import polars as pl

from pmcc.data.fetch import BarRequest, RicsResult, fetch_rics
from pmcc.data.provider import HistoryProvider, Interval
from research.conditional_option_risk_pricing.data_acquisition import (
    OPTION_FIELDS,
    Caret,
    Spelling,
    option_ric,
    wide,
)
from research.conditional_option_risk_pricing.pull import week_starts, write_new
from research.conditional_option_risk_pricing.spread_pricing import Right
from research.option_return_discovery.universe import ETFS, STOCKS, Stock

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / "data_cache" / "ord"
UNDERLYING = CACHE / "underlying.parquet"
DIVIDENDS = CACHE / "dividends.parquet"
EARNINGS = CACHE / "earnings.parquet"
CORP_UNDERLYING = ROOT / "data_cache" / "corp" / "underlying.parquet"
BARS_START = date(2017, 6, 1)
FIRST_YEAR, LAST_YEAR = 2018, 2026
LIVE_DAYS = 10
SECONDS_PER_RIC = (0.06, 0.2)  # CORP's pull ~0.05 s; the probe's guess-heavy asks ~0.15 s

SPX_TENORS: dict[str, tuple[int, tuple[float, ...], tuple[float, ...]]] = {
    # tenor: (target days, put moneyness, call moneyness)
    "w2": (9, (-0.05, -0.03, -0.02, -0.01, 0.0), (0.0, 0.01, 0.02, 0.03)),
    "m1": (30, (-0.10, -0.07, -0.05, -0.03, -0.02, -0.01, 0.0), (0.0, 0.01, 0.02, 0.03, 0.05)),
    "m2": (60, (-0.10, -0.07, -0.05, -0.03, -0.02, -0.01, 0.0), (0.0, 0.01, 0.02, 0.03, 0.05)),
}
WEEKLY_ETFS = ("SPY", "QQQ", "IWM")


# --- calendar ----------------------------------------------------------------------------------


def sessions() -> list[date]:
    """The S&P 500 tape's sessions (CORP's cache, from Dec 2007)."""
    return pl.read_parquet(CORP_UNDERLYING)["day"].to_list()


def on_or_before(days: set[date], day: date) -> date:
    """`day`, or the session before it when it's a holiday."""
    while day not in days:
        day -= timedelta(days=1)
    return day


def nearest_friday(t: date, target_days: int) -> date:
    aim = t + timedelta(days=target_days)
    back = aim - timedelta(days=(aim.weekday() - 4) % 7)
    ahead = back + timedelta(days=7)
    return back if (aim - back) <= (ahead - aim) and back > t else ahead


def third_friday(year: int, month: int) -> date:
    first = date(year, month, 1)
    return first + timedelta(days=(4 - first.weekday()) % 7 + 14)


def monthly_expiries(days: set[date], first: date, last: date) -> list[date]:
    """Each month's standard expiry (the third Friday, or the session before a holiday)."""
    out: list[date] = []
    y, m = first.year, first.month
    while date(y, m, 1) <= last:
        out.append(on_or_before(days, third_friday(y, m)))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


# --- spelling ----------------------------------------------------------------------------------


def spellings(root: str, strike: float, expiry: date, today: date, index: bool) -> list[Spelling]:
    """Tenths and a lower-case month for SPXW and for strikes of 1,000 or more (ORD-02)."""
    big = index or strike >= 1000
    forms = [Caret.UPPER] + ([Caret.NONE] if expiry >= today - timedelta(days=LIVE_DAYS) else [])
    return [Spelling(root, big, big, f) for f in forms]


def rics_for(
    root: str, strike: float, expiry: date, right: Right, today: date, index: bool
) -> list[str]:
    out: list[str] = []
    for sp in spellings(root, strike, expiry, today, index):
        try:
            out.append(option_ric(sp, expiry, right, strike))
        except ValueError:
            continue
    return out


def round_to(value: float, step: float) -> float:
    return round(round(value / step) * step, 4)


def equity_step(spot: float) -> float:
    """The grid an at-the-money candidate is rounded to first (fallbacks coarsen it)."""
    if spot < 25:
        return 1.0
    if spot < 100:
        return 2.5
    if spot < 1000:
        return 5.0
    return 10.0


def equity_candidates(target: float, spot: float) -> tuple[float, ...]:
    step = equity_step(spot)
    coarse = (step, step * 2, step / 2) if step != 2.5 else (2.5, 5.0, 1.0)
    return tuple(dict.fromkeys(round_to(target, s) for s in coarse if s > 0))


# --- targets and rounds ------------------------------------------------------------------------


@final
@dataclass(frozen=True, slots=True)
class Target:
    """One contract wanted: the first of `strikes` with a bar on `decision` is kept."""

    family: str
    name: str
    decision: date
    tenor: str
    label: str
    expiry: date
    right: Right
    strikes: tuple[float, ...]
    root: str
    index: bool = False


@final
@dataclass(slots=True)
class Gathered:
    rows: list[pl.DataFrame] = field(default_factory=list[pl.DataFrame])
    chosen: dict[Target, tuple[float, str]] = field(default_factory=dict[Target, tuple[float, str]])
    requested: int = 0
    answered: int = 0
    errors: int = 0


ROW_SCHEMA = {
    "family": pl.String(),
    "name": pl.String(),
    "decision": pl.Date(),
    "tenor": pl.String(),
    "label": pl.String(),
    "expiry": pl.Date(),
    "right": pl.String(),
    "strike": pl.Float64(),
    "ric": pl.String(),
    "day": pl.Date(),
    "field": pl.String(),
    "value": pl.Float64(),
}


def ask_targets(
    provider: HistoryProvider, targets: Sequence[Target], request: BarRequest, today: date
) -> Gathered:
    """Round r asks each still-open target's r-th candidate, in every spelling."""
    got = Gathered()
    open_targets = list(targets)
    for turn in range(max((len(t.strikes) for t in targets), default=0)):
        asking: dict[str, list[tuple[Target, float]]] = {}
        for t in open_targets:
            if turn >= len(t.strikes):
                continue
            k = t.strikes[turn]
            for ric in rics_for(t.root, k, t.expiry, t.right, today, t.index):
                asking.setdefault(ric, []).append((t, k))
        if not asking:
            break
        result = fetch_rics(provider, list(asking), request)
        got.requested += len(result.requested)
        got.answered += len(result.answered)
        got.errors += len(result.errors)
        _keep(result, asking, got)
        open_targets = [t for t in open_targets if t not in got.chosen]
    return got


def _keep(result: RicsResult, asking: dict[str, list[tuple[Target, float]]], got: Gathered) -> None:
    for ric, wanted in asking.items():
        if ric not in result.answered:
            continue
        series = result.series(ric)
        table = wide(series)
        for t, k in wanted:
            if t in got.chosen or t.decision not in table:
                continue
            got.chosen[t] = (k, ric)
            life = series.filter(
                (pl.col("bar_start") >= t.decision) & (pl.col("bar_start") <= t.expiry)
            )
            got.rows.append(
                pl.DataFrame(
                    {
                        "family": t.family,
                        "name": t.name,
                        "decision": t.decision,
                        "tenor": t.tenor,
                        "label": t.label,
                        "expiry": t.expiry,
                        "right": t.right.value,
                        "strike": k,
                        "ric": ric,
                        "day": life["bar_start"],
                        "field": life["field"],
                        "value": life["value"],
                    },
                    schema=ROW_SCHEMA,
                )
            )


def gathered_frame(got: Gathered) -> pl.DataFrame:
    if not got.rows:
        return pl.DataFrame(schema=ROW_SCHEMA)
    return pl.concat(got.rows).sort("name", "decision", "tenor", "label", "day", "field")


def sidecar(
    family: str, year: int, targets: Sequence[Target], got: Gathered, rows: int
) -> dict[str, Any]:
    by_label: dict[str, list[int]] = {}
    for t in targets:
        pair = by_label.setdefault(f"{t.tenor}/{t.label}", [0, 0])
        pair[0] += 1
        pair[1] += t in got.chosen
    return {
        "family": family,
        "year": year,
        "pulled_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "interval": "daily",
        "fields": list(OPTION_FIELDS),
        "targets": len(targets),
        "found": len(got.chosen),
        "by_label": {k: {"targets": v[0], "found": v[1]} for k, v in sorted(by_label.items())},
        "rics": {"requested": got.requested, "answered": got.answered, "error_batches": got.errors},
        "rows": rows,
    }


# --- the panels' targets -----------------------------------------------------------------------


def spx_targets(days: list[date], spx: dict[date, float], year: int, last: date) -> list[Target]:
    dayset = set(days)
    monthlies = monthly_expiries(dayset, date(year, 1, 1), date(year + 1, 4, 1))
    out: list[Target] = []
    for t in week_starts(days, date(year, 1, 1), date(year, 12, 31)):
        spot = spx[t]
        for tenor, (aim, puts, calls) in SPX_TENORS.items():
            # ~60-day weeklies weren't always listed yet (2020's were not): m2 is the monthly.
            expiry = (
                _nearest(monthlies, t, aim, 50, 80)
                if tenor == "m2"
                else on_or_before(dayset, nearest_friday(t, aim))
            )
            if expiry is None or expiry > last:
                continue
            for right, grid in ((Right.PUT, puts), (Right.CALL, calls)):
                for m in grid:
                    step = 5.0 if abs(m) <= 0.03 else 25.0
                    k = round_to(spot * (1 + m), step)
                    alt = round_to(spot * (1 + m), 25.0 if step == 5.0 else 5.0)
                    label = f"{right.value}{round(m * 100):+d}"
                    out.append(
                        Target(
                            "spx",
                            "SPX",
                            t,
                            tenor,
                            label,
                            expiry,
                            right,
                            tuple(dict.fromkeys((k, alt))),
                            "SPXW",
                            index=True,
                        )
                    )
    return out


def _pair(
    family: str, name: str, t: date, tenor: str, expiry: date, spot: float, root: str
) -> list[Target]:
    cands = equity_candidates(spot, spot)
    return [
        Target(family, name, t, tenor, f"{r.value}+0", expiry, r, cands, root)
        for r in (Right.CALL, Right.PUT)
    ]


def _wings(
    family: str, name: str, t: date, tenor: str, expiry: date, spot: float, root: str
) -> list[Target]:
    return [
        Target(
            family,
            name,
            t,
            tenor,
            "P-5",
            expiry,
            Right.PUT,
            equity_candidates(spot * 0.95, spot),
            root,
        ),
        Target(
            family,
            name,
            t,
            tenor,
            "C+5",
            expiry,
            Right.CALL,
            equity_candidates(spot * 1.05, spot),
            root,
        ),
    ]


def etf_targets(
    days: list[date], closes: dict[str, dict[date, float]], year: int, last: date
) -> list[Target]:
    dayset = set(days)
    monthlies = monthly_expiries(dayset, date(year, 1, 1), date(year + 1, 4, 1))
    out: list[Target] = []
    for t in week_starts(days, date(year, 1, 1), date(year, 12, 31)):
        for etf in ETFS:
            spot = closes.get(etf.ticker, {}).get(t)
            if spot is None:
                continue
            m1 = (
                on_or_before(dayset, nearest_friday(t, 30))
                if etf.ticker in WEEKLY_ETFS
                else _nearest(monthlies, t, 30, 21, 49)
            )
            m2 = _nearest(monthlies, t, 60, 50, 80)
            if m1 is not None and m1 <= last:
                out += _pair("etf", etf.ticker, t, "m1", m1, spot, etf.ticker)
                out += _wings("etf", etf.ticker, t, "m1", m1, spot, etf.ticker)
            if m2 is not None and m2 <= last:
                out += _pair("etf", etf.ticker, t, "m2", m2, spot, etf.ticker)
    return out


def _nearest(expiries: Sequence[date], t: date, aim: int, low: int, high: int) -> date | None:
    ok = [e for e in expiries if low <= (e - t).days <= high]
    return min(ok, key=lambda e: (abs((e - t).days - aim), e)) if ok else None


def stock_decisions(days: list[date], year: int) -> list[tuple[date, date, date]]:
    """(decision, front, second): the session after each monthly expiry, the next two monthlies."""
    dayset = set(days)
    exps = monthly_expiries(dayset, date(year - 1, 12, 1), date(year + 1, 3, 1))
    out: list[tuple[date, date, date]] = []
    for prev, front, second in zip(exps, exps[1:], exps[2:], strict=False):
        after = [d for d in days if d > prev]
        if not after:
            continue
        t = after[0]
        if t.year == year:
            out.append((t, front, second))
    return out


def stock_targets(
    days: list[date], closes: dict[str, dict[date, float]], year: int, last: date
) -> list[Target]:
    out: list[Target] = []
    for t, front, second in stock_decisions(days, year):
        for s in STOCKS:
            spot = closes.get(s.ticker, {}).get(t)
            if spot is None or front > last:
                continue
            out += _pair("stocks", s.ticker, t, "m1", front, spot, s.root_on(front))
            out += _wings("stocks", s.ticker, t, "m1", front, spot, s.root_on(front))
            if second <= last:
                out += _pair("stocks", s.ticker, t, "m2", second, spot, s.root_on(second))
    return out


EVENT_LEAD = 5  # sessions before the report date
WING_MONEYNESS = (0.06, 0.10)


def event_targets(
    days: list[date],
    closes: dict[str, dict[date, float]],
    earnings: dict[str, list[date]],
    year: int,
    last: date,
    wings: bool = False,
) -> list[Target]:
    """The events panel's at-the-money pair, or (`wings`, ORD-06) its ±6% and ±10% wings."""
    dayset = set(days)
    index = {d: i for i, d in enumerate(days)}
    out: list[Target] = []
    for s in STOCKS:
        for report in earnings.get(s.ticker, []):
            if report.year != year or report not in index or index[report] < EVENT_LEAD:
                continue
            t = days[index[report] - EVENT_LEAD]
            spot = closes.get(s.ticker, {}).get(t)
            weekly = on_or_before(dayset, report + timedelta(days=(4 - report.weekday()) % 7 or 7))
            if weekly <= report:
                weekly = on_or_before(dayset, weekly + timedelta(days=7))
            if spot is None or weekly > last:
                continue
            root = s.root_on(weekly)
            if wings:
                for m in WING_MONEYNESS:
                    for r, sign in ((Right.PUT, -1), (Right.CALL, 1)):
                        k = spot * (1 + sign * m)
                        label = f"{r.value}{sign * round(m * 100):+d}"
                        out.append(
                            Target(
                                "events",
                                s.ticker,
                                t,
                                "e1",
                                label,
                                weekly,
                                r,
                                equity_candidates(k, spot),
                                root,
                            )
                        )
                continue
            cands = equity_candidates(spot, spot)
            for r in (Right.CALL, Right.PUT):
                out.append(
                    Target("events", s.ticker, t, "e1", f"{r.value}+0", weekly, r, cands, root)
                )
    return out


# --- underlying and reference ------------------------------------------------------------------


def pull_underlying(provider: HistoryProvider, reference: Any, end: date) -> pl.DataFrame:
    """Each name's RIC with the longest history; its unadjusted and adjusted closes."""
    names: list[Stock] = [*STOCKS, *ETFS]
    request = BarRequest(("TRDPRC_1",), BARS_START, end, Interval.DAILY)
    adjusted = fetch_rics(provider, [r for s in names for r in s.rics], request)
    frames: list[pl.DataFrame] = []
    for s in names:
        counts = {r: len(wide(adjusted.series(r))) for r in s.rics}
        ric = max(s.rics, key=lambda r: counts[r])
        if counts[ric] == 0:
            continue
        raw = reference.unadjusted([ric], ["TRDPRC_1"], BARS_START, end)
        un = {d: f["TRDPRC_1"] for d, f in wide(raw.rows).items() if "TRDPRC_1" in f}
        adj = {d: f["TRDPRC_1"] for d, f in wide(adjusted.series(ric)).items() if "TRDPRC_1" in f}
        days = sorted(set(un) & set(adj))
        frames.append(
            pl.DataFrame(
                {
                    "ticker": s.ticker,
                    "ric": ric,
                    "day": days,
                    "close": [un[d] for d in days],
                    "close_adj": [adj[d] for d in days],
                }
            )
        )
    return pl.concat(frames)


REFERENCE_DATES = {"SDate": "2017-06-01", "EDate": "2026-12-31"}
# Without Period=FQ0, Frq=FQ is ignored and the dates are fiscal years' (ORD-02).
QUARTERS = REFERENCE_DATES | {"Period": "FQ0", "Frq": "FQ"}


def _chunks(rics: dict[str, str]) -> Iterable[tuple[list[str], dict[str, str]]]:
    names = list(rics.items())
    for i in range(0, len(names), 20):
        chunk = dict(names[i : i + 20])
        yield list(chunk.values()), {v: k for k, v in chunk.items()}


def pull_dividends(reference: Any, rics: dict[str, str]) -> pl.DataFrame:
    fields = ["TR.DivExDate", "TR.DivUnadjustedGross"]
    frames = [
        _named(
            reference.records(asked, fields, REFERENCE_DATES), back, ["ric", "ex_date", "amount"]
        )
        for asked, back in _chunks(rics)
    ]
    return (
        pl.concat(frames)
        .drop_nulls()
        .with_columns(pl.col("ex_date").str.to_date(), pl.col("amount").cast(pl.Float64))
        .unique()
        .sort("ticker", "ex_date")
    )


def pull_earnings(reference: Any, rics: dict[str, str]) -> pl.DataFrame:
    frames = [
        _named(
            reference.records(asked, ["TR.EPSActReportDate"], QUARTERS),
            back,
            ["ric", "report_date"],
        )
        for asked, back in _chunks(rics)
    ]
    ear = pl.concat(frames).drop_nulls().with_columns(pl.col("report_date").str.to_date()).unique()
    return ear.sort("ticker", "report_date")


def _named(table: pl.DataFrame, back: dict[str, str], names: list[str]) -> pl.DataFrame:
    table = table.rename(dict(zip(table.columns, names, strict=True)))
    return table.with_columns(pl.col("ric").replace_strict(back, default=None).alias("ticker"))


# --- files and the plan ------------------------------------------------------------------------


def panel_path(family: str, year: int) -> Path:
    return CACHE / family / f"{year}.parquet"


def closes_by_name(frame: pl.DataFrame) -> dict[str, dict[date, float]]:
    out: dict[str, dict[date, float]] = {}
    for ticker, day, close in frame.select("ticker", "day", "close").iter_rows():
        out.setdefault(ticker, {})[day] = close
    return out


TargetBuilder = Callable[[int], list[Target]]


def builders(today: date) -> dict[str, TargetBuilder]:
    days = sessions()
    last = days[-1]
    under = pl.read_parquet(CORP_UNDERLYING)
    spx = {
        d: float(v)
        for d, v in zip(under["day"].to_list(), under["SPX"].to_list(), strict=True)
        if v
    }
    out: dict[str, TargetBuilder] = {"spx": lambda y: spx_targets(days, spx, y, last)}
    if UNDERLYING.exists():
        closes = closes_by_name(pl.read_parquet(UNDERLYING))
        out["etf"] = lambda y: etf_targets(days, closes, y, last)
        out["stocks"] = lambda y: stock_targets(days, closes, y, last)
        if EARNINGS.exists():
            earn: dict[str, list[date]] = {}
            for ticker, d in pl.read_parquet(EARNINGS).select("ticker", "report_date").iter_rows():
                earn.setdefault(ticker, []).append(d)
            out["events"] = lambda y: event_targets(days, closes, earn, y, last)
            out["eventwings"] = lambda y: event_targets(days, closes, earn, y, last, wings=True)
    return out


def plan(families: Iterable[str], years: Sequence[int], today: date) -> list[dict[str, Any]]:
    made = builders(today)
    rows: list[dict[str, Any]] = []
    for fam in families:
        if fam not in made:
            rows.append({"family": fam, "note": "needs the underlying (and earnings) pulled first"})
            continue
        todo = [y for y in years if not panel_path(fam, y).exists()]
        n = sum(len(made[fam](y)) for y in todo)
        rics = n * 1.25  # spellings for live contracts and fallback rounds, roughly
        low, high = (math.ceil(rics * s / 60) for s in SECONDS_PER_RIC)
        rows.append(
            {
                "family": fam,
                "years": todo,
                "targets": n,
                "rics_about": round(rics),
                "minutes": [low, high],
            }
        )
    return rows


def request_for(year: int) -> BarRequest:
    return BarRequest(
        OPTION_FIELDS, date(year, 1, 1) - timedelta(days=7), date(year + 1, 3, 15), Interval.DAILY
    )


def pull_panel(
    provider: HistoryProvider, family: str, year: int, today: date
) -> tuple[pl.DataFrame, dict[str, Any]]:
    targets = builders(today)[family](year)
    got = ask_targets(provider, targets, request_for(year), today)
    frame = gathered_frame(got)
    return frame, sidecar(family, year, targets, got, frame.height)


__all__ = ["write_new"]
