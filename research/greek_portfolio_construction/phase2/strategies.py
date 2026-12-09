"""SPEC §3's strategies on the daily loop (`sim.py`), per unit.

- A2 `Wheel`: the 30-day wheel (W-P*, W-C*, W-X* at monthly expiries).
- A3 `PutWrite`: cash-secured monthly puts; assigned shares sold the next session.
- B1 `Calendar`, B1r `Recycled`, B2 `Diagonal`: ~30/90 call spreads (§3.3).
- C1 `PutSpread`, C2 `Condor`: delta-placed credit spreads with a 1.5% width (§3.4).
- D1 `Hedge`: SPY's quarterly ~90-day bear put spread, one spread a unit (§3.5).

Every threshold is the SPEC's, fixed before any result (GP-10, GP-20, GP-23).
"""

import math
from collections.abc import Callable, Sequence
from datetime import date

from research.greek_portfolio_construction.phase2 import plan, sources
from research.greek_portfolio_construction.phase2.engine import (
    COMMISSION,
    MULT,
    C,
    Cycle,
    Leg,
    Level,
    Q,
    by_delta,
    early_call,
    early_put,
    fill,
    label,
    past_edge,
    payoff_range,
    rounded_width,
    strike_step,
    target_strike,
)
from research.greek_portfolio_construction.phase2.sim import CASH_SETTLED, Sim, Want

PUT_DELTA = 0.30  # A2, A3 (GP-10)
CALL_DELTA = 0.30
SPREAD_DELTA = 0.20  # C1, C2
LONG_DIAGONAL = 0.70  # B2
HEDGE_LONG, HEDGE_SHORT = 0.30, 0.16  # D1
WIDTH_SHARE, WIDTH_MIN_STEPS = 0.015, 2  # §3.4
TAKE_PROFIT = 0.50  # X-C1: close at a cost of 50% of the credit
TIME_EXIT_DAYS = 7  # X-C2
KEEP_BUFFER_DAYS = 21  # B1r (GP-20)
IMPLAUSIBLE = 0.90  # GP-23 §2: a credit ≥ 90% of the width is flagged
CHEAP_DEBIT = 0.10  # GP-23 §2: a debit ≤ 10% of a debit structure's payoff is flagged
SPREAD_GATE = 0.10  # W-T1 (the archived wheel's WD-14)
TOPUP_STEPS_PAST = 3  # GP-26: the top-up asks this many fine steps past a gap's target


def monthly_days(sim: Sim) -> set[date]:
    return set(plan.after_monthlies(sim.book.sessions))


def quarterly_days(sim: Sim) -> set[date]:
    return set(plan.after_monthlies(sim.book.sessions, plan.QUARTER_MONTHS))


def pick_delta(
    sim: Sim,
    day: date,
    expiry: date,
    right: str,
    target: float,
    what: str,
    keep: Callable[[C], bool] = lambda _: True,
    extra: float = 0.0,
) -> C | None:
    """§3.1's "Δ≈target", or None with the gap logged: no selectable contract (`data gap`), or
    one at the edge of what was asked, past which the rule's contract may lie (`beyond the band`;
    GP-23 §6: a contract never asked is not read as unlisted). A gap past the edge is wanted by
    the top-up (GP-26), `extra` dollars further out (a spread's wing beyond its short)."""
    c = by_delta(sim.book, day, expiry, right, target, keep)
    if c is None:
        sim.event(day, "data gap", f"no selectable {what} for {expiry}")
        return None
    if past_edge(sim.book, day, c, target, keep):
        sim.event(day, "beyond the band", f"{what} Δ≈{target:g} may lie past {label(c)}")
        want_past(sim, day, c, target, what, extra)
        return None
    return c


def fine_step(name: str, day: date, expiry: date) -> float:
    """The fine strike step config.yaml gives a contract `expiry` away from `day`."""
    cfg = sources.config()
    return float(cfg["steps"][plan.step_class((expiry - day).days, cfg)][name][0])


def grid(start: float, end: float, step: float) -> tuple[float, ...]:
    """The multiples of `step` strictly past `start` up to `end` (either direction), positive."""
    lo, hi = sorted((start, end))
    first, last = math.floor(lo / step + 1e-9), math.ceil(hi / step - 1e-9)
    ks = (round(k * step, 4) for k in range(first, last + 1))
    return tuple(k for k in ks if k > 0 and k != start and lo - 1e-9 <= k <= hi + 1e-9)


def want_past(sim: Sim, day: date, c: C, target: float, what: str, extra: float = 0.0) -> None:
    """GP-26: the strikes from past `c` to a few fine steps beyond where "Δ≈target" would lie."""
    step = fine_step(sim.book.name, day, c.expiry)
    est = target_strike(sim.book, day, c, target, step)
    out = -1 if est < c.strike else 1
    end = est + out * (TOPUP_STEPS_PAST * step + extra)
    sim.wants.append(Want(day, c.root, c.expiry, c.right, grid(c.strike, end, step), what))


def want_strikes(sim: Sim, day: date, c: C, strikes: Sequence[float], why: str) -> None:
    sim.wants.append(Want(day, c.root, c.expiry, c.right, tuple(strikes), why))


def next_after(days: Sequence[date], day: date) -> date | None:
    later = [d for d in days if d > day]
    return min(later) if later else None


