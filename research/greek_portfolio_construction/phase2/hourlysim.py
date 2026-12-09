"""A1h, the original weekly wheel bar by bar (SPEC §3.6; GP-23 §3, §7), and the hourly-vs-daily
reconciliation, over Group A's hourly window only (2025-12-08 on: LSEG keeps a year of hourly
history). From `data_cache/gpc2/hourly/` only.

A1h sells on the first hourly bar of the week's first session whose selected contract (Δ≈0.30,
solved from that bar's mid and the underlying's bar) has a valid bid and ask and a spread ≤ 10%
of its mid (W-T1), at that bar's quote and the run's level. Expiry, assignment, marks and the
account are A1's, on the daily bars. A bar is keyed by its end (DEC-06), in America/New_York.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from functools import cache
from typing import Any, final
from zoneinfo import ZoneInfo

import numpy as np
import polars as pl

from research.greek_portfolio_construction.phase2 import hourly, vbsm
from research.greek_portfolio_construction.phase2.engine import C, Leg, Q, label
from research.greek_portfolio_construction.phase2.strategies import (
    A4_DEFENSIVE,
    A4_FRIDAY_EM,
    A4_LONG_DELTA,
    A4_LONG_SPREAD,
    A4_RESET_DELTA,
    A4_ROLL_DAYS,
    A4_TAKE,
    CALL_DELTA,
    PUT_DELTA,
    BaselinePMCC,
    WeeklyWheel,
    spread_ok,
    week_final,
)

ET = ZoneInfo("America/New_York")
OPEN, CLOSE = time(9, 30), time(16, 0)
BAR = timedelta(hours=1)


@final
@dataclass(slots=True)
class Bars:
    """A name's hourly option quotes and underlying trades, keyed by session and bar end."""

    quotes: dict[date, dict[datetime, dict[C, tuple[float, float]]]] = field(
        default_factory=dict[date, dict[datetime, dict[C, tuple[float, float]]]]
    )
    spot: dict[datetime, float] = field(default_factory=dict[datetime, float])

    def first(self) -> date | None:
        return min(self.quotes) if self.quotes else None


def _in_session(end: datetime) -> bool:
    return OPEN < end.time() <= CLOSE


def _ends(frame: pl.DataFrame) -> pl.DataFrame:
    return frame.with_columns(
        (pl.col("bar_start") + pl.duration(hours=1)).dt.convert_time_zone(str(ET)).alias("end")
    )


@cache
def bars(name: str) -> Bars:
    files = sorted(hourly.HOURLY_DIR.glob("**/hourly/*.parquet"))  # with stage T's
    out = Bars()
    if not files:
        return out
    frames = [f for f in (pl.read_parquet(p) for p in files) if "name" in f.columns]
    if not frames:
        return out
    f = pl.concat(frames, how="diagonal_relaxed").filter(pl.col("name") == name)
    f = _ends(f.filter(pl.col("field").is_in(["BID", "ASK"]))).unique(
        ["end", "ric", "field"], keep="last"
    )
    wide = f.pivot(on="field", index=["end", "expiry", "right", "strike"], values="value")
    for end, expiry, right, strike, bid, ask in wide.select(
        "end", "expiry", "right", "strike", "BID", "ASK"
    ).iter_rows():
        if not _in_session(end) or bid is None or ask is None or bid <= 0 or ask < bid:
            continue
        day = end.date()
        out.quotes.setdefault(day, {}).setdefault(end, {})[C(name, expiry, right, strike)] = (
            bid,
            ask,
        )
    u = _ends(pl.read_parquet(hourly.HOURLY_DIR / "underlying_hourly.parquet"))
    u = u.filter(pl.col("ric").str.starts_with(f"{name}.") & (pl.col("field") == "TRDPRC_1"))
    for end, v in u.select("end", "value").iter_rows():
        if v is not None and _in_session(end):
            out.spot[end] = float(v)
    return out


