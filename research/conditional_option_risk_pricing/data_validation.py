"""SPEC §2 and §9: the pulled data's coverage, and which instrument is primary (CR-13).

Coverage is measured before any backtest result exists, on the decisions alone: per week, whether
a listed expiry was found, and whether each of §5's four candidates is executable at the
decision's closing quotes. The primary instrument follows from it by a rule fixed before any
result was seen (CR-13): **XSP if, in every period, at least `XSP_MINIMUM` of its weeks have all
four candidates executable; otherwise SPXW**, with XSP reported as the alternative instrument.
"""

from collections.abc import Mapping
from datetime import date
from typing import Any

from research.conditional_option_risk_pricing import strategy as st
from research.conditional_option_risk_pricing.backtest import Market
from research.conditional_option_risk_pricing.settings import Instrument, Settings
from research.conditional_option_risk_pricing.volatility_forecast import horizon_sigma

XSP_MINIMUM = 0.90


def week_coverage(
    inst: Instrument, market: Market, chains: Mapping[date, st.Chain], settings: Settings, d: date
) -> dict[str, Any]:
    i = market.index[d]
    row: dict[str, Any] = {"instrument": inst.name, "decision": d, "year": d.year}
    chain = chains.get(d)
    if chain is None:
        return row | {"chain": False, "candidates": 0, "all_four": False}
    horizon = market.sessions_to(i, chain.expiry)
    spot = float(market.spot[i])
    move = spot * horizon_sigma(float(market.variance[i]), horizon)
    week = st.build_week(chain, spot, move, settings.trade.strike_move_multiple, inst.width, d, 1.0)
    listed = len(chain.listed(st.Right.PUT, d)) + len(chain.listed(st.Right.CALL, d))
    return row | {
        "chain": True,
        "expiry": chain.expiry,
        "dte": (chain.expiry - d).days,
        "listed_strikes": listed,
        "candidates": len(week.candidates),
        "all_four": len(week.candidates) == 4,
        "missing": "; ".join(f"{k}: {v}" for k, v in week.missing.items()),
    }


def coverage(
    inst: Instrument, market: Market, chains: Mapping[date, st.Chain], settings: Settings,
    start: date, end: date,
) -> list[dict[str, Any]]:  # fmt: skip
    weeks = sorted(d for d in market.week_starts if start <= d <= end)
    return [week_coverage(inst, market, chains, settings, d) for d in weeks]


def by_year(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    years = sorted({r["year"] for r in rows})
    out: list[dict[str, Any]] = []
    for y in years:
        part = [r for r in rows if r["year"] == y]
        out.append({
            "instrument": part[0]["instrument"], "year": y, "weeks": len(part),
            "with_expiry": sum(r["chain"] for r in part),
            "all_four_executable": sum(r["all_four"] for r in part),
            "share_all_four": sum(r["all_four"] for r in part) / len(part),
            "mean_candidates": sum(r["candidates"] for r in part) / len(part),
        })  # fmt: skip
    return out


def period_shares(rows: list[dict[str, Any]], settings: Settings) -> dict[str, float]:
    shares: dict[str, float] = {}
    for p in settings.periods:
        part = [r for r in rows if p.start <= r["decision"] <= p.end]
        shares[p.name] = sum(r["all_four"] for r in part) / len(part) if part else 0.0
    return shares


def primary(xsp_shares: Mapping[str, float]) -> str:
    """CR-13's rule."""
    return "XSP" if all(s >= XSP_MINIMUM for s in xsp_shares.values()) else "SPXW"
