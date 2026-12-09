"""GP-23 §3: Group A's hourly window, preserved before LSEG's rolling retention drops it.

LSEG keeps hourly bars for about the last year only (stage 0, DATA_QUALITY §1.1). This pull keeps
what is left for the contracts the original weekly wheel (A1h) and PMCC (A4h) need, oldest first:

1. `probe`: each Group A underlying's hourly bars from October 2025, and one ATM weekly call per
   name every other week, hourly; the earliest hourly session each name still has.
2. `underlying`: each name's hourly bars from its earliest session to today.
3. the contracts: at every week-open from that session, W7's band (weekly puts and calls) and
   L180's (the ~180-day monthly calls), asked daily first and then hourly for those that
   answered, over the same span, so the hourly rules and the daily adaptations meet on the same
   dates and contracts. A file per month of first need, oldest first; written once, never
   overwritten, and a rerun resumes where it stopped.

An outage raises before the part in progress writes anything (CLAUDE.md › LSEG access).
"""

import bisect
import json
import math
import re
import time
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, final

import polars as pl

from pmcc.data.fetch import BarRequest, fetch_rics
from pmcc.data.provider import HistoryProvider, Interval, RawHistory
from research.conditional_option_risk_pricing.data_acquisition import Caret, Spelling, option_ric
from research.conditional_option_risk_pricing.pull import write_new
from research.conditional_option_risk_pricing.spread_pricing import Right as CorpRight
from research.greek_portfolio_construction.bsm import Right
from research.greek_portfolio_construction.phase2 import plan, sources
from research.greek_portfolio_construction.phase2.sources import Closes
from research.greek_portfolio_construction.phase2.stage0 import (
    OPTION_FIELDS,
    expired,
    ric_for,
    root_of,
)

HOURLY_DIR = sources.DATA / "gpc2" / "hourly"
PROBE = HOURLY_DIR / "probe.parquet"
UNDERLYING = HOURLY_DIR / "underlying_hourly.parquet"
DAILY_PART = HOURLY_DIR / "daily"
HOURLY_PART = HOURLY_DIR / "hourly"

PROBE_FROM = date(2025, 10, 1)  # before stage 0's last empty sample (2025-12-05)
PROBE_TO = date(2026, 4, 1)  # after its first answered one (2026-03-06)
PROBE_EVERY_WEEKS = 2
UNDERLYING_FIELDS = ("TRDPRC_1", "BID", "ASK", "HIGH_1", "LOW_1", "ACVOL_UNS")
HOURLY_FIELDS = ("BID", "ASK", "TRDPRC_1")
STAGES = ("W7", "L180")  # the original wheel's and PMCC's contracts (A1, A4)
BATCH = 25
BARS_PER_SESSION = 8  # an option's hourly bars on a full session (stage 0)
CALENDAR_AHEAD_DAYS = 200  # expiries come from a calendar past the last decision (it ends 2027)
SPELLING_SLACK_DAYS = 14  # near expiry the caret form may lag: a miss is asked in the other form


# --- closes -----------------------------------------------------------------------------------


def closes(name: str) -> Closes:
    """ORD's closes (SOFI's from Phase 1), extended past ORD's last day by Phase 1's bars, which
    run to the snapshot session. The extension's adjusted close is its close: no split or
    distribution falls in those few sessions for these names."""
    base = sources.closes(name)
    from research.greek_portfolio_construction import pull as p1

    ric = p1.spot_state().rics[name]
    bars = pl.read_parquet(p1.BARS).filter((pl.col("ric") == ric) & (pl.col("field") == "TRDPRC_1"))
    later = bars.filter(pl.col("bar_start").cast(pl.Date) > base.last).sort("bar_start")
    days = tuple(later["bar_start"].cast(pl.Date).to_list())
    values = tuple(float(v) for v in later["value"].to_list())
    return Closes(base.days + days, base.close + values, base.adjusted + values)


def close_before(c: Closes, day: date) -> float | None:
    i = bisect.bisect_right(c.days, day) - 1
    return c.close[i] if i >= 0 else None


# --- the probe ----------------------------------------------------------------------------------


@final
@dataclass(frozen=True, slots=True)
class ProbeAsk:
    name: str
    week_open: date
    expiry: date
    strike: float
    ric: str