def net_credit(
    legs: Sequence[tuple[C, int]], quotes: Sequence[Q | None], level: Level
) -> float | None:
    total = 0.0
    for (_, qty), q in zip(legs, quotes, strict=True):
        px = fill(q, qty, level) if q is not None else None
        if px is None:
            return None
        total -= qty * px
    return total


def quote_text(legs: Sequence[tuple[C, int]], quotes: Sequence[Q | None]) -> str:
    return "; ".join(
        f"{qty:+d}{c.right}{c.strike:g} {c.expiry} bid {q.bid} ask {q.ask}"
        if q
        else f"{c} no quote"
        for (c, qty), q in zip(legs, quotes, strict=True)
    )


# --- GP-23 §2: strategy-level quote validation -------------------------------------------------


class Validated(Sim):
    """An entry whose fixed payoff bounds its price. `bounds` gives (lowest valid credit,
    highest valid credit, the flag test) per structure."""

    def valid(self, credit: float, meta: dict[str, object]) -> tuple[bool, str | None]:
        return True, None

    def entry_level(
        self,
        day: date,
        legs: list[tuple[C, int]],
        quotes: Sequence[Q | None],
        meta: dict[str, object],
    ) -> Level | None:
        for level in dict.fromkeys((self.level, Level.NATURAL)):
            credit = net_credit(legs, quotes, level)
            if credit is None:
                return None
            ok, flag = self.valid(credit, meta)
            if not ok:
                self.event(
                    day,
                    "quote rejected",
                    f"{level.value}: credit {credit:.4f}; {quote_text(legs, quotes)}",
                )
                continue
            flags = meta.setdefault("flags", [])
            assert isinstance(flags, list)
            if flag:
                flags.append(flag)  # pyright: ignore[reportUnknownMemberType]
                self.event(day, "quote flagged", f"{flag}; {quote_text(legs, quotes)}")
            if level is not self.level:
                flags.append(f"filled at natural: {self.level.value} invalid")  # pyright: ignore[reportUnknownMemberType]
            return level
        self.event(day, "no executable quote", quote_text(legs, quotes))
        return None

    def close_level(self, legs: list[tuple[C, int]], quotes: Sequence[Q | None]) -> Level | None:
        """GP-23 §2 at an exit: selling the position can't bring more than its best payoff or
        cost more than its worst, at the run's level or else natural. None: neither is valid."""
        bounds = payoff_range([(c, -q) for c, q in legs])
        for level in dict.fromkeys((self.level, Level.NATURAL)):
            credit = net_credit(legs, quotes, level)
            if credit is not None and bounds[0] - 1e-9 <= credit <= bounds[1] + 1e-9:
                return level
        return None


# --- A2, A3 ------------------------------------------------------------------------------------


class Wheel(Sim):
    """A2: sell the next monthly put Δ≈0.30; once assigned, sell the next monthly call Δ≈0.30
    at or above the cost basis (W-C3), until called away. Decisions on the monthly schedule and
    the session after an assignment."""

    sid = "A2"
    holds_stock = True

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)  # pyright: ignore[reportArgumentType]
        self.decisions = monthly_days(self)
        self.basis = 0.0
        self.extra: set[date] = set()
        self.call_gaps: list[tuple[date, date, float]] = []  # stage T's needs (hourly window)

    def rules(self, day: date) -> None:
        if self.legs or self.queued() or not (day in self.decisions or day in self.extra):
            return
        if self.shares:
            self._call(day)
        else:
            self._put(day)

    def _until(self, day: date) -> date | None:
        return next_after(sorted(self.decisions), day)

    def expiry_for(self, day: date) -> date:
        return self.book.monthly(day, 1)

    def sell(self, day: date, c: C, phase: str) -> None:
        """Sell `c`; A1 gates it on its spread first (W-T1), A1h searches the hourly bars."""
        self.act(day, "open", [(c, -1)], {"until": self._until(day), "phase": phase})

    def _put(self, day: date) -> None:
        expiry = self.expiry_for(day)
        s = self.book.spot(day)
        c = pick_delta(self, day, expiry, "P", PUT_DELTA, "put", lambda c: c.strike < s)
        if c is not None:
            self.sell(day, c, "put")

    def _call(self, day: date) -> None:
        expiry = self.expiry_for(day)
        s = self.book.spot(day)
        floor = max(self.basis, s)
        c = by_delta(self.book, day, expiry, "C", CALL_DELTA, lambda c: c.strike >= floor)
        if c is not None and past_edge(self.book, day, c, CALL_DELTA, lambda c: c.strike >= floor):
            self.event(day, "beyond the band", f"call Δ≈{CALL_DELTA:g} may lie past {label(c)}")
            want_past(self, day, c, CALL_DELTA, "call")
            return
        if c is not None:
            self.sell(day, c, "call")
            return
        asked = self.book.asked(expiry, "C")
        reached = bool(asked) and max(asked) >= floor
        kind = "no call (W-C3)" if reached else "data gap"
        if not reached:
            self.call_gaps.append((day, expiry, floor))
            step = fine_step(self.book.name, day, expiry)
            lo = math.floor(floor / step) * step
            ks = [round(lo + i * step, 4) for i in range(TOPUP_STEPS_PAST + 2)]
            want_strikes(self, day, C(self.book.x.name, expiry, "C", lo), ks, "cost basis")
        self.event(day, kind, f"basis {self.basis:.2f}; band top {max(asked) if asked else None}")

    def on_fill(
        self,
        day: date,
        kind: str,
        legs: list[tuple[C, int]],
        meta: dict[str, object],
        decided: date,
    ) -> None:
        if kind != "open":
            return
        c = legs[0][0]
        px = self.legs[-1].price
        if meta.get("phase") == "put":
            self.committed = c.strike * MULT
            self.basis = c.strike - px + COMMISSION / MULT
            self.begin(decided, day, c.strike * MULT, meta)
        else:
            self.basis -= px - COMMISSION / MULT

    def on_assigned(self, day: date, leg: Leg) -> None:
        self.extra.add(self.book.next_session(day) or day)
        if not self.shares:
            self.committed = 0.0
            self.end(day)

    def _expire(self, day: date) -> None:
        super()._expire(day)
        if not self.legs and not self.shares and self.cycle is not None and not self.queued():
            self.end(day)

    def after_spinoff_close(self, day: date) -> None:
        x = self.book.x
        nxt = self.book.next_session(day)
        if nxt is not None and nxt in x.spinoff:
            self.basis -= x.spinoff[nxt]
        if not self.shares:
            self.end(day)


