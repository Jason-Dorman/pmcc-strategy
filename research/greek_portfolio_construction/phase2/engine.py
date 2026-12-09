"""The daily engine's parts every strategy shares (SPEC §3.1, §5): quotes, selection, fills,
marks, and the per-unit ledger.

A strategy is simulated once per execution level and fill timing, **per unit** (one contract a
leg, 100 shares a lot): its rules never depend on how many units an account holds. The account
layer (`account.py`) sizes each cycle and scales the unit's cash flows and marks. So every day
records, per unit:

- `value`: the open position's mark (options at the mid, stale ones at their last mid; shares at
  the close);
- `flow`: the cash it paid or received that day (fills, commissions, settlement, dividends);
- `committed`: the capital it ties up (collateral, or the debit's remaining basis);
- the P&L's split: execution (fill against the mid), commissions, carry (dividends, spin-off
  cash), and the held legs' delta, gamma, theta and vega terms from the previous close's
  Greeks, with the residual (SPEC §7.1).
"""

import copy
import math
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum
from itertools import pairwise
from typing import NamedTuple, final

import numpy as np
import polars as pl

from research.greek_portfolio_construction.phase2 import plan, sources, vbsm
from research.greek_portfolio_construction.phase2.inputs import Inputs

MULT = 100
COMMISSION = 0.65  # a contract, each fill (GP-03); none at expiry, exercise or assignment
CALENDAR_END = date(2027, 12, 31)


class Level(StrEnum):
    """§5.1's execution levels: the share of the half-spread paid against the mid."""

    MID = "mid"
    P25 = "p25"
    P50 = "p50"
    NATURAL = "natural"

    @property
    def capture(self) -> float:
        return {"mid": 0.0, "p25": 0.25, "p50": 0.5, "natural": 1.0}[self.value]


class Timing(StrEnum):
    SAME = "same-close"
    NEXT = "next-session"


class C(NamedTuple):
    """A contract, keyed by root: T1 is not T."""

    root: str
    expiry: date
    right: str
    strike: float


class Q(NamedTuple):
    bid: float | None
    ask: float | None
    mid: float | None
    iv: float | None
    delta: float | None
    gamma: float | None
    theta: float | None
    vega: float | None


def fill(q: Q, qty: int, level: Level) -> float | None:
    """The price a buy (`qty` > 0) or sell pays at `level`; None without a two-sided quote."""
    if q.mid is None or q.bid is None or q.ask is None:
        return None
    half = (q.ask - q.bid) / 2
    return q.mid + level.capture * half if qty > 0 else q.mid - level.capture * half


