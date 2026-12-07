"""Two-way cluster-robust OLS (SPEC §8): checked against hand computations and known limits."""

import numpy as np
import pytest

from research.fundamental_transmission.stats import fit, mean_ci


def test_ols_coefficients_match_least_squares() -> None:
    rng = np.random.default_rng(1)
    x = rng.normal(size=200)
    y = 0.5 + 2.0 * x + rng.normal(scale=0.1, size=200)
    groups = np.arange(200) // 4
    out = fit(y, np.column_stack([np.ones(200), x]), [groups])
    assert out.coef[1] == pytest.approx(2.0, abs=0.05)
    assert out.coef[0] == pytest.approx(0.5, abs=0.05)


def test_one_way_cluster_matches_hand_sandwich() -> None:
    y = np.array([1.0, 2.0, 2.5, 4.0, 3.0, 6.5])
    x = np.column_stack([np.ones(6), np.array([0.0, 1.0, 1.0, 2.0, 2.0, 3.0])])
    g = np.array([0, 0, 1, 1, 2, 2])
    out = fit(y, x, [g])
    bread = np.linalg.inv(x.T @ x)
    resid = y - x @ (bread @ x.T @ y)
    meat = sum(np.outer(x[g == k].T @ resid[g == k], x[g == k].T @ resid[g == k]) for k in range(3))
    scale = 3 / 2 * (6 - 1) / (6 - 2)
    expected = scale * bread @ meat @ bread
    assert out.se[1] == pytest.approx(np.sqrt(expected[1, 1]))
    assert out.df == 2


def test_two_way_with_identical_clusterings_equals_one_way() -> None:
    rng = np.random.default_rng(2)
    y = rng.normal(size=60)
    g = np.arange(60) // 3
    one = fit(y, np.ones((60, 1)), [g])
    two = fit(y, np.ones((60, 1)), [g, g.copy()])
    assert two.se[0] == pytest.approx(one.se[0])


def test_clustered_errors_widen_when_observations_repeat() -> None:
    rng = np.random.default_rng(3)
    base = rng.normal(size=40)
    y = np.repeat(base, 5)  # each cluster is one draw seen five times
    g = np.repeat(np.arange(40), 5)
    naive = fit(y, np.ones((200, 1)), [np.arange(200)])
    clustered = fit(y, np.ones((200, 1)), [g])
    assert clustered.se[0] > 2 * naive.se[0]
    assert clustered.clusters == 40


def test_mean_ci_excludes_zero_only_for_a_clear_effect() -> None:
    rng = np.random.default_rng(4)
    g = np.arange(100)
    clear = mean_ci(1.0 + rng.normal(scale=0.5, size=100), [g])
    noise = mean_ci(rng.normal(scale=0.5, size=100), [g])
    assert clear.low > 0
    assert noise.low < 0 < noise.high


def test_too_few_clusters_gives_no_interval() -> None:
    out = mean_ci(np.array([1.0, 2.0]), [np.array([0, 0])])
    assert out.clusters == 1
    assert np.isnan(out.low)
