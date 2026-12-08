"""GPC-01's bounded LSEG snapshot (SPEC §4.2): bars, a field check, dividends and earnings,
expiry discovery, the strike grid, wings and history depth.

Everything lands under the gitignored `data_cache/gpc/`, a file per part, each written once and
never overwritten; a rerun skips what is kept, so the pull resumes. An outage raises before the
part in progress writes anything (CLAUDE.md › LSEG: an outage is never "no data").
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from itertools import pairwise
from pathlib import Path
from typing import Any, final

import polars as pl

from pmcc.data.fetch import BarRequest, RicsResult, fetch_rics
from pmcc.data.provider import HistoryProvider, Interval, ProviderOutageError
from research.conditional_option_risk_pricing.data_acquisition import wide
from research.conditional_option_risk_pricing.pull import write_new
from research.fundamental_transmission.lseg_pull import write_once
from research.greek_portfolio_construction import bsm, market
from research.greek_portfolio_construction import targets as tg
from research.greek_portfolio_construction.bsm import Right
from research.greek_portfolio_construction.settings import Config, expiries, load
from research.greek_portfolio_construction.targets import Target
from research.greek_portfolio_construction.universe import BY_TICKER, MARKET, NAMES

CACHE = market.CACHE
BARS = CACHE / "bars.parquet"
FIELD_CHECK = CACHE / "field_check.json"
DIVIDENDS = CACHE / "dividends.parquet"
EARNINGS = CACHE / "earnings.parquet"
DISCOVERY = CACHE / "discovery.parquet"
GRID = CACHE / "grid.parquet"
WINGS = CACHE / "wings.parquet"
DEPTH = CACHE / "depth.parquet"
DEPTH_CLOSES = CACHE / "depth_closes.parquet"
CLOSEBAR = CACHE / "closebar.parquet"
# Phase 2's stage 0 (phase2/stage0.py) adds these for P1-4 and P1-7; each is written once.
UNDERLYING_HOURLY = CACHE / "underlying_hourly.parquet"
ADJWINGS = CACHE / "adjwings.parquet"
ADJWINGS_CLOSEBAR = CACHE / "adjwings_closebar.parquet"
CLOSE_FIELDS = ("BID", "ASK")

BAR_FIELDS = ("TRDPRC_1", "HIGH_1", "LOW_1", "ACVOL_UNS")
QUOTED = ("BID", "ASK", "TRDPRC_1")
ROW_SCHEMA = {
    "part": pl.String(),
    "name": pl.String(),
    "tenor": pl.String(),
    "label": pl.String(),
    "expiry": pl.Date(),
    "right": pl.String(),
    "strike": pl.Float64(),
    "ric": pl.String(),
    "day": pl.Date(),
    "field": pl.String(),
    "value": pl.Float64(),
}


@final
@dataclass(slots=True)
class Gathered:
    rows: list[pl.DataFrame] = field(default_factory=list[pl.DataFrame])
    chosen: dict[Target, tuple[float, str]] = field(default_factory=dict[Target, tuple[float, str]])
    requested: int = 0
    answered: int = 0
    error_batches: int = 0

    def frame(self) -> pl.DataFrame:
        if not self.rows:
            return pl.DataFrame(schema=ROW_SCHEMA)
        return pl.concat(self.rows).sort("name", "tenor", "label", "day", "field")


# --- asking ------------------------------------------------------------------------------------


def _quoted_on(series: pl.DataFrame, day: date) -> bool:
    row = wide(series).get(day, {})
    return any(row.get(f) is not None and not math.isnan(row[f]) for f in QUOTED)


def _keep(
    result: RicsResult, asking: dict[str, list[tuple[Target, float]]], day: date, got: Gathered
) -> None:
    for ric, wanted in asking.items():
        if ric not in result.answered:
            continue
        series = result.series(ric)
        if not _quoted_on(series, day):
            continue
        for t, k in wanted:
            if t in got.chosen:
                continue
            got.chosen[t] = (k, ric)
            got.rows.append(
                pl.DataFrame(
                    {
                        "part": t.part,
                        "name": t.name,
                        "tenor": t.tenor,
                        "label": t.label,
                        "expiry": t.expiry,
                        "right": t.right.value,
                        "strike": k,
                        "ric": ric,
                        "day": series["bar_start"],
                        "field": series["field"],
                        "value": series["value"],
                    },
                    schema=ROW_SCHEMA,
                )
            )


def ask(
    provider: HistoryProvider, targets: Sequence[Target], request: BarRequest, day: date
) -> Gathered:
    """Round r asks each open target's r-th strike; a contract quoted on `day` closes it."""
    got = Gathered()
    open_targets = list(targets)
    for turn in range(max((len(t.strikes) for t in targets), default=0)):
        asking: dict[str, list[tuple[Target, float]]] = {}
        for t in open_targets:
            if turn < len(t.strikes):
                k = t.strikes[turn]
                ric = tg.ric(BY_TICKER[t.name].root, t.expiry, t.right, k, t.expired)
                if ric is not None:
                    asking.setdefault(ric, []).append((t, k))
        if not asking:
            break
        result = fetch_rics(provider, list(asking), request)
        got.requested += len(result.requested)
        got.answered += len(result.answered)
        got.error_batches += len(result.errors)
        _keep(result, asking, day, got)
        open_targets = [t for t in open_targets if t not in got.chosen]
        print(f"    round {turn + 1}: {len(asking)} asked, {len(got.chosen)}/{len(targets)} found")
    return got


