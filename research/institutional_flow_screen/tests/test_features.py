"""IFA-01's definitions (SPEC §2.1, §3, §4, §6) on hand-made inputs."""

import math
from collections.abc import Callable
from datetime import date, timedelta

import numpy as np
import pytest

from research.institutional_flow_screen import data as dt
from research.institutional_flow_screen import features as fx


def weekdays(first: date, last: date) -> list[date]:
    out: list[date] = []
    d = first
    while d <= last:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


# ── §2.1 total-return adjustment ─────────────────────────────────────────────────────────────


def test_dividend_is_earned_only_when_ex_date_is_after_entry() -> None:
    days = weekdays(date(2020, 1, 6), date(2020, 1, 10))  # Mon … Fri
    close = np.array([100.0, 100.0, 99.0, 99.0, 99.0])  # drops by the $1 dividend on Wed
    events = [dt.Distribution(date(2020, 1, 8), 1.0)]
    factor, unknown, skipped, applied = dt.back_factors(days, close, close, events)
    adj = close * factor
    assert applied == 1
    assert not skipped
    assert not unknown.any()
    assert adj[2] / adj[1] - 1 == pytest.approx(0.0)  # Tue close → Wed close: no loss
    opens = adj.copy()
    assert adj[4] / opens[2] - 1 == pytest.approx(0.0)  # entry at Wed's open: already ex
    assert adj[2] / opens[1] - 1 == pytest.approx(0.0)  # entry Tue, exit Wed: earns it


def test_distribution_already_in_lseg_bars_is_skipped() -> None:
    days = weekdays(date(2020, 1, 6), date(2020, 1, 8))
    unadjusted = np.array([100.0, 100.0, 99.0])
    adjusted = np.array([99.0, 99.0, 99.0])  # LSEG scaled the history: a ratio step
    events = [dt.Distribution(date(2020, 1, 8), 1.0)]
    factor, _, skipped, applied = dt.back_factors(days, unadjusted, adjusted, events)
    assert skipped == (date(2020, 1, 8),)
    assert applied == 0
    assert np.allclose(factor, 1.0)


def test_distribution_without_amount_is_flagged_not_imputed() -> None:
    days = weekdays(date(2020, 1, 6), date(2020, 1, 8))
    close = np.array([100.0, 100.0, 99.0])
    factor, unknown, _, applied = dt.back_factors(
        days, close, close, [dt.Distribution(date(2020, 1, 8), None)]
    )
    assert applied == 0
    assert unknown.tolist() == [False, False, True]
    assert np.allclose(factor, 1.0)


def test_ex_date_on_a_holiday_moves_to_the_next_session() -> None:
    days = [date(2020, 1, 2), date(2020, 1, 3), date(2020, 1, 6)]
    close = np.array([100.0, 100.0, 100.0])
    factor, _, _, _ = dt.back_factors(days, close, close, [dt.Distribution(date(2020, 1, 4), 1.0)])
    assert factor.tolist() == pytest.approx([0.99, 0.99, 1.0])


# ── §4 IFA-C: settlement deadlines ───────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("month_end", "deadline"),
    [
        (date(2017, 8, 31), date(2017, 8, 28)),  # T+3
        (date(2017, 9, 29), date(2017, 9, 27)),  # T+2 from Sep 5 2017
        (date(2024, 4, 30), date(2024, 4, 26)),  # T+2
        (date(2024, 5, 31), date(2024, 5, 30)),  # T+1 from May 28 2024
    ],
)
def test_c_deadline_follows_the_settlement_cycle(month_end: date, deadline: date) -> None:
    days = weekdays(month_end - timedelta(days=20), month_end + timedelta(days=5))
    marked = [d for d, m in zip(days, fx.deadline_mask(days), strict=True) if m]
    assert deadline in marked
    assert all(not (deadline < d <= month_end) for d in marked)


def test_c_signal_is_short_the_session_before_the_deadline() -> None:
    days = weekdays(date(2024, 5, 1), date(2024, 6, 7))
    s = fx._next_is(fx.deadline_mask(days), -1.0)  # pyright: ignore[reportPrivateUsage]
    shorts = [days[i] for i in np.flatnonzero(s == -1)]
    assert shorts == [date(2024, 5, 29)]  # known at May 29's close, entry May 30's open


# ── §4 IFA-A: rebalancing deviation ──────────────────────────────────────────────────────────


