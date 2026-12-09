"""GP-26 §4: the targeted audit of B1r's position state, sizing and accounting (PO, 2026-12-09).

B1r runs here with its state checked at every session's close, in every name and fill variant,
and each variant is sized at every allocation and sizing. What is checked:

- **State** (per unit, from the sim's own legs): the previous front is gone before a new one is
  sold (at most one short); every short is covered by a long call at its strike that expires
  later; shorts never exceed longs; shares (an assignment's) are held one session at most; a back
  call is held alone only when it was kept at X-B1 (or for the session before X-B2's close).
- **Sizing** (per account): a retained back never holds more units than the calendar it came
  from; no cycle is sized beyond the free cash at its decision.
- **Accounting**: the account's P&L is the sum of its cycles' sized flows plus its interest, and
  each cycle's flows split into their sources (option fills, expiry and assignment settlement,
  share trades, dividends, financing, the retention transfer), which must add back to it.

`results/b1r_audit.csv` counts each check's breaks by name and variant, and
`results/local/b1r_paths.csv` keeps the worst cycles of the capacity- and risk-sized paths,
split by source, for the representative paths FINDINGS discusses.
"""

from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from datetime import date
from typing import Any, final

from research.greek_portfolio_construction.phase2 import account, inputs, panel, run, sources
from research.greek_portfolio_construction.phase2.account import Sizing
from research.greek_portfolio_construction.phase2.engine import Book, C, Leg, Level, Q, Timing
from research.greek_portfolio_construction.phase2.strategies import Recycled

TOLERANCE = 0.01  # dollars: the accounting checks' rounding
WORST = 3  # the worst cycles kept per audited path


@final
@dataclass(slots=True)
class Tally:
    sessions: int = 0
    breaks: dict[str, int] = field(default_factory=dict[str, int])
    examples: dict[str, str] = field(default_factory=dict[str, str])

    def flag(self, day: date, kind: str, detail: str) -> None:
        self.breaks[kind] = self.breaks.get(kind, 0) + 1
        self.examples.setdefault(kind, f"{day}: {detail}")


class Checked(Recycled):
    """B1r with its state checked at each close and its cash flows tagged by source."""

    def __init__(self, book: Book, level: Level, timing: Timing) -> None:
        super().__init__(book, level, timing)
        self.tally = Tally()
        self.source = "other"
        self.by_source: dict[int, dict[str, float]] = {}
        self.alone = 0  # sessions a back has sat alone, not kept, with nothing queued
        self.share_days = 0

    def pay(self, amount: float) -> None:
        super().pay(amount)
        got = self.by_source.setdefault(self.cidx, {})
        got[self.source] = got.get(self.source, 0.0) + amount

    def _tagged(self, source: str, fn: Any, *args: Any) -> Any:
        before, self.source = self.source, source
        try:
            return fn(*args)
        finally:
            self.source = before

    def _corporate(self, day: date) -> None:
        self._tagged("shares and dividends", super()._corporate, day)

    def _expire(self, day: date) -> None:
        self._tagged("expiry settlement", super()._expire, day)

    def _early_assignment(self, day: date) -> None:
        self._tagged("early assignment", super()._early_assignment, day)

    def retain(self, day: date) -> None:
        self._tagged("retention transfer", super().retain, day)

    def _trade(self, day: date, c: C, qty: int, q: Q, level: Level, kind: str) -> None:
        self._tagged(f"option {kind}", super()._trade, day, c, qty, q, level, kind)

    def _record(self, day: date, terms: tuple[float, float, float, float]) -> None:
        super()._record(day, terms)
        self.tally.sessions += 1
        check_state(self, day)


def check_state(sim: Checked, day: date) -> None:
    calls = [g for g in sim.legs if g.c.right == "C"]
    longs = [g for g in calls if g.qty > 0]
    shorts = [g for g in calls if g.qty < 0]
    t = sim.tally
    if len(shorts) > 1:
        t.flag(day, "two fronts held", " ".join(str(g.c) for g in shorts))
    if sum(-g.qty for g in shorts) > sum(g.qty for g in longs):
        t.flag(day, "shorts exceed longs", " ".join(str(g.c) for g in calls))
    for s in shorts:
        if not _covered(s, longs):
            t.flag(day, "short not covered by a later long at its strike", str(s.c))
    sim.share_days = sim.share_days + 1 if sim.shares else 0
    if sim.share_days > 1:
        t.flag(day, "shares held past one session", f"{sim.shares} shares")
    lone = bool(longs) and not shorts and not sim.kept and not sim.queued()
    sim.alone = sim.alone + 1 if lone else 0
    if sim.alone > 1:
        t.flag(day, "back held alone, not kept", " ".join(str(g.c) for g in longs))


