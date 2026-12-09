"""GP-23 §4: step 1 of the staged pull, M30P, M30C, Q90 and H90 (DATA_PLAN §3.5).

- **One union.** The four stages' bands (config.yaml) at each of their decisions, on the fine
  strike grid. A contract more than one stage needs (a ~90-day call that is later a ~30-day call)
  is asked once, from its first need to its expiry (or the data's end).
- **Reuse.** A contract ORD or CORP already holds over those days is read from their cache, not
  asked (`plan.reused`).
- **Spin-offs (DATA_QUALITY §1.3, GP-23 §6).** A T or PFE contract needed before the ex-date
  and expiring after it is asked under the adjusted root (T1, PFE1), which holds its whole life.
  A contract first needed on or after the ex-date is asked under the standard root only: the
  adjusted contract has a different deliverable, so it never stands in for a standard one.
- **Asking.** A request window is one root's contracts of one expiry, batches of 25; a RIC that
  doesn't answer is asked again alone (`fetch_rics`), recorded as a miss with its reason, and
  never asked again: a finished year's file is skipped on a rerun.
- **Checkpoints.** A file per year of first need, `data_cache/gpc2/step1/{year}.parquet`, with a
  sidecar: contracts asked and answered, misses, API calls, retries, seconds. Written once.

An outage raises before the year in progress writes anything (CLAUDE.md › LSEG access).
"""

import bisect
import json
import math
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, final

import polars as pl

from pmcc.data.fetch import BarRequest, fetch_rics
from pmcc.data.provider import HistoryProvider, Interval
from research.conditional_option_risk_pricing.data_acquisition import Caret, Spelling, option_ric
from research.conditional_option_risk_pricing.pull import write_new
from research.conditional_option_risk_pricing.spread_pricing import Right as CorpRight
from research.greek_portfolio_construction.phase2 import plan, sources
from research.greek_portfolio_construction.phase2.hourly import Counting
from research.greek_portfolio_construction.phase2.sources import Closes
from research.greek_portfolio_construction.phase2.stage0 import OPTION_FIELDS, expired, root_of

STEP1 = sources.DATA / "gpc2" / "step1"
STAGES = ("M30P", "M30C", "Q90", "H90")
BATCH = 25
APPROVED_RICS = (45_068, 50_378)  # GP-23 §4
# DATA_QUALITY §1.3: (name, ex-date, adjusted root), read from the cache's close and ratio breaks.
SPINOFFS = {"T": (date(2022, 4, 11), "T1"), "PFE": (date(2020, 11, 17), "PFE1")}


@final
@dataclass(frozen=True, slots=True)
class Key:
    """A contract as LSEG keys it: the root carries the deliverable (T1 is not T)."""

    name: str
    root: str
    expiry: date
    right: str
    strike: float


@final
@dataclass(slots=True)
class Need:
    key: Key
    first: date
    last: date
    stages: set[str] = field(default_factory=set[str])


def root_for(name: str, first: date, expiry: date) -> str:
    """The adjusted root for a contract alive across a spin-off's ex-date; else the standard."""
    spin = SPINOFFS.get(name)
    if spin is not None and first < spin[0] < expiry:
        return spin[1]
    return root_of(name)


def needs(cfg: Mapping[str, Any]) -> dict[Key, Need]:
    w = cfg["window"]
    span = sources.sessions(w["start"], w["end"] + timedelta(days=200))
    end = w["data_end"]
    out: dict[Key, Need] = {}
    for stage in (s for s in plan.stages(cfg) if s.key in STAGES):
        for name in stage.names:
            c = sources.closes(name)
            start = max(w["start"], cfg.get("listed_from", {}).get(name, w["start"]), c.first)
            for day in (d for d in plan.decisions(stage.schedule, span) if start <= d <= w["end"]):
                for k in _band(stage, name, c, day, span, cfg):
                    key = Key(name, root_for(name, day, k.expiry), k.expiry, k.right, k.strike)
                    got = out.get(key)
                    if got is None:
                        got = out[key] = Need(key, day, min(k.expiry, end))
                    got.first = min(got.first, day)
                    got.stages.add(stage.key)
    return out


