"""Phase 2's cached inputs (DATA_PLAN §1): closes, sessions, and the ORD and CORP option panels.

Reads the gitignored caches only; never the network.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from functools import cache
from pathlib import Path
from typing import Any, final

import polars as pl
import yaml

from pmcc.thesis.calendar import load_thesis_calendar

HERE = Path(__file__).resolve().parent
CONFIG = HERE / "config.yaml"
ROOT = HERE.parents[2]
DATA = ROOT / "data_cache"
ORD = DATA / "ord"
CORP = DATA / "corp"
GPC = DATA / "gpc"
ORD_FAMILIES = ("etf", "stocks")


@cache
def config(path: Path = CONFIG) -> dict[str, Any]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


@final
@dataclass(frozen=True, slots=True)
class Closes:
    """A name's daily closes: unadjusted (strikes are listed on these) and adjusted (returns)."""

    days: tuple[date, ...]
    close: tuple[float, ...]
    adjusted: tuple[float, ...]

    @property
    def first(self) -> date:
        return self.days[0]

    @property
    def last(self) -> date:
        return self.days[-1]


def _closes(frame: pl.DataFrame) -> Closes:
    f = frame.drop_nulls().sort("day")
    return Closes(
        tuple(f["day"].to_list()), tuple(f["close"].to_list()), tuple(f["adjusted"].to_list())
    )


def closes(name: str) -> Closes:
    """ORD's closes for its names; Phase 1's bars for SOFI; CORP's index level for XSP."""
    if name == "XSP":
        f = pl.read_parquet(CORP / "underlying.parquet").select("day", pl.col("XSP").alias("close"))
        return _closes(f.with_columns(pl.col("close").alias("adjusted")))
    if name == "SOFI":
        bars = pl.read_parquet(GPC / "bars.parquet").filter(
            (pl.col("ric") == "SOFI.O") & (pl.col("field") == "TRDPRC_1")
        )
        f = bars.select(pl.col("bar_start").cast(pl.Date).alias("day"), pl.col("value"))
        return _closes(f.select("day", close="value", adjusted="value"))
    u = pl.read_parquet(ORD / "underlying.parquet").filter(pl.col("ticker") == name)
    return _closes(u.select("day", "close", adjusted="close_adj"))


@cache
def sessions(first: date, last: date) -> tuple[date, ...]:
    """NYSE sessions from `first` to `last`, inclusive (2014 to 2027)."""
    return tuple(s.day for s in load_thesis_calendar().sessions(first, last))


def ord_index(names: Iterable[str]) -> pl.DataFrame:
    """ORD's contracts for `names`: name, expiry, right, strike, tenor, label, first and last day
    with any bar, across every year file of the ETF and stock panels."""
    wanted = list(names)
    paths = [p for fam in ORD_FAMILIES for p in sorted((ORD / fam).glob("*.parquet"))]
    frames = [
        pl.scan_parquet(p)
        .filter(pl.col("name").is_in(wanted))
        .select("name", "tenor", "label", "expiry", "right", "strike", "decision", "day")
        for p in paths
    ]
    if not frames:
        return pl.DataFrame()
    return (
        pl.concat(frames)
        .group_by("name", "expiry", "right", "strike")
        .agg(
            pl.col("tenor").first(),
            pl.col("label").first(),
            pl.col("decision").min().alias("first_decision"),
            pl.col("day").min().alias("first_day"),
            pl.col("day").max().alias("last_day"),
        )
        .collect()
    )


def corp_index() -> pl.DataFrame:
    """CORP's XSP contracts in `ord_index`'s columns (CORP's weekly 28-35-day bands)."""
    frames = [
        pl.scan_parquet(p).select("expiry", "right", "strike", "decision", "day")
        for p in sorted((CORP / "XSP").glob("*.parquet"))
    ]
    return (
        pl.concat(frames)
        .group_by("expiry", "right", "strike")
        .agg(
            pl.col("decision").min().alias("first_decision"),
            pl.col("day").min().alias("first_day"),
            pl.col("day").max().alias("last_day"),
        )
        .with_columns(name=pl.lit("XSP"), tenor=pl.lit("corp"), label=pl.lit(""))
        .collect()
    )


def cached_index(names: Iterable[str]) -> pl.DataFrame:
    """Every cached contract Phase 2 can reuse: ORD's panels, and CORP's XSP when XSP is asked."""
    wanted = list(names)
    ord_part = ord_index(n for n in wanted if n != "XSP")
    if "XSP" not in wanted:
        return ord_part
    corp = corp_index().select(ord_part.columns) if not ord_part.is_empty() else corp_index()
    return pl.concat([ord_part, corp], how="vertical_relaxed")


@final
@dataclass(frozen=True, slots=True)
class Calibration:
    """What one cached contract-session costs: rows and bytes, measured on ORD's panels."""

    rows_per_contract_session: float
    bytes_per_row: float


def calibration() -> Calibration:
    rows = sessions_seen = size = 0
    for fam in ORD_FAMILIES:
        for path in sorted((ORD / fam).glob("*.parquet")):
            f = pl.scan_parquet(path).select("ric", "day")
            rows += f.select(pl.len()).collect().item()
            sessions_seen += f.unique().select(pl.len()).collect().item()
            size += path.stat().st_size
    return Calibration(rows / sessions_seen, size / rows)