def probe_asks(names: Sequence[str], today: date) -> list[ProbeAsk]:
    span = sources.sessions(PROBE_FROM, PROBE_TO + timedelta(days=CALENDAR_AHEAD_DAYS))
    opens = [d for d in plan.week_opens(span) if d < PROBE_TO][::PROBE_EVERY_WEEKS]
    out: list[ProbeAsk] = []
    for name in names:
        c = closes(name)
        for d in opens:
            spot = close_before(c, d)
            if spot is None:
                continue
            expiry = plan.week_finals(span)[d]
            k = round(spot * 2) / 2
            ric = ric_for(root_of(name), expiry, Right.CALL, k, today)
            if ric is not None:
                out.append(ProbeAsk(name, d, expiry, k, ric))
    return out


def earliest(probe: pl.DataFrame, side: Mapping[str, Any]) -> dict[str, date]:
    """Each name's first hourly session: the earlier of its underlying's first hourly bar and its
    first probed option with hourly bars."""
    out: dict[str, date] = {}
    for name, ric in side["underlying_rics"].items():
        rows = probe.filter((pl.col("ric") == ric) & (pl.col("kind") == "underlying"))
        days = [d.date() for d in rows["bar_start"].to_list()]
        opts = [
            date.fromisoformat(a["week_open"])
            for a in side["options"]
            if a["name"] == name and a["hourly_bars"] > 0
        ]
        found = [*days, *opts]
        if found:
            out[name] = min(found)
    return out


# --- the plan -------------------------------------------------------------------------------------


@final
@dataclass(frozen=True, slots=True)
class Need:
    """A contract, what asked for it, and the span its bars are wanted over."""

    contract: plan.Contract
    stage: str
    first: date
    last: date


def needs(
    starts: Mapping[str, date], last: date, cfg: Mapping[str, Any], today: date
) -> list[Need]:
    """W7's and L180's bands at every week-open from each name's first hourly session."""
    # The calendar runs past `last`, so the current week's and month's expiries are its real ones.
    span = sources.sessions(min(starts.values()), last + timedelta(days=CALENDAR_AHEAD_DAYS))
    stages = {s.key: s for s in plan.stages(cfg) if s.key in STAGES}
    out: dict[plan.Contract, Need] = {}
    for name, start in starts.items():
        c = closes(name)
        for d in (x for x in plan.week_opens(span) if start <= x <= last):
            for key, stage in stages.items():
                for k in _band(stage, name, c, d, span, cfg):
                    end = min(k.expiry, last)
                    have = out.get(k)
                    if have is None:
                        out[k] = Need(k, key, d, end)
    return sorted(out.values(), key=lambda n: (n.first, n.contract.name, n.contract.expiry))


def _band(
    stage: plan.Stage, name: str, c: Closes, day: date, span: Sequence[date], cfg: Mapping[str, Any]
) -> list[plan.Contract]:
    i = bisect.bisect_right(c.days, day) - 1
    if i < 0:
        return []
    v = cfg["vol"]
    sigma = plan.realized_vol(c.adjusted, i, int(v["sessions"]), float(v["floor"]))
    expiry = plan.expiry_for(stage.expiry, day, span)
    days = (expiry - day).days
    step = float(cfg["steps"][plan.step_class(days, cfg)][name][0])
    out: list[plan.Contract] = []
    for right, z in stage.bands.items():
        for k in plan.band(c.close[i], sigma, days, z, step, stage.min_steps):
            out.append(plan.Contract(name, expiry, right, k))
    return out


@final
@dataclass(frozen=True, slots=True)
class Group:
    """One name's contracts of one expiry, first needed in one month: one request window."""

    month: str
    name: str
    expiry: date
    start: date
    end_exclusive: date
    needs: tuple[Need, ...]


def groups(all_needs: Iterable[Need]) -> list[Group]:
    by: dict[tuple[str, str, date], list[Need]] = {}
    for n in all_needs:
        by.setdefault((f"{n.first:%Y-%m}", n.contract.name, n.contract.expiry), []).append(n)
    out = [
        Group(m, name, e, min(n.first for n in ns), max(n.last for n in ns) + timedelta(1), (*ns,))
        for (m, name, e), ns in by.items()
    ]
    return sorted(out, key=lambda g: (g.start, g.name, g.expiry))


