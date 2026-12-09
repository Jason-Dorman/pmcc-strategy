"""`just gpc run`: everything from the caches (SPEC §10) → `results/`.

- `underlyings.csv`: one row per name (SPEC §2).
- `positions.csv`: one row per (name, structure), its money, Greeks, capital and stress (§6 to §8).
- `position_scenarios.csv`: the representative names' P&L and Greeks over §7's grid.
- `screen.csv`: each (name, structure)'s fit in A, B and C, scenario C's collateral stress, and
  its group with the reason (§9).
- `summary.md`: the tables the documents quote. Generated; never hand-edited.
"""

import json
import math
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any, final

import polars as pl

from research.greek_portfolio_construction import chain as ch
from research.greek_portfolio_construction import margin, market, risk, underlyings
from research.greek_portfolio_construction import pull as p
from research.greek_portfolio_construction import structures as st
from research.greek_portfolio_construction.settings import Config, expiries, load
from research.greek_portfolio_construction.targets import choose_tenors
from research.greek_portfolio_construction.universe import BY_TICKER, MARKET, NAMES

RESULTS = Path(__file__).resolve().parent / "results"
ORDER = {n.ticker: i for i, n in enumerate(NAMES)}  # the universe's order, for stable tables


@final
@dataclass(frozen=True, slots=True)
class Snapshot:
    day: date
    r: float
    q: dict[str, float]
    rics: dict[str, str]
    closes: dict[str, dict[date, float]]
    volumes: dict[str, dict[date, float]]
    dividends: pl.DataFrame
    earnings: pl.DataFrame
    quotes: list[ch.Quote]
    listed: dict[str, list[date]]
    depth: dict[str, dict[str, bool]]
    volume_carried: bool
    hour_spots: dict[str, float]  # the 15:00 ET bar's last trade (P1-4)


def _side(path: Path) -> dict[str, Any]:
    return json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))


def _depth() -> dict[str, dict[str, bool]]:
    out: dict[str, dict[str, bool]] = {}
    for sample in _side(p.DEPTH)["samples"]:
        expiry = sample["expiry"]
        missing = {m.split(" ")[0] for m in sample["missing"]}
        names = {m.split(" ")[0] for m in sample["missing"]} | set(_found(p.DEPTH, expiry))
        for n in names:
            out.setdefault(n, {})[expiry] = n not in missing
    return out


def _found(path: Path, expiry: str) -> list[str]:
    frame = pl.read_parquet(path).filter(pl.col("expiry") == date.fromisoformat(expiry))
    return frame["name"].unique().to_list()


def load_snapshot() -> Snapshot:
    side = _side(p.GRID)
    day = date.fromisoformat(side["snapshot_day"])
    bars = pl.read_parquet(p.BARS)
    rics = market.chosen_rics(bars, p.spellings())
    frames = [pl.read_parquet(x) for x in (p.DISCOVERY, p.GRID, p.WINGS, p.ADJWINGS) if x.exists()]
    disc = frames[0]
    closing = [pl.read_parquet(x) for x in (p.CLOSEBAR, p.ADJWINGS_CLOSEBAR) if x.exists()]
    check = json.loads(p.FIELD_CHECK.read_text(encoding="utf-8"))
    return Snapshot(
        day=day,
        r=float(side["r"]),
        q={k: float(v) for k, v in side["q"].items()},
        rics=rics,
        closes={n: _upto(market.series(bars, r), day) for n, r in rics.items()},
        volumes={n: _upto(market.series(bars, r, "ACVOL_UNS"), day) for n, r in rics.items()},
        dividends=pl.read_parquet(p.DIVIDENDS),
        earnings=pl.read_parquet(p.EARNINGS),
        quotes=ch.quotes(pl.concat(frames), day, pl.concat(closing)),
        listed=p.listed(disc),
        depth=_depth(),
        volume_carried=bool(check["carried"]),
        hour_spots=_hour_spots(day),
    )