def _band(
    stage: plan.Stage,
    name: str,
    c: Closes,
    day: date,
    span: Sequence[date],
    cfg: Mapping[str, Any],
) -> list[plan.Contract]:
    i = bisect.bisect_right(c.days, day) - 1
    if i < 0:
        return []
    v = cfg["vol"]
    sigma = plan.realized_vol(c.adjusted, i, int(v["sessions"]), float(v["floor"]))
    expiry = plan.expiry_for(stage.expiry, day, span)
    days = (expiry - day).days
    step = float(cfg["steps"][plan.step_class(days, cfg)][name][0])
    return [
        plan.Contract(name, expiry, right, k)
        for right, z in stage.bands.items()
        for k in plan.band(c.close[i], sigma, days, z, step, stage.min_steps)
    ]


def split_reused(
    all_needs: Mapping[Key, Need], cached: pl.DataFrame, end: date
) -> tuple[dict[Key, Need], set[Key]]:
    """The needs to ask, and those ORD or CORP already hold (standard roots only)."""
    standard = {
        plan.Contract(k.name, k.expiry, k.right, k.strike): n.first
        for k, n in all_needs.items()
        if k.root == root_of(k.name)
    }
    held = plan.reused(standard, cached, end)
    again = {
        k for k in all_needs if plan.Contract(k.name, k.expiry, k.right, k.strike) in held
        and k.root == root_of(k.name)
    }  # fmt: skip
    return {k: n for k, n in all_needs.items() if k not in again}, again


def ric(key: Key, today: date) -> str | None:
    caret = Caret.UPPER if expired(key.expiry, today) else Caret.NONE
    try:
        return option_ric(
            Spelling(key.root, False, False, caret), key.expiry, CorpRight(key.right), key.strike
        )
    except ValueError:
        return None


# --- the estimate ------------------------------------------------------------------------------


@final
@dataclass(frozen=True, slots=True)
class Estimate:
    contracts: int
    by_stage: dict[str, int]
    reused: int
    asked: int
    adjusted_root: int
    windows: int
    calls: int
    contract_sessions: int
    rows: int
    megabytes: float
    minutes_low: float
    minutes_high: float
    within_approved: bool


def windows(asked: Mapping[Key, Need]) -> dict[tuple[int, str, date], list[Need]]:
    """(year of first need, root, expiry) → its needs: one request window each."""
    out: dict[tuple[int, str, date], list[Need]] = {}
    for n in asked.values():
        out.setdefault((n.first.year, n.key.root, n.key.expiry), []).append(n)
    return out


def estimate(
    all_needs: Mapping[Key, Need], asked: Mapping[Key, Need], cfg: Mapping[str, Any]
) -> Estimate:
    miss = cfg["pull"]["miss_rate"]
    ws = windows(asked)
    misses = sum(
        float(miss[plan.step_class((n.key.expiry - n.first).days, cfg)]) for n in asked.values()
    )
    calls = sum(math.ceil(len(ns) / BATCH) for ns in ws.values()) + round(misses)
    w = cfg["window"]
    every = sources.sessions(w["start"], w["data_end"])
    cs = sum(
        bisect.bisect_right(every, n.last) - bisect.bisect_left(every, n.first)
        for n in asked.values()
    )
    cal = sources.calibration()
    rows = round(cs * cal.rows_per_contract_session)
    secs = cfg["pull"]["seconds_per_ric"]
    by_stage = {s: sum(1 for n in all_needs.values() if s in n.stages) for s in STAGES}
    return Estimate(
        contracts=len(all_needs),
        by_stage=by_stage,
        reused=len(all_needs) - len(asked),
        asked=len(asked),
        adjusted_root=sum(1 for k in asked if k.root != root_of(k.name)),
        windows=len(ws),
        calls=calls,
        contract_sessions=cs,
        rows=rows,
        megabytes=round(rows * cal.bytes_per_row / 1e6, 1),
        minutes_low=round(len(asked) * float(secs[0]) / 60, 1),
        minutes_high=round(len(asked) * float(secs[1]) / 60, 1),
        within_approved=len(asked) <= APPROVED_RICS[1] * 1.1,
    )


def plan_now(today: date) -> Estimate:
    cfg = sources.config()
    all_needs = needs(cfg)
    names = sorted({k.name for k in all_needs})
    asked, _ = split_reused(all_needs, sources.cached_index(names), cfg["window"]["data_end"])
    return estimate(all_needs, asked, cfg)


# --- the pull ----------------------------------------------------------------------------------

META_SCHEMA = {
    "ric": pl.String(),
    "name": pl.String(),
    "root": pl.String(),
    "stages": pl.String(),
    "expiry": pl.Date(),
    "right": pl.String(),
    "strike": pl.Float64(),
    "first_need": pl.Date(),
    "last_need": pl.Date(),
}


