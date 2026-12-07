"""Source events and source-target pairs, point in time (SPEC §4 to §7).

Every quantity a prediction uses is known at the source's announcement time τ: the consensus
from a calculation date strictly before τ's ET date, the target's next quarter from reports
before τ, relationships from filings accepted before τ, and prices from closes at or before
entry. Outcomes (revisions, returns) and contamination flags look forward and are never inputs.
"""

import bisect
import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from typing import Any, final

import numpy as np
import polars as pl

from research.fundamental_transmission import universe as u
from research.fundamental_transmission.lseg_pull import next_label
from research.fundamental_transmission.normalize import ET

REVISION_HORIZONS = (1, 3, 5, 10)
RETURN_HORIZONS = (1, 3, 5, 10)
STALE_DAYS = 10  # a pre-event consensus older than this is missing (SPEC §4)
REV_FLOOR, EPS_FLOOR, Z_CLIP = 0.005, 0.01, 10.0
MOMENTUM_SESSIONS, CORRELATION_SESSIONS = 20, 250


# ── calendar ────────────────────────────────────────────────────────────────────────────────


@final
@dataclass(frozen=True, slots=True)
class Calendar:
    days: tuple[date, ...]
    closes: tuple[datetime, ...]  # each session's 16:00 ET close as a UTC instant

    @staticmethod
    def of(days: Sequence[date]) -> "Calendar":
        closes = tuple(datetime.combine(d, time(16), tzinfo=ET).astimezone(UTC) for d in days)
        return Calendar(tuple(days), closes)

    def first_close_after(self, tau: datetime) -> int | None:
        """Index of the first session whose close is strictly after `tau` (the entry, s₁)."""
        i = bisect.bisect_right(self.closes, tau)
        return i if i < len(self.days) else None

    def last_close_before(self, tau: datetime) -> int | None:
        """Index of the last session whose close is strictly before `tau` (s₀)."""
        i = bisect.bisect_left(self.closes, tau) - 1
        return i if i >= 0 else None

    def end_of_day(self, i: int) -> datetime:
        """Midnight ET after session `i`, in UTC: the end of a revision window."""
        return datetime.combine(self.days[i] + timedelta(days=1), time(0), tzinfo=ET).astimezone(
            UTC
        )


def et_date(instant: datetime) -> date:
    return instant.astimezone(ET).date()


# ── consensus lookups ───────────────────────────────────────────────────────────────────────


@final
@dataclass(slots=True)
class Consensus:
    """Each (name, absolute quarter)'s consensus rows, by calculation date."""

    rows: dict[tuple[str, str], tuple[list[date], list[dict[str, Any]]]] = field(
        default_factory=dict[tuple[str, str], tuple[list[date], list[dict[str, Any]]]]
    )

    @staticmethod
    def of(table: pl.DataFrame) -> "Consensus":
        out = Consensus()
        for (ticker, label), group in table.sort("calc_date").group_by(
            ["ticker", "fperiod"], maintain_order=True
        ):
            rows = group.to_dicts()
            out.rows[(str(ticker), str(label))] = ([r["calc_date"] for r in rows], rows)
        return out

    def strictly_before(self, ticker: str, label: str, day: date) -> dict[str, Any] | None:
        """The latest row calculated before `day`, if no more than STALE_DAYS old."""
        days, rows = self.rows.get((ticker, label), ([], []))
        i = bisect.bisect_left(days, day) - 1
        if i < 0 or (day - days[i]).days > STALE_DAYS:
            return None
        return rows[i]

    def on_or_before(self, ticker: str, label: str, day: date) -> dict[str, Any] | None:
        days, rows = self.rows.get((ticker, label), ([], []))
        i = bisect.bisect_right(days, day) - 1
        return rows[i] if i >= 0 else None


# ── surprise ────────────────────────────────────────────────────────────────────────────────


