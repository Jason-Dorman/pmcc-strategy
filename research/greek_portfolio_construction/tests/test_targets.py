"""SPEC §4.3 to §5: what the snapshot asks for."""

from datetime import date

import pytest

from research.greek_portfolio_construction import targets as t
from research.greek_portfolio_construction.bsm import Right
from research.greek_portfolio_construction.settings import expiries, load


def test_candidates_round_to_the_likely_grid_first_and_coarse_first_far_out() -> None:
    assert t.candidates(741.3, 741.3, coarse=False) == (740.0, 742.5, 750.0)
    assert t.candidates(741.3, 741.3, coarse=True) == (750.0, 740.0, 742.5)
    assert t.candidates(12.3, 12.3, coarse=False) == (12.5, 12.0)
    assert t.candidates(61.8, 61.8, coarse=False) == (62.0, 62.5, 60.0)


def test_z_strike_is_the_lognormal_level() -> None:
    assert t.z_strike(100, 0.0, 0.2, 30) == pytest.approx(100)
    assert t.z_strike(100, -1.0, 0.2, 365) == pytest.approx(100 * 0.8187307531)


def test_choose_tenors_takes_the_nearest_listed_expiry_and_a_far_leap() -> None:
    day = date(2026, 12, 7)
    listed = [
        date(2026, 12, 11),
        date(2026, 12, 18),
        date(2027, 1, 15),
        date(2027, 3, 19),
        date(2027, 6, 17),
        date(2028, 1, 21),
    ]
    got = t.choose_tenors(listed, day, {"T7": 7, "T30": 30, "T90": 90, "LEAP": 400}, 300)
    assert got["T7"] == date(2026, 12, 11)  # 4 days beats 11
    assert got["T30"] == date(2027, 1, 15)  # 39 beats 11 and 102
    assert got["T90"] == date(2027, 3, 19)  # 102
    assert got["LEAP"] == date(2028, 1, 21)


def test_choose_tenors_breaks_a_tie_toward_the_later_expiry() -> None:
    day = date(2026, 12, 7)
    got = t.choose_tenors([date(2026, 12, 10), date(2026, 12, 18)], day, {"T7": 7}, 1)
    assert got["T7"] == date(2026, 12, 18)  # 3 and 11 days: both 4 from 7
    got = t.choose_tenors([date(2026, 12, 12), date(2026, 12, 16)], day, {"T7": 7}, 1)
    assert got["T7"] == date(2026, 12, 16)  # 5 and 9 days: both 2 from 7


def test_choose_tenors_has_no_leap_without_a_far_expiry() -> None:
    got = t.choose_tenors([date(2027, 6, 17)], date(2026, 12, 7), {"LEAP": 400}, 300)
    assert "LEAP" not in got


def test_wing_strikes_stay_within_the_fraction_band_and_on_whole_cents() -> None:
    offsets = (0.5, 1.0, 2.0, 2.5, 5.0, 10.0)
    assert t.wing_strikes(700.0, -1, 740.0, offsets, 0.001, 0.05) == (
        699.0,
        698.0,
        697.5,
        695.0,
        690.0,
    )
    assert t.wing_strikes(11.5, -1, 12.0, offsets, 0.001, 0.05) == (11.0,)
    assert t.wing_strikes(30.0, 1, 30.0, offsets, 0.001, 0.05) == (30.5, 31.0)


def test_ric_spells_the_live_and_the_expired_forms() -> None:
    assert t.ric("SPY", date(2027, 1, 15), Right.CALL, 740.0, expired=False) == "SPYA152774000.U"
    assert t.ric("SPY", date(2027, 1, 15), Right.PUT, 740.0, expired=False) == "SPYM152774000.U"
    assert t.ric("F", date(2024, 12, 20), Right.CALL, 11.0, expired=True) == "FL202401100.U^L24"
    assert t.ric("SPY", date(2027, 1, 15), Right.CALL, 1000.5, expired=False) is None


def test_spec_expiries_are_fridays_or_the_thursday_before_a_holiday() -> None:
    raw = load().raw
    days = [*expiries(raw, "weekly"), *expiries(raw, "monthly"), *expiries(raw, "leaps")]
    thursdays = {date(2026, 12, 31), date(2027, 6, 17)}  # Jan 1 and Juneteenth (observed)
    for d in days:
        assert d.weekday() == (3 if d in thursdays else 4), d
    for d in [*expiries(raw, "monthly"), *expiries(raw, "leaps")]:
        assert 15 <= d.day + (1 if d in thursdays else 0) <= 21, d  # the third Friday
