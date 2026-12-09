"""The daily loop every option strategy runs on (SPEC §3.1, §5), per unit.

Each session, in order:

1. corporate actions: dividends and spin-off cash on shares held at the previous close (§5.4);
2. next-session orders frozen at the previous decision are filled at today's quote (§5.1);
3. the strategy's rules at the close: exits, then entries (same-close fills now, next-session
   ones frozen for tomorrow);
4. early assignment of short American legs that remain (§5.4);
5. expiry: options expiring today settle against the close (physical, or cash for XSP);
6. before a spin-off's ex-date, every option leg is closed at the close (§5.4);
7. the day is recorded.

The window's last session liquidates everything at the run's level (§5.4).
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import final

from research.greek_portfolio_construction.phase2 import stress as st
from research.greek_portfolio_construction.phase2.engine import (
    COMMISSION,
    MULT,
    Book,
    C,
    Cycle,
    Ledger,
    Leg,
    Level,
    Q,
    Timing,
    Today,
    describe,
    early_call,
    early_put,
    fill,
    greek_terms,
    intrinsic,
    label,
    payoff_range,
    vega_term,
)

MARGIN_RATE = 0.115  # a temporary debit's interest a year (GP-03)
CASH_SETTLED = frozenset({"XSP"})


@final
@dataclass(frozen=True, slots=True)
class Want:
    """A contract a rule needed and the caches don't hold (GP-26): the top-up's input. `strikes`
    are the candidates on the fine step, from the band's edge to past the rule's target."""

    day: date
    root: str
    expiry: date
    right: str
    strikes: tuple[float, ...]
    why: str


@final
@dataclass(slots=True)
class Order:
    """A frozen trade for the next session: the contracts and quantities never change."""

    kind: str  # "open" or "close"
    legs: list[tuple[C, int]]
    decided: date
    until: date | None  # an entry not filled by then is dropped; exits are retried until filled
    meta: dict[str, object] = field(default_factory=dict[str, object])


class Sim:
    """A strategy over one name, at one level and timing, per unit."""

    sid = "?"
    holds_stock = False  # a wheel keeps assigned shares; other structures close them next day

    def __init__(self, book: Book, level: Level, timing: Timing) -> None:
        self.book = book
        self.level = level
        self.timing = timing
        self.legs: list[Leg] = []
        self.shares = 0
        self.committed = 0.0
        self.cycle: Cycle | None = None
        self.pending: list[Order] = []
        self.ledger = Ledger()
        self.today = Today()
        self.prev_day: date | None = None
        self.close_shares_next = False
        self.cidx = -1  # the cycle the day's flows belong to
        self.stress_cache: dict[tuple[date, str], tuple[float, float | None]] = {}
        self.wants: list[Want] = []  # what the top-up should ask (GP-26)
        self.exit_level: Level | None = None  # the level the last exit's side filled at

    # --- the loop --------------------------------------------------------------------------------

    def run(self) -> Ledger:
        days = self.book.sessions
        for i, day in enumerate(days):
            self.today = Today()
            terms = self._attribution(day)
            self._corporate(day)
            self._fill_pending(day)
            self.rules(day)
            self._early_assignment(day)
            self._expire(day)
            if i + 1 < len(days):
                self._before_spinoff(day, days[i + 1])
            if i == len(days) - 1:
                self._liquidate(day)
            self._record(day, terms)
            self.prev_day = day
        return self.ledger

    def rules(self, day: date) -> None:
        raise NotImplementedError

    # --- trading ---------------------------------------------------------------------------------

    def act(self, day: date, kind: str, legs: list[tuple[C, int]], meta: dict[str, object]) -> bool:
        """Trade now (same-close) or freeze for the next session. True if traded or queued. A
        same-close exit that leaves a leg unfilled queues it, retried from the next session
        (§5.3)."""
        if self.timing is Timing.SAME:
            if self.execute(day, kind, legs, meta, day):
                return True
            held = {(leg.c, -leg.qty) for leg in self.legs}
            rest = [x for x in legs if x in held]
            if kind == "close" and rest:
                self.pending.append(Order(kind, rest, day, None, meta))
            return False
        until = meta.get("until") if kind == "open" else None
        self.pending.append(
            Order(kind, legs, day, until if isinstance(until, date) else None, meta)
        )
        return True

    def execute(
        self,
        day: date,
        kind: str,
        legs: list[tuple[C, int]],
        meta: dict[str, object],
        decided: date,
    ) -> bool:
        quotes = [self.book.q(c, day) for c, _ in legs]
        if kind == "close":
            return self._close_quoted(day, legs, quotes, meta, decided)
        if any(q is None or q.mid is None for q in quotes):
            return False
        level = self.entry_level(day, legs, quotes, meta)
        if level is None:
            return False
        if self.cycle is None:
            self.cidx = len(self.ledger.cycles)
        for (c, qty), q in zip(legs, quotes, strict=True):
            assert q is not None
            self._trade(day, c, qty, q, level, kind)
        self.on_fill(day, kind, legs, meta, decided)
        return True

    def _close_quoted(
        self,
        day: date,
        legs: list[tuple[C, int]],
        quotes: Sequence[Q | None],
        meta: dict[str, object],
        decided: date,
    ) -> bool:
        """§1, §5.3: an exit fills side by side. A side (the puts, the calls) whose legs all have a
        two-sided quote closes together, at the run's level or else natural, where its price stays
        inside the side's payoff (GP-23 §2); a side with a leg unquoted, or no valid price, stays
        queued and is retried at each later session. No leg leaves its side alone. A rule that
        closes part of a side (B1r's front) is checked with the side's other legs valued at the
        same level, when they are quoted, so the part can't fill at a price the whole side's
        quotes rule out (GP-26). True if every leg filled."""
        done: list[tuple[C, int]] = []
        for right in dict.fromkeys(c.right for c, _ in legs):
            side = [(x, q) for x, q in zip(legs, quotes, strict=True) if x[0].right == right]
            if any(q is None or q.mid is None for _, q in side):
                continue
            check = [x for x, _ in side], [q for _, q in side]
            rest = [(g.c, -g.qty) for g in self.legs if g.c.right == right and (g.c, -g.qty)
                    not in check[0]]  # fmt: skip
            rest_q = [self.book.q(c, day) for c, _ in rest]
            if rest and all(q is not None and q.mid is not None for q in rest_q):
                check = check[0] + rest, check[1] + rest_q
            level = self.close_level(*check)
            self.exit_level = level
            if level is None:
                text = "; ".join(f"{n:+d} {label(c)}" for (c, n), _ in side)
                self.event(day, "exit not executable", text)
                continue
            if level is not self.level:
                self.event(day, "exit at natural", f"{self.level.value} invalid")
            for (c, qty), q in side:
                assert q is not None
                self._trade(day, c, qty, q, level, "close")
                done.append((c, qty))
        if done:
            self.on_fill(day, "close", done, meta, decided)
        return len(done) == len(legs)

    def close_level(self, legs: list[tuple[C, int]], quotes: Sequence[Q | None]) -> Level | None:
        """GP-23 §2: the level a whole exit fills at; strategies with fixed payoffs override."""
        return self.level

    def entry_level(
        self,
        day: date,
        legs: list[tuple[C, int]],
        quotes: Sequence[Q | None],
        meta: dict[str, object],
    ) -> Level | None:
        """GP-23 §2: the level an entry fills at; strategies with fixed payoffs override."""
        return self.level

    def pay(self, amount: float) -> None:
        """A cash flow of the current cycle (the account sizes each cycle on its own)."""
        self.today.flow[self.cidx] = self.today.flow.get(self.cidx, 0.0) + amount

    def _trade(self, day: date, c: C, qty: int, q: Q, level: Level, kind: str) -> None:
        px = fill(q, qty, level)
        assert px is not None
        assert q.mid is not None
        self.pay(-(qty * MULT * px))
        self.today.execution -= qty * MULT * (px - q.mid)
        self.today.commission -= COMMISSION * abs(qty)
        self.pay(-(COMMISSION * abs(qty)))
        if qty < 0 and kind == "open":
            self.today.premium += -qty * MULT * px
        if kind == "open":
            self.legs.append(Leg(c, qty, day, px, q.mid, q))
            return
        for leg in self.legs:
            if leg.c == c and leg.qty == -qty:
                self.legs.remove(leg)
                return
        raise ValueError(f"no open leg {c} to close with {qty}")

    def close_all(self, day: date, meta: dict[str, object]) -> bool:
        if not self.legs:
            return True
        return self.act(day, "close", [(leg.c, -leg.qty) for leg in self.legs], meta)

    def on_fill(
        self,
        day: date,
        kind: str,
        legs: list[tuple[C, int]],
        meta: dict[str, object],
        decided: date,
    ) -> None:
        """A strategy's bookkeeping after a fill (cycles, state)."""

    def _fill_pending(self, day: date) -> None:
        left: list[Order] = []
        for o in self.pending:
            if o.decided >= day:
                left.append(o)
                continue
            if o.kind == "close":
                held = {(leg.c, -leg.qty) for leg in self.legs}
                o.legs = [x for x in o.legs if x in held]
                if not o.legs:
                    continue
            if self.execute(day, o.kind, o.legs, o.meta, o.decided):
                continue
            if o.kind == "open" and (o.until is None or day >= o.until):
                self.event(
                    day, "entry dropped", "no quote on a frozen leg before the next decision"
                )
                continue
            left.append(o)
        self.pending = left

    def queued(self) -> bool:
        return bool(self.pending)

    # --- cycles and events ----------------------------------------------------------------------

    def begin(self, decided: date, day: date, requirement: float, meta: dict[str, object]) -> None:
        """A new cycle, measured at the decision: its quotes, spot and stress (§6.4)."""
        specs: list[st.LegSpec] = []
        cost = 0.0
        for leg in self.legs:
            q = self.book.q(leg.c, decided) or leg.last_q
            mid = q.mid if q is not None and q.mid is not None else leg.last_mid
            iv = q.iv if q is not None and q.iv is not None else 0.0
            specs.append(st.LegSpec(leg.c, leg.qty, iv))
            cost += leg.qty * MULT * mid + COMMISSION * abs(leg.qty)
        loss, bound = self._stress(decided, specs, cost)
        shorts = [leg for leg in self.legs if leg.qty < 0]
        gross = sum(
            MULT * leg.c.strike
            for leg in shorts
            if leg.c.right == "P" and leg.c.root not in CASH_SETTLED
        )
        self.cycle = Cycle(
            self.sid,
            decided,
            day,
            requirement,
            loss,
            bound,
            gross,
            self.net_settlement(),
            -cost,
            self.unit_delta(decided),
            describe(self.legs),
        )
        flags = meta.get("flags")
        if isinstance(flags, list):
            self.cycle.flags.extend(str(f) for f in flags)  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]
        self.ledger.cycles.append(self.cycle)

    def _stress(self, day: date, legs: list[st.LegSpec], cost: float) -> tuple[float, float | None]:
        key = (day, describe(self.legs))
        got = self.stress_cache.get(key)
        if got is None:
            x = self.book.x
            i = x.index(day)
            got = (
                st.stress_loss(legs, x.close[i], day, x.r[i], x.q[i], cost),
                st.payoff_bound(legs, cost),
            )
            self.stress_cache[key] = got
        return got

    def net_settlement(self) -> float:
        """GP-23 §1: a short put covered by a same-expiry long put at the same or a higher strike
        needs no settlement cash; otherwise each short put's strike less its best protection."""
        total = 0.0
        for s in (leg for leg in self.legs if leg.qty < 0 and leg.c.right == "P"):
            if s.c.root in CASH_SETTLED:
                continue
            longs = [
                g.c.strike
                for g in self.legs
                if g.qty > 0 and g.c.right == "P" and g.c.expiry == s.c.expiry
            ]
            protect = max(longs) if longs else 0.0
            total += MULT * max(s.c.strike - protect, 0.0)
        return total

    def end(self, day: date) -> None:
        if self.cycle is not None and self.cycle.end is None:
            self.cycle.end = day
        self.cycle = None

    def event(self, day: date, kind: str, detail: str) -> None:
        self.ledger.events.append(
            {
                "strategy": self.sid,
                "name": self.book.name,
                "day": day,
                "kind": kind,
                "detail": detail,
            }
        )

    # --- marks and the record --------------------------------------------------------------------

    def unit_delta(self, day: date) -> float:
        total = float(self.shares)
        for leg in self.legs:
            q = self.book.q(leg.c, day) or leg.last_q
            if q is not None and q.delta is not None:
                total += leg.qty * MULT * q.delta
        return total

    def _attribution(self, day: date) -> tuple[float, float, float, float]:
        if self.prev_day is None:
            return (0.0, 0.0, 0.0, 0.0)
        s0, s1 = self.book.spot(self.prev_day), self.book.spot(day)
        days = (day - self.prev_day).days
        d = g = t = v = 0.0
        for leg in self.legs:
            terms = greek_terms(leg, leg.last_q, s0, s1, days)
            d, g, t = d + terms[0], g + terms[1], t + terms[2]
            v += vega_term(leg, leg.last_q, self.book.q(leg.c, day))
        return (d + self.shares * (s1 - s0), g, t, v)

    def _marks(self, day: date) -> int:
        """§5.2: each leg's mark is its mid, or its last valid mid when it has no two-sided quote.
        A side (the puts, the calls) whose new marks would value it outside what it can be worth
        (`payoff_range`) keeps its last marks that day: the quotes are implausible (GP-23 §2).
        Returns the legs marked stale."""
        stale = 0
        for right in dict.fromkeys(leg.c.right for leg in self.legs):
            side = [leg for leg in self.legs if leg.c.right == right]
            quotes = [self.book.q(leg.c, day) for leg in side]
            mids = [q.mid if q is not None and q.mid is not None else None for q in quotes]
            marks = [m if m is not None else g.last_mid for g, m in zip(side, mids, strict=True)]
            value = sum(g.qty * m for g, m in zip(side, marks, strict=True))
            lo, hi = payoff_range([(g.c, g.qty) for g in side])
            if not lo - 1e-9 <= value <= hi + 1e-9:
                self.event(day, "mark rejected", describe(side))
                mids = [None] * len(side)
            for g, q, m in zip(side, quotes, mids, strict=True):
                if m is not None:
                    g.last_mid, g.last_q, g.stale = m, q, False
                else:
                    g.stale, stale = True, stale + 1
        return stale

    def _record(self, day: date, terms: tuple[float, float, float, float]) -> None:
        stale = self._marks(day)
        value = float(self.shares) * self.book.spot(day)
        value += sum(leg.qty * MULT * leg.last_mid for leg in self.legs)
        lg = self.ledger
        lg.days.append(day)
        lg.value.append(value)
        lg.flow.append(self.today.flow)
        lg.owner.append(self.cidx if (self.legs or self.shares) else -1)
        lg.committed.append(self.committed if (self.legs or self.shares) else 0.0)
        lg.delta.append(self.unit_delta(day))
        lg.stale.append(stale)
        lg.execution.append(self.today.execution)
        lg.commission.append(self.today.commission)
        lg.carry.append(self.today.carry)
        lg.premium.append(self.today.premium)
        for series, x in zip((lg.a_delta, lg.a_gamma, lg.a_theta, lg.a_vega), terms, strict=True):
            series.append(x)

    # --- settlement, assignment, corporate actions ----------------------------------------------

    def _corporate(self, day: date) -> None:
        x = self.book.x
        cash = self.shares * (x.dividends.get(day, 0.0) + x.spinoff.get(day, 0.0))
        self.pay(cash)
        self.today.carry += cash
        if self.close_shares_next and self.shares:
            self._stock(day, -self.shares, self.book.spot(day), "assigned shares closed")
            self.close_shares_next = False
            self._end_if_flat(day)

    def _stock(self, day: date, qty: int, px: float, why: str) -> None:
        self.pay(-(qty * px))
        self.shares += qty
        if self.sid != "A0":
            self.event(day, "stock", f"{qty:+d} at {px:.2f}: {why}")

    def _settle(self, day: date, leg: Leg, s: float, why: str) -> None:
        """Exercise or assignment of `leg` at its strike (cash for XSP)."""
        self.legs.remove(leg)
        if leg.c.root in CASH_SETTLED:
            cash = leg.qty * MULT * intrinsic(leg.c, s)
            self.pay(cash)
            return
        sign = 1 if leg.c.right == "C" else -1
        self._stock(day, sign * leg.qty * MULT, leg.c.strike, why)
        self.on_assigned(day, leg)
        if self.shares and not self.holds_stock:
            self.close_shares_next = True
            exposure = abs(self.shares) * leg.c.strike
            if exposure > self.committed + 1e-9:
                self.event(day, "temporary debit", f"{self.shares} shares held overnight ({why})")
                self.pay(-((exposure - self.committed) * MARGIN_RATE / 365))

    def on_assigned(self, day: date, leg: Leg) -> None:
        """A strategy's state change when a leg is exercised or assigned."""

    def _expire(self, day: date) -> None:
        s = self.book.spot(day)
        for leg in [g for g in self.legs if g.c.expiry == day]:
            leg.last_mid = intrinsic(leg.c, s)
            if intrinsic(leg.c, s) >= 0.01:
                self._settle(day, leg, s, "expiry")
            else:
                self.legs.remove(leg)
        self._end_if_flat(day)

    def _end_if_flat(self, day: date) -> None:
        """Drop exits left with no held leg (expired or settled), then end a flat cycle."""
        held = {(leg.c, -leg.qty) for leg in self.legs}
        for o in [o for o in self.pending if o.kind == "close"]:
            o.legs = [x for x in o.legs if x in held]
            if not o.legs:
                self.pending.remove(o)
        if not self.legs and not self.shares and not self.queued():
            self.end(day)

    def _early_assignment(self, day: date) -> None:
        s, r = self.book.spot(day), self.book.rate(day)
        nxt = self.book.next_session(day)
        dividend = self.book.x.dividends.get(nxt, 0.0) if nxt else 0.0
        for leg in [g for g in self.legs if g.qty < 0 and g.c.root not in CASH_SETTLED]:
            q = self.book.q(leg.c, day)
            if q is None or leg.c.expiry == day:
                continue
            hit = (
                early_put(q, leg.c, s, r, day)
                if leg.c.right == "P"
                else early_call(q, leg.c, s, dividend)
            )
            if hit:
                self._resolution(day, leg, s)
                leg.last_mid = q.mid or leg.last_mid
                self._settle(day, leg, s, "early assignment")
                self.event(day, "early assignment", f"{leg.c}")

    def _resolution(self, day: date, short: Leg, s: float) -> None:
        """GP-23 §1's diagnostic, at an early assignment of a protected short leg: close the
        assigned stock and sell the long option, against exercising the long. Both at this
        close's quotes, a contract each; a day's financing on the stock either way. Physical
        settlement only (XSP is cash-settled and European)."""
        for long in [g for g in self.legs if g.qty > 0 and g.c.right == short.c.right]:
            q = self.book.q(long.c, day)
            if q is None or q.bid is None or q.mid is None:
                continue
            put = short.c.right == "P"  # a put's shares are received and sold; a call's owed
            close = ((s if put else -s) + q.bid) * MULT - COMMISSION
            exercise = (long.c.strike if put else -long.c.strike) * MULT
            self.ledger.resolutions.append(
                {
                    "strategy": self.sid,
                    "name": self.book.name,
                    "day": day,
                    "short": label(short.c),
                    "long": label(long.c),
                    "spot": s,
                    "long_bid": q.bid,
                    "lost_extrinsic": max(q.mid - intrinsic(long.c, s), 0.0) * MULT,
                    "close_route": close,
                    "exercise_route": exercise,
                    "close_minus_exercise": close - exercise,
                    "financing_day": short.c.strike * MULT * MARGIN_RATE / 365,
                    "same_expiry": long.c.expiry == short.c.expiry,
                }
            )

    def _before_spinoff(self, day: date, nxt: date) -> None:
        if nxt not in self.book.x.spinoff or not self.legs:
            return
        legs = [(leg.c, -leg.qty) for leg in self.legs]
        if self.execute(day, "close", legs, {"why": "spin-off"}, day):
            self.event(day, "spin-off close", describe(self.legs) or "closed")
        self.pending = []
        self.after_spinoff_close(day)

    def after_spinoff_close(self, day: date) -> None:
        if not self.shares:
            self.end(day)

    def _liquidate(self, day: date) -> None:
        self.pending = []
        for leg in list(self.legs):
            q = self.book.q(leg.c, day)
            if q is not None and q.mid is not None:
                self._trade(day, leg.c, -leg.qty, q, self.level, "close")
            else:
                self.pay(leg.qty * MULT * leg.last_mid)
                self.legs.remove(leg)
                self.event(day, "liquidated stale", f"{leg.c} at its last mid")
        if self.shares:
            self._stock(day, -self.shares, self.book.spot(day), "end of test")
        self.end(day)
