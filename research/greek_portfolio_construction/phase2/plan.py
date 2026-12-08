"""Phase 2's acquisition plan (DATA_PLAN §3): the contracts each pull stage would ask for, from
cached closes only, and what they would cost in requests, rows, storage and time.

An estimate, not the pull: the pull measures each expiry's real strike step first and asks that
grid. Contracts ORD already holds over the same days are counted as reused, not asked.
"""

import bisect
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from functools import cache
from typing import Any, final

import numpy as np
import polars as pl

from research.greek_portfolio_construction.phase2 import sources
from research.greek_portfolio_construction.phase2.sources import Calibration, Closes

QUARTER_MONTHS = (3, 6, 9, 12)
TRADING_DAYS = 252


@final
@dataclass(frozen=True, slots=True)
class Contract:
    name: str
    expiry: date
    right: str
    strike: float


# --- calendar ----------------------------------------------------------------------------------


def third_friday(year: int, month: int) -> date:
    first = date(year, month, 1)
    return first + timedelta(days=(4 - first.weekday()) % 7 + 14)


def monthly_expiry(year: int, month: int, sessions: Sequence[date]) -> date:
    """The third Friday, or the session before it when that Friday is closed (inside `sessions`'
    span; beyond it, the third Friday)."""
    day = third_friday(year, month)
    if not sessions or day > sessions[-1]:
        return day
    i = bisect.bisect_right(sessions, day)
    return sessions[i - 1]


def monthlies_after(day: date, count: int, sessions: Sequence[date]) -> list[date]:
    """The first `count` monthly expiries strictly after `day`."""
    out: list[date] = []
    y, m = day.year, day.month
    while len(out) < count:
        e = monthly_expiry(y, m, sessions)
        if e > day:
            out.append(e)
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def week_opens(sessions: Sequence[date]) -> list[date]:
    return [d for i, d in enumerate(sessions) if i == 0 or _week(d) != _week(sessions[i - 1])]


@cache
def week_finals(sessions: tuple[date, ...]) -> dict[date, date]:
    """Each session's week-final session (the weekly expiry)."""
    out: dict[date, date] = {}
    by_week: dict[tuple[int, int], date] = {}
    for d in sessions:
        by_week[_week(d)] = d
    for d in sessions:
        out[d] = by_week[_week(d)]
    return out


def _week(d: date) -> tuple[int, int]:
    iso = d.isocalendar()
    return iso.year, iso.week


def after_monthlies(sessions: Sequence[date], months: Sequence[int] = ()) -> list[date]:
    """The window's first session, then the first session after each monthly expiry (only the
    `months` listed, when given)."""
    if not sessions:
        return []
    out = {sessions[0]}
    y, m = sessions[0].year, sessions[0].month
    while date(y, m, 1) <= sessions[-1]:
        if not months or m in months:
            e = monthly_expiry(y, m, sessions)
            i = bisect.bisect_right(sessions, e)
            if i < len(sessions):
                out.add(sessions[i])
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return sorted(out)


def decisions(schedule: str, sessions: Sequence[date]) -> list[date]:
    if schedule == "week_open":
        return week_opens(sessions)
    if schedule == "after_monthly":
        return after_monthlies(sessions)
    if schedule == "quarterly":
        return after_monthlies(sessions, QUARTER_MONTHS)
    raise ValueError(f"unknown schedule {schedule!r}")


def expiry_for(rule: Mapping[str, Any], day: date, sessions: Sequence[date]) -> date:
    kind = rule["rule"]
    if kind == "week_final":
        return week_finals(tuple(sessions))[day]
    if kind == "monthly_k":
        return monthlies_after(day, int(rule["k"]), sessions)[-1]
    if kind == "monthly_nearest":
        aim = day + timedelta(days=int(rule["days"]))
        ahead = monthlies_after(day, 12, sessions)
        return min(ahead, key=lambda e: (abs((e - aim).days), -e.toordinal()))
    if kind == "january_nearest":
        return _january(day, int(rule["days"]), int(rule["min_days"]), sessions)
    raise ValueError(f"unknown expiry rule {kind!r}")


def _january(day: date, days: int, min_days: int, sessions: Sequence[date]) -> date:
    aim = day + timedelta(days=days)
    options = [monthly_expiry(y, 1, sessions) for y in range(day.year + 1, day.year + 4)]
    far = [e for e in options if (e - day).days >= min_days]
    return min(far, key=lambda e: abs((e - aim).days))


# --- strikes -----------------------------------------------------------------------------------


def realized_vol(adjusted: Sequence[float], end: int, n: int, floor: float) -> float:
    """Annualized vol of the `n` log returns ending at index `end`, floored; the floor when the
    history is shorter."""
    lo = end - n
    if lo < 0:
        return floor
    r = np.diff(np.log(np.asarray(adjusted[lo : end + 1], dtype=float)))
    return max(float(np.std(r, ddof=1)) * math.sqrt(TRADING_DAYS), floor)