def sidecar(
    part: str, targets: Sequence[Target], got: Gathered, extra: dict[str, Any]
) -> dict[str, Any]:
    missing = [t for t in targets if t not in got.chosen]
    return {
        "part": part,
        "pulled_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "interval": "daily",
        "targets": len(targets),
        "found": len(got.chosen),
        "missing": sorted(f"{t.name} {t.tenor} {t.label} {t.expiry}" for t in missing),
        "rics": {
            "requested": got.requested,
            "answered": got.answered,
            "error_batches": got.error_batches,
        },
        **extra,
    }


# --- the parts ---------------------------------------------------------------------------------


def spellings() -> dict[str, tuple[str, ...]]:
    return {n.ticker: n.rics for n in NAMES}


def bar_windows(cfg: Config, today: date) -> list[tuple[date, date]]:
    start = date.fromisoformat(str(cfg.section("snapshot")["bars_start"]))
    cuts = [start, date(2023, 1, 1), date(2025, 1, 1), today]
    return list(pairwise(cuts))


def pull_bars(provider: HistoryProvider, cfg: Config, today: date) -> None:
    if BARS.exists():
        return
    rics = [r for rs in spellings().values() for r in rs]
    frames: list[pl.DataFrame] = []
    misses: dict[str, list[str]] = {}
    for start, end in bar_windows(cfg, today):
        result = fetch_rics(provider, rics, BarRequest(BAR_FIELDS, start, end, Interval.DAILY))
        frames.append(result.history.rows)
        misses[start.isoformat()] = sorted(result.misses)
        print(f"  bars {start}: {len(result.answered)} of {len(rics)} spellings answered")
    rows = pl.concat(frames).unique(["bar_start", "ric", "field"]).sort("ric", "bar_start")
    write_new(
        rows,
        BARS,
        {
            "asked": rics,
            "fields": list(BAR_FIELDS),
            "misses": misses,
            "run_date": today.isoformat(),
        },
    )


@final
@dataclass(frozen=True, slots=True)
class Spot:
    """The snapshot session and each name's chosen RIC and close on it."""

    day: date
    rics: dict[str, str]
    closes: dict[str, dict[date, float]]

    def spot(self, name: str) -> float | None:
        return self.closes.get(name, {}).get(self.day)


def spot_state() -> Spot:
    bars = pl.read_parquet(BARS)
    rics = market.chosen_rics(bars, spellings())
    closes = {n: market.series(bars, r) for n, r in rics.items()}
    day = max(closes[MARKET])
    return Spot(day, rics, closes)


def window(cfg: Config, day: date) -> tuple[date, date]:
    return day - timedelta(days=int(cfg.section("snapshot")["window_days"])), day + timedelta(1)


def check_fields(provider: HistoryProvider, cfg: Config, st: Spot) -> None:
    """SPEC §4.2 part 2: does LSEG carry the volume field on daily option bars?"""
    if FIELD_CHECK.exists():
        return
    snap = cfg.section("snapshot")
    base, volume = tuple(snap["option_fields"]), str(snap["volume_field"])
    spot = st.spot(MARKET)
    assert spot is not None
    k = tg.round_to(spot, float(snap["field_check_strike_step"]))
    expiry = expiries(cfg.raw, "monthly")[1]
    ric = tg.ric(MARKET, expiry, Right.CALL, k, expired=False)
    assert ric is not None
    start, end = window(cfg, st.day)
    outcome = "answered"
    try:
        res = fetch_rics(provider, [ric], BarRequest((*base, volume), start, end, Interval.DAILY))
        values = res.series(ric).filter(pl.col("field") == volume).drop_nulls("value").height
    except ProviderOutageError as exc:
        outcome, values = f"refused: {str(exc)[:300]}", 0
        fetch_rics(provider, [ric], BarRequest(base, start, end, Interval.DAILY))  # outage? raise
    write_once(
        FIELD_CHECK,
        {"ric": ric, "field": volume, "outcome": outcome, "values": values, "carried": values > 0},
    )
    print(f"  field check: {volume} {'carried' if values > 0 else 'not carried'} ({ric})")


