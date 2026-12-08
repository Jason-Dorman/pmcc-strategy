"""SPEC §6.2, §7 and §8 on a synthetic chain: legs, money, maximum loss and requirements."""

from dataclasses import replace
from datetime import date, timedelta

import pytest

from research.greek_portfolio_construction import bsm, margin, report, risk
from research.greek_portfolio_construction import structures as st
from research.greek_portfolio_construction.bsm import Right
from research.greek_portfolio_construction.chain import Chain, Quote, build
from research.greek_portfolio_construction.settings import load

DAY = date(2026, 12, 7)
SPOT, R, Q, VOL = 50.0, 0.04, 0.0, 0.30
TENORS = {
    "T7": DAY + timedelta(4),
    "T30": DAY + timedelta(39),
    "T90": DAY + timedelta(102),
    "T180": DAY + timedelta(193),
    "LEAP": DAY + timedelta(410),
}


def _quote(expiry: date, right: Right, k: float, *, in_grid: bool = True) -> Quote:
    t = (expiry - DAY).days / 365
    fair = bsm.price(right, SPOT, k, t, R, Q, VOL)
    half = max(0.01, 0.02 * fair)
    return Quote(
        "XYZ",
        expiry,
        right,
        k,
        round(fair - half, 4),
        round(fair + half, 4),
        500.0,
        50.0,
        None,
        None,
        in_grid,
    )


def chain() -> Chain:
    quotes = [
        _quote(e, right, float(k))
        for e in TENORS.values()
        for right in Right
        for k in range(30, 71)
    ]
    return build("XYZ", DAY, SPOT, R, Q, dict(TENORS), quotes)


def _strikes(pos: st.Built) -> list[tuple[int, str, float]]:
    assert isinstance(pos, st.Position)
    return [
        (leg.qty, leg.option.quote.right.value, leg.option.quote.strike)
        for leg in pos.options
        if leg.option
    ]


def test_s01_csp_sells_the_otm_put_nearest_030_delta() -> None:
    pos = st.csp(chain(), load().targets)
    [(qty, right, k)] = _strikes(pos)
    assert (qty, right) == (-1, "P")
    assert k < SPOT
    assert isinstance(pos, st.Position)
    assert pos.legs[0].option
    assert pos.legs[0].option.greeks
    assert abs(pos.legs[0].option.greeks.delta) == pytest.approx(0.30, abs=0.04)


def test_s04_pmcc_long_leap_is_deep_itm_and_below_the_short_strike() -> None:
    legs = _strikes(st.pmcc(chain(), load().targets))
    (lq, _, lk), (sq, _, sk) = legs
    assert (lq, sq) == (1, -1)
    assert lk < SPOT < sk


def test_s12_narrow_condor_uses_the_adjacent_strikes() -> None:
    legs = _strikes(st.condor_narrow(chain(), load().targets))
    sp, lp, sc, lc = (k for _, _, k in legs)
    assert (sp - lp, lc - sc) == (1.0, 1.0)


def test_s15_hedge_is_built_only_for_broad_market_names() -> None:
    assert st.hedge(chain(), load().targets) is None


def test_a_missing_tenor_is_recorded_not_dropped() -> None:
    c = chain()
    c.tenors.pop("T90")
    got = st.calendar(c, load().targets)
    assert isinstance(got, st.Missing)
    assert "T30/T90" in got.reason


def _money(pos: st.Built) -> tuple[st.Position, risk.Market, float]:
    assert isinstance(pos, st.Position)
    mkt = risk.Market(DAY, SPOT, R, Q)
    cash, fees = risk.entry(pos, mkt, 0.65)
    return pos, mkt, cash + fees


def test_max_loss_of_a_credit_spread_is_its_width_less_the_credit() -> None:
    pos, _, cost = _money(st.credit_narrow(chain(), load().targets))
    assert cost < 0
    assert risk.max_loss(pos, cost) == pytest.approx(100 + cost)


def test_max_loss_of_a_csp_is_the_strike_less_the_credit_and_a_strangle_is_unbounded() -> None:
    pos, _, cost = _money(st.csp(chain(), load().targets))
    k = pos.legs[0].option.quote.strike if pos.legs[0].option else 0
    assert risk.max_loss(pos, cost) == pytest.approx(k * 100 + cost)
    pos, _, cost = _money(st.strangle(chain(), load().targets))
    assert risk.max_loss(pos, cost) is None