def standardized(
    actual: float | None, mean: float | None, sd: float | None, floor: float
) -> float | None:
    """(A − M) / max(SD, floor·|M|), clipped to ±Z_CLIP; None when undefined (SPEC §5)."""
    if actual is None or mean is None:
        return None
    scale = max(sd or 0.0, floor * abs(mean))
    if scale <= 0:
        return None
    return float(np.clip((actual - mean) / scale, -Z_CLIP, Z_CLIP))


def field_of(row: dict[str, Any] | None, name: str) -> float | None:
    return None if row is None else row[name]


def source_events(actuals: pl.DataFrame, consensus: Consensus) -> pl.DataFrame:
    """Every report in the event window with its pre-event consensus and surprises."""
    rows: list[dict[str, Any]] = []
    for a in actuals.filter(~pl.col("conflict")).iter_rows(named=True):
        tau: datetime = a["report_utc"]
        day = et_date(tau)
        if not (u.EVENTS_FROM <= day <= u.EVENTS_TO):
            continue
        c = consensus.strictly_before(a["ticker"], a["fperiod"], day)
        rows.append(
            {
                "event_id": f"{a['ticker']}_{a['fperiod']}",
                "source": a["ticker"],
                "fperiod": a["fperiod"],
                "tau_utc": tau,
                "event_date": day,
                "period": u.period_of(day),
                "consensus_date": c["calc_date"] if c else None,
                "rev_n": c["rev_n"] if c else None,
                "z_rev": standardized(
                    a["revenue_actual"], field_of(c, "rev_mean"), field_of(c, "rev_sd"), REV_FLOOR
                ),
                "z_eps": standardized(
                    a["eps_actual"], field_of(c, "eps_mean"), field_of(c, "eps_sd"), EPS_FLOOR
                ),
                "rev_surprise_pct": (a["revenue_actual"] / c["rev_mean"] - 1)
                if c and c["rev_mean"]
                else None,
            }
        )
    return pl.DataFrame(rows).sort("tau_utc", "source")


# ── the target's quarter and its revisions ──────────────────────────────────────────────────


@final
@dataclass(slots=True)
class Reports:
    """Each name's reports, in time order: (UTC time, quarter)."""

    by_ticker: dict[str, list[tuple[datetime, str]]]

    @staticmethod
    def of(actuals: pl.DataFrame) -> "Reports":
        out: dict[str, list[tuple[datetime, str]]] = {}
        for t, stamp, label in (
            actuals.sort("report_utc").select("ticker", "report_utc", "fperiod").iter_rows()
        ):
            out.setdefault(t, []).append((stamp, label))
        return Reports(out)

    def next_quarter(self, ticker: str, tau: datetime) -> str | None:
        """The quarter after the latest one `ticker` reported strictly before `tau`."""
        done = [label for stamp, label in self.by_ticker.get(ticker, []) if stamp < tau]
        return next_label(done[-1]) if done else None

    def report_time(self, ticker: str, label: str) -> datetime | None:
        return next((s for s, q in self.by_ticker.get(ticker, []) if q == label), None)


def revision(
    consensus: Consensus,
    ticker: str,
    label: str,
    base: dict[str, Any],
    end_day: date,
    own_report: datetime | None,
) -> tuple[dict[str, Any] | None, bool]:
    """The consensus row that ends a revision window (latest on or before `end_day`, capped
    before the target's own report of `label`), and whether the cap applied. None when the
    window holds no calculation after the base."""
    capped = own_report is not None and et_date(own_report) <= end_day
    if capped and own_report is not None:
        end_day = et_date(own_report) - timedelta(days=1)
    row = consensus.on_or_before(ticker, label, end_day)
    if row is None or row["calc_date"] <= base["calc_date"]:
        return None, capped
    return row, capped


def ratio_change(new: float | None, old: float | None) -> float | None:
    if new is None or old is None or old == 0:
        return None
    return new / old - 1


# ── broker revisions ─────────────────────────────────────────────────────────────────────────