def _adjacent_wings() -> dict[tuple[str, str, float], float]:
    """Stage 0's first listed strike beyond each S11 short: (name, right, short) → strike."""
    if not p.ADJWINGS.exists():
        return {}
    return {
        (s["name"], s["right"], float(s["short"])): float(s["first"])
        for s in _side(p.ADJWINGS)["shorts"]
        if s.get("first") is not None
    }


def _hour_spots(day: date) -> dict[str, float]:
    if not p.UNDERLYING_HOURLY.exists():
        return {}
    rics: dict[str, str] = _side(p.UNDERLYING_HOURLY)["rics"]
    return ch.hour_last_trade(pl.read_parquet(p.UNDERLYING_HOURLY), rics, day)


def _upto(series: dict[date, float], day: date) -> dict[date, float]:
    return {d: v for d, v in series.items() if d <= day}


def chains(snap: Snapshot, cfg: Config, *, hour: bool = True) -> dict[str, ch.Chain]:
    """Each name's chain, its IVs and Greeks solved against the 15:00 ET bar's last trade, the
    same hour as the option quotes (P1-4); `hour=False` uses the daily close, as Phase 1 did."""
    out: dict[str, ch.Chain] = {}
    for name, exps in snap.listed.items():
        close = snap.closes[name].get(snap.day)
        spot = snap.hour_spots.get(name, close) if hour else close
        if spot is None:
            continue
        tenors = choose_tenors(exps, snap.day, cfg.tenors, cfg.leap_min_days)
        out[name] = ch.build(name, snap.day, spot, snap.r, snap.q[name], tenors, snap.quotes)
    return out


# --- rows --------------------------------------------------------------------------------------


def _r(x: float | None, n: int = 2) -> float | None:
    return None if x is None or (isinstance(x, float) and math.isnan(x)) else round(x, n)


@final
@dataclass(frozen=True, slots=True)
class Context:
    cfg: Config
    snap: Snapshot
    beta: dict[str, float]
    worst5: dict[str, float | None]
    events: dict[str, dict[str, Any]]


def complete(pos: st.Position) -> bool:
    return all(
        leg.option and leg.option.quote.two_sided and leg.option.greeks for leg in pos.options
    )


def _money(pos: st.Position, c: ch.Chain, cfg: Config) -> tuple[risk.Market, float, float]:
    mkt = risk.Market(c.day, c.spot, c.r, c.q, european=BY_TICKER[pos.name].is_index)
    cash, fees = risk.entry(pos, mkt, cfg.per_contract)
    return mkt, cash, fees