def test_max_loss_of_a_pmcc_is_its_debit() -> None:
    pos, _, cost = _money(st.pmcc(chain(), load().targets))
    assert risk.max_loss(pos, cost) == pytest.approx(cost)


def test_covered_call_delta_is_shares_less_the_calls() -> None:
    pos, mkt, _ = _money(st.covered_call(chain(), load().targets))
    e = risk.exposure(pos, mkt, SPOT, 0.0, DAY, 0.01)
    assert 100 - 40 < e.delta < 100 - 20
    assert e.theta > 0
    assert e.vega < 0


def test_requirements_follow_the_scenarios() -> None:
    cfg = load()
    pos, mkt, cost = _money(st.csp(chain(), cfg.targets))
    req = margin.requirement(pos, mkt, cost, cfg.margin, index=False)
    k = pos.legs[0].option.quote.strike if pos.legs[0].option else 0
    assert req.a == pytest.approx(k * 100 + cost)  # cash-secured, the credit applied
    assert req.b is not None
    assert req.b < 0.25 * SPOT * 100  # Reg T: about 20% of the stock
    assert req.assignment_cash == k * 100
    pos, mkt, cost = _money(st.strangle(chain(), cfg.targets))
    assert margin.requirement(pos, mkt, cost, cfg.margin, index=False).a is None
    pos, mkt, cost = _money(st.covered_call(chain(), cfg.targets))
    req = margin.requirement(pos, mkt, cost, cfg.margin, index=False)
    assert req.loan_c == pytest.approx(0.5 * SPOT * 100)
    assert req.c == pytest.approx(cost - 0.5 * SPOT * 100)


def test_a_cash_settled_index_put_needs_no_assignment_cash() -> None:
    """XSP is European and cash-settled: no shares are delivered, so B's assignment rule can't
    bind, while A still secures the strike in cash (SPEC §8)."""
    cfg = load()
    pos, mkt, cost = _money(st.csp(chain(), cfg.targets))
    req = margin.requirement(pos, mkt, cost, cfg.margin, index=True)
    k = pos.legs[0].option.quote.strike if pos.legs[0].option else 0
    assert req.assignment_cash == 0
    assert req.a == pytest.approx(k * 100 + cost)
    pos, mkt, cost = _money(st.credit_spread(chain(), cfg.targets))
    assert margin.requirement(pos, mkt, cost, cfg.margin, index=True).assignment_cash == 0


def test_naked_requirement_has_the_ten_percent_floor() -> None:
    cfg = load()
    pos, _, _ = _money(st.csp(chain(), cfg.targets))
    leg = pos.legs[0]
    far_otm = margin.naked(leg, 1000.0, 0.0, cfg.margin, index=False)
    k = leg.option.quote.strike if leg.option else 0
    assert far_otm == pytest.approx(0.10 * k * 100)


def test_collateral_stress_calls_margin_on_levered_naked_puts() -> None:
    cfg = load()
    pos, mkt, cost = _money(st.csp(chain(), cfg.targets))
    one = margin.collateral(pos, mkt, cost, 1, -0.30, 1.0, 25, 11000, cfg.margin, False, 0.01, 3000)
    many = margin.collateral(
        pos, mkt, cost, 8, -0.30, 1.0, 25, 11000, cfg.margin, False, 0.01, 3000
    )
    assert one.call == 0
    assert many.call > 0
    assert many.sleeve_exhausted


def test_entry_fills_at_the_mid_and_reports_the_natural_price_beside_it() -> None:
    pos, mkt, _ = _money(st.credit_narrow(chain(), load().targets))
    cash, fees = risk.entry(pos, mkt, 0.65)
    assert cash == pytest.approx(risk.mid_value(pos, mkt))
    assert fees == pytest.approx(2 * 0.65)
    natural = risk.entry_natural(pos, mkt)
    assert natural - cash == pytest.approx(risk.natural_spread(pos) / 2)  # half on each leg


def test_p1_5_weekly_wheel_sells_the_t7_put_and_keeps_its_own_id() -> None:
    pos = st.wheel_weekly(chain(), load().targets)
    assert isinstance(pos, st.Position)
    assert (pos.sid, pos.family) == ("S03w", st.Family.WHEEL_WEEKLY)
    [(qty, right, _)] = _strikes(pos)
    assert (qty, right) == (-1, "P")
    assert pos.legs[0].option
    assert pos.legs[0].option.quote.expiry == TENORS["T7"]
    assert st.wheel(chain(), load().targets).family is st.Family.WHEEL