@final
@dataclass(slots=True)
class Brokers:
    """Revenue estimates by (name, quarter): (UTC time, broker, value or None, ambiguous)."""

    rows: dict[tuple[str, str], list[tuple[datetime, str, float | None, bool]]]

    @staticmethod
    def of(detail: pl.DataFrame, measure: str = "revenue") -> "Brokers":
        out: dict[tuple[str, str], list[tuple[datetime, str, float | None, bool]]] = {}
        frame = detail.filter(pl.col("measure") == measure).sort("stamp_utc")
        for t, q, b, s, v, amb in frame.select(
            "ticker", "fperiod", "broker", "stamp_utc", "value", "ambiguous"
        ).iter_rows():
            out.setdefault((t, q), []).append((s, b, v, amb))
        return Brokers(out)

    def net_revision_ratio(
        self, ticker: str, label: str, tau: datetime, end: datetime
    ) -> tuple[float | None, int]:
        """(up − down) / brokers with a live estimate before τ, over (τ, end] (SPEC §6)."""
        rows = self.rows.get((ticker, label), [])
        before = _latest_by_broker(r for r in rows if r[0] < tau)
        after = _latest_by_broker(r for r in rows if tau < r[0] <= end)
        prior = {b: v for b, (v, amb) in before.items() if v is not None and not amb}
        if not prior:
            return None, 0
        up = down = 0
        for broker, old in prior.items():
            new, amb = after.get(broker, (None, True))
            if new is None or amb:
                continue
            up += new > old
            down += new < old
        return (up - down) / len(prior), len(prior)


def _latest_by_broker(
    rows: Iterable[tuple[datetime, str, float | None, bool]],
) -> dict[str, tuple[float | None, bool]]:
    """Each broker's last (value, ambiguous) from rows in time order. Rows are distinct, and
    `normalize.detail` already flags a broker's two values at one minute as ambiguous."""
    return {broker: (value, amb) for _, broker, value, amb in rows}


# ── prices ──────────────────────────────────────────────────────────────────────────────────


@final
@dataclass(slots=True)
class Prices:
    """Close, high and low by ticker, aligned to the calendar's sessions (NaN when missing)."""

    close: dict[str, np.ndarray]
    high: dict[str, np.ndarray]
    low: dict[str, np.ndarray]

    @staticmethod
    def of(table: pl.DataFrame, calendar: Calendar) -> "Prices":
        index = {d: i for i, d in enumerate(calendar.days)}
        out: dict[str, dict[str, np.ndarray]] = {"close": {}, "high": {}, "low": {}}
        for (ticker,), group in table.group_by(["ticker"]):
            for name in out:
                arr = np.full(len(calendar.days), np.nan)
                for d, v in group.select("day", name).iter_rows():
                    if d in index and v is not None:
                        arr[index[d]] = v
                out[name][str(ticker)] = arr
        return Prices(out["close"], out["high"], out["low"])

    def ret(self, ticker: str, i: int, j: int) -> float:
        c = self.close[ticker]
        if not (0 <= i < len(c) and 0 <= j < len(c)):
            return math.nan
        return float(c[j] / c[i] - 1)

    def correlation(self, a: str, b: str, end: int, n: int = CORRELATION_SESSIONS) -> float:
        if end - n < 0:
            return math.nan
        ra = np.diff(np.log(self.close[a][end - n : end + 1]))
        rb = np.diff(np.log(self.close[b][end - n : end + 1]))
        ok = np.isfinite(ra) & np.isfinite(rb)
        if ok.sum() < n // 2:
            return math.nan
        return float(np.corrcoef(ra[ok], rb[ok])[0, 1])

    def excursions(self, ticker: str, i: int, h: int, sign: int) -> tuple[float, float]:
        """(favourable, adverse) excursion over the h sessions after entry `i`, in the
        direction `sign` (+1 long, −1 short), from the highs and lows against entry's close."""
        if i + h >= len(self.close[ticker]) or sign == 0:
            return (math.nan, math.nan)
        entry = self.close[ticker][i]
        hi = float(np.nanmax(self.high[ticker][i + 1 : i + h + 1]) / entry - 1)
        lo = float(np.nanmin(self.low[ticker][i + 1 : i + h + 1]) / entry - 1)
        return (hi, lo) if sign > 0 else (-lo, -hi)


