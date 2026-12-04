"""SPEC §4 to §6 against numbers worked by hand."""

from datetime import date, timedelta

import numpy as np
import pytest

from research.conditional_option_risk_pricing import probability_distribution as pd_
from research.conditional_option_risk_pricing import spread_pricing as sp
from research.conditional_option_risk_pricing import volatility_forecast as vf
from research.conditional_option_risk_pricing.probability_distribution import Model, State
from research.conditional_option_risk_pricing.spread_pricing import Kind, Quote, Vertical

# --- Step A ---------------------------------------------------------------------------------


def test_step_a_log_returns_align_with_closes() -> None:
    r = vf.log_returns(np.array([100.0, 110.0, 99.0]))
    assert np.isnan(r[0])
    assert r[1] == pytest.approx(np.log(1.1))
    assert r[2] == pytest.approx(np.log(0.9))


def test_step_a_ewma_initializes_on_the_mean_square_then_recurses() -> None:
    r = np.array([np.nan, 0.01, -0.03, 0.02, 0.0])
    v = vf.ewma_variance(r, lam=0.94, init=2)
    assert np.isnan(v[1])
    assert v[2] == pytest.approx((0.01**2 + 0.03**2) / 2)
    assert v[3] == pytest.approx(0.94 * v[2] + 0.06 * 0.02**2)
    assert v[4] == pytest.approx(0.94 * v[3])


def test_step_a_horizon_sigma_scales_with_root_h() -> None:
    assert vf.horizon_sigma(0.0001, 25) == pytest.approx(0.05)
    with pytest.raises(ValueError, match="at least one session"):
        vf.horizon_sigma(0.0001, 0)


def test_step_a_refuses_bad_closes() -> None:
    with pytest.raises(ValueError, match="positive"):
        vf.log_returns(np.array([100.0, 0.0]))


# --- Steps B to D ---------------------------------------------------------------------------


def _days(n: int, start: date = date(2008, 1, 1)) -> list[date]:
    return [start + timedelta(days=2 * i) for i in range(n)]  # ~6 sessions a fortnight's span


def test_step_b_uses_only_windows_closed_by_the_decision() -> None:
    n = 2000  # 2 days apart: ~11 years
    days = _days(n)
    closes = np.exp(np.linspace(0, 1, n))
    variance = np.full(n, 1e-4)
    t, h = n - 1, 20
    index, z = pd_.standardized_outcomes(days, closes, variance, t, h, 10, 5)
    assert index.max() == t - h
    assert days[int(index[0])] >= date(days[t].year - 10, days[t].month, days[t].day)
    step = 1 / (n - 1)
    assert z[0] == pytest.approx(h * step / np.sqrt(h * 1e-4))


def test_step_b_needs_five_years_of_history() -> None:
    n = 800  # ~4.4 years
    index, z = pd_.standardized_outcomes(_days(n), np.ones(n), np.full(n, 1e-4), n - 1, 20, 10, 5)
    assert index.size == 0
    assert z.size == 0


def test_step_c_scales_outcomes_by_today_sigma() -> None:
    z = np.array([-1.0, 0.0, 2.0])
    dist = pd_.distribution(
        Model.CORP_1, 100.0, 0.05, np.arange(3), z, [State.NORMAL] * 3, State.NORMAL, 100
    )
    assert dist is not None
    assert dist.terminal == pytest.approx(100 * np.exp(z * 0.05))
    assert dist.weights == pytest.approx(np.full(3, 1 / 3))


def test_step_d_corp2_shrinks_toward_the_unconditional() -> None:
    states = [State.STRESSED] * 50 + [State.NORMAL] * 150 + [State.UNKNOWN] * 10
    z = np.zeros(len(states))
    dist = pd_.distribution(
        Model.CORP_2, 100.0, 0.05, np.arange(len(states)), z, states, State.STRESSED, 100
    )
    assert dist is not None
    w = 50 / 150
    assert dist.conditional == 50
    assert dist.conditional_weight == pytest.approx(w)
    assert dist.weights.sum() == pytest.approx(1.0)
    assert dist.weights[0] == pytest.approx((1 - w) / 210 + w / 50)
    assert dist.weights[100] == pytest.approx((1 - w) / 210)


def test_step_d_corp2_has_no_distribution_in_an_unknown_state() -> None:
    dist = pd_.distribution(
        Model.CORP_2, 100.0, 0.05, np.arange(1), np.zeros(1), [State.NORMAL], State.UNKNOWN, 100
    )
    assert dist is None


def test_step_d_stressed_needs_both_conditions() -> None:
    closes = np.concatenate([np.full(100, 100.0), [90.0, 90.0, 110.0]])
    vix = np.concatenate([np.full(100, 20.0), [30.0, 15.0, 30.0]])
    vix3m = np.full(103, 22.0)
    states = pd_.market_states(closes, vix, vix3m, 100)
    assert states[98] is State.UNKNOWN  # the average isn't full yet
    assert states[100] is State.STRESSED  # VIX above VIX3M, close below the average
    assert states[101] is State.NORMAL  # below the average but VIX below VIX3M
    assert states[102] is State.NORMAL  # VIX above but the close above the average


