"""DATA_PLAN §1.3: whether a cached XSP band holds a ~0.20-delta short with its wing. Synthetic."""

from datetime import date

import polars as pl

from research.greek_portfolio_construction.bsm import Right
from research.greek_portfolio_construction.phase2 import coverage as cv


def puts(strikes: range, iv: float = 0.20) -> list[cv.Quote]:
    return [(30, float(k), iv) for k in strikes]


def test_side_ok_finds_the_020_delta_put_and_its_wing_one_width_lower() -> None:
    # At S=100, 20% vol, 30 days, the 0.20-delta put is near 95; 90 is listed.
    assert cv.side_ok(puts(range(88, 101)), 100.0, 0.04, Right.PUT)


def test_side_ok_fails_when_the_wing_is_outside_the_band() -> None:
    # The band stops at 93: the nearest-to-0.20 put has no strike five lower.
    assert not cv.side_ok(puts(range(93, 101)), 100.0, 0.04, Right.PUT)


def test_side_ok_checks_calls_above() -> None:
    calls = [(30, float(k), 0.20) for k in range(100, 113)]
    assert cv.side_ok(calls, 100.0, 0.04, Right.CALL)
    assert not cv.side_ok([], 100.0, 0.04, Right.CALL)


def test_ord_panels_count_contracts_and_decisions_per_tenor() -> None:
    index = pl.DataFrame(
        {
            "name": ["F", "F", "F"],
            "tenor": ["m1", "m1", "m2"],
            "label": ["P+0", "P-5", "P+0"],
            "expiry": [date(2022, 2, 18)] * 3,
            "right": ["P"] * 3,
            "strike": [12.0, 11.5, 12.0],
            "first_decision": [date(2022, 1, 24)] * 3,
            "first_day": [date(2022, 1, 24)] * 3,
            "last_day": [date(2022, 2, 18)] * 3,
        }
    )
    got = cv.ord_panels(index).to_dicts()
    assert [(r["tenor"], r["contracts"], r["decisions"], r["labels"]) for r in got] == [
        ("m1", 2, 1, "P+0 P-5"),
        ("m2", 1, 1, "P+0"),
    ]