def bar_quotes(
    quotes: dict[C, tuple[float, float]], s: float, end: datetime, r: float, q: float
) -> dict[C, Q]:
    """Each two-sided contract's mid, IV and Greeks at the bar (vectorised BSM)."""
    cs = list(quotes)
    if not cs:
        return {}
    bid = np.array([quotes[c][0] for c in cs])
    ask = np.array([quotes[c][1] for c in cs])
    mid = (bid + ask) / 2
    call = np.array([c.right == "C" for c in cs])
    k = np.array([c.strike for c in cs])
    expiry_close = [datetime.combine(c.expiry, CLOSE, ET) for c in cs]
    t = np.array([max((x - end).total_seconds(), 0.0) / (365 * 86400) for x in expiry_close])
    sv, rv, qv = np.full(k.shape, s), np.full(k.shape, r), np.full(k.shape, q)
    iv = vbsm.implied_vol(call, mid, sv, k, t, rv, qv)
    d, g, th, ve = vbsm.greeks(call, sv, k, t, rv, qv, iv)
    out: dict[C, Q] = {}
    for i, c in enumerate(cs):
        if math.isnan(float(d[i])):
            continue
        out[c] = Q(*(float(x[i]) for x in (bid, ask, mid, iv, d, g, th, ve)))
    return out


def pick(qs: dict[C, Q], expiry: date, right: str, target: float, floor: float) -> C | None:
    """Δ≈target among the expiry's OTM contracts past `floor`; a tie goes further OTM."""

    def ok(c: C) -> bool:
        if c.expiry != expiry or c.right != right:
            return False
        return c.strike < floor if right == "P" else c.strike >= floor

    cands = [c for c in qs if ok(c)]
    if not cands:
        return None
    far = -1 if right == "P" else 1

    def key(c: C) -> tuple[float, float]:
        d = qs[c].delta
        return (abs(abs(d) - target) if d is not None else math.inf, -far * c.strike)

    return min(cands, key=key)


class HourlyWeeklyWheel(WeeklyWheel):
    """A1h: A1 with W-T1 searched bar by bar on the week's first session."""

    sid = "A1h"

    def _put(self, day: date) -> None:
        self._search(day, "P")

    def _call(self, day: date) -> None:
        self._search(day, "C")

    def _search(self, day: date, right: str) -> None:
        b = bars(self.book.name)
        expiry = self.expiry_for(day)
        x = self.book.x
        i = x.index(day)
        r, q = x.r[i], x.q[i]
        selectable = False
        for end, quotes in sorted(b.quotes.get(day, {}).items()):
            s = b.spot.get(end)
            if s is None:
                continue
            qs = bar_quotes(quotes, s, end, r, q)
            floor = s if right == "P" else max(self.basis, s)
            target = PUT_DELTA if right == "P" else CALL_DELTA
            c = pick(qs, expiry, right, target, floor)
            selectable = selectable or c is not None
            if c is not None and spread_ok(qs[c]):
                self._open_bar(day, c, qs[c], "put" if right == "P" else "call", end)
                return
        self.event(day, self._why(day, right, expiry, selectable), f"{expiry} {right}")

    def _why(self, day: date, right: str, expiry: date, selectable: bool) -> str:
        """A1's classification: no bar passed W-T1, W-C3 had no strike, or the band fell short."""
        if selectable:
            return "skipped (W-T1)"
        asked = self.book.asked(expiry, right)
        floor = max(self.basis, self.book.spot(day))
        if right == "C" and asked and max(asked) >= floor:
            return "no call (W-C3)"
        if right == "C":
            self.call_gaps.append((day, expiry, floor))
        return "data gap"

    def _open_bar(self, day: date, c: C, q: Q, phase: str, end: datetime) -> None:
        if self.cycle is None:
            self.cidx = len(self.ledger.cycles)
        self._trade(day, c, -1, q, self.level, "open")
        self.on_fill(day, "open", [(c, -1)], {"phase": phase, "bar": end.isoformat()}, day)
        self.event(day, "hourly fill", f"{c} at the bar ending {end:%H:%M}")


# --- A4h -------------------------------------------------------------------------------------

FRIDAY_BAR = time(15, 0)  # X-S3: the bar ending at or before 15:00 ET on the short's expiry