def option_fields(cfg: Config) -> tuple[str, ...]:
    import json

    snap = cfg.section("snapshot")
    base = tuple(str(f) for f in snap["option_fields"])
    check = json.loads(FIELD_CHECK.read_text(encoding="utf-8"))
    return (*base, str(snap["volume_field"])) if check["carried"] else base


def pull_reference(reference: Any, st: Spot) -> None:
    from research.option_return_discovery.pull import pull_dividends, pull_earnings

    rics = {n: r for n, r in st.rics.items() if not BY_TICKER[n].is_index}
    if not DIVIDENDS.exists():
        write_new(pull_dividends(reference, rics), DIVIDENDS, {"asked": rics})
        print("  dividends kept")
    if not EARNINGS.exists():
        write_new(pull_earnings(reference, rics), EARNINGS, {"asked": rics})
        print("  earnings dates kept")


def discovery_targets(cfg: Config, st: Spot) -> list[Target]:
    raw = cfg.raw
    every = [*expiries(raw, "weekly"), *expiries(raw, "monthly"), *expiries(raw, "leaps")]
    coarse_from = int(cfg.section("grid")["coarse_from_days"])
    out: list[Target] = []
    for name in st.rics:
        spot = st.spot(name)
        if spot is None:
            continue
        for e in sorted(every):
            coarse = (e - st.day).days >= coarse_from
            strikes = tg.candidates(spot, spot, coarse)
            out.append(Target("discovery", name, "D", "C+0.00", e, Right.CALL, strikes))
    return out


def pull_part(
    provider: HistoryProvider,
    cfg: Config,
    st: Spot,
    part: str,
    path: Path,
    targets: list[Target],
    extra: dict[str, Any],
) -> None:
    if path.exists():
        return
    start, end = window(cfg, st.day)
    request = BarRequest(option_fields(cfg), start, end, Interval.DAILY)
    print(f"  {part}: {len(targets)} targets")
    got = ask(provider, targets, request, st.day)
    side = sidecar(
        part,
        targets,
        got,
        {"snapshot_day": st.day.isoformat(), "fields": list(request.fields), **extra},
    )
    write_new(got.frame(), path, side)


# --- the grid: tenors and vols from discovery ---------------------------------------------------


def quotes_on(frame: pl.DataFrame, day: date) -> pl.DataFrame:
    """One row per (name, tenor, label, expiry, right, strike) with its fields on `day`."""
    on = frame.filter(pl.col("day") == day)
    keys = ["name", "tenor", "label", "expiry", "right", "strike", "ric"]
    return on.pivot(on="field", index=keys, values="value", aggregate_function="first")


def mid_of(row: dict[str, Any]) -> float | None:
    bid, ask_ = row.get("BID"), row.get("ASK")
    if bid is None or ask_ is None or bid <= 0 or ask_ < bid:
        return None
    return 0.5 * (bid + ask_)


@final
@dataclass(frozen=True, slots=True)
class Inputs:
    r: float
    q: dict[str, float]
    hv60: dict[str, float]


def inputs(st: Spot) -> Inputs:
    divs = pl.read_parquet(DIVIDENDS)
    r, _ = market.risk_free(st.day)
    q: dict[str, float] = {}
    hv: dict[str, float] = {}
    for name in st.rics:
        spot = st.spot(name)
        if spot is None:
            continue
        payer = MARKET if BY_TICKER[name].is_index else name
        payer_spot = st.spot(payer) or spot
        q[name] = market.dividend_yield(divs, payer, st.day, payer_spot)
        closes = [c for d, c in st.closes[name].items() if d <= st.day]
        hv[name] = market.realized_vol(closes, 60) or 0.0
    return Inputs(r, q, hv)