def test_p1_5_weekly_pmcc_is_a_t180_long_under_a_t7_short() -> None:
    pos = st.pmcc_weekly(chain(), load().targets)
    assert isinstance(pos, st.Position)
    assert pos.sid == "S04w"
    long, short = (leg.option.quote for leg in pos.options if leg.option)
    assert (long.expiry, short.expiry) == (TENORS["T180"], TENORS["T7"])
    assert long.strike < SPOT < short.strike


def test_p1_6_front_and_back_shocks_move_the_legs_apart() -> None:
    pos, mkt, _ = _money(st.calendar(chain(), load().targets))
    day1 = DAY + timedelta(1)
    parallel = risk.value(pos, mkt, SPOT, 10.0, day1, 0.01)
    front_only = risk.value(pos, mkt, SPOT, 10.0, day1, 0.01, back_shift=0.0)
    back_only = risk.value(pos, mkt, SPOT, 0.0, day1, 0.01, back_shift=10.0)
    flat = risk.value(pos, mkt, SPOT, 0.0, day1, 0.01)
    assert front_only < flat < back_only  # short front, long back
    assert parallel == pytest.approx(front_only + back_only - flat)


def test_p1_6_term_shocks_apply_only_to_multi_expiry_positions() -> None:
    cfg = load()
    cal, _, _ = _money(st.calendar(chain(), cfg.targets))
    csp, _, _ = _money(st.csp(chain(), cfg.targets))
    labels = {s.label for s in risk.shock_list(cfg.shocks, None, cfg.term_shocks, cal)}
    assert {"crash_term", "front_event", "back_rise", "front_relief", "calm"} <= labels
    assert not any(
        s.back is not None for s in risk.shock_list(cfg.shocks, None, cfg.term_shocks, csp)
    )


def _recon(pos: st.Built, *, index: bool = False) -> dict[str, object]:
    cfg = load()
    p, mkt, cost = _money(pos)
    req = margin.requirement(p, mkt, cost, cfg.margin, index)
    shocks = risk.shock_list(cfg.shocks, None, cfg.term_shocks, p)
    worst = min(min(s.next_day, s.at_horizon) for s in risk.stress(p, mkt, cost, shocks, 0.01))
    return report.reconcile(p, req, risk.max_loss(p, cost), worst, 0.65, index)


def test_p1_1_a_credit_spread_reconciles() -> None:
    got = _recon(st.credit_narrow(chain(), load().targets))
    assert got["recon_defined_req_eq_max_loss"] is True
    assert got["recon_stress_within_max_loss"] is True
    assert got["recon_breaks"] == ""
    assert got["max_loss_excludes"] != ""  # American: early assignment is outside it


def test_p1_1_a_csp_requirement_is_the_strike_less_the_premium() -> None:
    got = _recon(st.csp(chain(), load().targets))
    assert got["recon_csp_req_eq_strike_less_premium"] is True
    assert got["recon_defined_req_eq_max_loss"] is None


def test_p1_1_a_european_single_expiry_spread_excludes_nothing() -> None:
    assert _recon(st.credit_narrow(chain(), load().targets), index=True)["max_loss_excludes"] == ""


def test_p1_1_a_calendar_names_what_its_max_loss_leaves_out() -> None:
    got = _recon(st.calendar(chain(), load().targets))
    assert "assignment" in str(got["max_loss_excludes"])


def test_p1_7_adjacent_only_strikes_serve_s12_wings_and_nothing_else() -> None:
    """Even strikes are the grid; odd ones were asked only as adjacent wings."""
    quotes = [
        replace(_quote(e, right, float(k), in_grid=k % 2 == 0), adjacent_only=k % 2 == 1)
        for e in TENORS.values()
        for right in Right
        for k in range(30, 71)
    ]
    c = build("XYZ", DAY, SPOT, R, Q, dict(TENORS), quotes)
    tgt = load().targets
    assert all(k % 2 == 0 for k in (p.quote.strike for p in c.contracts))
    s11, s12 = _strikes(st.condor(c, tgt)), _strikes(st.condor_narrow(c, tgt))
    assert [k for q, _, k in s11 if q < 0] == [k for q, _, k in s12 if q < 0]  # shared shorts
    assert all(k % 2 == 1 for q, _, k in s12 if q > 0)  # the adjacent strikes
    for built in (st.credit_spread(c, tgt), st.strangle(c, tgt), st.condor(c, tgt)):
        assert all(k % 2 == 0 for _, _, k in _strikes(built))
