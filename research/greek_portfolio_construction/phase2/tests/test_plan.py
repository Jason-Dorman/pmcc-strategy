"""DATA_PLAN §3: the acquisition estimate's calendar, bands and reuse. Synthetic inputs only."""

from datetime import date, timedelta

import polars as pl
import pytest

from research.greek_portfolio_construction.phase2 import plan as p
from research.greek_portfolio_construction.phase2.plan import Contract


def weekdays(first: date, last: date, closed: tuple[date, ...] = ()) -> tuple[date, ...]:
    days = (first + timedelta(days=i) for i in range((last - first).days + 1))
    return tuple(d for d in days if d.weekday() < 5 and d not in closed)


def test_monthly_expiry_is_the_third_friday_or_the_session_before_a_holiday() -> None:
    juneteenth = date(2027, 6, 18)
    s = weekdays(date(2027, 6, 1), date(2027, 6, 30), closed=(juneteenth,))
    assert p.monthly_expiry(2027, 6, s) == date(2027, 6, 17)
    assert p.monthly_expiry(2027, 7, s) == date(2027, 7, 16)  # beyond the span: the Friday


def test_after_monthlies_starts_the_window_then_follows_each_expiry() -> None:
    presidents_day = date(2022, 2, 21)
    s = weekdays(date(2022, 1, 3), date(2022, 3, 31), closed=(presidents_day,))
    want = [date(2022, 1, 3), date(2022, 1, 24), date(2022, 2, 22), date(2022, 3, 21)]
    assert p.after_monthlies(s) == want
    assert p.after_monthlies(s, (3,)) == [date(2022, 1, 3), date(2022, 3, 21)]


def test_week_opens_and_finals_follow_holidays() -> None:
    good_friday = date(2022, 4, 15)
    s = weekdays(date(2022, 4, 11), date(2022, 4, 22), closed=(good_friday,))
    assert p.week_opens(s) == [date(2022, 4, 11), date(2022, 4, 18)]
    assert p.week_finals(s)[date(2022, 4, 11)] == date(2022, 4, 14)


def test_expiry_rules() -> None:
    s = weekdays(date(2022, 1, 3), date(2023, 12, 29), closed=(date(2022, 4, 15),))
    day = date(2022, 1, 24)
    assert p.expiry_for({"rule": "monthly_k", "k": 1}, day, s) == date(2022, 2, 18)
    assert p.expiry_for({"rule": "monthly_k", "k": 3}, day, s) == date(2022, 4, 14)
    assert p.expiry_for({"rule": "monthly_nearest", "days": 180}, day, s) == date(2022, 7, 15)
    leap = {"rule": "january_nearest", "days": 400, "min_days": 300}
    assert p.expiry_for(leap, day, s) == date(2023, 1, 20)
    # From August the next January is too near; the one after is nearest 400 days.
    assert p.expiry_for(leap, date(2022, 8, 22), s) == date(2024, 1, 19)


def test_band_spans_the_z_levels_on_the_grid() -> None:
    got = p.band(100.0, 0.20, 365, (-1.0, 0.0), 5.0, 0)
    assert got == [85.0, 90.0, 95.0, 100.0]  # 100·e^−0.2 = 81.9


def test_band_is_widened_to_min_steps_each_side_of_the_money() -> None:
    got = p.band(12.0, 0.10, 7, (-0.25, 0.25), 0.5, 3)
    assert got == [10.5, 11.0, 11.5, 12.0, 12.5, 13.0, 13.5]


def test_band_of_itm_calls_stays_below_the_money() -> None:
    got = p.band(100.0, 0.30, 180, (-1.5, -0.3), 5.0, 0)
    assert max(got) < 100
    assert min(got) >= 70


def test_realized_vol_is_floored_and_needs_history() -> None:
    flat = [100.0] * 70
    assert p.realized_vol(flat, 69, 60, 0.10) == 0.10
    assert p.realized_vol(flat, 30, 60, 0.10) == 0.10
    zigzag = [100.0 * (1.01 if i % 2 else 1.0) for i in range(70)]
    assert p.realized_vol(zigzag, 69, 60, 0.10) == pytest.approx(0.159, abs=0.001)


def test_reuse_needs_ord_to_hold_the_contract_from_the_day_needed_to_expiry() -> None:
    k = Contract("F", date(2022, 2, 18), "P", 12.0)
    later = Contract("F", date(2022, 2, 18), "P", 11.5)
    index = pl.DataFrame(
        {
            "name": ["F", "F"],
            "expiry": [k.expiry, later.expiry],
            "right": ["P", "P"],
            "strike": [12.0, 11.5],
            "first_day": [date(2022, 1, 24), date(2022, 1, 31)],
            "last_day": [date(2022, 2, 17), date(2022, 2, 18)],
        }
    )
    needs = {k: date(2022, 1, 24), later: date(2022, 1, 24)}
    assert p.reused(needs, index, date(2026, 12, 3)) == {k}


def test_contract_sessions_count_from_need_to_expiry() -> None:
    s = weekdays(date(2022, 1, 3), date(2022, 1, 31))
    k = Contract("F", date(2022, 1, 21), "C", 20.0)
    assert p.contract_sessions({k: date(2022, 1, 17)}, s) == 5


def test_step_class_follows_days_to_expiry() -> None:
    cfg = {"steps": {"mid_from_days": 60, "far_from_days": 150}}
    assert [p.step_class(d, cfg) for d in (7, 59, 60, 149, 150, 400)] == [
        "near",
        "near",
        "mid",
        "mid",
        "far",
        "far",
    ]


def test_api_calls_are_batches_plus_one_solo_call_per_miss() -> None:
    assert p.api_calls([4] * 207, 162, 4) == 207 + 162  # stage 0's listings: asks of four
    assert p.api_calls([30, 10], 2.4, 25) == 2 + 1 + 2


def test_a_batch_shares_one_window_so_it_never_spans_expiries() -> None:
    e1, e2 = date(2024, 1, 19), date(2024, 2, 16)
    ks = [Contract("F", e1, "P", k) for k in (11.0, 11.5)] + [Contract("F", e2, "P", 11.0)]
    assert sorted(p.window_groups(ks)) == [1, 2]