def position_row(pos: st.Position, c: ch.Chain, ctx: Context) -> dict[str, Any]:
    cfg, floor = ctx.cfg, ctx.cfg.stress_vol_floor
    mkt, cash, fees = _money(pos, c, cfg)
    cost = cash + fees
    beta = ctx.beta.get(pos.name, 1.0)
    e = risk.exposure(pos, mkt, c.spot, 0.0, c.day, floor)
    max_loss = risk.max_loss(pos, cost)
    max_profit, basis = risk.max_profit(pos, mkt, cost, floor)
    index = BY_TICKER[pos.name].is_index
    req = margin.requirement(pos, mkt, cost, cfg.margin, index)
    shocks = risk.shock_list(cfg.shocks, ctx.worst5.get(pos.name), cfg.term_shocks, pos)
    stresses = risk.stress(pos, mkt, cost, shocks, floor)
    worst = min(min(s.next_day, s.at_horizon) for s in stresses)
    hold = margin.maintenance_after(pos, mkt, c.spot, 0.0, c.day, cfg.margin, index, floor)
    committed = req.a if req.a is not None else req.b
    spread = risk.natural_spread(pos)
    row: dict[str, Any] = {
        "name": pos.name,
        "class": BY_TICKER[pos.name].klass.value,
        "sid": pos.sid,
        "family": pos.family.value,
        "legs": "; ".join(leg.describe() for leg in pos.legs),
        "note": pos.note,
        "spot": c.spot,
        "horizon": risk.horizon(pos, mkt),
        "horizon_days": (risk.horizon(pos, mkt) - c.day).days,
        "entry_cash": _r(cash),
        "entry_cash_natural": _r(risk.entry_natural(pos, mkt)),
        "quote_sources": ",".join(
            sorted({leg.option.quote.source for leg in pos.options if leg.option})
        ),
        "commissions": _r(fees),
        "entry_cost": _r(cost),
        "natural_round_trip": _r(spread),
        "max_profit": _r(max_profit),
        "max_profit_basis": basis,
        "max_loss": _r(max_loss),
        "max_loss_unbounded": max_loss is None,
        "delta_shares": _r(e.delta),
        "dollar_delta": _r(e.delta * c.spot),
        "beta_dollar_delta": _r(e.delta * c.spot * beta),
        "beta_dollar_delta_pct_core": _r(e.delta * c.spot * beta / cfg.accounts.core, 4),
        "gamma_shares_per_1": _r(e.gamma, 4),
        "theta_per_day": _r(e.theta),
        "vega_per_vol_pt": _r(e.vega),
        "req_a": _r(req.a),
        "req_b": _r(req.b),
        "req_c": _r(req.c),
        "loan_c": _r(req.loan_c),
        "interest_c_per_year": _r(req.loan_c * cfg.margin.interest_apr),
        "assignment_cash": _r(req.assignment_cash),
        "net_settlement": _r(req.net_settlement),
        "maint_c_entry": _r(hold),
        "committed": _r(committed),
        "dollar_delta_per_committed": _r(_per(e.delta * c.spot, committed), 4),
        "theta_per_committed_bp_day": _r(_per(e.theta * 1e4, committed), 2),
        "vega_per_committed_bp": _r(_per(e.vega * 1e4, committed), 2),
        "stress_worst": _r(worst),
        **{f"stress_{s.label}_1d": _r(s.next_day) for s in stresses},
        **{f"stress_{s.label}_h": _r(s.at_horizon) for s in stresses},
        "stress_loss_pct_sleeve": _r(-worst / cfg.accounts.sleeve, 4),
        "stress_loss_pct_equity_14k": _r(-worst / cfg.accounts.equity_combined, 4),
        "max_loss_pct_sleeve": _r(None if max_loss is None else max_loss / cfg.accounts.sleeve, 4),
        "capital_pct_sleeve": _r(_per(committed, cfg.accounts.sleeve), 4),
    }
    row |= _min_account(req, worst, cfg)
    row |= reconcile(pos, req, max_loss, worst, cfg.per_contract, index)
    row |= _liquidity(pos, max_profit, cost, spread)
    row |= _events(pos, ctx.events.get(pos.name, {}), risk.horizon(pos, mkt))
    return row


TOLERANCE = 0.01  # dollars: rounding, not a modelling allowance
EXCLUDED = "assignment, financing, legging and forced liquidation"
CSP_FAMILIES = (st.Family.CSP, st.Family.WHEEL, st.Family.WHEEL_WEEKLY)
DEFINED_FAMILIES = {f.value for f in margin.DEFINED}  # as the rows carry them