class WeeklyWheel(Wheel):
    """A1: the original weekly wheel. W-P1 to W-P4 and W-C1 to W-C3 at the week-open close, the
    week's last session as expiry, held to expiry with no rolls (WD-09). W-T1 on the day's quote:
    the selected contract's spread ≤ 10% of its mid, or the week is skipped. Decisions only at
    week-opens: an assignment waits for the next week's first session."""

    sid = "A1"

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)  # pyright: ignore[reportArgumentType]
        self.decisions = week_opens(self.book.sessions)

    def expiry_for(self, day: date) -> date:
        return week_final(day, self.book.calendar)

    def _until(self, day: date) -> date | None:
        return self.expiry_for(day)

    def sell(self, day: date, c: C, phase: str) -> None:
        q = self.book.q(c, day)
        if not spread_ok(q):
            self.event(day, "skipped (W-T1)", f"{c} spread over {SPREAD_GATE:.0%} of its mid")
            return
        super().sell(day, c, phase)

    def on_assigned(self, day: date, leg: Leg) -> None:
        if not self.shares:
            self.committed = 0.0
            self.end(day)


class WeeklyWheelWindow(WeeklyWheel):
    """A1w: A1 over the hourly window only, the daily side of A1h's comparison (§3.6; GP-26)."""

    sid = "A1w"


def week_opens(sessions: Sequence[date]) -> set[date]:
    """Each ISO week's first session."""
    seen: set[tuple[int, int]] = set()
    out: set[date] = set()
    for d in sessions:
        wk = d.isocalendar()[:2]
        if wk not in seen:
            seen.add(wk)
            out.add(d)
    return out


def week_final(day: date, calendar: Sequence[date]) -> date:
    """The last session of `day`'s ISO week."""
    wk = day.isocalendar()[:2]
    return max(d for d in calendar if d >= day and d.isocalendar()[:2] == wk)


def spread_ok(q: Q | None, gate: float = SPREAD_GATE) -> bool:
    """W-T1 and E-T1: a valid bid and ask and a spread ≤ `gate` of the mid (10%; 3% for A4's
    long)."""
    if q is None or q.mid is None or q.bid is None or q.ask is None or q.mid <= 0:
        return False
    return q.ask - q.bid <= gate * q.mid


# --- A4 ----------------------------------------------------------------------------------------

A4_LONG_DELTA = 0.80  # E-L3
A4_LONG_DAYS = 180  # E-L2: the monthly nearest 180 days; a tie takes the later
A4_LONG_SPREAD = 0.03  # E-T1, the long
A4_TAKE = 0.25  # X-S1: the short's mid at or below 25% of its credit
A4_DEFENSIVE = 0.60  # X-S2
A4_FRIDAY_EM = 0.25  # X-S3
A4_RESET_DELTA = 0.50  # X-L1
A4_ROLL_DAYS = 90  # X-L2


