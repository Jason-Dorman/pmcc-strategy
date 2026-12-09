"""Each name's market inputs for the runs (SPEC §3.1, §5.4), from the caches only.

- `close`: the unadjusted close (strikes, settlement and fills are in these prices).
- `r`: CORP's 3-month T-bill on the day (or the last before it), as a fraction.
- `q`: trailing 12-month dividends ÷ the close; XSP takes SPY's (an index has no dividends of its
  own, but its level does: SPEC §3.1).
- `dividends`: ex-date → amount per share (ORD's).
- `spinoff`: ex-date → the cash value per share credited at a spin-off (§5.4): the previous close
  × (1 − 1 / the adjustment ratio's jump), read where ORD's adjusted and unadjusted closes break.
"""

import bisect
from dataclasses import dataclass
from datetime import date, timedelta
from functools import cache
from typing import final

import polars as pl

from research.greek_portfolio_construction.phase2 import sources

SPINOFF_JUMP = 1.01  # an adjustment-ratio jump this large is a corporate action, not rounding


@final
@dataclass(frozen=True, slots=True)
class Inputs:
    name: str
    days: tuple[date, ...]
    close: tuple[float, ...]
    adjusted: tuple[float, ...]
    r: tuple[float, ...]
    q: tuple[float, ...]
    dividends: dict[date, float]
    spinoff: dict[date, float]

    def index(self, day: date) -> int:
        """The position of `day`, or of the last session before it."""
        return bisect.bisect_right(self.days, day) - 1

    def close_on(self, day: date) -> float | None:
        i = self.index(day)
        return self.close[i] if i >= 0 and self.days[i] == day else None


@cache
def tbill() -> tuple[tuple[date, ...], tuple[float, ...]]:
    f = pl.read_parquet(sources.CORP / "underlying.parquet").select("day", "TBILL3M")
    f = f.drop_nulls().sort("day")
    return tuple(f["day"].to_list()), tuple(v / 100 for v in f["TBILL3M"].to_list())


def rate_on(day: date) -> float:
    days, values = tbill()
    i = bisect.bisect_right(days, day) - 1
    return values[max(i, 0)]


@cache
def dividend_table() -> pl.DataFrame:
    return pl.read_parquet(sources.ORD / "dividends.parquet")


def dividends_of(name: str) -> dict[date, float]:
    if name == "XSP":
        return {}
    rows = dividend_table().filter(pl.col("ticker") == name)
    out: dict[date, float] = {}
    for d, a in rows.select("ex_date", "amount").iter_rows():
        out[d] = out.get(d, 0.0) + float(a)
    return out


def trailing_yield(
    divs: dict[date, float], days: tuple[date, ...], close: tuple[float, ...]
) -> list[float]:
    ex = sorted(divs)
    out: list[float] = []
    for d, c in zip(days, close, strict=True):
        lo = bisect.bisect_right(ex, d - timedelta(days=365))
        hi = bisect.bisect_right(ex, d)
        out.append(sum(divs[e] for e in ex[lo:hi]) / c if c > 0 else 0.0)
    return out


def spinoffs(name: str) -> dict[date, float]:
    if name in ("XSP", "SOFI"):
        return {}
    u = pl.read_parquet(sources.ORD / "underlying.parquet").filter(pl.col("ticker") == name)
    u = u.drop_nulls().sort("day")
    days, close, adj = u["day"].to_list(), u["close"].to_list(), u["close_adj"].to_list()
    out: dict[date, float] = {}
    for i in range(1, len(days)):
        jump = (adj[i] / close[i]) / (adj[i - 1] / close[i - 1])
        if jump > SPINOFF_JUMP:
            out[days[i]] = close[i - 1] * (1 - 1 / jump)
    return out


@cache
def load(name: str) -> Inputs:
    c = sources.closes(name)
    divs = dividends_of(name)
    if name == "XSP":
        spy = load("SPY")
        q = [spy.q[max(spy.index(d), 0)] for d in c.days]
    else:
        q = trailing_yield(divs, c.days, c.close)
    return Inputs(
        name,
        c.days,
        c.close,
        c.adjusted,
        tuple(rate_on(d) for d in c.days),
        tuple(q),
        divs,
        spinoffs(name),
    )