def reconcile(
    pos: st.Position,
    req: margin.Requirement,
    max_loss: float | None,
    worst: float,
    per_contract: float,
    index: bool,
) -> dict[str, Any]:
    """Phase 2 SPEC §2, P1-1: maximum theoretical loss, modelled stress loss and collateral side
    by side, with the checks that tie them. A failed check is listed in `recon_breaks`, never
    hidden. None means the check doesn't apply to the row. The stress loss is never clipped to
    the payoff bound: what exceeds it is reported as model uncertainty (GP-23 §5)."""
    stress_loss = max(-worst, 0.0)
    excess = None if max_loss is None else max(stress_loss - max_loss, 0.0)
    defined = None
    if pos.family in margin.DEFINED and max_loss is not None and req.b is not None:
        defined = abs(req.b - max_loss) <= TOLERANCE
    within = None if max_loss is None else stress_loss <= max_loss + TOLERANCE
    csp = None
    if pos.family in CSP_FAMILIES and req.a is not None:
        leg = pos.options[0]
        assert leg.option is not None
        q = leg.option.quote
        assert q.mid is not None
        csp = abs(req.a - ((q.strike - q.mid) * risk.MULTIPLIER + per_contract)) <= TOLERANCE
    checks = {
        "recon_defined_req_eq_max_loss": defined,
        "recon_stress_within_max_loss": within,
        "recon_csp_req_eq_strike_less_premium": csp,
    }
    shorts = any(leg.qty < 0 for leg in pos.options)
    excludes = risk.multi_expiry(pos) or (shorts and not index)
    return {
        "max_loss_theoretical": _r(max_loss),
        "stress_loss": _r(stress_loss),
        "model_uncertainty_excess": _r(excess),
        "requirement_b": _r(req.b),
        "max_loss_excludes": EXCLUDED if excludes else "",
        **checks,
        "recon_breaks": ";".join(k.removeprefix("recon_") for k, v in checks.items() if v is False),
    }


def _per(x: float | None, base: float | None) -> float | None:
    return None if x is None or not base else x / base


def _min_account(req: margin.Requirement, worst: float, cfg: Config) -> dict[str, Any]:
    out: dict[str, Any] = {
        "min_account_cash": _r(req.a),
        "min_account_margin": _r(None if req.b is None else max(req.b, cfg.margin.account_minimum)),
    }
    for b in cfg.risk_budgets:
        out[f"min_account_stress_{round(b * 100)}pct"] = _r(max(-worst, 0.0) / b, 0)
    return out


def _liquidity(
    pos: st.Position, max_profit: float | None, cost: float, spread: float
) -> dict[str, Any]:
    ois = [leg.option.quote.open_interest or 0.0 for leg in pos.options if leg.option]
    vols = [leg.option.quote.volume for leg in pos.options if leg.option]
    basis = max_profit if max_profit is not None and max_profit > 0 else abs(cost)
    return {
        "min_leg_oi": min(ois, default=None),
        "min_leg_volume": _r(
            None if any(v is None for v in vols) else min(v for v in vols if v is not None), 1
        ),
        "friction_share": _r(spread / basis if basis else None, 4),
        "iv_sources": ",".join(sorted({leg.option.iv_source for leg in pos.options if leg.option})),
    }


def _events(pos: st.Position, ev: dict[str, Any], end: date) -> dict[str, Any]:
    ex, earn = ev.get("next_ex_div_est"), ev.get("next_earnings_est")
    short_call = any(
        leg.qty < 0 and leg.option and leg.option.quote.right.value == "C" for leg in pos.options
    )
    return {
        "earnings_before_horizon": earn is not None and earn <= end,
        "ex_div_before_horizon": ex is not None and ex <= end,
        "early_assignment_watch": bool(short_call and ex is not None and ex <= end),
    }


def missing_row(m: st.Missing) -> dict[str, Any]:
    return {
        "name": m.name,
        "class": BY_TICKER[m.name].klass.value,
        "sid": m.sid,
        "family": m.family.value,
        "note": m.reason,
    }


# --- scenario C and groups ---------------------------------------------------------------------