@final
class Book:
    """One name's quotes over the window: by contract and day, and each day's selectable chain
    (two-sided, with a solved IV)."""

    def __init__(self, name: str, frame: pl.DataFrame, x: Inputs, window: tuple[date, date]):
        self.name = name
        self.x = x
        self.sessions = tuple(d for d in x.days if window[0] <= d <= window[1])
        self.quotes: dict[C, dict[date, Q]] = {}
        self.chain: dict[date, dict[tuple[date, str], list[C]]] = {}
        cols = ("root", "expiry", "right", "strike", "day", "bid", "ask", "mid", "iv", "delta")
        cols += ("gamma", "theta", "vega")
        for row in frame.select(cols).iter_rows():
            c = C(row[0], row[1], row[2], float(row[3]))
            q = Q(*row[5:])
            self.quotes.setdefault(c, {})[row[4]] = q
            if q.mid is not None and q.iv is not None and q.delta is not None:
                self.chain.setdefault(row[4], {}).setdefault((c.expiry, c.right), []).append(c)
        self.calendar = sources.sessions(window[0], CALENDAR_END)
        self._firsts: dict[tuple[date, str], list[tuple[float, date]]] | None = None

    def narrowed(self, window: tuple[date, date]) -> "Book":
        """The same quotes over a shorter window (A1 and A1h's hourly window)."""
        out = copy.copy(self)
        out.sessions = tuple(d for d in self.x.days if window[0] <= d <= window[1])
        out.calendar = sources.sessions(window[0], CALENDAR_END)
        return out

    def q(self, c: C, day: date) -> Q | None:
        return self.quotes.get(c, {}).get(day)

    def spot(self, day: date) -> float:
        i = self.x.index(day)
        return self.x.close[i]

    def rate(self, day: date) -> float:
        return self.x.r[self.x.index(day)]

    def listed(self, day: date, expiry: date, right: str) -> list[C]:
        return self.chain.get(day, {}).get((expiry, right), [])

    def asked(self, expiry: date, right: str) -> list[float]:
        """Every strike of this expiry and right the caches hold on any day: what was asked."""
        return sorted({c.strike for c in self.quotes if c.expiry == expiry and c.right == right})

    def covered(self, day: date, expiry: date, right: str, strike: float, lower: bool) -> bool:
        """GP-23 §6: whether the caches hold, by `day`, a contract of this expiry and right at
        `strike` or past it (below it if `lower`). A contract never asked is not an unlisted one:
        past what was asked, the rule's contract is unknown."""
        if self._firsts is None:
            firsts: dict[tuple[date, str], list[tuple[float, date]]] = {}
            for c, days in self.quotes.items():
                firsts.setdefault((c.expiry, c.right), []).append((c.strike, min(days)))
            self._firsts = firsts
        for k, first in self._firsts.get((expiry, right), []):
            past = k <= strike + 1e-9 if lower else k >= strike - 1e-9
            if past and first <= day:
                return True
        return False

    def next_session(self, day: date) -> date | None:
        i = self.sessions.index(day) if day in self.sessions else -1
        return self.sessions[i + 1] if 0 <= i < len(self.sessions) - 1 else None

    def monthly(self, day: date, k: int) -> date:
        return plan.monthlies_after(day, k, self.calendar)[k - 1]


def by_delta(
    book: Book,
    day: date,
    expiry: date,
    right: str,
    target: float,
    keep: Callable[[C], bool] = lambda _: True,
) -> C | None:
    """§3.1's "Δ≈x": the selectable contract whose |Δ| is nearest `target`; a tie goes further
    out of the money."""
    best: tuple[float, float, C] | None = None
    for c in book.listed(day, expiry, right):
        if not keep(c):
            continue
        q = book.q(c, day)
        assert q is not None
        assert q.delta is not None
        out = -c.strike if right == "P" else c.strike
        key = (abs(abs(q.delta) - target), -out, c)
        if best is None or key[:2] < best[:2]:
            best = key
    return None if best is None else best[2]


def past_edge(
    book: Book, day: date, c: C, target: float, keep: Callable[[C], bool] = lambda _: True
) -> bool:
    """GP-23 §6: whether `c`, chosen as "Δ≈target", may not be the rule's contract because the
    one nearer `target` lies past what the caches asked. The test prices the next strike past
    `c` (one listed step on, toward `target`) at `c`'s own IV: never asked, and nearer `target`
    on that estimate, the selection is a data gap, not a substitute."""
    q = book.q(c, day)
    assert q is not None
    assert q.delta is not None
    assert q.iv is not None
    d = abs(q.delta)
    if d == target:
        return False
    lower = (d > target) == (c.right == "P")
    step = strike_step([x.strike for x in book.listed(day, c.expiry, c.right)], c.strike)
    k = c.strike - step if lower else c.strike + step
    nxt = C(c.root, c.expiry, c.right, k)
    if k <= 0 or not keep(nxt) or book.covered(day, c.expiry, c.right, k, lower):
        return False
    x, t = book.x, (c.expiry - day).days / 365
    i = x.index(day)
    est = vbsm.greeks(
        *(np.array([v]) for v in (c.right == "C", x.close[i], k, t, x.r[i], x.q[i], q.iv))
    )[0][0]
    return abs(abs(float(est)) - target) < abs(d - target)


TARGET_SEARCH = 0.6  # how far past the edge (a share of the strike) the target is looked for


