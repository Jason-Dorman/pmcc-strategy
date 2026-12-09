"""SPEC §2's underlying measures (`results/underlyings.csv`): the stock, its events, its chain on
the snapshot day, and its history in the caches. No network."""

import math
import statistics
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

from research.greek_portfolio_construction import market
from research.greek_portfolio_construction.bsm import Right
from research.greek_portfolio_construction.chain import Chain, Priced, nearest_delta, nearest_strike
from research.greek_portfolio_construction.universe import BY_TICKER, MARKET

ROOT = market.ROOT
ORD = ROOT / "data_cache" / "ord"
HOURLY = {"NVDA", "QQQ", "TSLA"}  # data_cache/{SYM}/chains, 2026 (the PMCC and the wheel)
YEARS_3 = 756


def _round(x: float | None, n: int = 4) -> float | None:
    return None if x is None or (isinstance(x, float) and math.isnan(x)) else round(x, n)


# --- the stock ---------------------------------------------------------------------------------


def stock_measures(
    name: str, closes: dict[date, float], volume: dict[date, float], spy: dict[date, float]
) -> dict[str, Any]:
    c = list(closes.values())
    rets = np.diff(np.log(np.asarray(c[-(YEARS_3 + 1) :], dtype=float)))
    vols = list(volume.values())[-60:]
    price = c[-1]
    b, corr = market.beta(closes, spy, YEARS_3) if name != MARKET else (1.0, 1.0)
    hv60 = market.realized_vol(c, 60)
    return {
        "price": price,
        "contract_notional": price * 100,
        "adv_shares_60d": statistics.fmean(vols) if vols else None,
        "adv_dollars_60d": statistics.fmean(vols) * price if vols else None,
        "hv20": market.realized_vol(c, 20),
        "hv60": hv60,
        "hv252": market.realized_vol(c, 252),
        "beta_spy_3y": b,
        "corr_spy_3y": corr,
        "worst_1d_since_2020_12": market.worst_move(c, 1),
        "worst_5d_since_2020_12": market.worst_move(c, 5),
        "days_abs_move_over_5pct_3y": int(np.sum(np.abs(np.exp(rets) - 1) > 0.05)),
        "first_bar": next(iter(closes)),
    }


def event_measures(
    name: str, day: date, spot: float, divs: pl.DataFrame, earnings: pl.DataFrame, t30: date | None
) -> dict[str, Any]:
    payer = MARKET if BY_TICKER[name].is_index else name
    ex = market.next_ex_date(divs, payer, day)
    rows = earnings.filter(pl.col("ticker") == name).sort("report_date")
    dates: list[date] = rows["report_date"].to_list()
    last_year = [d for d in dates if day - timedelta(days=365) < d <= day]
    nxt = _next_earnings(dates, day)
    return {
        "dividend_yield_ttm": market.dividend_yield(divs, payer, day, spot)
        if name != "XSP"
        else 0.0,
        "next_ex_div_est": ex,
        "ex_div_before_t30": ex is not None and t30 is not None and ex <= t30,
        "earnings_last_12m": len(last_year) if not BY_TICKER[name].is_fund else 0,
        "next_earnings_est": nxt,
        "earnings_before_t30": nxt is not None and t30 is not None and nxt <= t30,
    }


def _next_earnings(dates: list[date], day: date) -> date | None:
    ahead = [d for d in dates if d > day]
    if ahead:
        return ahead[0]
    if len(dates) < 4:
        return None
    nxt = dates[-1] + timedelta(days=91)
    while nxt <= day:
        nxt += timedelta(days=91)
    return nxt


# --- the chain ---------------------------------------------------------------------------------


def _atm(chain: Chain, tenor: str, right: Right) -> Priced | None:
    expiry = chain.tenor(tenor)
    return None if expiry is None else nearest_strike(chain.at(expiry, right), chain.spot)


def _step(
    chain: Chain, tenor: str, right: Right, base: Priced | None, outward: int
) -> float | None:
    """The smallest listed gap from `base` outward: the strike step there (SPEC §4.3)."""
    expiry = chain.tenor(tenor)
    if base is None or expiry is None:
        return None
    k = base.quote.strike
    gaps = [outward * (p.quote.strike - k) for p in chain.at(expiry, right)]
    gaps = [g for g in gaps if g > 1e-9]
    return round(min(gaps), 4) if gaps else None


def chain_measures(chain: Chain, listed: list[date], weeklies: list[date]) -> dict[str, Any]:
    out: dict[str, Any] = {
        "expiries_listed_of_asked": len(listed),
        "weeklies_listed": sum(e in listed for e in weeklies),
    }
    for tenor in ("T7", "T30", "T60", "T90", "T180", "LEAP"):
        expiry = chain.tenor(tenor)
        out[f"{tenor}_expiry"] = expiry
        out[f"{tenor}_dte"] = None if expiry is None else (expiry - chain.day).days
        call = _atm(chain, tenor, Right.CALL)
        out[f"{tenor}_atm_spread_pct"] = _round(call.quote.spread_pct if call else None)
        out[f"{tenor}_atm_spread_pct_daily"] = _round(call.quote.daily_spread_pct if call else None)
        out[f"{tenor}_atm_iv"] = _round(call.iv if call else None)
    out |= _t30(chain)
    out |= _leap(chain)
    return out