def expiry_vols(disc: pl.DataFrame, st: Spot, inp: Inputs) -> dict[tuple[str, date], float]:
    """Each (name, expiry)'s ATM call IV from its discovery mid (SPEC §4.3)."""
    out: dict[tuple[str, date], float] = {}
    for row in quotes_on(disc, st.day).iter_rows(named=True):
        name, expiry = row["name"], row["expiry"]
        spot, mid = st.spot(name), mid_of(row)
        if spot is None or mid is None:
            continue
        t = (expiry - st.day).days / 365
        iv = bsm.implied_vol(Right.CALL, mid, spot, row["strike"], t, inp.r, inp.q[name])
        if iv is not None:
            out[(name, expiry)] = iv
    return out


def listed(disc: pl.DataFrame) -> dict[str, list[date]]:
    out: dict[str, list[date]] = {}
    for name, expiry in disc.select("name", "expiry").unique().iter_rows():
        out.setdefault(name, []).append(expiry)
    return out


def tenor_levels(cfg: Config, tenor: str) -> list[tuple[Right, float]]:
    g = cfg.section("grid")
    if tenor == g["short_tenor"]:
        puts, calls = g["short_puts"], g["short_calls"]
        return [(Right.PUT, z) for z in puts] + [(Right.CALL, z) for z in calls]
    levels = [(Right.PUT, z) for z in g["puts"]] + [(Right.CALL, z) for z in g["calls"]]
    if tenor in g["itm_tenors"]:
        levels += [(Right.CALL, z) for z in g["itm_calls"]]
    return levels


def grid_targets(cfg: Config, st: Spot, disc: pl.DataFrame, inp: Inputs) -> list[Target]:
    vols = expiry_vols(disc, st, inp)
    floor = float(cfg.section("grid")["vol_floor"])
    coarse_from = int(cfg.section("grid")["coarse_from_days"])
    out: list[Target] = []
    for name, exps in listed(disc).items():
        spot = st.spot(name)
        assert spot is not None
        chosen = tg.choose_tenors(exps, st.day, cfg.tenors, cfg.leap_min_days)
        for tenor, expiry in chosen.items():
            days = (expiry - st.day).days
            sigma = vols.get((name, expiry)) or max(inp.hv60.get(name, 0.0), floor)
            for right, z in tenor_levels(cfg, tenor):
                k = tg.z_strike(spot, z, sigma, days)
                strikes = tg.candidates(k, spot, days >= coarse_from)
                out.append(Target("grid", name, tenor, tg.label(right, z), expiry, right, strikes))
    return out


def wing_targets(cfg: Config, st: Spot, grid: pl.DataFrame) -> list[Target]:
    w = cfg.section("wings")
    offsets = tuple(float(o) for o in w["offsets"])
    lo, hi = float(w["min_fraction"]), float(w["max_fraction"])
    wanted = {(w["tenor"], tg.label(Right.PUT, z)): -1 for z in w["put_z"]}
    wanted |= {(w["tenor"], tg.label(Right.CALL, z)): 1 for z in w["call_z"]}
    wanted[("LEAP", tg.label(Right.CALL, float(w["leap_call_z"])))] = 1
    kept = grid.select("name", "tenor", "label", "expiry", "right", "strike").unique()
    out: list[Target] = []
    for name, tenor, lab, expiry, right, strike in kept.iter_rows():
        outward = wanted.get((tenor, lab))
        spot = st.spot(name)
        if outward is None or spot is None:
            continue
        for k in tg.wing_strikes(strike, outward, spot, offsets, lo, hi):
            off = abs(k - strike)
            out.append(Target("wings", name, tenor, f"{lab}w{off:g}", expiry, Right(right), (k,)))
    return out


# --- depth -------------------------------------------------------------------------------------


def pull_depth(provider: HistoryProvider, reference: Any, cfg: Config, st: Spot) -> None:
    if DEPTH.exists():
        return
    rics = list(st.rics.values())
    back = {r: n for n, r in st.rics.items()}
    before = int(cfg.section("expiries")["depth_days_before"])
    closes: list[pl.DataFrame] = []
    frames: list[pl.DataFrame] = []
    sides: list[dict[str, Any]] = []
    for expiry in expiries(cfg.raw, "depth"):
        aim = expiry - timedelta(days=before)
        raw = reference.unadjusted(rics, ["TRDPRC_1"], aim - timedelta(days=10), aim + timedelta(1))
        rows = raw.rows.with_columns(pl.col("ric").replace_strict(back, default=None).alias("name"))
        closes.append(rows)
        table = {n: market.series(rows, r) for n, r in st.rics.items()}
        day = max(table[MARKET])
        found = [
            Target(
                "depth",
                n,
                "H",
                "C+0.00",
                expiry,
                Right.CALL,
                tg.candidates(c[day], c[day], False),
                expired=True,
            )
            for n, c in table.items()
            if day in c
        ]
        request = BarRequest(
            option_fields(cfg), day - timedelta(days=4), day + timedelta(1), Interval.DAILY
        )
        print(f"  depth {expiry}: {len(found)} targets on {day}")
        got = ask(provider, found, request, day)
        frames.append(got.frame())
        sides.append(
            sidecar(
                "depth", found, got, {"expiry": expiry.isoformat(), "decision": day.isoformat()}
            )
        )
    write_new(pl.concat(closes), DEPTH_CLOSES, {"asked": rics})
    write_new(pl.concat(frames), DEPTH, {"samples": sides})