def _meta(asked: Mapping[str, Need]) -> pl.DataFrame:
    rows = [
        {
            "ric": r,
            "name": n.key.name,
            "root": n.key.root,
            "stages": ",".join(sorted(n.stages)),
            "expiry": n.key.expiry,
            "right": n.key.right,
            "strike": n.key.strike,
            "first_need": n.first,
            "last_need": n.last,
        }
        for r, n in asked.items()
    ]
    return pl.DataFrame(rows, schema=META_SCHEMA)


@final
@dataclass(slots=True)
class YearTally:
    asked: int = 0
    answered: int = 0
    misses: dict[str, str] = field(default_factory=dict[str, str])
    unspellable: int = 0


def pull_year(
    provider: Counting,
    year: int,
    ws: Mapping[tuple[int, str, date], list[Need]],
    today: date,
) -> dict[str, Any] | None:
    path = STEP1 / f"{year}.parquet"
    if path.exists():
        return None
    began, calls, retries = time.monotonic(), provider.calls, provider.retries
    tally = YearTally()
    frames: list[pl.DataFrame] = []
    for _, ns in sorted(ws.items(), key=lambda kv: (min(n.first for n in kv[1]), kv[0])):
        asking = {r: n for n in ns if (r := ric(n.key, today))}
        tally.unspellable += len(ns) - len(asking)
        start = min(n.first for n in ns)
        end = max(n.last for n in ns) + timedelta(days=1)
        res = fetch_rics(
            provider, list(asking), BarRequest(OPTION_FIELDS, start, end, Interval.DAILY)
        )
        tally.asked += len(asking)
        tally.answered += len(res.answered)
        tally.misses |= {r: m.reason.value for r, m in res.misses.items()}
        answered = {r: asking[r] for r in res.answered}
        if answered:
            frames.append(res.history.rows.join(_meta(answered), on="ric"))
    frame = pl.concat(frames, how="diagonal_relaxed") if frames else pl.DataFrame()
    side = {
        "year": year,
        "pulled_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "windows": len(ws),
        "contracts_asked": tally.asked,
        "contracts_answered": tally.answered,
        "unspellable": tally.unspellable,
        "misses": tally.misses,
        "api_calls": provider.calls - calls,
        "retries": provider.retries - retries,
        "seconds": round(time.monotonic() - began, 1),
        "fields": list(OPTION_FIELDS),
    }
    write_new(frame, path, side)
    return side


def pull(provider: HistoryProvider, today: date) -> dict[str, Any]:
    cfg = sources.config()
    all_needs = needs(cfg)
    names = sorted({k.name for k in all_needs})
    asked, reused = split_reused(all_needs, sources.cached_index(names), cfg["window"]["data_end"])
    _write_reused(all_needs, reused)
    counting = Counting(provider)
    began = time.monotonic()
    by_year: dict[int, dict[tuple[int, str, date], list[Need]]] = {}
    for key, ns in windows(asked).items():
        by_year.setdefault(key[0], {})[key] = ns
    years: list[dict[str, Any]] = []
    for year in sorted(by_year):
        side = pull_year(counting, year, by_year[year], today)
        if side is not None:
            years.append(side)
            print(
                f"  {year}: {side['contracts_answered']}/{side['contracts_asked']} contracts, "
                f"{side['api_calls']} calls, {side['seconds']} s",
                flush=True,
            )
    tally = {
        "pulled_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "seconds": round(time.monotonic() - began, 1),
        "api_calls": counting.calls,
        "rics_in_calls": counting.rics,
        "retries": counting.retries,
        "years": [{k: v for k, v in y.items() if k != "misses"} for y in years],
        "bytes": sum(p.stat().st_size for p in STEP1.glob("*.parquet")),
    }
    _write_json(STEP1 / f"tally_{datetime.now(UTC):%Y%m%dT%H%M%S}.json", tally)
    return tally


def _write_reused(all_needs: Mapping[Key, Need], reused: set[Key]) -> None:
    """The contracts read from ORD's or CORP's cache: the run's loader joins them in."""
    path = STEP1 / "reused.parquet"
    if path.exists():
        return
    rows = [
        {"name": k.name, "expiry": k.expiry, "right": k.right, "strike": k.strike,
         "first_need": all_needs[k].first, "stages": ",".join(sorted(all_needs[k].stages))}
        for k in sorted(reused, key=lambda k: (k.name, k.expiry, k.right, k.strike))
    ]  # fmt: skip
    write_new(pl.DataFrame(rows), path, {"reused": len(rows)})


def _write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(payload, f, indent=2, default=str)
        f.write("\n")
