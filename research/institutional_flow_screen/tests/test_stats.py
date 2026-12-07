"""SPEC §5.3's statistics on known answers."""

import math

import numpy as np
import pytest

from research.institutional_flow_screen import stats as st


def test_newey_west_lag_zero_is_the_white_standard_error_of_the_mean() -> None:
    x = np.array([1.0, 2.0, 3.0, 4.0, 5.0])
    e = st.mean(x, 0)
    n = len(x)
    white = math.sqrt(np.sum((x - x.mean()) ** 2) / n**2 * n / (n - 1))
    assert e.value == pytest.approx(3.0)
    assert e.se == pytest.approx(white)


def test_newey_west_widens_for_positively_overlapping_returns() -> None:
    rng = np.random.default_rng(3)
    daily = rng.normal(0, 1, 2000)
    overlapping = np.convolve(daily, np.ones(5), "valid")
    assert st.mean(overlapping, 9).se > 1.8 * st.mean(overlapping, 0).se


def test_benjamini_hochberg_known_values() -> None:
    q = st.benjamini_hochberg([0.01, 0.04, 0.03, 0.20, math.nan])
    assert q[:4] == pytest.approx([0.04, 0.04 * 4 / 3, 0.04 * 4 / 3, 0.20])
    assert math.isnan(q[4])


def test_holm_known_values() -> None:
    # sorted: 0.01·4, 0.03·3, 0.04·2 → 0.08 lifted to 0.09 (monotone), 0.20·1
    assert st.holm([0.01, 0.04, 0.03, 0.20]) == pytest.approx([0.04, 0.09, 0.09, 0.20])


def test_spearman_ranks_share_ties() -> None:
    from research.institutional_flow_screen.evaluate import ranks

    assert ranks(np.array([0.0, -1.0, 0.0, 1.0, 0.0])).tolist() == [2.0, 0.0, 2.0, 4.0, 2.0]
    signal = np.array([0.0, -1.0, 0.0, 0.0, -1.0])
    indicator = (signal != 0).astype(np.float64)
    assert np.corrcoef(ranks(signal), ranks(indicator))[0, 1] == pytest.approx(-1.0)


def test_ols_recovers_a_known_slope() -> None:
    rng = np.random.default_rng(4)
    x = rng.normal(size=500)
    y = 0.5 * x + rng.normal(0, 0.1, 500)
    e = st.coefficient(y, np.column_stack([np.ones(500), x]), 1, 5)
    assert e.value == pytest.approx(0.5, abs=0.02)
    assert e.p < 1e-10
