"""SPEC §6.1's Black-Scholes-Merton on textbook values (Hull, S=K=100, T=1, r=5%, vol=20%)."""

import math

import pytest

from research.greek_portfolio_construction import bsm
from research.greek_portfolio_construction.bsm import Right


def test_bsm_prices_match_the_textbook() -> None:
    assert bsm.price(Right.CALL, 100, 100, 1.0, 0.05, 0.0, 0.2) == pytest.approx(10.4506, abs=1e-4)
    assert bsm.price(Right.PUT, 100, 100, 1.0, 0.05, 0.0, 0.2) == pytest.approx(5.5735, abs=1e-4)


def test_bsm_greeks_match_the_textbook_in_the_specs_units() -> None:
    g = bsm.greeks(Right.CALL, 100, 100, 1.0, 0.05, 0.0, 0.2)
    assert g.delta == pytest.approx(0.6368, abs=1e-4)
    assert g.gamma == pytest.approx(0.018762, abs=1e-6)
    assert g.vega == pytest.approx(0.37524, abs=1e-4)  # per vol point
    assert g.theta == pytest.approx(-6.4140 / 365, abs=1e-5)  # per calendar day


def test_bsm_put_call_parity_holds_with_a_dividend_yield() -> None:
    s, k, t, r, q, v = 50.0, 55.0, 0.4, 0.04, 0.03, 0.35
    c = bsm.price(Right.CALL, s, k, t, r, q, v)
    p = bsm.price(Right.PUT, s, k, t, r, q, v)
    assert c - p == pytest.approx(s * math.exp(-q * t) - k * math.exp(-r * t), abs=1e-10)


def test_bsm_at_expiry_is_intrinsic_with_step_delta() -> None:
    assert bsm.price(Right.PUT, 90, 100, 0.0, 0.05, 0.0, 0.2) == pytest.approx(10.0)
    g = bsm.greeks(Right.PUT, 90, 100, 0.0, 0.05, 0.0, 0.2)
    assert (g.delta, g.gamma, g.theta, g.vega) == (-1.0, 0.0, 0.0, 0.0)
    assert bsm.greeks(Right.CALL, 90, 100, 0.0, 0.05, 0.0, 0.2).delta == 0.0


def test_implied_vol_recovers_the_vol_that_priced_it() -> None:
    for right in (Right.CALL, Right.PUT):
        mid = bsm.price(right, 742.0, 700.0, 40 / 365, 0.043, 0.012, 0.17)
        iv = bsm.implied_vol(right, mid, 742.0, 700.0, 40 / 365, 0.043, 0.012)
        assert iv == pytest.approx(0.17, abs=1e-6)


def test_implied_vol_is_none_outside_the_no_arbitrage_bounds() -> None:
    # Below the European lower bound K·e^(−rT) − S ≈ 7.53 no vol prices it.
    assert bsm.implied_vol(Right.PUT, 7.0, 90, 100, 0.5, 0.05, 0.0) is None
    assert bsm.implied_vol(Right.CALL, 0.0, 100, 100, 0.5, 0.05, 0.0) is None