class BaselinePMCC(Sim):
    """A4: the original baseline PMCC at daily resolution (§3.2). The long is the ~180 monthly
    call Δ≈0.80, entered on the first session whose quote passes E-T1 (spread ≤ 3% of the mid);
    the short is the week's OTM call Δ≈0.30, sold at the week-open close when its spread is
    ≤ 10% of the mid (G-1) and E-S5 holds (G-2). Each close: X-S1, X-S2, and X-S3 on the session
    before the short's expiry; X-L1 and X-L2 at week-opens. Order: long exits, short exits,
    short entry. A cycle is a long leg, from its entry to its exit."""

    sid = "A4"
    roll_days = A4_ROLL_DAYS  # X-L2
    long_spread: float | None = A4_LONG_SPREAD  # E-T1's long gate; None: no gate (A5)
    short_spread: float | None = SPREAD_GATE  # G-1; None: no gate (A5)

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)  # pyright: ignore[reportArgumentType]
        self.decisions = self.schedule()
        self.credit = 0.0
        self.em: float | None = None

    def schedule(self) -> set[date]:
        return week_opens(self.book.sessions)

    def short_expiry(self, day: date) -> date:
        return week_final(day, self.book.calendar)

    def long_leg(self) -> Leg | None:
        return next((leg for leg in self.legs if leg.qty > 0), None)

    def short_leg(self) -> Leg | None:
        return next((leg for leg in self.legs if leg.qty < 0), None)

    def rules(self, day: date) -> None:
        """Long exits, short exits, short entry; a long bought in the session (E-L1, or a reset's
        re-entry) gets its short in the same session at a week-open."""
        if self.queued() or self.close_shares_next:
            return
        long = self.long_leg()
        if long is not None and day in self.decisions and self.long_exit(day, long):
            long = self.long_leg()
        elif long is None and not self.legs:
            self.enter_long(day)
            long = self.long_leg()
        elif long is not None:
            self.short_exits(day)
        if long is None or day not in self.decisions or self.short_leg() or self.queued():
            return
        self.enter_short(day, long)

    def long_expiry(self, day: date) -> date | None:
        """E-L2, point in time: among the monthly expiries quoted that day, the nearest 180 days
        (a tie takes the later). A name that lists a month only ~2 months ahead (F) has no
        calendar-nearest expiry to sell; the nearest listed one is what a trader could buy."""
        quoted = {e for (e, right) in self.book.chain.get(day, {}) if right == "C"}
        months = [
            e for e in quoted if e == plan.monthly_expiry(e.year, e.month, self.book.calendar)
        ]
        if not months:
            return None
        return min(months, key=lambda e: (abs((e - day).days - A4_LONG_DAYS), -e.toordinal()))

    def enter_long(self, day: date) -> None:
        expiry = self.long_expiry(day)
        if expiry is None:
            self.event(day, "data gap", "no selectable long for None")
            return
        c = pick_delta(self, day, expiry, "C", A4_LONG_DELTA, "long")
        if c is None:
            return
        if self.long_spread is not None and not spread_ok(self.book.q(c, day), self.long_spread):
            self.event(day, "skipped (E-T1)", f"long {label(c)} spread over 3% of its mid")
            return
        self.act(day, "open", [(c, 1)], {"phase": "long"})

    def long_exit(self, day: date, long: Leg) -> bool:
        q = self.book.q(long.c, day)
        why = None
        if q is not None and q.delta is not None and q.delta < A4_RESET_DELTA:
            why = "X-L1"
        elif (long.c.expiry - day).days < self.roll_days:
            why = "X-L2"
        if why is None:
            return False
        self.event(day, why, label(long.c))
        self.close_all(day, {"why": why})
        if not self.legs and not self.queued():
            self.enter_long(day)  # same-close: re-enter in the session
        return True

    def short_exits(self, day: date) -> None:
        short = self.short_leg()
        q = self.book.q(short.c, day) if short else None
        if short is None or q is None or q.mid is None:
            return
        why = None
        if q.mid <= A4_TAKE * self.credit:
            why = "X-S1"
        elif q.delta is not None and q.delta > A4_DEFENSIVE:
            why = "X-S2"
        elif self._friday_check(day, short):
            why = "X-S3"
        if why is not None:
            self.event(day, why, label(short.c))
            self.act(day, "close", [(short.c, 1)], {"why": why})

    def _friday_check(self, day: date, short: Leg) -> bool:
        """X-S3, at the close of the session before the short's expiry."""
        if self.book.next_session(day) != short.c.expiry or self.em is None:
            return False
        return self.book.spot(day) >= short.c.strike - A4_FRIDAY_EM * self.em

    def enter_short(self, day: date, long: Leg) -> None:
        expiry = self.short_expiry(day)
        s = self.book.spot(day)
        c = pick_delta(self, day, expiry, "C", CALL_DELTA, "short", lambda c: c.strike > s)
        if c is None:
            return
        q = self.book.q(c, day)
        if self.short_spread is not None and not spread_ok(q, self.short_spread):
            self.event(day, "skipped (G-1)", f"short {label(c)} spread over 10% of its mid")
            return
        assert q is not None
        assert q.mid is not None
        if not c.strike - long.c.strike > long.price - q.mid:
            self.event(day, "skipped (G-2)", f"E-S5 fails for {label(c)}")
            return
        self.em = self.straddle(day, expiry, s)
        self.act(day, "open", [(c, -1)], {"phase": "short", "until": expiry})

    def straddle(self, day: date, expiry: date, s: float) -> float | None:
        """X-S3's EM: the week's ATM straddle mid at the short's entry."""
        calls = {c.strike: c for c in self.book.listed(day, expiry, "C")}
        puts = {c.strike: c for c in self.book.listed(day, expiry, "P")}
        both = sorted(set(calls) & set(puts), key=lambda k: (abs(k - s), k))
        if not both:
            return None
        qc, qp = self.book.q(calls[both[0]], day), self.book.q(puts[both[0]], day)
        if qc is None or qp is None or qc.mid is None or qp.mid is None:
            return None
        return qc.mid + qp.mid

    def on_fill(
        self,
        day: date,
        kind: str,
        legs: list[tuple[C, int]],
        meta: dict[str, object],
        decided: date,
    ) -> None:
        if kind == "open" and meta.get("phase") == "long":
            long = self.legs[-1]
            self.committed = long.price * MULT + COMMISSION
            self.begin(decided, day, self.committed, meta)
        elif kind == "open":
            self.credit = self.legs[-1].price
        if kind == "close" and self.long_leg() is None:
            self.committed = 0.0
            self.end(day)


