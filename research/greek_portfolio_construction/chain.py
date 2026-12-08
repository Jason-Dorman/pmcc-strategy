"""The snapshot's chains (SPEC §4.2, §6.1): every contract kept by discovery, grid and wings, with
its quote on the snapshot day, open interest, volume, and model IV and Greeks. No network.

A contract's quote is the 15:00 ET hourly bar's final bid and ask (the last before the close) when
that is two-sided, else the daily bar's final bid and ask, which can be a post-close quote
(GP-06). Both are kept, and `source` says which one is used."""

import math
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
from typing import Any, final

import polars as pl

from research.greek_portfolio_construction import bsm
from research.greek_portfolio_construction.bsm import Greeks, Right


@final
@dataclass(frozen=True, slots=True)
class Quote:
    name: str
    expiry: date
    right: Right
    strike: float
    bid: float | None
    ask: float | None
    open_interest: float | None
    volume: float | None  # mean daily contracts over the window; None when not carried
    lseg_iv: float | None
    lseg_delta: float | None
    in_grid: bool = True  # asked at a z-level (grid or discovery), not only as a wing
    source: str = "daily"  # "close bar" or "daily": where bid and ask come from (GP-06)
    daily_bid: float | None = None
    daily_ask: float | None = None
    adjacent_only: bool = False  # asked only as an adjacent condor wing (P1-7): S12 alone uses it

    @property
    def two_sided(self) -> bool:
        return self.bid is not None and self.ask is not None and 0 < self.bid <= self.ask

    @property
    def mid(self) -> float | None:
        if not self.two_sided:
            return None
        assert self.bid is not None
        assert self.ask is not None
        return 0.5 * (self.bid + self.ask)

    @property
    def spread(self) -> float | None:
        if not self.two_sided:
            return None
        assert self.bid is not None
        assert self.ask is not None
        return self.ask - self.bid

    @property
    def spread_pct(self) -> float | None:
        mid, spread = self.mid, self.spread
        return None if mid is None or spread is None else spread / mid

    @property
    def daily_spread_pct(self) -> float | None:
        """The daily bar's final spread ÷ its mid, for comparison with the closing bar (GP-06)."""
        b, a = self.daily_bid, self.daily_ask
        if b is None or a is None or not 0 < b <= a:
            return None
        return (a - b) / ((a + b) / 2)


@final
@dataclass(frozen=True, slots=True)
class Priced:
    """A quote with its model IV (from the mid, else LSEG's) and Greeks per share."""

    quote: Quote
    days: int
    iv: float | None
    iv_source: str
    greeks: Greeks | None


@final
@dataclass(slots=True)
class Chain:
    name: str
    day: date
    spot: float
    r: float
    q: float
    tenors: dict[str, date]
    contracts: list[Priced] = field(default_factory=list[Priced])
    # Contracts asked only as adjacent condor wings (P1-7): S12's wings, and nothing else.
    adjacent: list[Priced] = field(default_factory=list[Priced])

    def at(self, expiry: date, right: Right, *, adjacent: bool = False) -> list[Priced]:
        pool = self.contracts + self.adjacent if adjacent else self.contracts
        rows = [p for p in pool if p.quote.expiry == expiry and p.quote.right is right]
        return sorted(rows, key=lambda p: p.quote.strike)

    def tenor(self, tenor: str) -> date | None:
        return self.tenors.get(tenor)

    def t(self, expiry: date) -> float:
        return (expiry - self.day).days / 365


def _num(value: Any) -> float | None:
    if value is None:
        return None
    v = float(value)
    return None if math.isnan(v) else v


def lseg_iv(value: float | None) -> float | None:
    """LSEG's IMP_VOLT, which is in percent."""
    return None if value is None or value <= 0 else value / 100


CLOSE_HOUR_ET = 15  # the bar 15:00 to 16:00 ET (LDG §4.9)
WING_PARTS = ("wings", "adjwings")  # asked only as wings: z-level wings, adjacent wings (P1-7)


def close_bar(rows: pl.DataFrame, day: date) -> pl.DataFrame:
    """Each RIC's bid and ask in the 15:00 ET hourly bar of `day`, as CB_BID and CB_ASK."""
    if rows.is_empty():
        return pl.DataFrame(
            schema={"ric": pl.String(), "CB_BID": pl.Float64(), "CB_ASK": pl.Float64()}
        )
    et = rows.with_columns(pl.col("bar_start").dt.convert_time_zone("America/New_York").alias("et"))
    bar = et.filter((pl.col("et").dt.date() == day) & (pl.col("et").dt.hour() == CLOSE_HOUR_ET))
    wide_bar = bar.pivot(on="field", index="ric", values="value", aggregate_function="last")
    return wide_bar.rename({"BID": "CB_BID", "ASK": "CB_ASK"}, strict=False)


