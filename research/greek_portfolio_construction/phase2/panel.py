"""Each name's daily option quotes, from every cache that holds them, with IV and Greeks.

Sources, in order of preference when two hold the same contract-day (all are LSEG's daily bars):
the staged pulls and the top-up (`data_cache/gpc2/step1/`, `step2/`, `step3/`, `topup/r*/`;
GP-23 §4, GP-26), the hourly window's daily bars
(`data_cache/gpc2/hourly/daily/`), ORD's panels and CORP's XSP chains. A contract is keyed by its
root as well as its terms: T1 and PFE1 (the spin-offs' adjusted contracts) are not T and PFE, and
their rows from the ex-date on are dropped, since their deliverable then includes the spun-off
shares (GP-23 §6).

The result is derived, so it is rebuilt freely: `data_cache/gpc2/panel/{name}.parquet`.
"""

from datetime import date
from pathlib import Path

import numpy as np
import polars as pl

from research.greek_portfolio_construction.phase2 import inputs as inp
from research.greek_portfolio_construction.phase2 import sources, vbsm
from research.greek_portfolio_construction.phase2.stage0 import root_of
from research.greek_portfolio_construction.phase2.step1 import SPINOFFS, STEPS

PANEL = sources.DATA / "gpc2" / "panel"
GPC2 = sources.DATA / "gpc2"
HOURLY_DAILY = sources.DATA / "gpc2" / "hourly"  # its daily/ and stage T's basis/*/daily/
FIELDS = {
    "BID": "bid",
    "ASK": "ask",
    "TRDPRC_1": "last",
    "OPINT_1": "oi",
    "IMP_VOLT": "lseg_iv",
    "DELTA": "lseg_delta",
}
KEYS = ["root", "expiry", "right", "strike", "day"]
LONG = {
    "root": pl.String(),
    "expiry": pl.Date(),
    "right": pl.String(),
    "strike": pl.Float64(),
    "day": pl.Date(),
    "field": pl.String(),
    "value": pl.Float64(),
    "source": pl.Int8(),
}


def _scan(paths: list[Path], name: str, root: str | None, source: int) -> list[pl.LazyFrame]:
    out: list[pl.LazyFrame] = []
    for p in paths:
        f = pl.scan_parquet(p)
        cols = f.collect_schema().names()
        if "expiry" not in cols:
            continue  # a month asked whose contracts all missed: its sidecar keeps the misses
        if "name" in cols:
            f = f.filter(pl.col("name") == name)
        day = pl.col("bar_start").cast(pl.Date) if "bar_start" in cols else pl.col("day")
        root_col = pl.col("root") if "root" in cols else pl.lit(root)
        out.append(
            f.select(
                root_col.alias("root"),
                "expiry",
                "right",
                "strike",
                day.alias("day"),
                "field",
                "value",
                pl.lit(source, pl.Int8).alias("source"),
            ).cast(LONG)  # pyright: ignore[reportArgumentType]
        )
    return out


def long_rows(name: str) -> pl.DataFrame:
    root = root_of(name)
    years = [p for s in STEPS for p in sorted((GPC2 / s).glob("*.parquet")) if p.stem.isdigit()]
    years += sorted(p for p in (GPC2 / "topup").glob("r*/*.parquet") if p.stem.isdigit())
    frames = _scan(years, name, None, 0)
    frames += _scan(sorted(HOURLY_DAILY.glob("**/daily/*.parquet")), name, root, 1)
    if name == "XSP":
        frames += _scan(sorted((sources.CORP / "XSP").glob("*.parquet")), name, "XSP", 3)
    else:
        ord_paths = [
            p for fam in sources.ORD_FAMILIES for p in sorted((sources.ORD / fam).glob("*.parquet"))
        ]
        frames += _scan(ord_paths, name, root, 2)
    return pl.concat(frames).collect()


def wide(rows: pl.DataFrame) -> pl.DataFrame:
    best = rows.filter(pl.col("field").is_in(list(FIELDS))).sort("source")
    best = best.unique(subset=[*KEYS, "field"], keep="first")
    w = best.pivot(on="field", index=KEYS, values="value", aggregate_function="first")
    for f in FIELDS:
        if f not in w.columns:
            w = w.with_columns(pl.lit(None, pl.Float64).alias(f))
    return w.rename(FIELDS)


def _drop_after_spinoff(w: pl.DataFrame, name: str) -> pl.DataFrame:
    spin = SPINOFFS.get(name)
    if spin is None:
        return w
    ex, adjusted = spin
    return w.filter(~((pl.col("root") == adjusted) & (pl.col("day") >= ex)))


def build(name: str) -> pl.DataFrame:
    x = inp.load(name)
    market = pl.DataFrame(
        {"day": x.days, "spot": x.close, "r": x.r, "q": x.q},
        schema={"day": pl.Date(), "spot": pl.Float64(), "r": pl.Float64(), "q": pl.Float64()},
    )
    w = _drop_after_spinoff(wide(long_rows(name)), name).join(market, on="day", how="inner")
    w = w.with_columns(
        ((pl.col("expiry") - pl.col("day")).dt.total_days() / 365).alias("t"),
        pl.when((pl.col("bid") > 0) & (pl.col("ask") >= pl.col("bid")))
        .then((pl.col("bid") + pl.col("ask")) / 2)
        .otherwise(None)
        .alias("mid"),
    )
    call = (w["right"] == "C").to_numpy()
    arr = {
        c: w[c].fill_null(np.nan).to_numpy().astype(float)
        for c in ("mid", "spot", "strike", "t", "r", "q")
    }
    iv = vbsm.implied_vol(
        call, arr["mid"], arr["spot"], arr["strike"], arr["t"], arr["r"], arr["q"]
    )
    delta, gamma, theta, vega = vbsm.greeks(
        call, arr["spot"], arr["strike"], arr["t"], arr["r"], arr["q"], iv
    )
    return w.with_columns(
        pl.Series("iv", iv).fill_nan(None),
        pl.Series("delta", delta).fill_nan(None),
        pl.Series("gamma", gamma).fill_nan(None),
        pl.Series("theta", theta).fill_nan(None),
        pl.Series("vega", vega).fill_nan(None),
    ).sort("day", "expiry", "right", "strike")


def path(name: str) -> Path:
    return PANEL / f"{name}.parquet"


def load(name: str, rebuild: bool = False) -> pl.DataFrame:
    p = path(name)
    if rebuild or not p.exists():
        PANEL.mkdir(parents=True, exist_ok=True)
        build(name).write_parquet(p)
    return pl.read_parquet(p)


def first_day(frame: pl.DataFrame) -> date | None:
    return None if frame.is_empty() else frame["day"].min()  # pyright: ignore[reportReturnType]