class HourlyPMCC(BaselinePMCC):
    """A4h: the original baseline PMCC bar by bar (§3.6). E-T1 is searched over each session's
    bars (the long's every session until it passes; the short's on the week-open session);
    X-S1 and X-S2 on every bar after the short's entry; X-S3 at the last bar ending by 15:00 ET
    on the short's expiry; X-L1 and X-L2 at the week-open's first bar where the long quotes.
    Fills at the bar's quote and the run's level. Expiry, assignment and marks are A4's, daily.
    A bar without the underlying's trade is skipped."""

    sid = "A4h"

    def rules(self, day: date) -> None:
        if self.queued() or self.close_shares_next:
            return
        bars_today = self._bars(day)
        long = self.long_leg()
        self.long_bar = None
        if long is not None and day in self.decisions and self._long_exit(day, long, bars_today):
            long = self.long_leg()
        elif long is None and not self.legs:
            self._enter_long(day, bars_today)
            long = self.long_leg()
        elif long is not None:
            self._short_exits(day, bars_today)
        if long is None or day not in self.decisions or self.short_leg() or self.queued():
            return
        start = self.long_bar
        end = self._enter_short(day, long, [b for b in bars_today if not start or b[0] > start])
        if end is not None:
            self._short_exits(day, [b for b in bars_today if b[0] > end])

    long_bar: datetime | None = None  # the bar a long was bought on today

    def _bars(self, day: date) -> list[tuple[datetime, dict[C, Q], float]]:
        b = bars(self.book.name)
        x = self.book.x
        i = x.index(day)
        out: list[tuple[datetime, dict[C, Q], float]] = []
        for end, quotes in sorted(b.quotes.get(day, {}).items()):
            s = b.spot.get(end)
            if s is not None:
                out.append((end, bar_quotes(quotes, s, end, x.r[i], x.q[i]), s))
        return out

    def _open(self, day: date, c: C, qty: int, q: Q, meta: dict[str, object]) -> None:
        if self.cycle is None and qty > 0:
            self.cidx = len(self.ledger.cycles)
        self._trade(day, c, qty, q, self.level, "open")
        self.on_fill(day, "open", [(c, qty)], meta, day)

    def _close(self, day: date, leg_c: C, qty: int, q: Q, why: str, end: datetime) -> None:
        self._trade(day, leg_c, qty, q, self.level, "close")
        self.event(day, why, f"{label(leg_c)} at the bar ending {end:%H:%M}")
        self.on_fill(day, "close", [(leg_c, qty)], {"why": why}, day)

    def _enter_long(
        self, day: date, bars_today: list[tuple[datetime, dict[C, Q], float]]
    ) -> datetime | None:
        expiry = self.long_expiry(day)
        if expiry is None:
            self.event(day, "data gap", "no monthly quoted")
            return None
        for end, qs, _ in bars_today:
            c = pick(qs, expiry, "C", A4_LONG_DELTA, 0.0)
            if c is not None and spread_ok(qs[c], A4_LONG_SPREAD):
                self._open(day, c, 1, qs[c], {"phase": "long", "bar": end.isoformat()})
                self.long_bar = end
                return end
        self.event(day, "skipped (E-T1)", f"no hourly bar passed for the {expiry} long")
        return None

    def _long_exit(
        self, day: date, long: Leg, bars_today: list[tuple[datetime, dict[C, Q], float]]
    ) -> bool:
        for end, qs, _ in bars_today:
            q = qs.get(long.c)
            if q is None:
                continue
            if q.delta is not None and q.delta < A4_RESET_DELTA:
                why = "X-L1"
            elif (long.c.expiry - day).days < A4_ROLL_DAYS:
                why = "X-L2"
            else:
                return False
            short = self.short_leg()
            sq = qs.get(short.c) if short else None
            if short is not None and sq is None:
                self.close_all(day, {"why": why})  # the short has no bar: both at the close
                return True
            if short is not None and sq is not None:
                self._close(day, short.c, 1, sq, why, end)
            self._close(day, long.c, -1, q, why, end)
            self._enter_long(day, [b for b in bars_today if b[0] > end])
            return True
        return False

    def _short_exits(self, day: date, bars_today: list[tuple[datetime, dict[C, Q], float]]) -> None:
        short = self.short_leg()
        if short is None:
            return
        friday = [b for b in bars_today if b[0].time() <= FRIDAY_BAR]
        last_by_15 = friday[-1][0] if friday and day == short.c.expiry else None
        for end, qs, s in bars_today:
            q = qs.get(short.c)
            if q is None or q.mid is None:
                continue
            why = None
            if q.mid <= A4_TAKE * self.credit:
                why = "X-S1"
            elif q.delta is not None and q.delta > A4_DEFENSIVE:
                why = "X-S2"
            elif end == last_by_15 and self.em is not None:
                why = "X-S3" if s >= short.c.strike - A4_FRIDAY_EM * self.em else None
            if why is not None:
                self._close(day, short.c, 1, q, why, end)
                return

    def _enter_short(
        self, day: date, long: Leg, bars_today: list[tuple[datetime, dict[C, Q], float]]
    ) -> datetime | None:
        expiry = week_final(day, self.book.calendar)
        found = False
        for end, qs, s in bars_today:
            c = pick(qs, expiry, "C", CALL_DELTA, s + 1e-9)
            if c is None:
                continue
            found = True
            q = qs[c]
            if not spread_ok(q):
                continue
            assert q.mid is not None
            if not c.strike - long.c.strike > long.price - q.mid:
                self.event(day, "skipped (G-2)", f"E-S5 fails for {label(c)}")
                return None
            self.em = bar_straddle(qs, expiry, s)
            self._open(day, c, -1, q, {"phase": "short", "bar": end.isoformat()})
            return end
        self.event(day, "skipped (G-1)" if found else "data gap", f"the {expiry} short")
        return None