@final
@dataclass(frozen=True, slots=True)
class Estimate:
    names: int
    first: dict[str, str]
    contracts: dict[str, int]
    months: int
    daily_calls: int
    hourly_calls: int
    contract_sessions: int
    hourly_rows: int
    daily_rows: int
    megabytes: float
    minutes_low: float
    minutes_high: float


def estimate(
    starts: Mapping[str, date], all_needs: Sequence[Need], cfg: Mapping[str, Any]
) -> Estimate:
    miss = cfg["pull"]["miss_rate"]
    gs = groups(all_needs)
    batches = sum(math.ceil(len(g.needs) / BATCH) for g in gs)
    misses = sum(
        float(miss[plan.step_class((n.contract.expiry - n.first).days, cfg)]) for n in all_needs
    )
    every = sources.sessions(min(starts.values()), max(n.last for n in all_needs))
    cs = sum(
        bisect.bisect_right(every, n.last) - bisect.bisect_left(every, n.first) for n in all_needs
    )
    hourly_rows = cs * BARS_PER_SESSION * len(HOURLY_FIELDS)
    daily_rows = round(cs * sources.calibration().rows_per_contract_session)
    per_ric = cfg["pull"]["seconds_per_ric"]
    asked = len(all_needs) * 2  # daily, then hourly
    return Estimate(
        names=len(starts),
        first={n: d.isoformat() for n, d in sorted(starts.items())},
        contracts={s: sum(1 for n in all_needs if n.stage == s) for s in STAGES},
        months=len({g.month for g in gs}),
        daily_calls=batches + round(misses),
        hourly_calls=batches,
        contract_sessions=cs,
        hourly_rows=hourly_rows,
        daily_rows=daily_rows,
        megabytes=round((hourly_rows + daily_rows) * 2.6 / 1e6, 1),
        minutes_low=round(asked * float(per_ric[0]) / 60, 1),
        minutes_high=round(asked * float(per_ric[1]) / 60 * 3, 1),  # hourly answers are larger
    )


# --- counting ---------------------------------------------------------------------------------


@final
class Counting:
    """Counts API calls, the RICs in them, and retries (a call repeating the previous one)."""

    def __init__(self, inner: HistoryProvider) -> None:
        self.inner = inner
        self.calls = 0
        self.rics = 0
        self.retries = 0
        self._last: tuple[tuple[str, ...], date, date, Interval] | None = None

    def history(
        self,
        rics: Sequence[str],
        fields: Sequence[str],
        start: date,
        end_exclusive: date,
        interval: Interval,
    ) -> RawHistory:
        key = (tuple(rics), start, end_exclusive, interval)
        self.retries += key == self._last
        self._last = key
        self.calls += 1
        self.rics += len(rics)
        return self.inner.history(rics, fields, start, end_exclusive, interval)


# --- the pull -----------------------------------------------------------------------------------


def _stamp() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def pull_probe(provider: Counting, names: Sequence[str], today: date) -> None:
    if PROBE.exists():
        return
    from research.greek_portfolio_construction import pull as p1

    rics = {n: p1.spot_state().rics[n] for n in names}
    request = BarRequest(UNDERLYING_FIELDS, PROBE_FROM, PROBE_TO, Interval.HOURLY)
    und = fetch_rics(provider, list(rics.values()), request)
    frames = [und.history.rows.with_columns(kind=pl.lit("underlying"))]
    asked: list[dict[str, Any]] = []
    by_week: dict[date, list[ProbeAsk]] = {}
    for a in probe_asks(names, today):
        by_week.setdefault(a.week_open, []).append(a)
    for week, asks in sorted(by_week.items()):
        req = BarRequest(HOURLY_FIELDS, week, asks[0].expiry + timedelta(1), Interval.HOURLY)
        res = fetch_rics(provider, [a.ric for a in asks], req)
        frames.append(res.history.rows.with_columns(kind=pl.lit("option")))
        for a in asks:
            bars = res.series(a.ric).select("bar_start").unique().height
            asked.append(
                {
                    "name": a.name,
                    "week_open": a.week_open.isoformat(),
                    "ric": a.ric,
                    "hourly_bars": bars,
                }
            )
        print(f"  probe {week}: {sum(1 for a in asks if a.ric in res.answered)}/{len(asks)}")
    side = {
        "part": "hourly probe",
        "pulled_at": _stamp(),
        "window": [PROBE_FROM.isoformat(), PROBE_TO.isoformat()],
        "underlying_rics": rics,
        "underlying_answered": sorted(und.answered),
        "options": asked,
    }
    write_new(pl.concat(frames, how="diagonal_relaxed"), PROBE, side)