def collateral_cols(pos: st.Position, c: ch.Chain, ctx: Context, req_c: float) -> dict[str, Any]:
    cfg = ctx.cfg
    mkt, cash, fees = _money(pos, c, cfg)
    cost = cash + fees
    levered = max(1, math.floor(cfg.accounts.sleeve / req_c)) if req_c > 0 else 1
    out: dict[str, Any] = {"c_levered_units": levered}
    for move in cfg.market_moves:
        vol = min(cfg.shocks, key=lambda mv: abs(mv[0] - move))[1]
        tag = f"m{round(-move * 100)}"
        for units, unit_tag in ((1, "1u"), (levered, "lev")):
            col = margin.collateral(
                pos,
                mkt,
                cost,
                units,
                move,
                ctx.beta.get(pos.name, 1.0),
                vol,
                cfg.accounts.core,
                cfg.margin,
                BY_TICKER[pos.name].is_index,
                cfg.stress_vol_floor,
                cfg.accounts.sleeve,
            )
            out[f"c_{tag}_{unit_tag}_equity"] = _r(col.equity, 0)
            out[f"c_{tag}_{unit_tag}_call"] = _r(col.call, 0)
            out[f"c_{tag}_{unit_tag}_sleeve_exhausted"] = col.sleeve_exhausted
    return out


def fits(row: dict[str, Any], cfg: Config, core: float, sleeve: float) -> dict[str, bool]:
    """One unit's fit with `core` in the core portfolio and `sleeve` for options (Phase 2 SPEC
    §2). A and B alike (PO, GP-23 §1): the requirement and the net settlement cash fit the
    sleeve, and so does a defined-risk structure's maximum loss. (A naked put's or covered call's
    maximum loss is the stock at zero, a strangle's unbounded: the requirement and the settlement
    cash bound those, as before.) Gross assignment cash above the sleeve doesn't stop a fit; it
    raises the temporary-debit flag beside it. C: the opening requirement against initial buying
    power and the holding requirement against maintenance excess (P1-3)."""
    acct, m = cfg.accounts, cfg.margin
    a, b, c = row["req_a"], row["req_b"], row["req_c"]
    loss = row["max_loss"] if row.get("family") in DEFINED_FAMILIES else None
    common = (loss is None or loss <= sleeve) and row["net_settlement"] <= sleeve
    fits_a = a is not None and a <= sleeve and common
    fits_b = b is not None and b <= sleeve and common
    gross = row["assignment_cash"] > sleeve
    c_open = c is not None and c <= acct.initial_capacity(m.stock_initial, core)
    c_hold = (row.get("maint_c_entry") or 0.0) <= acct.excess_equity(m.stock_maintenance, core)
    return {
        "fits_a": fits_a,
        "fits_b": fits_b,
        "fits_c": c_open and c_hold,
        "fits_a_temp_debit": fits_a and gross,
        "fits_b_temp_debit": fits_b and gross,
        "fits_c_open": c_open,
        "fits_c_hold": c_hold,
    }


def allocation_fits(row: dict[str, Any], cfg: Config) -> dict[str, bool]:
    """A or B, and C, at each of the amendment's (core, sleeve) splits."""
    out: dict[str, bool] = {}
    for core, sleeve in cfg.accounts.allocations:
        f = fits(row, cfg, core, sleeve)
        tag = f"alloc_{core / 1000:g}_{sleeve / 1000:g}"
        out[f"{tag}_ab"] = f["fits_a"] or f["fits_b"]
        out[f"{tag}_c"] = f["fits_c"]
    return out


def group(row: dict[str, Any], cfg: Config) -> tuple[str, str, dict[str, bool]]:
    """SPEC §9 (GP-05): the group and its reason, at the base split ($11,000 core, $3,000)."""
    sleeve = cfg.accounts.sleeve
    a, b, c = row["req_a"], row["req_b"], row["req_c"]
    f = fits(row, cfg, cfg.accounts.core, sleeve)
    if not (f["fits_a"] or f["fits_b"] or f["fits_c"]):
        need = min(x for x in (a, b, c) if x is not None)
        return "structurally unsuitable", f"one unit needs ${need:,.0f}; above every scenario", f
    if not (f["fits_a"] or f["fits_b"]):
        return "potentially suitable at higher capital", _beyond_sleeve(row, sleeve), f
    temp = _temp_debit(row) if f["fits_a_temp_debit"] or f["fits_b_temp_debit"] else ""
    thin = _thin(row, cfg)
    if thin:
        return "worth investigating with additional evidence", "; ".join(thin) + temp, f
    return (
        "potentially executable now",
        "fits the sleeve; every leg OI ≥ 100; friction ≤ 25%" + temp,
        f,
    )