def test_distribution_summary_quantiles() -> None:
    z = np.linspace(-1, 1, 101)
    dist = pd_.distribution(
        Model.CORP_1, 100.0, 0.1, np.arange(101), z, [State.NORMAL] * 101, State.NORMAL, 100
    )
    assert dist is not None
    summary = dist.summary()
    assert summary["p50"] == pytest.approx(100.0, abs=0.2)
    assert summary["observations"] == 101


# --- §6 ---------------------------------------------------------------------------------------


def _put_credit(bid: float, ask: float) -> Vertical:
    return Vertical(
        Kind.BULL_PUT_CREDIT, 400.0, 395.0, Quote(bid, bid + 0.1), Quote(ask - 0.1, ask)
    )


def test_s6_the_spec_example() -> None:
    """$5 wide, $1.60 credit, $0.85 liability: +$73, $342 at risk, 21.3% (§6's example)."""
    spread = _put_credit(2.60, 1.00)
    assert spread.price() == pytest.approx(1.60)
    loss = sp.max_loss(spread, 100, 1.0)
    ev = sp.expected_value(spread, 0.85, 100, 1.0)
    assert loss == pytest.approx(342.0)
    assert ev == pytest.approx(73.0)
    assert ev / loss == pytest.approx(0.2135, abs=1e-4)


def test_s6_debit_spread_buys_at_the_ask_and_sells_at_the_bid() -> None:
    spread = Vertical(Kind.BEAR_PUT_DEBIT, 400.0, 395.0, Quote(2.5, 2.7), Quote(1.0, 1.1))
    assert spread.price() == pytest.approx(1.7)
    assert sp.max_loss(spread, 100, 1.0) == pytest.approx(172.0)
    assert sp.expected_value(spread, 2.0, 100, 1.0) == pytest.approx(28.0)


def test_s6_spread_values_are_capped_at_the_width() -> None:
    terminal = np.array([380.0, 397.0, 410.0])
    puts = sp.spread_value(Kind.BULL_PUT_CREDIT, 400.0, 395.0, terminal)
    calls = sp.spread_value(Kind.BULL_CALL_DEBIT, 400.0, 405.0, terminal)
    assert puts == pytest.approx([5.0, 3.0, 0.0])
    assert calls == pytest.approx([0.0, 0.0, 5.0])


@pytest.mark.parametrize(
    ("inner", "outer", "ok"),
    [
        (Quote(1.0, 1.2), Quote(0.5, 0.6), True),
        (Quote(0.0, 0.1), Quote(0.0, 0.05), False),  # zero bids
        (Quote(0.5, 0.6), Quote(0.7, 0.8), False),  # no credit
    ],
)
def test_s6_executable_needs_quotes_and_a_price_inside_the_width(
    inner: Quote, outer: Quote, ok: bool
) -> None:
    assert Vertical(Kind.BEAR_CALL_CREDIT, 400.0, 405.0, inner, outer).executable() is ok


def test_b3_condor_risks_the_wider_wing_less_both_credits() -> None:
    put = Vertical(Kind.BULL_PUT_CREDIT, 400.0, 395.0, Quote(1.0, 1.1), Quote(0.4, 0.5))
    call = Vertical(Kind.BEAR_CALL_CREDIT, 420.0, 425.0, Quote(0.8, 0.9), Quote(0.3, 0.4))
    assert sp.condor_max_loss(put, call, 100, 1.0) == pytest.approx(100 * (5 - 0.9) + 4)


def test_s11_doubled_costs_pay_two_half_spreads_a_leg_and_double_fees() -> None:
    spread = Vertical(Kind.BULL_PUT_CREDIT, 400.0, 395.0, Quote(1.0, 1.2), Quote(0.4, 0.6))
    assert spread.price(1.0) == pytest.approx(1.0 - 0.6)
    assert spread.price(2.0) == pytest.approx(0.6 - 2 * 0.2)
    assert sp.max_loss(spread, 100, 1.0, 2.0) == pytest.approx(100 * (5 - 0.2) + 4)


def test_s10_liquidation_buys_back_credits_at_the_ask_and_sells_debits_at_the_bid() -> None:
    credit = Vertical(Kind.BULL_PUT_CREDIT, 400.0, 395.0, Quote(1.0, 1.2), Quote(0.4, 0.6))
    debit = Vertical(Kind.BEAR_PUT_DEBIT, 400.0, 395.0, Quote(1.0, 1.2), Quote(0.4, 0.6))
    assert credit.liquidation() == pytest.approx(0.8)
    assert debit.liquidation() == pytest.approx(0.4)