def band(
    spot: float, sigma: float, days: int, z: tuple[float, float], step: float, min_steps: int
) -> list[float]:
    """Listed strikes on `step` from `S · exp(z_lo · sigma · sqrt(t))` to the same at `z_hi`,
    each end below or above the money widened to at least `min_steps` steps from it."""
    root = sigma * math.sqrt(max(days, 1) / 365)
    lo, hi = spot * math.exp(z[0] * root), spot * math.exp(z[1] * root)
    if z[0] < 0:
        lo = min(lo, spot - min_steps * step)
    if z[1] > 0:
        hi = max(hi, spot + min_steps * step)
    first = max(math.ceil(lo / step - 1e-9), 1)
    last = math.floor(hi / step + 1e-9)
    return [round(k * step, 4) for k in range(first, last + 1)]


# --- a stage -----------------------------------------------------------------------------------


@final
@dataclass(frozen=True, slots=True)
class Stage:
    key: str
    purpose: str
    names: tuple[str, ...]
    schedule: str
    expiry: Mapping[str, Any]
    bands: Mapping[str, tuple[float, float]]
    min_steps: int

    @classmethod
    def of(cls, key: str, raw: Mapping[str, Any]) -> "Stage":
        bands = {r: (float(z[0]), float(z[1])) for r, z in raw["bands"].items()}
        return cls(
            key,
            str(raw["purpose"]),
            tuple(raw["names"]),
            str(raw["schedule"]),
            dict(raw["expiry"]),
            bands,
            int(raw["min_steps"]),
        )


@final
@dataclass(frozen=True, slots=True)
class Needs:
    """A stage's contracts at one strike step: each with the first day it's needed."""

    contracts: dict[Contract, date]
    expiries: int
    decisions: int
    months: int  # distinct (name, expiry month): where the pull measures the strike step


def stage_needs(
    stage: Stage,
    closes: Mapping[str, Closes],
    cfg: Mapping[str, Any],
    which: int,
) -> Needs:
    """`which` picks the step: 0 the fine grid, 1 the coarse."""
    w = cfg["window"]
    span = sources.sessions(w["start"], w["end"])
    found: dict[Contract, date] = {}
    pairs: set[tuple[str, date]] = set()
    count = 0
    for name in stage.names:
        c = closes[name]
        start = max(w["start"], cfg.get("listed_from", {}).get(name, w["start"]), c.first)
        days = [d for d in decisions(stage.schedule, span) if d >= start]
        for day in days:
            expiry = expiry_for(stage.expiry, day, span)
            pairs.add((name, expiry))
            count += 1
            for k in _strikes(stage, name, c, day, expiry, cfg, which):
                found.setdefault(k, day)
    months = {(n, e.year, e.month) for n, e in pairs}
    return Needs(found, len(pairs), count, len(months))


def step_class(days: int, cfg: Mapping[str, Any]) -> str:
    """near, mid or far: which measured strike grid a contract `days` out is listed on."""
    s = cfg["steps"]
    if days >= int(s["far_from_days"]):
        return "far"
    return "mid" if days >= int(s["mid_from_days"]) else "near"


def api_calls(groups: Iterable[int], misses: float, batch: int) -> int:
    """One call per batch of up to `batch` RICs that share a request window, plus one solo call
    for each RIC that doesn't answer (stage 0 measured both: 828 RICs in 207 asks of four, 162
    misses, 369 calls). `groups` are the RIC counts that can share a window: one name's
    contracts of one expiry."""
    return sum(math.ceil(n / batch) for n in groups) + round(misses)


def window_groups(contracts: Iterable[Contract]) -> list[int]:
    """RICs per (name, expiry): a batch shares one window, from first need to expiry."""
    counts: dict[tuple[str, date], int] = {}
    for k in contracts:
        counts[k.name, k.expiry] = counts.get((k.name, k.expiry), 0) + 1
    return list(counts.values())


def _strikes(
    stage: Stage,
    name: str,
    c: Closes,
    day: date,
    expiry: date,
    cfg: Mapping[str, Any],
    which: int,
) -> list[Contract]:
    i = bisect.bisect_right(c.days, day) - 1
    if i < 0:
        return []
    v = cfg["vol"]
    sigma = realized_vol(c.adjusted, i, int(v["sessions"]), float(v["floor"]))
    days = (expiry - day).days
    step = float(cfg["steps"][step_class(days, cfg)][name][which])
    out: list[Contract] = []
    for right, z in stage.bands.items():
        for k in band(c.close[i], sigma, days, z, step, stage.min_steps):
            out.append(Contract(name, expiry, right, k))
    return out


