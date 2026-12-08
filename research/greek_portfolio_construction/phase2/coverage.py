"""What the existing caches already cover for Phase 2 (DATA_PLAN §1, §2). No network.

- `underlyings()`: each name's cached closes, first and last day.
- `ord_panels()`: ORD's ~30- and ~60-day contracts per name (fixed moneyness: ATM and ±5%).
- `xsp_spreads()`: per year, the share of CORP's XSP decisions whose band holds a two-sided
  ~0.20-delta short put (and call) with a two-sided wing $5 further out.
"""

import math
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from typing import final

import polars as pl

from research.greek_portfolio_construction import bsm
from research.greek_portfolio_construction.phase2 import sources

XSP_WIDTH = 5.0
TARGET_DELTA = 0.20


@final
@dataclass(frozen=True, slots=True)
class Underlying:
    name: str
    source: str
    first: date
    last: date
    sessions: int


def underlyings(names: Iterable[str]) -> list[Underlying]:
    src = {"XSP": "CORP underlying", "SOFI": "GPC Phase 1 bars"}
    out: list[Underlying] = []
    for n in names:
        c = sources.closes(n)
        out.append(Underlying(n, src.get(n, "ORD underlying"), c.first, c.last, len(c.days)))
    return out


def ord_panels(index: pl.DataFrame) -> pl.DataFrame:
    """Per name and tenor: contracts, decisions, the first and last decision, the labels."""
    if index.is_empty():
        return index
    return (
        index.group_by("name", "tenor")
        .agg(
            pl.len().alias("contracts"),
            pl.col("first_decision").n_unique().alias("decisions"),
            pl.col("first_decision").min().alias("from"),
            pl.col("first_decision").max().alias("to"),
            pl.col("label").unique().sort().str.join(" ").alias("labels"),
        )
        .sort("name", "tenor")
    )


def _decision_quotes(year: int) -> pl.DataFrame:
    x = pl.read_parquet(sources.CORP / "XSP" / f"{year}.parquet")
    day = x.filter(pl.col("day") == pl.col("decision"))
    wide = day.pivot(on="field", index=["decision", "expiry", "right", "strike"], values="value")
    return wide.filter(
        (pl.col("BID") > 0) & (pl.col("ASK") >= pl.col("BID")) & pl.col("IMP_VOLT").is_not_null()
    )


Quote = tuple[int, float, float]  # (calendar days to expiry, strike, implied vol as a fraction)


def side_ok(quotes: list[Quote], spot: float, r: float, right: bsm.Right) -> bool:
    """A two-sided short with model |delta| nearest 0.20, and a two-sided wing one width out."""
    if not quotes:
        return False

    def gap(q: Quote) -> float:
        g = bsm.greeks(right, spot, q[1], max(q[0], 1) / 365, r, 0.0, q[2])
        return abs(abs(g.delta) - TARGET_DELTA)

    k = min(quotes, key=gap)[1]
    wing = k - XSP_WIDTH if right is bsm.Right.PUT else k + XSP_WIDTH
    return any(math.isclose(wing, q[1]) for q in quotes)


def _quotes(g: pl.DataFrame, right: bsm.Right) -> list[Quote]:
    rows = g.filter(pl.col("right") == right.value).select(
        (pl.col("expiry") - pl.col("decision")).dt.total_days(), "strike", pl.col("IMP_VOLT") / 100
    )
    return [(int(d), float(k), float(v)) for d, k, v in rows.iter_rows()]


def xsp_spreads(years: Iterable[int]) -> pl.DataFrame:
    """Per year: decisions, and the shares with an executable put side, call side and both."""
    u = pl.read_parquet(sources.CORP / "underlying.parquet")
    spot = dict(zip(u["day"].to_list(), u["XSP"].to_list(), strict=True))
    rate = dict(zip(u["day"].to_list(), u["TBILL3M"].to_list(), strict=True))
    out: list[dict[str, object]] = []
    for year in years:
        q = _decision_quotes(year)
        n = puts = calls = both = 0
        for (decision,), g in q.group_by("decision"):
            s, r = spot.get(decision), rate.get(decision)
            if s is None or r is None:
                continue
            n += 1
            p_ok = side_ok(_quotes(g, bsm.Right.PUT), s, r / 100, bsm.Right.PUT)
            c_ok = side_ok(_quotes(g, bsm.Right.CALL), s, r / 100, bsm.Right.CALL)
            puts, calls, both = puts + p_ok, calls + c_ok, both + (p_ok and c_ok)
        out.append(
            {"year": year, "decisions": n, "put_side": puts, "call_side": calls, "condor": both}
        )
    return pl.DataFrame(out)