def read_probe() -> tuple[pl.DataFrame, dict[str, Any]]:
    return pl.read_parquet(PROBE), json.loads(PROBE.with_suffix(".json").read_text("utf-8"))


def pull_underlying(provider: Counting, starts: Mapping[str, date], today: date) -> None:
    if UNDERLYING.exists():
        return
    from research.greek_portfolio_construction import pull as p1

    rics = {n: p1.spot_state().rics[n] for n in starts}
    request = BarRequest(UNDERLYING_FIELDS, min(starts.values()), today, Interval.HOURLY)
    res = fetch_rics(provider, list(rics.values()), request)
    side = {
        "part": "underlying hourly",
        "pulled_at": _stamp(),
        "window": [min(starts.values()).isoformat(), today.isoformat()],
        "rics": rics,
        "answered": sorted(res.answered),
        "fields": list(UNDERLYING_FIELDS),
    }
    write_new(res.history.rows, UNDERLYING, side)
    print(f"  underlying hourly: {res.history.rows.height} rows, {len(res.answered)} RICs")


@final
@dataclass(slots=True)
class MonthTally:
    asked: int = 0
    answered: int = 0
    misses: dict[str, str] = field(default_factory=dict[str, str])
    respelled: int = 0


META_SCHEMA = {
    "ric": pl.String(),
    "name": pl.String(),
    "stage": pl.String(),
    "expiry": pl.Date(),
    "right": pl.String(),
    "strike": pl.Float64(),
    "first_need": pl.Date(),
    "last_need": pl.Date(),
}


def _meta(g: Group, rics: Mapping[str, Need]) -> pl.DataFrame:
    rows = [
        {
            "ric": r,
            "name": n.contract.name,
            "stage": n.stage,
            "expiry": n.contract.expiry,
            "right": n.contract.right,
            "strike": n.contract.strike,
            "first_need": n.first,
            "last_need": n.last,
        }
        for r, n in rics.items()
    ]
    return pl.DataFrame(rows, schema=META_SCHEMA)


def spelled(n: Need, today: date, other: bool) -> str | None:
    """The RIC in the form `ric_for` picks (the caret form once expired), or with `other` the
    other form: near expiry LSEG can still answer to the live form, or already to the caret."""
    right = Right.CALL if n.contract.right == "C" else Right.PUT
    caret = Caret.UPPER if expired(n.contract.expiry, today) else Caret.NONE
    if other:
        caret = Caret.NONE if caret is Caret.UPPER else Caret.UPPER
    spelling = Spelling(root_of(n.contract.name), False, False, caret)
    try:
        return option_ric(spelling, n.contract.expiry, CorpRight(right.value), n.contract.strike)
    except ValueError:
        return None


def _ask_daily(
    provider: Counting, g: Group, today: date, tally: MonthTally
) -> tuple[pl.DataFrame, dict[str, Need]]:
    rics = {r: n for n in g.needs if (r := spelled(n, today, other=False))}
    request = BarRequest(OPTION_FIELDS, g.start, g.end_exclusive, Interval.DAILY)
    res = fetch_rics(provider, list(rics), request)
    frames = [res.history.rows]
    answered = {r: rics[r] for r in res.answered}
    near = (today - g.expiry).days < SPELLING_SLACK_DAYS
    retry = {a: rics[r] for r in res.unanswered if near and (a := spelled(rics[r], today, True))}
    if retry:
        again = fetch_rics(provider, list(retry), request)
        frames.append(again.history.rows)
        answered |= {r: retry[r] for r in again.answered}
        tally.respelled += len(again.answered)
    tally.asked += len(rics)
    tally.answered += len(answered)
    found = {n.contract for n in answered.values()}
    for r, n in rics.items():
        if n.contract not in found:
            tally.misses[r] = res.misses[r].reason.value if r in res.misses else "empty"
    rows = pl.concat(frames).filter(pl.col("ric").is_in(list(answered)))
    return rows.join(_meta(g, answered), on="ric"), answered


