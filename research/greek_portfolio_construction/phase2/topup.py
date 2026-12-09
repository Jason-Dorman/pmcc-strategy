"""GP-26: the top-up, the contracts the runs found missing, asked in rounds.

The bands each stage asked were sized from trailing realized volatility, so a rule's contract can
lie past them (GP-25 › The band's edge), and some contracts depend on the run's path: the wheel's
calls at or above the cost basis (W-C3), and B1r's front at its kept back call's strike. The
runs record each such gap as a `Want` (`sim.py`): the decision, the expiry and right, and the
candidate strikes on the fine step from the band's edge to a few steps past the rule's target.

- **Gathering.** Every daily strategy (not A0, nor the hourly A1h and A4h, whose bars choose
  their contracts) runs on every name it trades, at every level and timing, from the caches
  only; their wants are pooled.
- **What is asked.** Each wanted contract (under the adjusted root across a spin-off, as step 1
  asks), from its first decision to its expiry, less every contract a cache already holds from
  that day, every contract any Phase 2 pull asked and missed (GP-23 §4), and every contract a
  Phase 2 pull already asked from that day or earlier: LSEG answered it with what it holds, so a
  first bar later than the need is LSEG's coverage, not a gap a new ask would fill. Priority, oldest
  first, is the pull's own order: a file per year of first need.
- **Rounds.** After a round the panels are rebuilt and the runs gathered again; a round asks only
  what is new, until none is (at most `MAX_ROUNDS`). Selection never sees anything after its
  decision: the top-up changes only what was fetched.
- **Files.** `data_cache/gpc2/topup/r{n}/{year}.parquet` with sidecars, never overwritten.

An outage raises before the year in progress writes anything (CLAUDE.md › LSEG access).
"""

import json
from collections.abc import Callable, Iterable, Mapping
from concurrent.futures import ProcessPoolExecutor
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import final

import polars as pl

from pmcc.data.provider import HistoryProvider
from research.greek_portfolio_construction.phase2 import sources, step1
from research.greek_portfolio_construction.phase2.step1 import GPC2, Key, Need

TOPUP = GPC2 / "topup"
MAX_ROUNDS = 3
SKIPPED = frozenset({"A0", "A1h", "A4h"})  # shares only, or the hourly bars choose the contract


@final
@dataclass(frozen=True, slots=True)
class Wanted:
    """One wanted contract-decision, pooled across variants: what the plan counts."""

    name: str
    day: date
    expiry: date
    right: str
    strike: float
    strategy: str
    why: str


def gather_name(name: str) -> list[Wanted]:
    """Every want of every daily strategy that trades `name`, in every variant."""
    from research.greek_portfolio_construction.phase2 import inputs, panel, run
    from research.greek_portfolio_construction.phase2.engine import Book

    cfg = sources.config()
    book = Book(name, panel.load(name), inputs.load(name), run.window(cfg, name))
    out: set[Wanted] = set()
    for sid, names in run.suites(cfg).items():
        if sid in SKIPPED or name not in names:
            continue
        b = run.book_for(sid, name, book, cfg)
        if b is None:
            continue
        for level, timing in run.variants(sid):
            sim = run.registry()[sid](b, level, timing)
            sim.run()
            for w in sim.wants:
                out |= {Wanted(name, w.day, w.expiry, w.right, k, sid, w.why) for k in w.strikes}
    return sorted(out, key=lambda w: (w.day, w.strategy, w.expiry, w.right, w.strike))


def gather(names: Iterable[str], workers: int = 4) -> list[Wanted]:
    todo = list(names)
    with ProcessPoolExecutor(max_workers=workers) as pool:
        return [w for ws in pool.map(gather_name, todo) for w in ws]


def needs(wanted: Iterable[Wanted], end: date) -> dict[Key, Need]:
    """The wanted contracts as step 1's keys, each from its first decision to its expiry."""
    out: dict[Key, Need] = {}
    for w in wanted:
        key = Key(w.name, step1.root_for(w.name, w.day, w.expiry), w.expiry, w.right, w.strike)
        got = out.get(key)
        if got is None:
            got = out[key] = Need(key, w.day, min(w.expiry, end))
        got.first = min(got.first, w.day)
        got.stages.add(w.strategy)
    return out


def held_by_day(names: Iterable[str]) -> dict[Key, date]:
    """Every cached contract (ORD, CORP and Phase 2's pulls, any root) → its first bar."""
    from research.greek_portfolio_construction.phase2 import panel

    out: dict[Key, date] = {}
    for name in names:
        f = panel.load(name).group_by("root", "expiry", "right", "strike").agg(pl.col("day").min())
        for root, expiry, right, strike, first in f.iter_rows():
            out[Key(name, root, expiry, right, float(strike))] = first
    return out


def to_ask(
    wanted: Iterable[Wanted],
    held: Mapping[Key, date],
    missed: set[Key],
    end: date,
    asked_from: Mapping[Key, date] | None = None,
) -> dict[Key, Need]:
    """The wanted contracts no cache holds from their first need, no pull has missed, and no
    Phase 2 pull has already asked from their first need."""
    out: dict[Key, Need] = {}
    asked_from = asked_from or {}
    for key, n in needs(wanted, end).items():
        first, asked = held.get(key), asked_from.get(key)
        if key in missed or (first is not None and first <= n.first):
            continue
        if asked is not None and asked <= n.first:
            continue
        out[key] = n
    return out


SCOPES = 4  # the scope numbers below; `--scope N` asks scopes 1 to N