def _covered(short: Leg, longs: Sequence[Leg]) -> bool:
    return any(g.c.strike == short.c.strike and g.c.expiry > short.c.expiry for g in longs)


AUDIT_SIZINGS = tuple(Sizing)


def audit_name(name: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(the check counts for each variant and sizing; the worst cycles of the paths kept)."""
    cfg = sources.config()
    book = Book(name, panel.load(name), inputs.load(name), run.window(cfg, name))
    counts: list[dict[str, Any]] = []
    worst: list[dict[str, Any]] = []
    for level, timing in run.variants("B1r"):
        sim = Checked(book, level, timing)
        ledger = sim.run()
        tag = {"name": name, "level": level.value, "timing": timing.value}
        counts.append({**tag, "check": "state", **_state_row(sim.tally)})
        rates = run.rates_for(book, "tbill")
        for capital in run.CAPITALS:
            for sizing in AUDIT_SIZINGS:
                path = account.run(ledger, capital, sizing, rates)
                row = account_checks(ledger, path, capital)
                counts.append({**tag, "check": "account", "capital": capital,
                               "sizing": sizing.value, **row})  # fmt: skip
                if sizing in (Sizing.CAPACITY, Sizing.RISK) and capital == 7_000.0:
                    worst += worst_cycles(sim, path, {**tag, "sizing": sizing.value})
    return counts, worst


def _state_row(t: Tally) -> dict[str, Any]:
    return {
        "sessions": t.sessions,
        "breaks": sum(t.breaks.values()),
        "kinds": "; ".join(f"{k} {v}" for k, v in sorted(t.breaks.items())),
        "example": "; ".join(f"{k}: {v}" for k, v in sorted(t.examples.items())),
    }


def account_checks(ledger: Any, path: account.Path, capital: float) -> dict[str, Any]:
    """Units of retained cycles against their calendar's, the P&L reconciliation, ruin and the
    days the cash was negative."""
    over = sum(
        1
        for i, c in enumerate(ledger.cycles)
        if c.continues is not None
        and path.cycle_units.get(i, 0) > path.cycle_units.get(c.continues, 0)
    )
    pnl = path.equity[-1] - capital
    explained = sum(path.cycle_pnl.values()) + sum(path.interest)
    negative = [i for i, cash in enumerate(path.cash) if cash < -TOLERANCE]
    return {
        "retained_over_units": over,
        "unreconciled": round(pnl - explained, 2) if abs(pnl - explained) > TOLERANCE else 0.0,
        "ruined": min(path.equity) <= 0,
        "negative_cash_days": len(negative),
        "first_negative_cash": path.days[negative[0]].isoformat() if negative else None,
        "min_equity": min(path.equity),
        "final": path.equity[-1],
    }


def worst_cycles(sim: Checked, path: account.Path, tag: dict[str, Any]) -> list[dict[str, Any]]:
    """The worst sized cycles, their P&L split by source (each must add back to the cycle's)."""
    ranked = sorted(path.cycle_pnl.items(), key=lambda kv: kv[1])[:WORST]
    out: list[dict[str, Any]] = []
    for i, pnl in ranked:
        c = sim.ledger.cycles[i]
        n = path.cycle_units.get(i, 0)
        parts = {k: n * v for k, v in sim.by_source.get(i, {}).items()}
        out.append(
            {**tag, "cycle": i, "decided": c.decided, "end": c.end, "units": n,
             "requirement": n * c.requirement, "stress": n * c.stress, "pnl": pnl,
             "retained_from": c.continues, "legs": c.legs,
             "sources_gap": round(pnl - sum(parts.values()), 2)}
            | {f"src_{k}": v for k, v in sorted(parts.items())}
        )  # fmt: skip
    return out


def audit(
    names: Sequence[str] | None = None, workers: int = 4
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Every B1r name (group B), a process a name."""
    todo = list(names or sources.config()["groups"]["B"])
    counts: list[dict[str, Any]] = []
    worst: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for c, w in pool.map(audit_name, todo):
            counts += c
            worst += w
    return counts, worst
