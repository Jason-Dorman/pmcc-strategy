"""The cache, loaded for research (no LSEG): option quote paths by slot, closes, events.

A **slot** is one pulled contract: `(name, decision, tenor, label)` within a panel, e.g.
`("AAPL", 2019-03-18, "m1", "P+0")`. Its quote path runs from the decision to its expiry. The
store keeps every panel's paths in flat numpy columns sorted by slot, then day, so a slot's path
is a slice.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from functools import cache
from pathlib import Path
from typing import final

import numpy as np
import polars as pl
from numpy.typing import NDArray

from research.option_return_discovery.pull import (
    CACHE,
    CORP_UNDERLYING,
    DIVIDENDS,
    EARNINGS,
    UNDERLYING,
)

type Floats = NDArray[np.float64]
type Ints = NDArray[np.int64]
type SlotKey = tuple[str, date, str, str]  # name, decision, tenor, label

FIELDS = {
    "BID": "bid",
    "ASK": "ask",
    "MID_PRICE": "mid",
    "IMP_VOLT": "iv",
    "OPINT_1": "oi",
    "DELTA": "delta",
}
SETTLE_NAME = {"spx": "SPX"}


@final
@dataclass(frozen=True, slots=True)
class Contract:
    family: str
    name: str
    decision: date
    tenor: str
    label: str
    expiry: date
    right: str  # "C" or "P"
    strike: float
    ric: str

    @property
    def american(self) -> bool:
        return self.family != "spx"

    @property
    def underlying(self) -> str:
        return SETTLE_NAME.get(self.family, self.name)


@final
@dataclass(frozen=True, slots=True)
class Quote:
    bid: float  # nan when missing
    ask: float
    mid: float
    iv: float  # percent, as LSEG sends it
    oi: float
    delta: float

    @property
    def two_sided(self) -> bool:
        return bool(self.bid > 0 and self.ask >= self.bid)


@final
class Panel:
    """One panel's contracts and quote paths."""

    def __init__(self, family: str, frame: pl.DataFrame) -> None:
        self.family = family
        wide = (
            frame.filter(pl.col("field").is_in(list(FIELDS)))
            .pivot(
                on="field",
                index=[
                    "name",
                    "decision",
                    "tenor",
                    "label",
                    "expiry",
                    "right",
                    "strike",
                    "ric",
                    "day",
                ],
                values="value",
                aggregate_function="first",
            )
            .sort("name", "decision", "tenor", "label", "day")
        )
        for f in FIELDS:
            if f not in wide.columns:
                wide = wide.with_columns(pl.lit(None, pl.Float64()).alias(f))
        keys = wide.select("name", "decision", "tenor", "label").to_numpy()
        change = np.ones(len(keys), dtype=bool)
        if len(keys) > 1:
            change[1:] = np.any(keys[1:] != keys[:-1], axis=1)
        starts = np.flatnonzero(change)
        self._start = starts
        self._end = np.append(starts[1:], len(keys))
        meta = wide.select("name", "decision", "tenor", "label", "expiry", "right", "strike", "ric")
        rows = meta[starts.tolist()].iter_rows()
        self.contracts: list[Contract] = [Contract(family, *r) for r in rows]
        self.index: dict[SlotKey, int] = {
            (c.name, c.decision, c.tenor, c.label): i for i, c in enumerate(self.contracts)
        }
        self._day: Ints = np.array([d.toordinal() for d in wide["day"].to_list()], dtype=np.int64)
        self._cols: dict[str, Floats] = {
            short: wide[f].cast(pl.Float64).fill_null(np.nan).to_numpy()
            for f, short in FIELDS.items()
        }

    def slot(self, key: SlotKey) -> int | None:
        return self.index.get(key)

    def quote(self, slot: int, day: date) -> Quote | None:
        lo, hi = int(self._start[slot]), int(self._end[slot])
        o = day.toordinal()
        i = lo + int(np.searchsorted(self._day[lo:hi], o))
        if i >= hi or self._day[i] != o:
            return None
        c = self._cols
        return Quote(c["bid"][i], c["ask"][i], c["mid"][i], c["iv"][i], c["oi"][i], c["delta"][i])

    def days(self, slot: int) -> list[date]:
        lo, hi = int(self._start[slot]), int(self._end[slot])
        return [date.fromordinal(int(o)) for o in self._day[lo:hi]]

    def decisions(self) -> list[date]:
        return sorted({c.decision for c in self.contracts})

    def by_decision(self) -> dict[date, list[int]]:
        out: dict[date, list[int]] = {}
        for i, c in enumerate(self.contracts):
            out.setdefault(c.decision, []).append(i)
        return out


def panel_files(family: str) -> list[Path]:
    return sorted((CACHE / family).glob("*.parquet"))


@cache
def load_panel(family: str) -> Panel:
    files = panel_files(family) + (panel_files("eventwings") if family == "events" else [])
    if not files:
        raise FileNotFoundError(f"no {family} panel in {CACHE.as_posix()}; run the pull first")
    return Panel(family, pl.concat([pl.read_parquet(f) for f in files]))


@final
@dataclass(frozen=True, slots=True)
class Market:
    """Closes and calendars. `close[name]` is the unadjusted close (strikes' units); `factor[name]`
    is unadjusted ÷ adjusted (it changes on a split); `ret[name]` is the split-adjusted daily log
    return. SPX, VIX, VIX3M, SPXTR and TBILL3M come from CORP's cache."""

    sessions: list[date]
    close: dict[str, dict[date, float]]
    factor: dict[str, dict[date, float]]
    dividends: dict[str, list[tuple[date, float]]]
    earnings: dict[str, list[date]]
    index_series: dict[str, dict[date, float]]

    def session_index(self) -> dict[date, int]:
        return {d: i for i, d in enumerate(self.sessions)}


@cache
def load_market() -> Market:
    corp = pl.read_parquet(CORP_UNDERLYING)
    days: list[date] = corp["day"].to_list()
    series = {
        c: _series(days, corp[c].to_list())
        for c in ("SPX", "VIX", "VIX3M", "SPXTR", "TBILL3M", "SPY")
    }
    close: dict[str, dict[date, float]] = {"SPX": series["SPX"]}
    factor: dict[str, dict[date, float]] = {"SPX": dict.fromkeys(series["SPX"], 1.0)}
    under = pl.read_parquet(UNDERLYING)
    for (ticker,), g in under.group_by(["ticker"]):
        name = str(ticker)
        d = g["day"].to_list()
        close[name] = dict(zip(d, g["close"].to_list(), strict=True))
        factor[name] = {
            k: (u / a if a else 1.0)
            for k, u, a in zip(d, g["close"].to_list(), g["close_adj"].to_list(), strict=True)
        }
    divs: dict[str, list[tuple[date, float]]] = {}
    for t, d, a in pl.read_parquet(DIVIDENDS).select("ticker", "ex_date", "amount").iter_rows():
        divs.setdefault(t, []).append((d, a))
    earn: dict[str, list[date]] = {}
    for t, d in pl.read_parquet(EARNINGS).select("ticker", "report_date").iter_rows():
        earn.setdefault(t, []).append(d)
    return Market(days, close, factor, divs, {k: sorted(v) for k, v in earn.items()}, series)


def _series(days: Iterable[date], values: Iterable[float | None]) -> dict[date, float]:
    return {d: float(v) for d, v in zip(days, values, strict=True) if v is not None}