# ── links ───────────────────────────────────────────────────────────────────────────────────


@final
@dataclass(frozen=True, slots=True)
class Link:
    linked: bool
    role: str | None  # target_supplies_source, source_supplies_target or both
    target_share: float | None  # share of the target's revenue from the source (target's filing)
    source_share: float | None  # share of the source's revenue from the target
    evidence: str | None  # the accessions behind the link, ";"-joined


NO_LINK = Link(False, None, None, None, None)


@final
@dataclass(slots=True)
class Links:
    """Customer and supplier evidence (`relationships.evidence`), valid in [from, to)."""

    rows: list[dict[str, Any]]

    def at(self, source: str, target: str, tau: datetime) -> Link:
        valid = [
            r
            for r in self.rows
            if {r["supplier_ticker"], r["customer_ticker"]} == {source, target}
            and r["valid_from"] < tau < r["valid_to"]
        ]
        if not valid:
            return NO_LINK
        roles = {
            "target_supplies_source" if r["supplier_ticker"] == target else "source_supplies_target"
            for r in valid
        }
        return Link(
            True,
            roles.pop() if len(roles) == 1 else "both",
            _latest_share(valid, supplier=target),
            _latest_share(valid, supplier=source),
            ";".join(sorted({r["accession"] for r in valid})),
        )


def _latest_share(rows: list[dict[str, Any]], supplier: str) -> float | None:
    """The most recent stated share of `supplier`'s revenue from its customer, else unknown."""
    stated = [
        r for r in rows if r["supplier_ticker"] == supplier and r["revenue_share"] is not None
    ]
    return max(stated, key=lambda r: r["valid_from"])["revenue_share"] if stated else None


# ── pairs ───────────────────────────────────────────────────────────────────────────────────


@final
@dataclass(slots=True)
class Context:
    calendar: Calendar
    consensus: Consensus
    reports: Reports
    brokers: Brokers
    prices: Prices
    links: Links
    eight_ks: dict[str, list[datetime]]  # each name's 8-K acceptance times, sorted


def any_between(times: list[datetime], start: datetime, end: datetime) -> bool:
    i = bisect.bisect_right(times, start)
    return i < len(times) and times[i] <= end


def _sign(x: float | None) -> int:
    if x is None or not math.isfinite(x) or x == 0:
        return 0
    return 1 if x > 0 else -1


def _revisions(
    ctx: Context, target: str, label: str | None, ev: dict[str, Any], i1: int
) -> dict[str, Any]:
    out: dict[str, Any] = {"target_period": label}
    base = ctx.consensus.strictly_before(target, label, ev["event_date"]) if label else None
    out["target_base_date"] = base["calc_date"] if base else None
    if base is None or label is None:
        return out
    own = ctx.reports.report_time(target, label)
    price = _close_on_or_before(ctx, target, base["calc_date"])
    for h in REVISION_HORIZONS:
        idx = i1 + h - 1
        if idx >= len(ctx.calendar.days):
            continue
        row, capped = revision(ctx.consensus, target, label, base, ctx.calendar.days[idx], own)
        out[f"own_report_rev{h}"] = capped
        out[f"rev_rev{h}"] = ratio_change(field_of(row, "rev_mean"), base["rev_mean"])
        out[f"rev_eps{h}"] = (
            (row["eps_mean"] - base["eps_mean"]) / price
            if row and row["eps_mean"] is not None and base["eps_mean"] is not None and price
            else None
        )
        end = ctx.calendar.end_of_day(idx)
        end = min(end, own) if own else end
        nrr, n = ctx.brokers.net_revision_ratio(target, label, ev["tau_utc"], end)
        out[f"nrr{h}"], out[f"nrr_brokers{h}"] = nrr, n
    return out


