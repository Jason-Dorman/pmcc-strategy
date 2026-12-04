"""The probe's offline parts: RIC spellings, samples, legs, and what a contract's bars count."""

from datetime import UTC, date, datetime

import polars as pl
import pytest

from pmcc.data.provider import Interval, raw_schema
from research.conditional_option_risk_pricing import data_acquisition as da
from research.conditional_option_risk_pricing.data_acquisition import Caret, Right, Spelling

EQUITY_EXPIRED = Spelling("QQQ", False, False, Caret.UPPER)
SPXW_LIVE = Spelling("SPXW", True, True, Caret.NONE)


@pytest.mark.parametrize(
    ("spelling", "expiry", "right", "strike", "ric"),
    [
        # LDG §3's examples, proven against LSEG
        (EQUITY_EXPIRED, date(2026, 7, 10), Right.CALL, 625.0, "QQQG102662500.U^G26"),
        (Spelling("UUUU", False, False, Caret.UPPER), date(2026, 6, 12), Right.PUT, 11.0,
         "UUUUR122601100.U^F26"),
        (Spelling("QQQ", False, False, Caret.NONE), date(2026, 9, 18), Right.CALL, 710.0,
         "QQQI182671000.U"),
        # TD-19's, from LSEG's own search
        (SPXW_LIVE, date(2027, 1, 29), Right.CALL, 7730.0, "SPXWa292777300.U"),
        (SPXW_LIVE, date(2027, 1, 29), Right.PUT, 7730.0, "SPXWm292777300.U"),
    ],
)  # fmt: skip
def test_option_ric_matches_proven_rics(
    spelling: Spelling, expiry: date, right: Right, strike: float, ric: str
) -> None:
    assert da.option_ric(spelling, expiry, right, strike) == ric


def test_option_ric_caret_takes_the_call_letter_in_either_case() -> None:
    upper = Spelling("SPXW", True, True, Caret.UPPER)
    lower = Spelling("SPXW", True, True, Caret.LOWER)
    assert da.option_ric(upper, date(2018, 2, 2), Right.PUT, 2800.0) == "SPXWn021828000.U^B18"
    assert da.option_ric(lower, date(2018, 2, 2), Right.PUT, 2800.0) == "SPXWn021828000.U^b18"


def test_option_ric_zero_pads_the_day_and_writes_xsp_in_cents() -> None:
    xsp = Spelling("XSP", False, False, Caret.UPPER)
    assert da.option_ric(xsp, date(2018, 2, 2), Right.CALL, 275.0) == "XSPB021827500.U^B18"


@pytest.mark.parametrize("strike", [10_000.0, 1000.0 + 0.05, 0.0])
def test_option_ric_refuses_strikes_that_do_not_fit(strike: float) -> None:
    with pytest.raises(ValueError, match="five-digit"):
        da.option_ric(SPXW_LIVE, date(2027, 1, 29), Right.CALL, strike)


def test_nth_friday() -> None:
    assert da.nth_friday(2018, 2, 1) == date(2018, 2, 2)
    assert da.nth_friday(2018, 2, 3) == date(2018, 2, 16)
    assert da.nth_friday(2026, 8, 1) == date(2026, 8, 7)


def test_sample_expiries_are_settled_first_fridays_and_third_for_xsp() -> None:
    xsp, spxw = da.UNDERLYINGS[0], da.UNDERLYINGS[1]
    today = date(2018, 8, 6)  # Aug 3 is past by 3 days; Aug 17 isn't yet
    assert da.sample_expiries(spxw, today) == (date(2018, 2, 2), date(2018, 8, 3))
    assert da.sample_expiries(xsp, today) == (date(2018, 2, 2), date(2018, 2, 16), date(2018, 8, 3))


def test_sample_legs_follow_the_spec_shape() -> None:
    spxw = da.UNDERLYINGS[1]
    legs = {leg.label: leg for leg in da.sample_legs(spxw, 2800.0)}
    assert legs["atm_call"].strike == 2800.0
    assert legs["short_put"].strike == 2700.0  # 2,688 rounded to 25
    assert legs["long_put"].strike == 2650.0  # $50 wide
    assert legs["short_call"].strike == 2900.0  # 2,912 rounded to 25
    assert legs["long_call"].strike == 2950.0
    assert legs["long_put"].right is Right.PUT


def test_decision_day_is_the_last_session_thirty_days_out() -> None:
    sessions = [date(2018, 1, 2), date(2018, 1, 3), date(2018, 1, 5)]
    assert da.decision_day(sessions, date(2018, 2, 3)) == date(2018, 1, 3)  # Jan 4 not a session
    assert da.decision_day(sessions, date(2018, 1, 30)) is None


def _rows(ric: str, cells: list[tuple[date, str, float]]) -> pl.DataFrame:
    return pl.DataFrame(
        [(d, ric, f, v) for d, f, v in cells], schema=raw_schema(Interval.DAILY), orient="row"
    )


def test_contract_summary_counts_two_sided_quotes_over_the_life() -> None:
    d1, d2, d3, expiry = date(2018, 1, 3), date(2018, 1, 4), date(2018, 1, 5), date(2018, 1, 8)
    rows = _rows("R", [
        (d1, "BID", 1.0), (d1, "ASK", 1.2),
        (d2, "BID", 0.0), (d2, "ASK", 0.1),  # a zero bid: one-sided
        (d3, "ASK", 0.9),  # no bid at all
    ])  # fmt: skip
    summary = da.contract_summary("R", rows, [d1, d2, d3, expiry], d1, expiry)
    assert summary["life_sessions"] == 3
    assert summary["life_two_sided"] == 1
    assert summary["decision_two_sided"] is True
    assert summary["entry_day"] == "2018-01-04"
    assert summary["entry_two_sided"] is False
    assert summary["fields"] == {"ASK": 3, "BID": 2}


def test_build_samples_anchors_each_expiry_on_its_decision_close() -> None:
    xsp = da.UNDERLYINGS[0]
    closes = {date(2018, 1, 2): 2695.81, date(2018, 1, 3): 2713.06}
    samples, unanchored = da.build_samples(xsp, closes, date(2018, 2, 20))
    assert [s.expiry for s in samples] == [date(2018, 2, 2), date(2018, 2, 16)]
    assert samples[0].decision == date(2018, 1, 3)  # exactly 30 days out: on or before counts
    assert samples[0].spot == pytest.approx(271.306)
    assert unanchored == ()


def test_plan_counts_every_spelling_of_every_sample() -> None:
    estimate = da.plan()
    today = datetime.now(UTC).date()
    first = sum(len(da.sample_expiries(u, today)) * len(u.spellings) for u in da.UNDERLYINGS)
    assert estimate["option_rics_first_stage"] == first
    assert estimate["requests_at_most"] > first