def _ask_hourly(provider: Counting, g: Group, answered: Mapping[str, Need]) -> pl.DataFrame:
    if not answered:
        return pl.DataFrame()
    request = BarRequest(HOURLY_FIELDS, g.start, g.end_exclusive, Interval.HOURLY)
    res = fetch_rics(provider, list(answered), request)
    if res.history.rows.is_empty():
        return pl.DataFrame()
    return res.history.rows.join(_meta(g, dict(answered)), on="ric")


def pull_month(
    provider: Counting, month: str, gs: Sequence[Group], today: date, root: Path | None = None
) -> dict[str, Any] | None:
    """One month's groups into `daily/` and `hourly/` (under `root`, stage T's round)."""
    daily_path = (root / "daily" if root else DAILY_PART) / f"{month}.parquet"
    hourly_path = (root / "hourly" if root else HOURLY_PART) / f"{month}.parquet"
    if daily_path.exists() and hourly_path.exists():
        return None
    began, calls, retries = time.monotonic(), provider.calls, provider.retries
    tally = MonthTally()
    daily: list[pl.DataFrame] = []
    hourly: list[pl.DataFrame] = []
    for g in gs:
        rows, answered = _ask_daily(provider, g, today, tally)
        daily.append(rows)
        hourly.append(_ask_hourly(provider, g, answered))
    side = {
        "month": month,
        "pulled_at": _stamp(),
        "groups": len(gs),
        "contracts_asked": tally.asked,
        "contracts_answered": tally.answered,
        "respelled": tally.respelled,
        "misses": tally.misses,
        "api_calls": provider.calls - calls,
        "retries": provider.retries - retries,
        "seconds": round(time.monotonic() - began, 1),
        "daily_fields": list(OPTION_FIELDS),
        "hourly_fields": list(HOURLY_FIELDS),
        "tz": "bar_start is UTC at the bar's start (LDG §8); daily bars are dates",
    }
    if not daily_path.exists():
        write_new(_concat(daily), daily_path, side)
    hourly_frame = _concat(hourly)
    write_new(hourly_frame, hourly_path, {**side, "hourly_contracts": _rics(hourly_frame)})
    return side


def _concat(frames: Sequence[pl.DataFrame]) -> pl.DataFrame:
    kept = [f for f in frames if not f.is_empty()]
    return pl.concat(kept, how="diagonal_relaxed") if kept else pl.DataFrame()


def _rics(frame: pl.DataFrame) -> int:
    return 0 if frame.is_empty() else frame["ric"].n_unique()


def last_session(today: date) -> date:
    return sources.sessions(today - timedelta(days=10), today - timedelta(days=1))[-1]


def plan_now(today: date) -> tuple[dict[str, date], list[Need], Estimate]:
    cfg = sources.config()
    probe, side = read_probe()
    starts = earliest(probe, side)
    all_needs = needs(starts, last_session(today), cfg, today)
    return starts, all_needs, estimate(starts, all_needs, cfg)


def pull(provider: HistoryProvider, today: date, plan_only: bool) -> dict[str, Any]:
    names = tuple(sources.config()["groups"]["A"])
    counting = Counting(provider)
    began = time.monotonic()
    pull_probe(counting, names, today)
    starts, all_needs, est = plan_now(today)
    print(f"  plan: {est}")
    if plan_only:
        return {"estimate": est}
    pull_underlying(counting, starts, today)
    by_month: dict[str, list[Group]] = {}
    for g in groups(all_needs):
        by_month.setdefault(g.month, []).append(g)
    months: list[dict[str, Any]] = []
    for month, gs in sorted(by_month.items()):
        side = pull_month(counting, month, gs, today)
        if side is not None:
            months.append(side)
            print(
                f"  {month}: {side['contracts_answered']}/{side['contracts_asked']} contracts, "
                f"{side['api_calls']} calls, {side['seconds']} s"
            )
    tally = {
        "pulled_at": _stamp(),
        "seconds": round(time.monotonic() - began, 1),
        "api_calls": counting.calls,
        "rics_in_calls": counting.rics,
        "retries": counting.retries,
        "months": months,
        "bytes": sum(p.stat().st_size for p in HOURLY_DIR.rglob("*.parquet")),
    }
    _write_tally(tally, HOURLY_DIR / "tally.json")
    return tally