class BaselinePMCCWindow(BaselinePMCC):
    """A4w: A4 over the hourly window only, the daily side of A4h's comparison (§3.6; GP-26)."""

    sid = "A4w"


A5_LEAP_DAYS, A5_LEAP_MIN_DAYS = 400, 300  # SPEC §3.1's LEAP
A5_ROLL_DAYS = 180  # A5's X-L2


class MonthlyPMCC(BaselinePMCC):
    """A5: the 30-day PMCC (§3.2). The long is the LEAP call Δ≈0.80 (the January monthly nearest
    400 days and at least 300 away, among those quoted that day); the short is the next monthly
    OTM call Δ≈0.30, sold on the monthly schedule, with E-S5. Exits: X-S1, X-S2, X-S3 at the
    session before the short's expiry, X-S4 and X-S5 (expiry and the missed assignment, as A4's),
    X-L1 at a monthly decision, and X-L2 as a roll under 180 days left. No spread gates (A5 is
    not given E-T1 or G-1, as A2 isn't given W-T1)."""

    sid = "A5"
    roll_days = A5_ROLL_DAYS
    long_spread = None
    short_spread = None

    def schedule(self) -> set[date]:
        return monthly_days(self)

    def short_expiry(self, day: date) -> date:
        return self.book.monthly(day, 1)

    def long_expiry(self, day: date) -> date | None:
        """The LEAP, point in time: among the January monthlies quoted that day at least 300 days
        away, the nearest 400 days (a tie takes the later)."""
        quoted = {e for (e, right) in self.book.chain.get(day, {}) if right == "C"}
        leaps = [
            e for e in quoted
            if e.month == 1
            and e == plan.monthly_expiry(e.year, 1, self.book.calendar)
            and (e - day).days >= A5_LEAP_MIN_DAYS
        ]  # fmt: skip
        if not leaps:
            return None
        return min(leaps, key=lambda e: (abs((e - day).days - A5_LEAP_DAYS), -e.toordinal()))


class LongCall(MonthlyPMCC):
    """A6: A5's long leg alone. Buy the LEAP Δ≈0.80; reset at Δ < 0.50 and roll under 180 days
    left, at a monthly decision."""

    sid = "A6"

    def enter_short(self, day: date, long: Leg) -> None:
        return


class PutWrite(Sim):
    """A3: sell the next monthly put Δ≈0.30, cash-secured, held to expiry; assigned shares are
    sold at the next session's close, which is a decision."""

    sid = "A3"

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)  # pyright: ignore[reportArgumentType]
        self.decisions = monthly_days(self)
        self.extra: set[date] = set()

    def rules(self, day: date) -> None:
        if self.legs or self.queued() or not (day in self.decisions or day in self.extra):
            return
        if self.shares or self.close_shares_next:
            return
        expiry = self.book.monthly(day, 1)
        s = self.book.spot(day)
        c = pick_delta(self, day, expiry, "P", PUT_DELTA, "put", lambda c: c.strike < s)
        if c is None:
            return
        self.act(day, "open", [(c, -1)], {"until": next_after(sorted(self.decisions), day)})

    def _corporate(self, day: date) -> None:
        had = self.shares
        super()._corporate(day)
        if had and not self.shares:
            self.end(day)

    def on_fill(
        self,
        day: date,
        kind: str,
        legs: list[tuple[C, int]],
        meta: dict[str, object],
        decided: date,
    ) -> None:
        if kind == "open":
            self.committed = legs[0][0].strike * MULT
            self.begin(decided, day, legs[0][0].strike * MULT, meta)

    def on_assigned(self, day: date, leg: Leg) -> None:
        self.extra.add(self.book.next_session(day) or day)


# --- B1, B1r, B2 -------------------------------------------------------------------------------


class Calendar(Validated):
    """B1: sell the next monthly call, buy the third monthly call, at the strike nearest the
    close that both list. X-B1: close both the session before the front expiry; X-B2: close both
    if the short call meets §5.4's test."""

    sid = "B1"

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)  # pyright: ignore[reportArgumentType]
        self.decisions = monthly_days(self)

    def valid(self, credit: float, meta: dict[str, object]) -> tuple[bool, str | None]:
        return credit < 0, None  # a longer-dated call at the same or a lower strike costs more

    def rules(self, day: date) -> None:
        if self.queued():
            return
        if self.legs:
            self.manage(day)
        elif day in self.decisions:
            self.enter(day)

    def front(self) -> Leg | None:
        shorts = [leg for leg in self.legs if leg.qty < 0]
        return shorts[0] if shorts else None

    def exit_due(self, day: date) -> str | None:
        f = self.front()
        if f is None:
            return "no front"
        nxt = self.book.next_session(day)
        if nxt is not None and nxt >= f.c.expiry:
            return "X-B1"
        q = self.book.q(f.c, day)
        s = self.book.spot(day)
        div = self.book.x.dividends.get(nxt, 0.0) if nxt else 0.0
        if q is not None and early_call(q, f.c, s, div):
            return "X-B2"
        return None

    def manage(self, day: date) -> None:
        why = self.exit_due(day)
        if why is not None:
            self.close_all(day, {"why": why})

    def pick(self, day: date) -> list[tuple[C, int]] | None:
        front, back = self.book.monthly(day, 1), self.book.monthly(day, 3)
        s = self.book.spot(day)
        backs = {c.strike: c for c in self.book.listed(day, back, "C")}
        fronts = [c for c in self.book.listed(day, front, "C") if c.strike in backs]
        if not fronts:
            self.event(day, "data gap", "no strike both expiries list")
            return None
        f = min(fronts, key=lambda c: (abs(c.strike - s), c.strike))
        return [(f, -1), (backs[f.strike], 1)]

    def enter(self, day: date) -> None:
        legs = self.pick(day)
        if legs is None:
            return
        self.act(day, "open", legs, {"until": next_after(sorted(self.decisions), day)})

    def on_fill(
        self,
        day: date,
        kind: str,
        legs: list[tuple[C, int]],
        meta: dict[str, object],
        decided: date,
    ) -> None:
        if kind == "open" and self.cycle is None:
            debit = sum(leg.qty * MULT * leg.price for leg in self.legs) + COMMISSION * len(
                self.legs
            )
            self.committed = debit
            self.begin(decided, day, debit, meta)
        if kind == "close" and not self.legs:
            self.end(day)