@final
@dataclass(frozen=True, slots=True)
class Estimate:
    stage: str
    purpose: str
    names: int
    decisions: int
    expiries: int
    contracts_low: int
    contracts_high: int
    reused: int
    requests_low: int
    requests_high: int
    calls_low: int
    calls_high: int
    contract_sessions: int
    rows: int
    megabytes: float
    minutes_low: float
    minutes_high: float


def reused(needs: Mapping[Contract, date], cached: pl.DataFrame, end: date) -> set[Contract]:
    """Contracts ORD or CORP already holds from the day they're needed to their expiry (or
    `end`)."""
    if cached.is_empty():
        return set()
    held: dict[Contract, tuple[date, date]] = {}
    for row in cached.iter_rows(named=True):
        k = Contract(row["name"], row["expiry"], row["right"], round(float(row["strike"]), 4))
        held[k] = (row["first_day"], row["last_day"])
    out: set[Contract] = set()
    for k, start in needs.items():
        span = held.get(k)
        # A contract's last bar can fall a session short of expiry; two days' slack.
        if span and span[0] <= start and span[1] >= min(k.expiry, end) - timedelta(days=2):
            out.add(k)
    return out


def contract_sessions(needs: Mapping[Contract, date], all_sessions: Sequence[date]) -> int:
    total = 0
    for k, start in needs.items():
        lo = bisect.bisect_left(all_sessions, start)
        hi = bisect.bisect_right(all_sessions, k.expiry)
        total += max(hi - lo, 0)
    return total


def estimate(
    stage: Stage,
    closes: Mapping[str, Closes],
    cfg: Mapping[str, Any],
    cached: pl.DataFrame,
    cal: Calibration,
) -> Estimate:
    fine, coarse = (stage_needs(stage, closes, cfg, w) for w in (0, 1))
    w = cfg["window"]
    end = w["data_end"]
    again_fine = reused(fine.contracts, cached, end)
    again_coarse = reused(coarse.contracts, cached, end)
    asked_fine = {k: d for k, d in fine.contracts.items() if k not in again_fine}
    asked_coarse = {k: d for k, d in coarse.contracts.items() if k not in again_coarse}
    p = cfg["pull"]
    # Low: measure each month's step, then ask the coarse grid. High: ask the fine grid outright
    # (an unlisted strike fails soft).
    discovery = fine.months * int(p["discovery_per_month"]) * len(stage.bands)
    measured, outright = len(asked_coarse) + discovery, len(asked_fine)
    low, high = min(measured, outright), max(measured, outright)
    all_sessions = sources.sessions(w["start"], end)
    cs = contract_sessions(asked_fine, all_sessions)
    rows = round(cs * cal.rows_per_contract_session)
    secs = p["seconds_per_ric"]
    batch, miss = int(p["batch"]), p["miss_rate"]
    fine_misses = sum(
        float(miss[step_class((k.expiry - d).days, cfg)]) for k, d in asked_fine.items()
    )
    # The measured route asks each month's step in calls of a few RICs, then listed strikes.
    disc_calls = fine.months * len(stage.bands)
    coarse_misses = float(miss["near"]) * len(asked_coarse)
    measured_calls = api_calls(window_groups(asked_coarse), coarse_misses, batch) + disc_calls
    outright_calls = api_calls(window_groups(asked_fine), fine_misses, batch)
    calls = (
        (measured_calls, outright_calls)
        if measured <= outright
        else (outright_calls, measured_calls)
    )
    return Estimate(
        stage=stage.key,
        purpose=stage.purpose,
        names=len(stage.names),
        decisions=fine.decisions,
        expiries=fine.expiries,
        contracts_low=len(coarse.contracts),
        contracts_high=len(fine.contracts),
        reused=len(again_fine),
        requests_low=low,
        requests_high=high,
        calls_low=calls[0],
        calls_high=calls[1],
        contract_sessions=cs,
        rows=rows,
        megabytes=rows * cal.bytes_per_row / 1e6,
        minutes_low=low * float(secs[0]) / 60,
        minutes_high=high * float(secs[1]) / 60,
    )


def stages(cfg: Mapping[str, Any]) -> list[Stage]:
    return [Stage.of(k, v) for k, v in cfg["stages"].items()]


def run(cfg: Mapping[str, Any] | None = None) -> list[Estimate]:
    cfg = cfg or sources.config()
    all_stages = stages(cfg)
    names = sorted({n for s in all_stages for n in s.names})
    closes = {n: sources.closes(n) for n in names}
    index = sources.cached_index(names)
    cal = sources.calibration()
    return [estimate(s, closes, cfg, index, cal) for s in all_stages]