def scope(w: Wanted) -> str:
    """Which part of the PO's approval (2026-12-09) a want falls under, numbered in the PO's
    priority: 1, GP-25's band gaps (A1w's and A4w's are the hourly window's, among them A4's 47);
    2, A2's cost-basis calls and B1r's kept strikes; 3, A5's and A6's (step 2); 4, A1's and A4's
    over the full window (step 3), which the PO's named scope didn't foresee."""
    if w.strategy in ("A1", "A4"):
        return "4 step 3: A1, A4 full window"
    if w.strategy in ("A5", "A6"):
        return "3 step 2: A5, A6"
    if w.why == "cost basis" and w.strategy == "A2":
        return "2 A2 cost basis"
    if w.strategy == "B1r":
        return "2 B1r kept strike"
    return "1 band gaps"


def first_scopes(wanted: Iterable[Wanted]) -> dict[Key, str]:
    """Each wanted contract → the highest-priority scope that wants it."""
    out: dict[Key, str] = {}
    for w in wanted:
        key = Key(w.name, step1.root_for(w.name, w.day, w.expiry), w.expiry, w.right, w.strike)
        out[key] = min(scope(w), out.get(key, "9"))
    return out


def within(asked: Mapping[Key, Need], wanted: Iterable[Wanted], upto: int) -> dict[Key, Need]:
    """The asked contracts that a scope from 1 to `upto` wants."""
    first = first_scopes(wanted)
    return {k: n for k, n in asked.items() if int(first.get(k, "9")[0]) <= upto}


@final
@dataclass(frozen=True, slots=True)
class Plan:
    """A round's estimate, by what wanted it."""

    round: str
    wanted_decisions: int
    by_strategy: dict[str, int]
    by_why: dict[str, int]
    asked: int
    contracts_by_scope: dict[str, int]
    sessions_by_scope: dict[str, int]
    estimate: step1.Estimate


def plan_round(tag: str, wanted: list[Wanted], asked: Mapping[Key, Need]) -> Plan:
    cfg = sources.config()
    by_strategy: dict[str, int] = {}
    by_why: dict[str, int] = {}
    for w in {(w.name, w.day, w.strategy, w.why) for w in wanted}:
        by_strategy[w[2]] = by_strategy.get(w[2], 0) + 1
        by_why[w[3]] = by_why.get(w[3], 0) + 1
    est = step1.estimate(asked, asked, cfg, "step1") if asked else None
    first = first_scopes(wanted)
    contracts: dict[str, int] = {}
    sessions: dict[str, int] = {}
    for key, n in asked.items():
        g = first.get(key, "9 other")
        contracts[g] = contracts.get(g, 0) + 1
        sessions[g] = sessions.get(g, 0) + len(sources.sessions(n.first, n.last))
    return Plan(
        tag,
        len({(w.name, w.day, w.strategy, w.why) for w in wanted}),
        dict(sorted(by_strategy.items())),
        dict(sorted(by_why.items())),
        len(asked),
        dict(sorted(contracts.items())),
        dict(sorted(sessions.items())),
        est,  # pyright: ignore[reportArgumentType]
    )


def rounds_done() -> int:
    """Rounds finished: a folder with its tally (a round cut short is resumed under its tag)."""
    if not TOPUP.exists():
        return 0
    return len([p for p in TOPUP.glob("r*") if p.is_dir() and any(p.glob("tally_*.json"))])


def run_rounds(
    today: date,
    plan_only: bool,
    session: Callable[[], AbstractContextManager[HistoryProvider]],
    upto: int = SCOPES,
) -> None:
    """Gather, plan and pull rounds until a round finds nothing new (at most `MAX_ROUNDS`),
    asking only scopes 1 to `upto`; the plan shows every scope."""
    from research.greek_portfolio_construction.phase2 import panel, run

    cfg = sources.config()
    names = run.names(cfg)
    end = cfg["window"]["data_end"]
    done = rounds_done()
    provider_cm: AbstractContextManager[HistoryProvider] | None = None
    provider: HistoryProvider | None = None
    try:
        for i in range(done + 1, done + 1 + MAX_ROUNDS):
            tag = f"r{i}"
            for n in names:
                panel.load(n, rebuild=True)
            wanted = gather(names)
            asked = to_ask(
                wanted, held_by_day(names), step1.gpc2_misses(), end, step1.gpc2_asked_from(names)
            )
            p = plan_round(tag, wanted, asked)
            print(f"plan {tag}: {p}", flush=True)
            asked = within(asked, wanted, upto)
            print(f"{tag} asks scopes 1 to {upto}: {len(asked)} contracts", flush=True)
            if plan_only or not asked:
                return
            if provider is None:
                provider_cm = session()
                provider = provider_cm.__enter__()
            folder = TOPUP / tag
            _write_wanted(folder, tag, wanted, asked)
            tally = step1.pull_asked(provider, asked, today, folder)
            print(f"round {tag}: {tally['api_calls']} API calls, {tally['seconds']} s", flush=True)
    finally:
        if provider_cm is not None:
            provider_cm.__exit__(None, None, None)
    for n in names:
        panel.load(n, rebuild=True)


def _write_wanted(folder: Path, tag: str, wanted: list[Wanted], asked: Mapping[Key, Need]) -> None:
    """The round's record: what wanted each contract asked (the decisions behind the pull)."""
    folder.mkdir(parents=True, exist_ok=True)
    if (folder / "wanted.json").exists():
        return  # a round cut short and resumed: its record stands
    rows = [
        {"name": w.name, "day": w.day.isoformat(), "expiry": w.expiry.isoformat(),
         "right": w.right, "strike": w.strike, "strategy": w.strategy, "why": w.why}
        for w in wanted
    ]  # fmt: skip
    side = {
        "round": tag,
        "written_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "asked": len(asked),
        "wanted": rows,
    }
    with (folder / "wanted.json").open("x", encoding="utf-8", newline="\n") as f:
        json.dump(side, f, indent=1)
        f.write("\n")