def _temp_debit(row: dict[str, Any]) -> str:
    return (
        f"; operational: an early assignment's ${row['assignment_cash']:,.0f} gross would need a "
        "temporary debit until the long leg is exercised or the shares sold"
    )


def _beyond_sleeve(row: dict[str, Any], sleeve: float) -> str:
    """Why one unit fits neither A nor B: each scenario's requirement, a maximum loss or net
    settlement beyond the sleeve."""
    a, b = row["req_a"], row["req_b"]
    if a is not None and a == b:
        parts = [f"one unit needs ${a:,.0f} in A and B"]
    else:
        parts = [f"A needs ${a:,.0f} cash-secured" if a is not None else "not permitted in A"]
        if b is not None:
            parts.append(f"B needs ${b:,.0f} at Reg T")
    loss, settle = row["max_loss"], row["net_settlement"]
    if loss is not None and loss > sleeve and loss not in (a, b):
        parts.append(f"maximum loss is ${loss:,.0f}")
    if settle > sleeve:
        parts.append(f"settling an assignment needs ${settle:,.0f}")
    return "; ".join(parts) + "; fits only with the core portfolio as collateral (C)"


def _thin(row: dict[str, Any], cfg: Config) -> list[str]:
    out: list[str] = []
    if (row["min_leg_oi"] or 0) < cfg.min_open_interest:
        out.append(f"a leg's open interest is {row['min_leg_oi'] or 0:,.0f}")
    friction = row["friction_share"]
    if friction is None or friction > cfg.max_friction_share:
        out.append(
            f"round-trip spread is {friction:.0%} of the payoff"
            if friction
            else "no friction basis"
        )
    if row["max_loss_unbounded"]:
        out.append("undefined risk (naked short call)")
    return out


# --- the scenario grid --------------------------------------------------------------------------


def scenario_rows(pos: st.Position, c: ch.Chain, cfg: Config) -> list[dict[str, Any]]:
    g = cfg.section("scenario_grid")
    mkt, cash, fees = _money(pos, c, cfg)
    cost, floor = cash + fees, cfg.stress_vol_floor
    end = risk.horizon(pos, mkt)
    times = [(f"+{d}d", c.day + timedelta(days=int(d))) for d in g["days"]] + [("horizon", end)]
    cells = [
        (lab, at, move, vol) for lab, at in times for move in g["moves"] for vol in g["vol_shifts"]
    ]
    pts = [risk.Point(c.spot * (1 + float(move)), float(vol), at) for _, at, move, vol in cells]
    pnl = risk.values(pos, mkt, pts, floor)
    out: list[dict[str, Any]] = []
    for (lab, at, move, vol), pt, v in zip(cells, pts, pnl, strict=True):
        e = risk.exposure(pos, mkt, pt.spot, pt.vol_shift, at, floor)
        out.append(
            {
                "name": pos.name,
                "sid": pos.sid,
                "time": lab,
                "days": (at - c.day).days,
                "move": move,
                "vol_shift": vol,
                "pnl": _r(v - cost),
                "delta_shares": _r(e.delta),
                "gamma": _r(e.gamma, 4),
                "theta_per_day": _r(e.theta),
                "vega_per_vol_pt": _r(e.vega),
            }
        )
    return out


# --- the run ------------------------------------------------------------------------------------


def context(snap: Snapshot, cfg: Config, cs: dict[str, ch.Chain]) -> Context:
    spy = snap.closes[MARKET]
    beta = {
        n: (market.beta(c, spy, underlyings.YEARS_3)[0] if n != MARKET else 1.0)
        for n, c in snap.closes.items()
        if c
    }
    worst5 = {n: market.worst_move(list(c.values()), 5) for n, c in snap.closes.items()}
    events = {
        n: underlyings.event_measures(
            n, snap.day, c.spot, snap.dividends, snap.earnings, c.tenor("T30")
        )
        for n, c in cs.items()
    }
    return Context(cfg, snap, beta, worst5, events)