def bar_straddle(qs: dict[C, Q], expiry: date, s: float) -> float | None:
    calls = {c.strike: q for c, q in qs.items() if c.expiry == expiry and c.right == "C"}
    puts = {c.strike: q for c, q in qs.items() if c.expiry == expiry and c.right == "P"}
    both = sorted(set(calls) & set(puts), key=lambda k: (abs(k - s), k))
    if not both:
        return None
    qc, qp = calls[both[0]], puts[both[0]]
    return (qc.mid or 0.0) + (qp.mid or 0.0)


# --- the reconciliation ---------------------------------------------------------------------


def reconcile(name: str, daily: Any) -> list[dict[str, Any]]:
    """For each contract-session both caches hold: the last hourly bar's quote against the daily
    bar's, as the daily close's (bid, ask) from `daily(c, day)`."""
    b = bars(name)
    out: list[dict[str, Any]] = []
    for day, by_end in sorted(b.quotes.items()):
        last: dict[C, tuple[datetime, tuple[float, float]]] = {}
        for end, quotes in sorted(by_end.items()):
            for c, ba in quotes.items():
                last[c] = (end, ba)
        for c, (end, (hb, ha)) in last.items():
            dq = daily(c, day)
            if dq is None or dq.bid is None or dq.ask is None or dq.mid is None:
                continue
            hm = (hb + ha) / 2
            out.append(
                {
                    "name": name,
                    "day": day,
                    "contract": label(c),
                    "last_bar_end": end.time().isoformat(),
                    "hourly_mid": hm,
                    "daily_mid": dq.mid,
                    "mid_diff_share": (hm - dq.mid) / dq.mid if dq.mid else None,
                    "inside_daily_spread": dq.bid <= hm <= dq.ask,
                    "hourly_spread_share": (ha - hb) / hm if hm else None,
                    "daily_spread_share": (dq.ask - dq.bid) / dq.mid if dq.mid else None,
                }
            )
    return out


def reconcile_summary(rows: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    by: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for r in rows:
        by.setdefault((r["name"], r["last_bar_end"]), []).append(r)
    out: list[dict[str, Any]] = []
    for (name, end), rs in sorted(by.items()):
        diffs = np.array([abs(r["mid_diff_share"]) for r in rs if r["mid_diff_share"] is not None])
        out.append(
            {
                "name": name,
                "last_bar_end": end,
                "contract_sessions": len(rs),
                "median_abs_mid_diff": float(np.median(diffs)) if diffs.size else None,
                "p90_abs_mid_diff": float(np.percentile(diffs, 90)) if diffs.size else None,
                "inside_daily_spread": sum(r["inside_daily_spread"] for r in rs) / len(rs),
            }
        )
    return out


# --- stage T's needs ------------------------------------------------------------------------------


def call_gaps(name: str) -> list[tuple[str, date, date, float]]:
    """Every week A1w or A1h (the hourly window's daily and hourly wheels), in any variant, found
    no call asked at or above its floor."""
    from research.greek_portfolio_construction.phase2 import inputs, panel, run, sources
    from research.greek_portfolio_construction.phase2.engine import Book

    cfg = sources.config()
    book = Book(name, panel.load(name, rebuild=True), inputs.load(name), run.window(cfg, name))
    hb = run.book_for("A1w", name, book, cfg)
    if hb is None:
        return []
    out: set[tuple[str, date, date, float]] = set()
    for sid in ("A1w", "A1h"):
        for level, timing in run.variants(sid):
            sim = run.registry()[sid](hb, level, timing)
            sim.run()
            out |= {(name, *g) for g in getattr(sim, "call_gaps", [])}
    return sorted(out)