class Diagonal(Calendar):
    """B2: buy the third monthly call Δ≈0.70, sell the next monthly call Δ≈0.30 above it."""

    sid = "B2"

    def pick(self, day: date) -> list[tuple[C, int]] | None:
        long = pick_delta(self, day, self.book.monthly(day, 3), "C", LONG_DIAGONAL, "long")
        if long is None:
            return None
        front = self.book.monthly(day, 1)
        above = long.strike
        short = pick_delta(self, day, front, "C", CALL_DELTA, "short", lambda c: c.strike > above)
        return None if short is None else [(short, -1), (long, 1)]


class Recycled(Calendar):
    """B1r (GP-20): at X-B1 close the front only, and keep the back call when it expires at least
    21 days after the next front expiry; at the next monthly decision sell the next monthly call
    at the back's strike. No quote, or §5.4's test, closes the back and opens a new B1.

    **Keeping is a sized commitment (GP-26).** Closing the front costs cash, and the back is then
    held alone until it is recycled: capital the calendar's sizing never authorised. So when the
    front-only close fills, the calendar's cycle ends with the back valued at what selling it
    would bring at the run's level (net of commission), and a new cycle retains it at that same
    value: a wash for each unit kept, a sale for each unit not. The account sizes the new cycle
    from that moment's free cash and the kept back's stress (§6.4), never above the units held
    (`Cycle.continues`), so a unit it can't fund is closed as B1 closes, and no unit is kept on
    borrowed cash (§6.1). The back must be quoted to be kept; unquoted, both legs close.
    A front that ends by assignment, early or at expiry, is X-B2's: both legs close."""

    sid = "B1r"
    kept = False  # the front was closed at X-B1 to keep the back (GP-20)

    def valid(self, credit: float, meta: dict[str, object]) -> tuple[bool, str | None]:
        """The recycle sells one call against the back already held: a credit, not a debit."""
        if meta.get("recycle"):
            return credit > 0, None
        return super().valid(credit, meta)

    def manage(self, day: date) -> None:
        f = self.front()
        if f is None:
            if not self.kept:  # the front was assigned: X-B2 closes what remains
                self.close_all(day, {"why": "X-B2"})
            elif day in self.decisions:
                self.resell(day)
            return
        why = self.exit_due(day)
        if why is None:
            return
        back = next(leg for leg in self.legs if leg.qty > 0)
        next_front = self.book.monthly(f.c.expiry, 1)
        buffer = (back.c.expiry - next_front).days >= KEEP_BUFFER_DAYS
        if why == "X-B1" and buffer and self.retain_price(day, back) is not None:
            self.act(day, "close", [(f.c, 1)], {"why": "front only"})
        else:
            self.close_all(day, {"why": why})

    def retain_price(self, day: date, back: Leg, level: Level | None = None) -> float | None:
        """What selling the back would bring a unit at `level` (the run's, or the level its
        side's exit filled at), net of commission."""
        q = self.book.q(back.c, day)
        px = fill(q, -1, level or self.level) if q is not None else None
        return None if px is None or px <= 0 else px * MULT - COMMISSION

    def on_fill(
        self,
        day: date,
        kind: str,
        legs: list[tuple[C, int]],
        meta: dict[str, object],
        decided: date,
    ) -> None:
        super().on_fill(day, kind, legs, meta, decided)
        if kind == "open" and not meta.get("recycle"):
            self.kept = False  # a new calendar
        if kind == "close" and meta.get("why") == "front only" and self.legs:
            self.retain(day)
        elif kind == "open" and meta.get("recycle"):
            credit = -sum(qty * MULT * leg.price for leg in self.legs for c, qty in legs
                          if leg.c == c)  # fmt: skip
            self.committed = max(self.committed - credit, 0.0)

    def retain(self, day: date) -> None:
        """End the calendar's cycle at the back's exit value and retain the back in a new one,
        sized by the account (GP-26)."""
        back = self.legs[0]
        value = self.retain_price(day, back, self.exit_level)
        if value is None:  # unquoted on the fill day: both legs close, as B1
            self.close_all(day, {"why": "retain unquoted"})
            return
        prior = self.cidx
        self.pay(value)
        self.end(day)
        self.cidx = len(self.ledger.cycles)
        self.pay(-value)
        self.committed = value
        self.begin(day, day, value, {})
        assert self.cycle is not None
        self.cycle.continues = prior
        self.kept = True

    def on_assigned(self, day: date, leg: Leg) -> None:
        self.kept = False

    def resell(self, day: date) -> None:
        back = self.legs[0]
        c = C(back.c.root, self.book.monthly(day, 1), "C", back.c.strike)
        q = self.book.q(c, day)
        s = self.book.spot(day)
        nxt = self.book.next_session(day)
        div = self.book.x.dividends.get(nxt, 0.0) if nxt else 0.0
        if q is None or q.mid is None or early_call(q, c, s, div):
            kind = (
                "data gap" if c.strike not in self.book.asked(c.expiry, "C") else "recycle failed"
            )
            if kind == "data gap":
                want_strikes(self, day, c, [c.strike], "recycled front")
            self.event(day, kind, f"front {c} unquoted or §5.4; back closed, new B1")
            self.kept = False
            self.close_all(day, {"why": "recycle failed"})
            self.pending_new = True
            return
        self.act(
            day,
            "open",
            [(c, -1)],
            {"until": next_after(sorted(self.decisions), day), "recycle": True},
        )

    pending_new = False

    def rules(self, day: date) -> None:
        super().rules(day)
        if self.pending_new and not self.legs and not self.queued():
            self.pending_new = False
            self.enter(day)