def target_strike(book: Book, day: date, c: C, target: float, step: float) -> float:
    """Where "Δ≈target" would lie past `c`, on `step`, priced at `c`'s own IV (as `past_edge`):
    the first strike outward whose |Δ| reaches `target`, or the search's end. An estimate for
    the top-up (GP-26), which asks a few steps beyond it; skew can put the rule's contract
    further out, and a later round asks again."""
    q = book.q(c, day)
    assert q is not None
    assert q.delta is not None
    assert q.iv is not None
    lower = (abs(q.delta) > target) == (c.right == "P")
    n = max(int(TARGET_SEARCH * c.strike / step), 1)
    ks = np.array([c.strike + (-i if lower else i) * step for i in range(1, n + 1)])
    ks = ks[ks > 0]
    if ks.size == 0:
        return c.strike
    x, t = book.x, (c.expiry - day).days / 365
    i = x.index(day)
    d = vbsm.greeks(
        np.full(ks.size, c.right == "C"), np.full(ks.size, x.close[i]), ks,
        np.full(ks.size, t), np.full(ks.size, x.r[i]), np.full(ks.size, x.q[i]),
        np.full(ks.size, q.iv),
    )[0]  # fmt: skip
    near = (np.abs(d) <= target) if abs(q.delta) > target else (np.abs(d) >= target)
    reached = np.nonzero(near)[0]
    return float(ks[reached[0]] if reached.size else ks[-1])


def nearest_strike(book: Book, day: date, expiry: date, right: str, k: float) -> C | None:
    got = book.listed(day, expiry, right)
    return min(got, key=lambda c: (abs(c.strike - k), c.strike)) if got else None


# --- the ledger --------------------------------------------------------------------------------


@final
@dataclass(slots=True)
class Leg:
    c: C
    qty: int  # contracts: + long, − short
    opened: date
    price: float  # fill per share
    last_mid: float
    last_q: Q | None = None
    stale: bool = False


@final
@dataclass(slots=True)
class Cycle:
    """One sizing decision: from the entry to the position's end. Per-unit figures at entry."""

    strategy: str
    decided: date
    start: date
    requirement: float  # collateral or debit (with commissions) per unit
    stress: float  # the worst modelled stress loss (≥ 0), American model
    max_loss: float | None  # the payoff bound; None where unbounded
    gross_assignment: float  # strike × 100 per short American put
    net_settlement: float  # after protection (GP-23 §1)
    credit: float  # premium received at entry, per unit (debit negative)
    delta: float  # unit delta in shares at entry
    legs: str
    end: date | None = None
    flags: list[str] = field(default_factory=list[str])
    continues: int | None = None  # a retained position: at most the units of this cycle (GP-26)


@final
@dataclass(slots=True)
class Ledger:
    """Per-unit daily series plus cycles and events."""

    days: list[date] = field(default_factory=list[date])
    value: list[float] = field(default_factory=list[float])
    flow: list[dict[int, float]] = field(default_factory=list[dict[int, float]])
    owner: list[int] = field(default_factory=list[int])  # the cycle holding the day's position
    committed: list[float] = field(default_factory=list[float])
    delta: list[float] = field(default_factory=list[float])
    stale: list[int] = field(default_factory=list[int])
    execution: list[float] = field(default_factory=list[float])
    commission: list[float] = field(default_factory=list[float])
    carry: list[float] = field(default_factory=list[float])
    a_delta: list[float] = field(default_factory=list[float])
    a_gamma: list[float] = field(default_factory=list[float])
    a_theta: list[float] = field(default_factory=list[float])
    a_vega: list[float] = field(default_factory=list[float])
    premium: list[float] = field(default_factory=list[float])
    cycles: list[Cycle] = field(default_factory=list[Cycle])
    events: list[dict[str, object]] = field(default_factory=list[dict[str, object]])
    resolutions: list[dict[str, object]] = field(default_factory=list[dict[str, object]])


@final
@dataclass(slots=True)
class Today:
    """What the day's trades and payments added, before the day is recorded."""

    flow: dict[int, float] = field(default_factory=dict[int, float])  # by cycle index
    execution: float = 0.0
    commission: float = 0.0
    carry: float = 0.0
    premium: float = 0.0