def _t30(chain: Chain) -> dict[str, Any]:
    call = _atm(chain, "T30", Right.CALL)
    expiry = chain.tenor("T30")
    puts = [] if expiry is None else chain.at(expiry, Right.PUT)
    put = nearest_delta(puts, 0.30, otm_spot=chain.spot)
    return {
        "T30_atm_oi": call.quote.open_interest if call else None,
        "T30_atm_volume": _round(call.quote.volume if call else None, 1),
        "T30_put30_strike": put.quote.strike if put else None,
        "T30_put30_spread_pct": _round(put.quote.spread_pct if put else None),
        "T30_put30_oi": put.quote.open_interest if put else None,
        "T30_put30_csp_collateral": put.quote.strike * 100 if put else None,
        "T30_step_near_put30": _step(chain, "T30", Right.PUT, put, -1),
    }


def _leap(chain: Chain) -> dict[str, Any]:
    tenor = "LEAP" if chain.tenor("LEAP") else "T180"
    expiry = chain.tenor(tenor)
    calls = [] if expiry is None else chain.at(expiry, Right.CALL)
    deep = nearest_delta(calls, 0.80)
    return {
        "deep_itm_tenor": tenor if deep else None,
        "deep_itm_strike": deep.quote.strike if deep else None,
        "deep_itm_delta": _round(deep.greeks.delta if deep and deep.greeks else None),
        "deep_itm_spread_pct": _round(deep.quote.spread_pct if deep else None),
        "deep_itm_oi": deep.quote.open_interest if deep else None,
        "deep_itm_ask_x100": deep.quote.ask * 100 if deep and deep.quote.ask else None,
        "deep_itm_step": _step(chain, tenor, Right.CALL, deep, 1),
    }


# --- history in the caches ---------------------------------------------------------------------


def ord_history() -> pl.DataFrame:
    """Per ORD name: its panels' years, the median ATM ~30-day spread (all, and the last 12
    months), and IV against the realized vol of the next 21 sessions (SPEC §4.1)."""
    frames: list[pl.DataFrame] = []
    for family in ("etf", "stocks"):
        for path in sorted((ORD / family).glob("[0-9]*.parquet")):
            panel = pl.read_parquet(path).filter(
                (pl.col("tenor") == "m1")
                & pl.col("label").is_in(["C+0", "P+0"])
                & (pl.col("day") == pl.col("decision"))
                & pl.col("field").is_in(["BID", "ASK"])
            )
            frames.append(panel.select("name", "decision", "ric", "field", "value"))
    rows = pl.concat(frames).pivot(
        on="field", index=["name", "decision", "ric"], values="value", aggregate_function="first"
    )
    rows = rows.filter((pl.col("BID") > 0) & (pl.col("ASK") >= pl.col("BID"))).with_columns(
        ((pl.col("ASK") - pl.col("BID")) / ((pl.col("ASK") + pl.col("BID")) / 2)).alias("sp")
    )
    last = rows["decision"].max()
    assert isinstance(last, date)
    recent = rows.filter(pl.col("decision") > last - timedelta(days=365))
    spreads = rows.group_by("name").agg(
        pl.col("decision").min().dt.year().alias("ord_first_year"),
        pl.col("decision").max().alias("ord_last_decision"),
        pl.col("sp").median().alias("ord_atm30_spread_median_all"),
    )
    spreads = spreads.join(
        recent.group_by("name").agg(pl.col("sp").median().alias("ord_atm30_spread_median_12m")),
        on="name",
        how="left",
    )
    return spreads.join(vrp(), on="name", how="left")


def vrp(
    paths: tuple[Path, ...] = (
        ORD / "derived" / "etf_units.parquet",
        ORD / "derived" / "stocks_units.parquet",
    ),
) -> pl.DataFrame:
    """ATM ~30-day IV at each ORD decision against the realized vol of the 21 sessions after it."""
    ivs = pl.concat([pl.read_parquet(p).select("name", "decision", "f_iv") for p in paths])
    ivs = ivs.unique(["name", "decision"]).drop_nulls("f_iv").filter(pl.col("f_iv").is_not_nan())
    ivs = ivs.sort("name", "decision")  # `unique` doesn't keep order: sum in a fixed one
    under = pl.read_parquet(ORD / "underlying.parquet")
    out: list[dict[str, Any]] = []
    for name in ivs["name"].unique().to_list():
        closes = under.filter(pl.col("ticker") == name).sort("day")
        days: list[date] = closes["day"].to_list()
        px = np.log(closes["close_adj"].to_numpy())
        index = {d: i for i, d in enumerate(days)}
        gaps: list[float] = []
        for decision, iv in (
            ivs.filter(pl.col("name") == name).select("decision", "f_iv").iter_rows()
        ):
            i = index.get(decision)
            if i is None or i + 21 >= len(px):
                continue
            rv = float(np.std(np.diff(px[i : i + 22]), ddof=1) * math.sqrt(252))
            gaps.append(float(iv) - rv)
        if gaps:
            arr = np.asarray(gaps)
            out.append(
                {
                    "name": name,
                    "vrp_obs": len(gaps),
                    "vrp_mean": float(arr.mean()),
                    "vrp_share_iv_above_rv": float((arr > 0).mean()),
                    "vrp_p05": float(np.quantile(arr, 0.05)),
                }
            )
    return pl.DataFrame(out)


def coverage(name: str, ord_names: set[str], depth: dict[str, dict[str, bool]]) -> dict[str, Any]:
    caches: list[str] = []
    if name in ord_names:
        caches.append("ORD daily 2018-2026")
    if name == "XSP":
        caches.append("CORP weekly chains 2018-2026")
    if name in HOURLY:
        caches.append("hourly chains 2026")
    got = depth.get(name, {})
    return {
        "history_caches": "; ".join(caches) or "none",
        "depth_dec2024_answered": got.get("2024-12-20"),
        "depth_dec2021_answered": got.get("2021-12-17"),
    }
