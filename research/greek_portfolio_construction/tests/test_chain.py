"""GP-06: the closing bar's quote is preferred to the daily bar's final one."""

from datetime import UTC, date, datetime

import polars as pl
import pytest

from research.greek_portfolio_construction.chain import quotes

DAY = date(2026, 12, 7)


def _daily(ric: str, bid: float, ask: float) -> pl.DataFrame:
    return pl.DataFrame(
        {
            "part": "grid",
            "name": "XLF",
            "tenor": "T30",
            "label": "C+0.00",
            "expiry": date(2027, 1, 15),
            "right": "C",
            "strike": 56.0,
            "ric": ric,
            "day": DAY,
            "field": ["BID", "ASK", "OPINT_1"],
            "value": [bid, ask, 17.0],
        }
    )


def _hourly(ric: str, hour_utc: int, bid: float, ask: float) -> pl.DataFrame:
    stamp = datetime(2026, 12, 7, hour_utc, tzinfo=UTC)
    return pl.DataFrame(
        {
            "bar_start": [stamp, stamp],
            "ric": [ric, ric],
            "field": ["BID", "ASK"],
            "value": [bid, ask],
        },
        schema={
            "bar_start": pl.Datetime("us", "UTC"),
            "ric": pl.String(),
            "field": pl.String(),
            "value": pl.Float64(),
        },
    )


def test_gp06_the_1500_et_bar_replaces_a_post_close_daily_quote() -> None:
    hourly = pl.concat([_hourly("A", 20, 1.68, 1.72), _hourly("A", 21, 0.37, 3.70)])  # EST: 15, 16
    [q] = quotes(_daily("A", 0.37, 3.70), DAY, hourly)
    assert (q.bid, q.ask, q.source) == (1.68, 1.72, "close bar")
    assert q.mid == pytest.approx(1.70)
    assert q.daily_spread_pct == pytest.approx(3.33 / 2.035, abs=1e-3)


def test_gp06_without_a_two_sided_closing_bar_the_daily_quote_stays() -> None:
    [q] = quotes(_daily("A", 1.60, 1.80), DAY, _hourly("A", 20, 0.0, 1.75))
    assert (q.bid, q.ask, q.source) == (1.60, 1.80, "daily")