def greek_terms(leg: Leg, q_prev: Q | None, s0: float, s1: float, days: int) -> tuple[float, ...]:
    """(delta, gamma, theta, vega) P&L of a held leg from the previous close's Greeks."""
    if q_prev is None or q_prev.delta is None or q_prev.gamma is None:
        return (0.0, 0.0, 0.0, 0.0)
    n = leg.qty * MULT
    ds = s1 - s0
    theta = (q_prev.theta or 0.0) * days
    vega = 0.0
    return (n * q_prev.delta * ds, n * 0.5 * q_prev.gamma * ds * ds, n * theta, n * vega)


def vega_term(leg: Leg, q_prev: Q | None, q_now: Q | None) -> float:
    if q_prev is None or q_now is None or q_prev.vega is None:
        return 0.0
    if q_prev.iv is None or q_now.iv is None:
        return 0.0
    return leg.qty * MULT * q_prev.vega * (q_now.iv - q_prev.iv) * 100


def intrinsic(c: C, s: float) -> float:
    return max(s - c.strike, 0.0) if c.right == "C" else max(c.strike - s, 0.0)


def payoff_range(held: Sequence[tuple[C, int]]) -> tuple[float, float]:
    """(lowest, highest) value a share the position can be worth: its payoff with every option
    at intrinsic, at the first expiry. Unbounded below with net short calls, and above with net
    long calls or several expiries. A long dated at or after every short dominates it (American
    options), so the floor holds for calendars and diagonals; it doesn't if a long expires
    first, and the range is then unbounded."""
    expiries = {c.expiry for c, _ in held}
    longs = [c.expiry for c, q in held if q > 0]
    shorts = [c.expiry for c, q in held if q < 0]
    if longs and shorts and min(longs) < max(shorts):
        return -math.inf, math.inf
    strikes = sorted({c.strike for c, _ in held})
    values = [
        sum(q * (max(s - c.strike, 0.0) if c.right == "C" else max(c.strike - s, 0.0))
            for c, q in held)
        for s in (0.0, *strikes, 10 * strikes[-1])
    ]  # fmt: skip
    calls = sum(q for c, q in held if c.right == "C")
    low = min(values) if calls >= 0 else -math.inf
    high = max(values) if calls <= 0 and len(expiries) == 1 else math.inf
    return low, high


def label(c: C) -> str:
    """`TLT 2026-04-17 87P`: a contract as the results print it."""
    return f"{c.root} {c.expiry} {c.strike:g}{c.right}"


def describe(legs: Iterable[Leg]) -> str:
    return " ".join(f"{leg.qty:+d}{leg.c.right}{leg.c.strike:g}@{leg.c.expiry}" for leg in legs)


def first_short_expiry(legs: Sequence[Leg]) -> date | None:
    shorts = [leg.c.expiry for leg in legs if leg.qty < 0]
    return min(shorts) if shorts else None


def rounded_width(close: float, step: float, share: float, min_steps: int) -> float:
    """SPEC §3.4: `share` of the close, to the nearest step, at least `min_steps` steps."""
    steps = max(round(close * share / step), min_steps)
    return round(steps * step, 4)


def strike_step(strikes: Sequence[float], near: float) -> float:
    """The smallest gap between listed strikes within 10% of `near`."""
    ks = sorted({k for k in strikes if abs(k - near) <= 0.1 * near})
    gaps = [round(b - a, 4) for a, b in pairwise(ks) if b > a]
    return min(gaps) if gaps else 1.0


def early_put(q: Q, c: C, s: float, r: float, day: date) -> bool:
    """§5.4: a short American put is assigned at a close when ITM and its time value is below
    the interest on the strike."""
    if q.mid is None or s >= c.strike:
        return False
    tau = max((c.expiry - day).days, 0) / 365
    return q.mid - (c.strike - s) < c.strike * (1 - math.exp(-r * tau))


def early_call(q: Q, c: C, s: float, dividend: float) -> bool:
    """§5.4: a short call is assigned at the close before an ex-date when ITM and its time value
    is below the dividend."""
    if q.mid is None or s <= c.strike or dividend <= 0:
        return False
    return q.mid - (s - c.strike) < dividend