def _close_on_or_before(ctx: Context, ticker: str, day: date) -> float | None:
    i = bisect.bisect_right(ctx.calendar.days, day) - 1
    value = float(ctx.prices.close[ticker][i]) if i >= 0 else math.nan
    return value if math.isfinite(value) else None


def _returns(ctx: Context, source: str, target: str, i0: int, i1: int, sign: int) -> dict[str, Any]:
    p, etf = ctx.prices, u.BY_TICKER[target].sector_etf
    out: dict[str, Any] = {
        "source_reaction": p.ret(source, i0, i1) - p.ret(u.MARKET, i0, i1),
        "sector_momentum": p.ret(etf, i1 - MOMENTUM_SESSIONS, i1),
        "correlation": p.correlation(source, target, i0),
    }
    for h in RETURN_HORIZONS:
        raw = p.ret(target, i1, i1 + h)
        out[f"ret{h}"] = raw
        out[f"mkt{h}"] = raw - p.ret(u.MARKET, i1, i1 + h)
        out[f"sec{h}"] = raw - p.ret(etf, i1, i1 + h)
        out[f"mfe{h}"], out[f"mae{h}"] = p.excursions(target, i1, h, sign)
    return out


def _contamination(ctx: Context, target: str, i0: int, i1: int) -> dict[str, Any]:
    """Diagnostics only (SPEC §6): the target's own report or an 8-K inside an outcome window."""
    cal = ctx.calendar
    out: dict[str, Any] = {}
    start = cal.closes[i0]
    reports = [s for s, _ in ctx.reports.by_ticker.get(target, [])]
    windows = {"rev5": i1 + 4, "ret3": i1 + 3}
    for name, last in windows.items():
        if last >= len(cal.days):
            continue
        end = cal.end_of_day(last) if name.startswith("rev") else cal.closes[last]
        out[f"own_report_in_{name}"] = any_between(reports, start, end)
        out[f"eight_k_in_{name}"] = any_between(ctx.eight_ks.get(target, []), start, end)
    return out


def pair_row(ctx: Context, ev: dict[str, Any], target: str) -> dict[str, Any] | None:
    i1 = ctx.calendar.first_close_after(ev["tau_utc"])
    i0 = ctx.calendar.last_close_before(ev["tau_utc"])
    if i1 is None or i0 is None:
        return None
    link = ctx.links.at(ev["source"], target, ev["tau_utc"])
    direction = 1  # every customer and supplier link transmits with sign +1 (SPEC §3)
    prediction = _sign(ev["z_rev"]) * direction
    row: dict[str, Any] = {
        "event_id": ev["event_id"],
        "source": ev["source"],
        "target": target,
        "period": ev["period"],
        "event_date": ev["event_date"],
        "entry_date": ctx.calendar.days[i1],
        "linked": link.linked,
        "role": link.role,
        "target_share": link.target_share,
        "source_share": link.source_share,
        "evidence": link.evidence,
        "direction": direction,
        "z_rev": ev["z_rev"],
        "z_eps": ev["z_eps"],
        "prediction": prediction,
    }
    row |= _revisions(ctx, target, ctx.reports.next_quarter(target, ev["tau_utc"]), ev, i1)
    row |= _returns(ctx, ev["source"], target, i0, i1, prediction)
    row |= _contamination(ctx, target, i0, i1)
    return row


def pairs(ctx: Context, events: pl.DataFrame) -> pl.DataFrame:
    rows = [
        r
        for ev in events.iter_rows(named=True)
        for target in u.TICKERS
        if target != ev["source"]
        if (r := pair_row(ctx, ev, target)) is not None
    ]
    return pl.DataFrame(rows, infer_schema_length=None).sort("event_date", "source", "target")