def test_a_deviation_resets_at_each_month_end() -> None:
    days = weekdays(date(2020, 1, 27), date(2020, 2, 4))  # Jan 31 is the month-end
    i_me = days.index(date(2020, 1, 31))
    equity = np.full(len(days), 100.0)
    bond = np.full(len(days), 50.0)
    equity[i_me + 1 :] = 110.0  # +10% after the month-end
    d = fx.allocation_deviation(days, equity, bond)
    w = 0.6 * 1.1 / (0.6 * 1.1 + 0.4)
    assert d[i_me + 1] == pytest.approx(w - 0.6)
    assert math.isnan(d[0])  # no earlier month-end in the data


def test_a_signal_sells_the_overweight_sleeve() -> None:
    d = np.array([0.03, -0.03, 0.001, math.nan])
    s = fx.thresholded(-d, d, 0.02)
    assert s[:3].tolist() == [-1.0, 1.0, 0.0]
    assert math.isnan(s[3])


# ── §4 IFA-B: volatility targeting ───────────────────────────────────────────────────────────


def test_b_exposure_is_capped() -> None:
    e = fx.exposure(np.array([0.05, 0.10, 0.20]))
    assert e.tolist() == pytest.approx([1.5, 1.0, 0.5])


def test_b_exposure_change_is_today_minus_yesterday() -> None:
    de = fx.exposure_change(np.array([0.10, 0.20, 0.20]))
    assert math.isnan(de[0])
    assert de[1:].tolist() == pytest.approx([-0.5, 0.0])


def test_realized_vol_uses_only_the_last_twenty_returns() -> None:
    rng = np.random.default_rng(0)
    close = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, 60)))
    vol = fx.realized_vol(close)
    logs = np.diff(np.log(close))
    assert vol[30] == pytest.approx(math.sqrt(252) * np.std(logs[10:30], ddof=1))
    assert math.isnan(vol[19])
    assert not math.isnan(vol[20])


def test_features_never_look_ahead() -> None:
    rng = np.random.default_rng(1)
    days = weekdays(date(2019, 11, 1), date(2020, 3, 31))
    equity = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, len(days))))
    bond = 100 * np.exp(np.cumsum(rng.normal(0, 0.003, len(days))))
    t = 60
    changed_e, changed_b = equity.copy(), bond.copy()
    changed_e[t + 1 :] *= 1.3
    changed_b[t + 1 :] *= 0.8
    builders: list[Callable[[dt.Array, dt.Array], dt.Array]] = [
        lambda e, b: fx.allocation_deviation(days, e, b),
        lambda e, b: fx.exposure_change(fx.realized_vol(e)),
        lambda e, b: fx.lagged_ratio(e, 20),
    ]
    for fn in builders:
        assert np.allclose(fn(equity, bond)[: t + 1], fn(changed_e, changed_b)[: t + 1],
                           equal_nan=True)  # fmt: skip


# ── §4 IFA-D ─────────────────────────────────────────────────────────────────────────────────


def test_d_needs_two_agreeing_votes_and_no_dissent() -> None:
    a = np.array([1.0, 1.0, 1.0, -1.0, 0.0, math.nan])
    b = np.array([1.0, 0.0, -1.0, -1.0, 0.0, 1.0])
    c = np.array([0.0, 0.0, 0.0, -1.0, -1.0, 1.0])
    d = fx.aligned_vote([a, b, c])
    assert d[:5].tolist() == [1.0, 0.0, 0.0, -1.0, 0.0]
    assert math.isnan(d[5])


# ── §3 outcomes and §6 periods ───────────────────────────────────────────────────────────────


def test_forward_return_enters_next_open_exits_hth_close() -> None:
    opens = np.array([10.0, 11.0, 12.0, 13.0])
    closes = np.array([10.5, 11.5, 12.5, 13.5])
    r = fx.forward_return(opens, closes, 2, np.zeros(4, dtype=np.bool_))
    assert r[0] == pytest.approx(12.5 / 11.0 - 1)
    assert math.isnan(r[2])
    assert math.isnan(r[3])


def test_forward_return_drops_windows_over_an_unknown_ex_date() -> None:
    opens = closes = np.ones(6)
    unknown = np.zeros(6, dtype=np.bool_)
    unknown[3] = True
    r1 = fx.forward_return(opens, closes, 1, unknown)
    r3 = fx.forward_return(opens, closes, 3, unknown)
    assert not math.isnan(r1[2])  # entry on the ex session itself: no dividend involved
    assert math.isnan(r3[0])
    assert math.isnan(r3[1])
    assert not math.isnan(r3[2])


def test_period_drops_observations_that_straddle_a_boundary() -> None:
    days = [date(2017, 12, 27), date(2017, 12, 28), date(2017, 12, 29), date(2018, 1, 2),
            date(2018, 1, 3)]  # fmt: skip
    k = fx.period_index(days, 2)
    assert k.tolist() == [0, -1, 1, -1, -1]