def concentration(name: str) -> str:
    n = BY_TICKER[name]
    if n.is_index or n.klass.value == "broad-market ETF":
        return "diversified index"
    if n.is_fund:
        return "sector or asset-class fund"
    return "single company"


def underlying_rows(snap: Snapshot, cs: dict[str, ch.Chain], ctx: Context) -> list[dict[str, Any]]:
    hist = {r["name"]: r for r in underlyings.ord_history().iter_rows(named=True)}
    weeklies = list(expiries(ctx.cfg.raw, "weekly"))
    spy = snap.closes[MARKET]
    rows: list[dict[str, Any]] = []
    for n in NAMES:
        name = n.ticker
        row: dict[str, Any] = {
            "name": name,
            "class": n.klass.value,
            "ric": snap.rics.get(name),
            "settlement": n.settlement,
            "concentration": concentration(name),
        }
        closes = snap.closes.get(name)
        if closes:
            row |= underlyings.stock_measures(name, closes, snap.volumes.get(name, {}), spy)
        c = cs.get(name)
        if c is not None:
            row |= ctx.events[name]
            row |= underlyings.chain_measures(c, snap.listed.get(name, []), weeklies)
        row |= {k: v for k, v in hist.get(name, {}).items() if k != "name"}
        row |= underlyings.coverage(name, set(hist), snap.depth)
        rows.append(row)
    return rows


