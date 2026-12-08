"""DATA_PLAN §3.2, stage 0 (PO, GP-14): the bounded probes and Phase 1's correction data.

- 0a `hourly`: how far back LSEG keeps hourly bars for expired options (and their underlyings).
- 0b `listings`: per name and year, whether the weekly, monthly, ~90-day, ~180-day and LEAP
  expiries were listed, and their strike steps.
- 0c `actions`: T's and PFE's contracts across their spin-offs, in the standard and adjusted roots.
- 0d `underlying_hourly`: each Phase 1 name's hourly bars on the snapshot session (P1-4).
- 0e `adjwings`: the strikes one and two steps beyond each S11 short on the snapshot (P1-7), and
  their 15:00 ET bar.

0a to 0c land in the gitignored `data_cache/gpc2/stage0/`; 0d and 0e are Phase 1 snapshot data and
land beside it in `data_cache/gpc/`. Every file is written once and never overwritten; a rerun
skips what is kept. An outage raises before a part writes (CLAUDE.md › LSEG access).
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from itertools import pairwise
from pathlib import Path
from typing import Any, final

import polars as pl

from pmcc.data.fetch import BarRequest, RicsResult, fetch_rics
from pmcc.data.provider import HistoryProvider, Interval, RawHistory
from research.conditional_option_risk_pricing.data_acquisition import (
    Caret,
    Spelling,
    option_ric,
)
from research.conditional_option_risk_pricing.pull import write_new
from research.conditional_option_risk_pricing.spread_pricing import Right as CorpRight
from research.greek_portfolio_construction import pull as p1
from research.greek_portfolio_construction import targets as tg
from research.greek_portfolio_construction.bsm import Right
from research.greek_portfolio_construction.phase2 import plan, sources
from research.greek_portfolio_construction.universe import BY_TICKER

STAGE0 = sources.DATA / "gpc2" / "stage0"
HOURLY = STAGE0 / "hourly.parquet"
LISTINGS = STAGE0 / "listings.parquet"
ACTIONS = STAGE0 / "actions.parquet"
UNDERLYING_HOURLY = p1.UNDERLYING_HOURLY
ADJWINGS = p1.ADJWINGS
ADJWINGS_CLOSEBAR = p1.ADJWINGS_CLOSEBAR

SNAPSHOT_DAY = date(2026, 12, 7)  # Phase 1's D
OPTION_FIELDS = ("BID", "ASK", "MID_PRICE", "TRDPRC_1", "OPINT_1", "IMP_VOLT", "DELTA")
HOURLY_FIELDS = ("BID", "ASK", "TRDPRC_1")
CARET_AFTER_DAYS = 4  # LDG §3: an expired contract answers to the caret form a few days on

# 0a: months back from the snapshot, the names, and the contract (the next monthly, ATM call).
DEPTH_MONTHS = (1, 2, 3, 6, 9, 12, 18, 24, 36, 60)
DEPTH_NAMES = ("SPY", "F")
# 0b: which expiries are checked for which names, and in which years.
LISTING_KINDS: dict[str, tuple[tuple[str, ...], tuple[int, ...]]] = {
    "weekly": (("F", "SOFI", "T", "PFE", "INTC", "TLT", "XLF"), tuple(range(2018, 2027))),
    "monthly": (
        ("F", "SOFI", "T", "PFE", "INTC", "TLT", "XLF", "IWM", "SPY", "GLD", "XSP"),
        (2018, 2020, 2022, 2024, 2026),
    ),
    "third": (("TLT", "IWM", "SPY", "SOFI", "GLD", "XLF"), (2018, 2020, 2022, 2024, 2026)),
    "m180": (("F", "SOFI", "T", "PFE", "INTC", "TLT", "XLF"), (2018, 2020, 2022, 2024, 2026)),
    "leap": (("F", "SOFI", "T", "PFE", "INTC", "TLT", "XLF"), (2018, 2020, 2022, 2024, 2026)),
}
LISTING_OFFSETS = (-1, 0, 1, 2)  # fine steps around the centre: enough to read the step
SOFI_FIRST_DAY = date(2021, 6, 14)
# 0c: (name, ex-date, expiry of contracts open across it, adjusted root)
ACTIONS_ASKED = (
    ("T", date(2022, 4, 11), date(2022, 5, 20), "T1"),
    ("PFE", date(2020, 11, 17), date(2020, 12, 18), "PFE1"),
)


# --- counting ----------------------------------------------------------------------------------


@final
class Counting:
    """A provider that counts its API calls (every request, retries included) and the RICs in
    them, so the plan can tell RIC requests from calls (PO, GP-14)."""

    def __init__(self, inner: HistoryProvider) -> None:
        self.inner = inner
        self.calls = 0
        self.rics_in_calls = 0

    def history(
        self,
        rics: Sequence[str],
        fields: Sequence[str],
        start: date,
        end_exclusive: date,
        interval: Interval,
    ) -> RawHistory:
        self.calls += 1
        self.rics_in_calls += len(rics)
        return self.inner.history(rics, fields, start, end_exclusive, interval)


@final
@dataclass(slots=True)
class Tally:
    rics: int = 0
    answered: int = 0
    calls: int = 0
    by_part: dict[str, dict[str, int]] = field(default_factory=dict[str, dict[str, int]])

    def add(self, part: str, result: RicsResult, calls: int) -> None:
        got = self.by_part.setdefault(part, {"rics": 0, "answered": 0, "calls": 0})
        got["rics"] += len(result.requested)
        got["answered"] += len(result.answered)
        got["calls"] += calls


def fetch(
    provider: Counting, tally: Tally, part: str, rics: Sequence[str], request: BarRequest
) -> RicsResult:
    before = provider.calls
    result = fetch_rics(provider, list(dict.fromkeys(rics)), request)
    tally.add(part, result, provider.calls - before)
    return result


# --- RICs --------------------------------------------------------------------------------------


def expired(expiry: date, today: date) -> bool:
    return expiry < today - timedelta(days=CARET_AFTER_DAYS)


def ric_for(root: str, expiry: date, right: Right, strike: float, today: date) -> str | None:
    caret = Caret.UPPER if expired(expiry, today) else Caret.NONE
    try:
        return option_ric(
            Spelling(root, False, False, caret), expiry, CorpRight(right.value), strike
        )
    except ValueError:
        return None


def root_of(name: str) -> str:
    return BY_TICKER[name].root


def session_on_or_before(day: date, sessions: Sequence[date]) -> date:
    return max(d for d in sessions if d <= day)


def months_back(day: date, months: int) -> date:
    y, m = divmod(day.year * 12 + day.month - 1 - months, 12)
    return date(y, m + 1, min(day.day, 28))


def close_on(c: sources.Closes, day: date) -> tuple[date, float] | None:
    before = [i for i, d in enumerate(c.days) if d <= day]
    return (c.days[before[-1]], c.close[before[-1]]) if before else None


# --- 0a hourly depth ---------------------------------------------------------------------------


@final
@dataclass(frozen=True, slots=True)
class DepthSample:
    name: str
    months: int
    day: date
    spot: float
    expiry: date


def depth_samples(today: date) -> list[DepthSample]:
    span = sources.sessions(date(2018, 1, 2), SNAPSHOT_DAY)
    out: list[DepthSample] = []
    for name in DEPTH_NAMES:
        c = sources.closes(name)
        for months in DEPTH_MONTHS:
            day = session_on_or_before(months_back(SNAPSHOT_DAY, months), span)
            got = close_on(c, day)
            if got is None:
                continue
            ahead = plan.monthlies_after(day + timedelta(days=7), 1, span)
            out.append(DepthSample(name, months, got[0], got[1], ahead[0]))
    return out


def depth_targets(samples: Sequence[DepthSample], today: date) -> list[tg.Target]:
    return [
        tg.Target(
            "hourly",
            s.name,
            f"m{s.months}",
            "C+0.00",
            s.expiry,
            Right.CALL,
            tg.candidates(s.spot, s.spot, False),
            expired=expired(s.expiry, today),
        )
        for s in samples
    ]


# --- 0b listings and steps ---------------------------------------------------------------------


@final
@dataclass(frozen=True, slots=True)
class ListingAsk:
    kind: str
    name: str
    day: date
    spot: float
    expiry: date
    strikes: tuple[float, ...]


def listing_day(name: str, year: int, sessions: Sequence[date]) -> date:
    if name == "SOFI" and year == 2021:
        return session_on_or_before(SOFI_FIRST_DAY, sessions)
    return plan.week_opens([d for d in sessions if d.year == year])[0]


def listing_expiry(kind: str, day: date, sessions: Sequence[date]) -> date:
    rules: dict[str, dict[str, Any]] = {
        "weekly": {"rule": "week_final"},
        "monthly": {"rule": "monthly_k", "k": 1},
        "third": {"rule": "monthly_k", "k": 3},
        "m180": {"rule": "monthly_nearest", "days": 180},
        "leap": {"rule": "january_nearest", "days": 400, "min_days": 300},
    }
    return plan.expiry_for(rules[kind], day, sessions)


def listing_strikes(kind: str, name: str, spot: float, cfg: dict[str, Any]) -> tuple[float, ...]:
    far = kind in ("m180", "leap")
    step = float(cfg["steps"]["far" if far else "near"][name][0])
    centre = 0.8 * spot if far else spot
    base = round(centre / step) * step
    return tuple(round(base + k * step, 4) for k in LISTING_OFFSETS if base + k * step > 0)


def listing_asks(cfg: dict[str, Any]) -> list[ListingAsk]:
    span = sources.sessions(date(2018, 1, 2), SNAPSHOT_DAY)
    out: list[ListingAsk] = []
    for kind, (names, years) in LISTING_KINDS.items():
        for name in names:
            c = sources.closes(name)
            for year in years:
                if name == "SOFI" and year < 2021:
                    continue
                day = listing_day(name, year, span)
                got = close_on(c, day)
                if got is None:
                    continue
                expiry = listing_expiry(kind, day, span)
                strikes = listing_strikes(kind, name, got[1], cfg)
                out.append(ListingAsk(kind, name, day, got[1], expiry, strikes))
    return out


def step_of(strikes: Sequence[float]) -> float | None:
    """The listed step: the smallest gap between answered strikes; None with fewer than two."""
    ks = sorted(set(strikes))
    gaps = [round(b - a, 4) for a, b in pairwise(ks)]
    return min(gaps) if gaps else None


# --- 0c corporate actions ----------------------------------------------------------------------


def action_rics(today: date) -> list[tuple[str, str, str, Right, float, str]]:
    """(name, root kind, root, right, strike, ric): strikes around the closes before and after."""
    out: list[tuple[str, str, str, Right, float, str]] = []
    for name, ex, expiry, adjusted in ACTIONS_ASKED:
        c = sources.closes(name)
        before = close_on(c, ex - timedelta(days=1))
        after = close_on(c, ex)
        assert before is not None
        assert after is not None
        strikes = sorted({round(x) for x in (before[1], before[1] - 1, after[1], after[1] + 1)})
        for kind, root in (("standard", name), ("adjusted", adjusted)):
            for right in (Right.CALL, Right.PUT):
                for k in strikes:
                    ric = ric_for(root, expiry, right, float(k), today)
                    if ric is not None:
                        out.append((name, kind, root, right, float(k), ric))
    return out


# --- 0e adjacent wings -------------------------------------------------------------------------


def wing_candidates(strike: float, outward: int, spot: float) -> tuple[float, ...]:
    """Strikes one and two plausible steps beyond `strike`, whole cents, positive, nearest first."""
    out: set[float] = set()
    for step in tg.grids(spot, coarse=False):
        for m in (1, 2):
            k = round(strike + outward * m * step, 2)
            if k > 0 and abs(k * 100 - round(k * 100)) < 1e-6:
                out.add(k)
    return tuple(sorted(out, key=lambda k: abs(k - strike)))


# --- the plan ----------------------------------------------------------------------------------


@final
@dataclass(frozen=True, slots=True)
class Short:
    """One S11 short on the snapshot, and how its outward strikes stand."""

    name: str
    expiry: date
    right: Right
    strike: float
    outward: int
    candidates: tuple[float, ...]  # plausible strikes beyond it, nearest first, before a kept one
    kept_next: float | None  # the nearest strike beyond it the snapshot already holds


def first_wing(
    strike: float, outward: int, spot: float, kept: set[float]
) -> tuple[tuple[float, ...], float | None]:
    """The candidates to ask for the nearest listed strike beyond `strike`: the plausible ones
    nearer than the nearest already-kept strike beyond it (which is the answer if none lists)."""
    beyond = sorted((k for k in kept if (k - strike) * outward > 0), key=lambda k: abs(k - strike))
    nearest_kept = beyond[0] if beyond else None
    cands = wing_candidates(strike, outward, spot)
    if nearest_kept is not None:
        cands = tuple(k for k in cands if abs(k - strike) < abs(nearest_kept - strike))
    return cands, nearest_kept


def second_wing(strike: float, first: float) -> float:
    """Two steps out, at the step the first wing measured."""
    return round(first + (first - strike), 2)


def s11_shorts() -> list[Short]:
    from research.greek_portfolio_construction import report
    from research.greek_portfolio_construction import structures as st
    from research.greek_portfolio_construction.settings import load

    cfg = load()
    snap = report.load_snapshot()
    kept: dict[tuple[str, date, Right], set[float]] = {}
    for q in snap.quotes:
        if q.two_sided:
            kept.setdefault((q.name, q.expiry, q.right), set()).add(q.strike)
    out: list[Short] = []
    for name, c in report.chains(snap, cfg).items():
        built = st.condor(c, cfg.targets)
        if isinstance(built, st.Missing):
            continue
        for leg in built.options:
            if leg.qty > 0 or leg.option is None:
                continue
            q = leg.option.quote
            outward = -1 if q.right is Right.PUT else 1
            have = kept.get((name, q.expiry, q.right), set())
            cands, nearest = first_wing(q.strike, outward, c.spot, have)
            out.append(Short(name, q.expiry, q.right, q.strike, outward, cands, nearest))
    return out


def _wing_target(s: Short, label: str, strikes: tuple[float, ...]) -> tg.Target:
    return tg.Target("adjwings", s.name, "T30", label, s.expiry, s.right, strikes)


def estimate(today: date) -> dict[str, int]:
    """RICs each part not yet kept would ask."""
    cfg = sources.config()
    samples = depth_samples(today)
    parts = {
        "0a hourly": 0
        if HOURLY.exists()
        else sum(len(t.strikes) for t in depth_targets(samples, today)) + 2 * len(samples),
        "0b listings": 0 if LISTINGS.exists() else sum(len(a.strikes) for a in listing_asks(cfg)),
        "0c actions": 0 if ACTIONS.exists() else len(action_rics(today)),
        "0d underlying hourly": 0 if UNDERLYING_HOURLY.exists() else len(p1.spot_state().rics),
        "0e adjacent wings": 0 if ADJWINGS.exists() else _adjwing_estimate(),
    }
    return parts


def _adjwing_estimate() -> int:
    """Upper bound: every first-wing candidate, one second wing a short, the 15:00 bars."""
    shorts = s11_shorts()
    return sum(len(s.candidates) for s in shorts) + 2 * len(shorts) + 2 * len(shorts)


# --- the pull ----------------------------------------------------------------------------------


def _stamp() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def pull_hourly(provider: Counting, tally: Tally, today: date) -> None:
    if HOURLY.exists():
        return
    samples = depth_samples(today)
    targets = depth_targets(samples, today)
    underlying = p1.spot_state().rics
    rows: list[pl.DataFrame] = []
    found: list[dict[str, Any]] = []
    for s, t in zip(samples, targets, strict=True):
        daily = BarRequest(OPTION_FIELDS, s.day, s.day + timedelta(days=1), Interval.DAILY)
        before = provider.calls
        got = p1.ask(provider, [t], daily, s.day)
        tally.by_part.setdefault("0a hourly", {"rics": 0, "answered": 0, "calls": 0})
        tally.by_part["0a hourly"]["rics"] += got.requested
        tally.by_part["0a hourly"]["answered"] += got.answered
        tally.by_part["0a hourly"]["calls"] += provider.calls - before
        option = got.chosen.get(t)
        hourly = BarRequest(HOURLY_FIELDS, s.day, s.day + timedelta(days=1), Interval.HOURLY)
        und = underlying[s.name]
        asked = [und] if option is None else [und, option[1]]
        res = fetch(provider, tally, "0a hourly", asked, hourly)
        if not res.history.rows.is_empty():
            rows.append(res.history.rows.with_columns(pl.lit(s.months).alias("months")))
        found.append(
            {
                "name": s.name,
                "months_back": s.months,
                "day": s.day.isoformat(),
                "expiry": s.expiry.isoformat(),
                "option_ric": None if option is None else option[1],
                "option_daily": option is not None,
                "option_hourly_bars": 0 if option is None else _bars(res, option[1]),
                "underlying_hourly_bars": _bars(res, und),
            }
        )
    frame = pl.concat(rows, how="diagonal_relaxed") if rows else pl.DataFrame()
    write_new(frame, HOURLY, {"part": "0a", "pulled_at": _stamp(), "samples": found})


def _bars(result: RicsResult, ric: str) -> int:
    if ric not in result.answered:
        return 0
    return result.series(ric).select("bar_start").unique().height


def pull_listings(provider: Counting, tally: Tally, today: date) -> None:
    if LISTINGS.exists():
        return
    rows: list[dict[str, Any]] = []
    for a in listing_asks(sources.config()):
        root = root_of(a.name)
        request = BarRequest(OPTION_FIELDS, a.day, a.day + timedelta(days=1), Interval.DAILY)
        rics = {r: k for k in a.strikes if (r := ric_for(root, a.expiry, Right.CALL, k, today))}
        res = fetch(provider, tally, "0b listings", list(rics), request)
        answered = sorted(k for r, k in rics.items() if r in res.answered)
        rows.append(
            {
                "kind": a.kind,
                "name": a.name,
                "day": a.day,
                "spot": a.spot,
                "expiry": a.expiry,
                "asked": list(a.strikes),
                "answered": answered,
                "listed": bool(answered),
                "step": step_of(answered),
            }
        )
    write_new(pl.DataFrame(rows), LISTINGS, {"part": "0b", "pulled_at": _stamp()})


def pull_actions(provider: Counting, tally: Tally, today: date) -> None:
    if ACTIONS.exists():
        return
    asked = action_rics(today)
    frames: list[pl.DataFrame] = []
    for name, ex, _, _ in ACTIONS_ASKED:
        rics = [a[5] for a in asked if a[0] == name]
        request = BarRequest(
            OPTION_FIELDS, ex - timedelta(days=14), ex + timedelta(days=14), Interval.DAILY
        )
        res = fetch(provider, tally, "0c actions", rics, request)
        frames.append(res.history.rows)
    meta = [
        {"name": n, "root_kind": k, "root": r, "right": rt.value, "strike": s, "ric": ric}
        for n, k, r, rt, s, ric in asked
    ]
    frame = pl.concat(frames, how="diagonal_relaxed")
    write_new(frame, ACTIONS, {"part": "0c", "pulled_at": _stamp(), "asked": meta})


def pull_underlying_hourly(provider: Counting, tally: Tally) -> None:
    if UNDERLYING_HOURLY.exists():
        return
    rics = p1.spot_state().rics
    request = BarRequest(
        ("TRDPRC_1",), SNAPSHOT_DAY, SNAPSHOT_DAY + timedelta(days=1), Interval.HOURLY
    )
    res = fetch(provider, tally, "0d underlying hourly", list(rics.values()), request)
    side = {
        "part": "0d",
        "pulled_at": _stamp(),
        "day": SNAPSHOT_DAY.isoformat(),
        "rics": rics,
        "answered": sorted(res.answered),
    }
    write_new(res.history.rows, UNDERLYING_HOURLY, side)


def _ask_counted(
    provider: Counting, tally: Tally, targets: list[tg.Target], request: BarRequest
) -> p1.Gathered:
    before = provider.calls
    got = p1.ask(provider, targets, request, SNAPSHOT_DAY)
    part = tally.by_part.setdefault("0e adjacent wings", {"rics": 0, "answered": 0, "calls": 0})
    part["rics"] += got.requested
    part["answered"] += got.answered
    part["calls"] += provider.calls - before
    return got


def pull_adjwings(provider: Counting, tally: Tally) -> None:
    """P1-7: first the nearest listed strike beyond each S11 short (nearest candidate first, a
    kept strike ending the search), then the strike two of those steps out."""
    if ADJWINGS.exists():
        return
    shorts = s11_shorts()
    start = SNAPSHOT_DAY - timedelta(days=8)
    request = BarRequest(OPTION_FIELDS, start, SNAPSHOT_DAY + timedelta(days=1), Interval.DAILY)
    firsts = {s: _wing_target(s, "w1", s.candidates) for s in shorts if s.candidates}
    got1 = _ask_counted(provider, tally, list(firsts.values()), request)
    seconds: dict[Short, tg.Target] = {}
    found: list[dict[str, Any]] = []
    for s in shorts:
        hit = got1.chosen.get(firsts[s]) if s in firsts else None
        first = hit[0] if hit is not None else s.kept_next
        found.append({"name": s.name, "right": s.right.value, "short": s.strike, "first": first})
        if first is not None:
            seconds[s] = _wing_target(s, "w2", (second_wing(s.strike, first),))
    got2 = _ask_counted(provider, tally, list(seconds.values()), request)
    for row, s in zip(found, shorts, strict=True):
        hit = got2.chosen.get(seconds[s]) if s in seconds else None
        row["second"] = hit[0] if hit is not None else None
    frame = pl.concat([got1.frame(), got2.frame()])
    rics = sorted(frame["ric"].unique().to_list()) if not frame.is_empty() else []
    hourly = BarRequest(
        p1.CLOSE_FIELDS, SNAPSHOT_DAY, SNAPSHOT_DAY + timedelta(days=1), Interval.HOURLY
    )
    bar = fetch(provider, tally, "0e adjacent wings", rics, hourly) if rics else None
    side = {
        "part": "0e",
        "pulled_at": _stamp(),
        "snapshot_day": SNAPSHOT_DAY.isoformat(),
        "shorts": found,
    }
    write_new(frame, ADJWINGS, side)
    rows = bar.history.rows if bar is not None else pl.DataFrame()
    write_new(rows, ADJWINGS_CLOSEBAR, {"part": "0e", "pulled_at": _stamp(), "asked": len(rics)})


def pull(provider: HistoryProvider, today: date, report: Path) -> Tally:
    import time

    began = time.monotonic()
    counting, tally = Counting(provider), Tally()
    pull_hourly(counting, tally, today)
    pull_listings(counting, tally, today)
    pull_actions(counting, tally, today)
    pull_underlying_hourly(counting, tally)
    pull_adjwings(counting, tally)
    tally.calls, tally.rics = counting.calls, counting.rics_in_calls
    tally.answered = sum(v["answered"] for v in tally.by_part.values())
    _write_tally(tally, report, time.monotonic() - began)
    return tally


def _write_tally(tally: Tally, path: Path, seconds: float) -> None:
    import json

    if not tally.by_part:
        return
    path = path.with_name(f"{path.stem}_{datetime.now(UTC):%Y%m%dT%H%M%S}{path.suffix}")
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "pulled_at": _stamp(),
        "seconds": round(seconds, 1),
        "api_calls": tally.calls,
        "rics_in_calls": tally.rics,
        "by_part": tally.by_part,
    }
    with path.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(payload, f, indent=2)
        f.write("\n")