# --- the closing bar (SPEC §4.2 part 8, GP-06) ------------------------------------------------


def snapshot_rics() -> list[str]:
    """Every contract the discovery, grid and wings kept, once."""
    frames = [pl.read_parquet(x).select("ric") for x in (DISCOVERY, GRID, WINGS) if x.exists()]
    return sorted(pl.concat(frames)["ric"].unique().to_list()) if frames else []


def pull_closebar(provider: HistoryProvider, st: Spot) -> None:
    """Each kept contract's hourly bid and ask on the snapshot day: the 15:00 ET bar's final quote
    is the last before the close, where the daily bar's may be a post-close quote (GP-06)."""
    if CLOSEBAR.exists():
        return
    rics = snapshot_rics()
    request = BarRequest(CLOSE_FIELDS, st.day, st.day + timedelta(1), Interval.HOURLY)
    print(f"  closing bar: {len(rics)} contracts, hourly, {st.day}")
    result = fetch_rics(provider, rics, request)
    side = {
        "day": st.day.isoformat(),
        "interval": "hourly",
        "fields": list(CLOSE_FIELDS),
        "asked": len(rics),
        "answered": len(result.answered),
        "error_batches": len(result.errors),
    }
    write_new(result.history.rows, CLOSEBAR, side)


# --- the plan and the pull ---------------------------------------------------------------------

SECONDS_PER_RIC = (0.06, 0.2)  # CORP's pull ~0.05 s a RIC; ORD's guess-heavy asks ~0.15 s
GUESS_FACTOR = 1.4  # strike candidates asked per contract kept, from ORD's panels


def plan(cfg: Config) -> dict[str, int]:
    """RICs each part not yet kept will ask (an estimate before the discovery)."""
    names = len(NAMES)
    every = sum(len(expiries(cfg.raw, k)) for k in ("weekly", "monthly", "leaps"))
    per_name = sum(len(tenor_levels(cfg, t)) for t in cfg.tenors)
    w = cfg.section("wings")
    wings = (len(w["put_z"]) + len(w["call_z"])) * 4 + 4
    spelled = sum(len(n.rics) for n in NAMES)
    parts = {
        "bars": 0 if BARS.exists() else spelled * 3,
        "field_check": 0 if FIELD_CHECK.exists() else 2,
        "reference": 0 if DIVIDENDS.exists() and EARNINGS.exists() else 4 * 25,
        "discovery": 0 if DISCOVERY.exists() else round(names * every * GUESS_FACTOR),
        "grid": 0 if GRID.exists() else round(names * per_name * GUESS_FACTOR),
        "wings": 0 if WINGS.exists() else names * wings,
        "depth": 0 if DEPTH.exists() else round(names * 2 * GUESS_FACTOR) + 2 * 25,
        "closebar": 0 if CLOSEBAR.exists() else (len(snapshot_rics()) or 3000),
    }
    return parts


def pull(provider: HistoryProvider, reference: Any, today: date) -> None:
    cfg = load()
    pull_bars(provider, cfg, today)
    st = spot_state()
    print(f"  snapshot session: {st.day}; {len(st.rics)} of {len(NAMES)} names have bars")
    check_fields(provider, cfg, st)
    pull_reference(reference, st)
    pull_part(provider, cfg, st, "discovery", DISCOVERY, discovery_targets(cfg, st), {})
    if not GRID.exists():
        disc, inp = pl.read_parquet(DISCOVERY), inputs(st)
        extra = {"r": inp.r, "q": inp.q}
        pull_part(provider, cfg, st, "grid", GRID, grid_targets(cfg, st, disc, inp), extra)
    if not WINGS.exists():
        pull_part(
            provider, cfg, st, "wings", WINGS, wing_targets(cfg, st, pl.read_parquet(GRID)), {}
        )
    pull_depth(provider, reference, cfg, st)
    pull_closebar(provider, st)