def position_rows(
    cs: dict[str, ch.Chain], ctx: Context
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    cfg = ctx.cfg
    scen_names = set(cfg.section("scenario_grid")["names"])
    positions: list[dict[str, Any]] = []
    screen: list[dict[str, Any]] = []
    scenarios: list[dict[str, Any]] = []
    for n in NAMES:
        c = cs.get(n.ticker)
        if c is None:
            continue
        for built in st.build_all(c, cfg.targets):
            if isinstance(built, st.Missing) or not complete(built):
                miss = (
                    built
                    if isinstance(built, st.Missing)
                    else st.Missing(
                        built.sid, built.family, built.name, "a leg has no two-sided quote or IV"
                    )
                )
                positions.append(missing_row(miss))
                screen.append(
                    missing_row(miss) | {"group": "structurally unsuitable", "reason": miss.reason}
                )
                continue
            row = position_row(built, c, ctx)
            positions.append(row)
            grp, why, fit = group(row, cfg)
            keep = (
                "name",
                "class",
                "sid",
                "family",
                "committed",
                "req_a",
                "req_b",
                "req_c",
                "assignment_cash",
                "net_settlement",
                "maint_c_entry",
                "max_loss",
                "stress_worst",
                "stress_loss_pct_sleeve",
                "capital_pct_sleeve",
                "friction_share",
                "min_leg_oi",
                "theta_per_committed_bp_day",
                "vega_per_committed_bp",
            )
            screen.append(
                {k: row[k] for k in keep}
                | fit
                | allocation_fits(row, cfg)
                | collateral_cols(built, c, ctx, row["req_c"])
                | {"group": grp, "reason": why}
            )
            if n.ticker in scen_names:
                scenarios += scenario_rows(built, c, cfg)
    return positions, screen, scenarios


def _write_csv(rows: list[dict[str, Any]], name: str) -> None:
    RESULTS.mkdir(parents=True, exist_ok=True)
    frame = pl.from_dicts(rows, infer_schema_length=None)
    with (RESULTS / name).open("w", encoding="utf-8", newline="\n") as handle:
        frame.write_csv(handle)


def facts(snap: Snapshot, cs: dict[str, ch.Chain]) -> list[str]:
    quoted = sum(q.two_sided for q in snap.quotes)
    bar = sum(q.source == "close bar" for q in snap.quotes)
    _, r_day = market.risk_free(snap.day)
    hours = sum(n in snap.hour_spots for n in cs)
    return [
        f"Snapshot session D: {snap.day}; {len(cs)} of {len(NAMES)} names with a chain.",
        f"IVs and Greeks solved against the 15:00 ET bar's last trade for {hours} of {len(cs)} "
        "names, the daily close for the rest (Phase 2 SPEC §2, P1-4).",
        f"Contracts kept: {len(snap.quotes)}, of which {quoted} two-sided on D; {bar} quoted "
        "from the 15:00 ET closing bar, the rest from the daily bar's final quote (GP-06).",
        "Fills at each leg's mid plus $0.65 a contract (PO, GP-07); natural entries beside.",
        f"Risk-free rate: {snap.r:.2%} (3-month T-bill, CORP cache, {r_day}).",
        "Option volume (ACVOL_UNS) on daily bars: "
        + ("carried" if snap.volume_carried else "not carried; volume columns are empty"),
    ]


def _contract_key(pr: ch.Priced) -> tuple[date, str, float]:
    return pr.quote.expiry, pr.quote.right.value, pr.quote.strike


def timestamp_rows(
    snap: Snapshot, hour: dict[str, ch.Chain], close: dict[str, ch.Chain]
) -> list[dict[str, Any]]:
    """P1-4: each name's daily close against its 15:00 ET bar's last trade, and what re-solving
    every contract against the latter changes in IV (vol points) and delta."""
    rows: list[dict[str, Any]] = []
    for name, h in sorted(hour.items(), key=lambda kv: ORDER.get(kv[0], len(ORDER))):
        c = close.get(name)
        if c is None:
            continue
        before = {_contract_key(x): x for x in c.contracts}
        div: list[float] = []
        ddel: list[float] = []
        for x in h.contracts:
            b = before.get(_contract_key(x))
            if b is None or x.iv is None or b.iv is None or not x.greeks or not b.greeks:
                continue
            div.append(abs(x.iv - b.iv) * 100)
            ddel.append(abs(x.greeks.delta - b.greeks.delta))
        rows.append(
            {
                "name": name,
                "daily_close": c.spot,
                "hour_last_trade": h.spot if name in snap.hour_spots else None,
                "diff_pct": _r((h.spot / c.spot - 1) * 100, 3),
                "contracts": len(div),
                "iv_change_median_pts": _r(_median(div), 3),
                "iv_change_max_pts": _r(max(div, default=None), 3),
                "delta_change_median": _r(_median(ddel), 4),
                "delta_change_max": _r(max(ddel, default=None), 4),
            }
        )
    return rows


def _median(xs: list[float]) -> float | None:
    import statistics

    return statistics.median(xs) if xs else None


def write() -> list[str]:
    from research.greek_portfolio_construction import summary

    cfg = load()
    snap = load_snapshot()
    cs = chains(snap, cfg)
    ctx = context(snap, cfg, cs)
    under = underlying_rows(snap, cs, ctx)
    positions, screen, scenarios = position_rows(cs, ctx)
    stamps = timestamp_rows(snap, cs, chains(snap, cfg, hour=False))
    _write_csv(under, "underlyings.csv")
    _write_csv(positions, "positions.csv")
    _write_csv(screen, "screen.csv")
    _write_csv(scenarios, "position_scenarios.csv")
    _write_csv(stamps, "timestamp_reconciliation.csv")
    text = summary.render(facts(snap, cs), under, screen, positions, stamps, cfg, _adjacent_wings())
    (RESULTS / "summary.md").write_text(text, encoding="utf-8", newline="\n")
    counts: dict[str, int] = {}
    for r in screen:
        counts[r["group"]] = counts.get(r["group"], 0) + 1
    return [*facts(snap, cs), f"positions: {len(positions)}; groups: {counts}"]
