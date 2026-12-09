"""GP-23 §5: the American pricer the stress model uses."""

import numpy as np

from research.greek_portfolio_construction import american, bsm
from research.greek_portfolio_construction.bsm import Right


def test_gp23_an_american_value_is_never_below_intrinsic() -> None:
    # A deep-ITM call on a 6% yielder, the case the European model priced below intrinsic.
    got = american.price(True, 120.0, 80.0, 0.25, 0.04, 0.06, 0.30)
    assert got[()] >= 40.0 - 1e-9
    assert bsm.price(Right.CALL, 120.0, 80.0, 0.25, 0.04, 0.06, 0.30) < 40.0


def test_gp23_without_dividends_an_american_call_is_the_european_one() -> None:
    got = american.price(True, 100.0, 100.0, 0.5, 0.03, 0.0, 0.25)[()]
    assert abs(got - bsm.price(Right.CALL, 100.0, 100.0, 0.5, 0.03, 0.0, 0.25)) < 0.02


def test_gp23_an_american_put_is_worth_at_least_the_european_put() -> None:
    euro = bsm.price(Right.PUT, 100.0, 110.0, 1.0, 0.05, 0.0, 0.2)
    got = american.price(False, 100.0, 110.0, 1.0, 0.05, 0.0, 0.2)[()]
    assert got >= euro
    assert got >= 10.0


def test_gp23_it_prices_many_contracts_at_once_and_expired_ones_at_intrinsic() -> None:
    got = american.price(
        np.array([True, False, True]),
        np.array([100.0, 100.0, 100.0]),
        np.array([90.0, 95.0, 110.0]),
        np.array([0.0, 0.1, 0.1]),
        0.03,
        0.0,
        0.25,
    )
    assert got.shape == (3,)
    assert got[0] == 10.0
    assert 0 < got[1] < 5
    assert 0 < got[2] < 10