def hour_last_trade(rows: pl.DataFrame, rics: dict[str, str], day: date) -> dict[str, float]:
    """Each name's last trade in the 15:00 ET hourly bar of `day` (`rics`: name → RIC), the
    underlying price contemporaneous with the closing bar's option quotes (P1-4)."""
    if rows.is_empty():
        return {}
    et = rows.filter(pl.col("field") == "TRDPRC_1").with_columns(
        pl.col("bar_start").dt.convert_time_zone("America/New_York").alias("et")
    )
    bar = et.filter((pl.col("et").dt.date() == day) & (pl.col("et").dt.hour() == CLOSE_HOUR_ET))
    by_ric = {r: float(v) for r, v in bar.select("ric", "value").iter_rows() if v == v}
    return {n: by_ric[r] for n, r in rics.items() if r in by_ric}


def _two_sided(bid: float | None, ask: float | None) -> bool:
    return bid is not None and ask is not None and 0 < bid <= ask


def quotes(frame: pl.DataFrame, day: date, closing: pl.DataFrame | None = None) -> list[Quote]:
    """One quote per contract (deduplicated by RIC) from the parts' long rows, with the closing
    bar's quote preferred where `closing` (hourly rows) has a two-sided one."""
    if frame.is_empty():
        return []
    keys = ["name", "expiry", "right", "strike", "ric"]
    wing = pl.col("part").is_in(WING_PARTS)
    contracts = frame.group_by(keys).agg(
        (~wing).any().alias("in_grid"), (pl.col("part") == "adjwings").all().alias("adjacent")
    )
    on = frame.filter(pl.col("day") == day)
    wide_on = on.pivot(on="field", index="ric", values="value", aggregate_function="first")
    volume = (
        frame.filter(pl.col("field") == "ACVOL_UNS")
        .group_by("ric")
        .agg(pl.col("value").fill_nan(None).mean().alias("VOLUME"))
    )
    rows = contracts.join(wide_on, on="ric", how="left").join(volume, on="ric", how="left")
    if closing is not None:
        rows = rows.join(close_bar(closing, day), on="ric", how="left")
    out: list[Quote] = []
    for row in rows.iter_rows(named=True):
        daily = (_num(row.get("BID")), _num(row.get("ASK")))
        bar = (_num(row.get("CB_BID")), _num(row.get("CB_ASK")))
        use_bar = _two_sided(*bar)
        bid, ask = bar if use_bar else daily
        out.append(
            Quote(
                name=row["name"],
                expiry=row["expiry"],
                right=Right(row["right"]),
                strike=float(row["strike"]),
                bid=bid,
                ask=ask,
                open_interest=_num(row.get("OPINT_1")),
                volume=_num(row.get("VOLUME")),
                lseg_iv=lseg_iv(_num(row.get("IMP_VOLT"))),
                lseg_delta=_num(row.get("DELTA")),
                in_grid=bool(row["in_grid"]),
                source="close bar" if use_bar else "daily",
                daily_bid=daily[0],
                daily_ask=daily[1],
                adjacent_only=bool(row["adjacent"]),
            )
        )
    return out


def price(quote: Quote, day: date, spot: float, r: float, q: float) -> Priced:
    days = (quote.expiry - day).days
    t = days / 365
    iv, source = None, "none"
    mid = quote.mid
    if mid is not None:
        iv = bsm.implied_vol(quote.right, mid, spot, quote.strike, t, r, q)
        source = "mid" if iv is not None else source
    if iv is None and quote.lseg_iv is not None:
        iv, source = quote.lseg_iv, "lseg"
    g = bsm.greeks(quote.right, spot, quote.strike, t, r, q, iv) if iv is not None else None
    return Priced(quote, days, iv, source, g)


def build(
    name: str,
    day: date,
    spot: float,
    r: float,
    q: float,
    tenors: dict[str, date],
    contracts: Iterable[Quote],
) -> Chain:
    priced = [price(c, day, spot, r, q) for c in contracts if c.name == name and c.expiry > day]
    kept = [p for p in priced if not p.quote.adjacent_only]
    adjacent = [p for p in priced if p.quote.adjacent_only]
    return Chain(name, day, spot, r, q, tenors, kept, adjacent)


def nearest_delta(
    rows: Iterable[Priced], target: float, *, otm_spot: float | None = None
) -> Priced | None:
    """The quoted contract whose |model delta| is nearest `target`; a tie goes to the farther OTM
    contract (SPEC §6.2). `otm_spot`, when given, keeps only out-of-the-money strikes."""
    pool = [p for p in rows if p.greeks is not None and p.quote.two_sided]
    if otm_spot is not None:
        pool = [p for p in pool if _otm(p, otm_spot)]
    if not pool:
        return None

    def key(p: Priced) -> tuple[float, float]:
        assert p.greeks is not None
        return (abs(abs(p.greeks.delta) - target), abs(p.greeks.delta))

    return min(pool, key=key)


def _otm(p: Priced, spot: float) -> bool:
    k = p.quote.strike
    return k >= spot if p.quote.right is Right.CALL else k <= spot


def nearest_strike(rows: Iterable[Priced], strike: float) -> Priced | None:
    pool = [p for p in rows if p.greeks is not None and p.quote.two_sided]
    return min(pool, key=lambda p: (abs(p.quote.strike - strike), p.quote.strike), default=None)
