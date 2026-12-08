"""DATA_PLAN §3.2, stage 0: what each probe asks. Pure parts only; no network."""

from collections.abc import Sequence
from datetime import date

import polars as pl

from pmcc.data.provider import Interval, RawHistory, raw_schema
from research.greek_portfolio_construction.bsm import Right
from research.greek_portfolio_construction.phase2 import stage0 as s0

TODAY = date(2026, 12, 8)


def test_months_back_clamps_the_day() -> None:
    assert s0.months_back(date(2026, 12, 7), 1) == date(2026, 11, 7)
    assert s0.months_back(date(2026, 3, 31), 1) == date(2026, 2, 28)
    assert s0.months_back(date(2026, 12, 7), 60) == date(2021, 12, 7)


def test_expired_contracts_use_the_caret_form_live_ones_the_plain_form() -> None:
    old = s0.ric_for("F", date(2022, 2, 18), Right.PUT, 12.0, TODAY)
    live = s0.ric_for("F", date(2027, 1, 15), Right.CALL, 12.5, TODAY)
    assert old == "FN182201200.U^B22"
    assert live == "FA152701250.U"
    assert s0.ric_for("F", date(2027, 1, 15), Right.CALL, 1000.0, TODAY) is None


def test_step_of_reads_the_smallest_gap_between_answered_strikes() -> None:
    assert s0.step_of([12.0, 13.0, 12.5]) == 0.5
    assert s0.step_of([100.0, 105.0]) == 5.0
    assert s0.step_of([100.0]) is None


def test_listing_strikes_sit_around_the_money_near_and_80pct_far() -> None:
    cfg = {"steps": {"near": {"F": [0.5, 1.0]}, "far": {"F": [1.0, 2.5]}}}
    assert s0.listing_strikes("weekly", "F", 12.2, cfg) == (11.5, 12.0, 12.5, 13.0)
    assert s0.listing_strikes("leap", "F", 12.2, cfg) == (9.0, 10.0, 11.0, 12.0)


def test_wing_candidates_are_beyond_the_short_nearest_first() -> None:
    got = s0.wing_candidates(20.0, -1, 20.5)  # under $25: grids 0.5, 1, 2.5
    assert got[0] == 19.5
    assert all(k < 20.0 for k in got)
    assert set(got) == {19.5, 19.0, 18.0, 17.5, 15.0}


def test_first_wing_stops_at_a_kept_strike() -> None:
    cands, kept = s0.first_wing(20.0, -1, 20.5, {21.0, 19.0, 17.0})
    assert kept == 19.0
    assert cands == (19.5,)
    none_left, kept_next = s0.first_wing(20.0, -1, 20.5, {19.5})
    assert none_left == ()
    assert kept_next == 19.5


def test_second_wing_is_two_measured_steps_out() -> None:
    assert s0.second_wing(20.0, 19.5) == 19.0
    assert s0.second_wing(600.0, 605.0) == 610.0


class Echo:
    def history(
        self,
        rics: Sequence[str],
        fields: Sequence[str],
        start: date,
        end_exclusive: date,
        interval: Interval,
    ) -> RawHistory:
        return RawHistory(interval, pl.DataFrame(schema=raw_schema(interval)))


def test_counting_counts_calls_and_the_rics_in_them() -> None:
    c = s0.Counting(Echo())
    c.history(["A", "B"], ["BID"], TODAY, TODAY, Interval.DAILY)
    c.history(["C"], ["BID"], TODAY, TODAY, Interval.DAILY)
    assert (c.calls, c.rics_in_calls) == (2, 3)