# --- C1, C2 ------------------------------------------------------------------------------------


class PutSpread(Validated):
    """C1: sell the next monthly put Δ≈0.20 and buy the put one width lower; X-C1 take profit at
    50%, X-C2 time exit at 7 days, X-C3 early-assignment exit (before the assignment §5.4
    models, and after one: what remains is closed at the next close); no stop."""

    sid = "C1"
    sides = ("P",)

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)  # pyright: ignore[reportArgumentType]
        self.decisions = monthly_days(self)
        self.credit = 0.0
        self.widths: dict[str, float] = {}
        self.assigned = False

    def on_assigned(self, day: date, leg: Leg) -> None:
        self.assigned = True

    def valid(self, credit: float, meta: dict[str, object]) -> tuple[bool, str | None]:
        width = float(meta["width"])  # pyright: ignore[reportArgumentType]
        if credit <= 0 or credit > width:
            return False, None
        return True, (
            "implausible credit ≥ 90% of width" if credit >= IMPLAUSIBLE * width else None
        )

    def rules(self, day: date) -> None:
        if self.queued():
            return
        if self.legs:
            self.manage(day)
        elif day in self.decisions:
            self.enter(day)

    def side(self, day: date, expiry: date, right: str) -> tuple[C, C, float] | None:
        """§3.4: the short Δ≈0.20 and the wing one width past it, or None with the gap logged.
        The wing is the rule's strike (GP-23 §6): past what was asked (`beyond the band`) or
        asked but unquoted that day (`data gap`), the side is a gap, never a narrower spread. A
        strike the listed grid skips takes the listed strike nearest it."""
        s = self.book.spot(day)
        lower = right == "P"
        short = pick_delta(
            self,
            day,
            expiry,
            right,
            SPREAD_DELTA,
            f"{right} short",
            lambda c: (c.strike < s) if lower else (c.strike > s),
            WIDTH_SHARE * s,
        )
        if short is None:
            return None
        listed = self.book.listed(day, expiry, right)
        width = rounded_width(
            s, strike_step([c.strike for c in listed], short.strike), WIDTH_SHARE, WIDTH_MIN_STEPS
        )
        target = round(short.strike - width if lower else short.strike + width, 4)
        if not self.book.covered(day, expiry, right, target, lower):
            self.event(day, "beyond the band", f"{right} wing {target:g} past what was asked")
            step = fine_step(self.book.name, day, expiry)
            out = -1 if lower else 1
            ks = grid(short.strike, target + out * TOPUP_STEPS_PAST * step, step)
            want_strikes(self, day, short, ks, f"{right} wing")
            return None
        rule = C(short.root, expiry, right, target)
        if rule in self.book.quotes and rule not in listed:
            self.event(day, "data gap", f"no selectable {right} wing {target:g} for {expiry}")
            return None
        outward = [c for c in listed if (c.strike < short.strike) == lower and c != short]
        if not outward:
            self.event(day, "data gap", f"no {right} wing for {expiry}")
            return None
        wing = min(outward, key=lambda c: (abs(c.strike - target), abs(c.strike - short.strike)))
        return short, wing, abs(wing.strike - short.strike)

    def enter(self, day: date) -> None:
        expiry = self.book.monthly(day, 1)
        legs: list[tuple[C, int]] = []
        widths: dict[str, float] = {}
        for right in self.sides:
            got = self.side(day, expiry, right)
            if got is None:
                return
            legs += [(got[0], -1), (got[1], 1)]
            widths[right] = got[2]
        meta: dict[str, object] = {
            "until": next_after(sorted(self.decisions), day),
            "width": max(widths.values()),
            "widths": widths,
        }
        self.act(day, "open", legs, meta)

    def on_fill(
        self,
        day: date,
        kind: str,
        legs: list[tuple[C, int]],
        meta: dict[str, object],
        decided: date,
    ) -> None:
        if kind == "open":
            self.assigned = False
            self.credit = -sum(leg.qty * MULT * leg.price for leg in self.legs)
            width = float(meta["width"])  # pyright: ignore[reportArgumentType]
            self.committed = width * MULT - self.credit + COMMISSION * len(self.legs)
            self.begin(decided, day, self.committed, meta)
        elif not self.legs:
            self.end(day)

    def exit_due(self, day: date) -> str | None:
        if self.assigned:
            return "X-C3"
        expiry = self.legs[0].c.expiry
        if (expiry - day).days <= TIME_EXIT_DAYS:
            return "X-C2"
        quotes = [self.book.q(leg.c, day) for leg in self.legs]
        closing = [(leg.c, -leg.qty) for leg in self.legs]
        level = self.close_level(closing, quotes)
        cost = net_credit(closing, quotes, level) if level is not None else None
        if cost is not None and -cost * MULT <= TAKE_PROFIT * self.credit:
            return "X-C1"
        s, r = self.book.spot(day), self.book.rate(day)
        nxt = self.book.next_session(day)
        div = self.book.x.dividends.get(nxt, 0.0) if nxt else 0.0
        for leg, q in zip(self.legs, quotes, strict=True):
            if leg.qty > 0 or q is None or leg.c.root in CASH_SETTLED:
                continue
            hit = (
                early_put(q, leg.c, s, r, day)
                if leg.c.right == "P"
                else early_call(q, leg.c, s, div)
            )
            if hit:
                return "X-C3"
        return None

    def manage(self, day: date) -> None:
        why = self.exit_due(day)
        if why is not None and self.close_all(day, {"why": why}):
            self.event(day, why, f"credit {self.credit:.2f}")