def _write_tally(tally: Mapping[str, Any], path: Path) -> None:
    path = path.with_name(f"{path.stem}_{datetime.now(UTC):%Y%m%dT%H%M%S}{path.suffix}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(tally, f, indent=2, default=str)
        f.write("\n")


# --- stage T: the cost-basis calls W-C3 needs (GP-23 §3) ----------------------------------------
# The W7 band follows the spot; after an assignment, W-C3 wants calls at or above the cost basis,
# which can sit above the band. Which basis depends on the run's path, so the needs come from the
# runs' own "data gap" weeks, and a round repeats until no new gap appears.

BASIS_DIR = HOURLY_DIR / "basis"
BASIS_STEPS_ABOVE = 3  # W7's min_steps, past the basis


def held() -> set[plan.Contract]:
    """Every contract the hourly window's daily files hold, and every one asked and missed (a
    miss is never asked again: GP-23 §4)."""
    out: set[plan.Contract] = set()
    for p in HOURLY_DIR.glob("**/daily/*.parquet"):
        f = pl.read_parquet(p)
        if "expiry" in f.columns:
            f = f.select("name", "expiry", "right", "strike").unique()
            out |= {plan.Contract(*r) for r in f.iter_rows()}
    for p in HOURLY_DIR.glob("**/daily/*.json"):
        misses = json.loads(p.read_text(encoding="utf-8")).get("misses", {})
        out |= {c for r in misses if (c := contract_of(r)) is not None}
    return out


RIC = re.compile(r"^([A-Z]+?)([A-X])(\d{2})(\d{2})(\d{5})\.U")


def contract_of(ric: str) -> plan.Contract | None:
    """`SOFIE292602650.U^E26` → SOFI, 2026-05-29, C, 26.5: an option RIC's contract (the month
    letter is A to L for calls, M to X for puts)."""
    m = RIC.match(ric)
    if m is None:
        return None
    root, letter, day, year, strike = m.groups()
    k = ord(letter) - ord("A")
    right, month = ("C", k + 1) if k < 12 else ("P", k - 11)
    return plan.Contract(root, date(2000 + int(year), month, int(day)), right, int(strike) / 100)


def basis_needs(
    gaps: Iterable[tuple[str, date, date, float]], cfg: Mapping[str, Any], last: date
) -> list[Need]:
    """(name, decision, expiry, floor) → the calls from the floor's strike to three steps past
    it, at W7's fine near-the-money step, less what is already held."""
    have = held()
    out: dict[plan.Contract, Need] = {}
    for name, day, expiry, floor in gaps:
        step = float(cfg["steps"]["near"][name][0])
        lo = math.floor(floor / step) * step
        for i in range(BASIS_STEPS_ABOVE + 2):
            k = plan.Contract(name, expiry, "C", round(lo + i * step, 2))
            if k in have:
                continue
            n = out.get(k)
            first = min(day, n.first) if n else day
            out[k] = Need(k, "T", first, min(expiry, last))
    return sorted(out.values(), key=lambda n: (n.first, n.contract.name, n.contract.expiry))


def pull_basis(
    provider: HistoryProvider | None,
    wanted: Sequence[Need],
    today: date,
    tag: str,
    plan_only: bool,
) -> dict[str, Any]:
    """One round of stage T into `basis/{tag}/`, a month a file, never overwriting."""
    print(f"  stage T round {tag}: {len(wanted)} contracts, {len(groups(wanted))} windows")
    if plan_only or not wanted or provider is None:
        return {"contracts": len(wanted)}
    counting = Counting(provider)
    began = time.monotonic()
    root = BASIS_DIR / tag
    by_month: dict[str, list[Group]] = {}
    for g in groups(wanted):
        by_month.setdefault(g.month, []).append(g)
    months = [
        side
        for month, gs in sorted(by_month.items())
        if (side := pull_month(counting, month, gs, today, root)) is not None
    ]
    tally = {
        "pulled_at": _stamp(),
        "round": tag,
        "seconds": round(time.monotonic() - began, 1),
        "api_calls": counting.calls,
        "rics_in_calls": counting.rics,
        "retries": counting.retries,
        "months": months,
    }
    _write_tally(tally, root / "tally.json")
    return tally