class Condor(PutSpread):
    """C2: C1 plus a call side Δ≈0.20 and one width higher, managed as one position."""

    sid = "C2"
    sides = ("P", "C")


# --- D1 ----------------------------------------------------------------------------------------


class Hedge(Validated):
    """D1's unit: buy SPY's third monthly put Δ≈0.30, sell the Δ≈0.16 put; close the session
    before expiry; renewed at each quarterly decision. If its short put is assigned early
    (§5.4), the long is sold at the next close with the shares."""

    sid = "D1"

    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)  # pyright: ignore[reportArgumentType]
        self.decisions = quarterly_days(self)
        self.assigned = False

    def on_assigned(self, day: date, leg: Leg) -> None:
        self.assigned = True

    def valid(self, credit: float, meta: dict[str, object]) -> tuple[bool, str | None]:
        width = float(meta["width"])  # pyright: ignore[reportArgumentType]
        debit = -credit
        if debit <= 0 or debit >= width:
            return False, None
        return True, ("cheap debit ≤ 10% of width" if debit <= CHEAP_DEBIT * width else None)

    def rules(self, day: date) -> None:
        if self.queued():
            return
        if self.legs:
            nxt = self.book.next_session(day)
            if self.assigned:
                self.close_all(day, {"why": "assigned"})
            elif nxt is not None and nxt >= self.legs[0].c.expiry:
                self.close_all(day, {"why": "before expiry"})
            return
        if day in self.decisions:
            self.enter(day)

    def enter(self, day: date) -> None:
        expiry = self.book.monthly(day, 3)
        long = pick_delta(self, day, expiry, "P", HEDGE_LONG, "long put")
        if long is None:
            return
        below = long.strike
        short = pick_delta(
            self, day, expiry, "P", HEDGE_SHORT, "short put", lambda c: c.strike < below
        )
        if short is None:
            return
        meta: dict[str, object] = {
            "until": next_after(sorted(self.decisions), day),
            "width": long.strike - short.strike,
        }
        self.act(day, "open", [(long, 1), (short, -1)], meta)

    def on_fill(
        self,
        day: date,
        kind: str,
        legs: list[tuple[C, int]],
        meta: dict[str, object],
        decided: date,
    ) -> None:
        if kind == "open":
            self.assigned = False
            debit = sum(leg.qty * MULT * leg.price for leg in self.legs) + COMMISSION * 2
            self.committed = debit
            self.begin(decided, day, debit, meta)
        elif not self.legs:
            self.end(day)


# --- A0 ----------------------------------------------------------------------------------------

A0_STRESS_MOVE = 0.30  # Phase 1's worst parallel shock, applied to a share


class BuyHold(Sim):
    """A0: buy at the window's first close and hold; dividends and spin-off cash paid into cash.
    The unit is one share (`account.py` makes "one unit" 100 shares)."""

    sid = "A0"
    holds_stock = True

    def rules(self, day: date) -> None:
        if self.cycle is not None or self.ledger.cycles:
            return
        s = self.book.spot(day)
        self.cidx = 0
        self._stock(day, 1, s, "buy and hold")
        self.committed = s
        self.cycle = Cycle(
            self.sid, day, day, s, A0_STRESS_MOVE * s, s, 0.0, 0.0, 0.0, 1.0, "+1 share"
        )
        self.ledger.cycles.append(self.cycle)


STRATEGIES: dict[str, type[Sim]] = {
    "A0": BuyHold,
    "A1": WeeklyWheel,
    "A1w": WeeklyWheelWindow,
    "A2": Wheel,
    "A4": BaselinePMCC,
    "A4w": BaselinePMCCWindow,
    "A5": MonthlyPMCC,
    "A6": LongCall,
    "A3": PutWrite,
    "B1": Calendar,
    "B1r": Recycled,
    "B2": Diagonal,
    "C1": PutSpread,
    "C2": Condor,
    "D1": Hedge,
}
