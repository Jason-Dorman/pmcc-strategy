"""GP-23 §3, the hourly window: what it asks and how it keeps it. A fake provider; no network."""

from collections.abc import Sequence
from datetime import UTC, date, datetime
from pathlib import Path

import polars as pl
import pytest

from pmcc.data.provider import Interval, RawHistory, raw_schema
from research.greek_portfolio_construction.phase2 import hourly as h
from research.greek_portfolio_construction.phase2 import plan

TODAY = date(2026, 12, 8)


class Book:
    """Answers the RICs in `listed`, daily and hourly, with one bar each; records every call."""

    def __init__(self, listed: set[str]) -> None:
        self.listed = listed
        self.calls: list[tuple[tuple[str, ...], Interval]] = []

    def history(
        self,
        rics: Sequence[str],
        fields: Sequence[str],
        start: date,
        end_exclusive: date,
        interval: Interval,
    ) -> RawHistory:
        self.calls.append((tuple(rics), interval))
        found = [r for r in rics if r in self.listed]
        stamp: date | datetime = (
            start if interval is Interval.DAILY else datetime(2026, 1, 5, 19, tzinfo=UTC)
        )
        rows = pl.DataFrame(
            {
                "bar_start": [stamp] * len(found),
                "ric": found,
                "field": ["BID"] * len(found),
                "value": [1.0] * len(found),
            },
            schema=raw_schema(interval),
        )
        return RawHistory(interval, rows)


def need(strike: float, first: date, expiry: date = date(2026, 1, 9)) -> h.Need:
    return h.Need(plan.Contract("F", expiry, "P", strike), "W7", first, expiry)


def test_gp23_groups_share_a_window_per_name_expiry_and_month_of_first_need() -> None:
    a = need(12.0, date(2026, 1, 5))
    b = need(12.5, date(2026, 1, 5))
    c = need(13.0, date(2026, 2, 2), date(2026, 2, 6))
    gs = h.groups([c, a, b])
    assert [g.month for g in gs] == ["2026-01", "2026-02"]
    assert gs[0].needs == (a, b)
    assert gs[0].start == date(2026, 1, 5)
    assert gs[0].end_exclusive == date(2026, 1, 10)


def test_gp23_counting_tells_retries_from_new_calls() -> None:
    c = h.Counting(Book(set()))
    c.history(["A"], ["BID"], TODAY, TODAY, Interval.DAILY)
    c.history(["A"], ["BID"], TODAY, TODAY, Interval.DAILY)
    c.history(["B"], ["BID"], TODAY, TODAY, Interval.DAILY)
    assert (c.calls, c.rics, c.retries) == (3, 3, 1)


def test_gp23_earliest_takes_the_first_hourly_session_of_underlying_or_option() -> None:
    probe = pl.DataFrame(
        {
            "bar_start": [datetime(2025, 12, 9, 15, tzinfo=UTC), datetime(2026, 1, 2, tzinfo=UTC)],
            "ric": ["F.N", "T.N"],
            "field": ["TRDPRC_1", "TRDPRC_1"],
            "value": [12.0, 25.0],
            "kind": ["underlying", "underlying"],
        }
    )
    side = {
        "underlying_rics": {"F": "F.N", "T": "T.N", "PFE": "PFE.N"},
        "options": [
            {"name": "T", "week_open": "2025-12-15", "hourly_bars": 8},
            {"name": "PFE", "week_open": "2025-12-15", "hourly_bars": 0},
        ],
    }
    assert h.earliest(probe, side) == {"F": date(2025, 12, 9), "T": date(2025, 12, 15)}


@pytest.fixture
def parts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(h, "DAILY_PART", tmp_path / "daily")
    monkeypatch.setattr(h, "HOURLY_PART", tmp_path / "hourly")
    return tmp_path


def test_gp23_a_month_asks_daily_then_hourly_only_for_what_answered(parts: Path) -> None:
    ns = [need(12.0, date(2026, 1, 5)), need(12.5, date(2026, 1, 5))]
    listed = h.spelled(ns[0], TODAY, other=False)
    assert listed is not None
    book = Book({listed})
    side = h.pull_month(h.Counting(book), "2026-01", h.groups(ns), TODAY)
    assert side is not None
    assert (side["contracts_asked"], side["contracts_answered"]) == (2, 1)
    assert list(side["misses"].values()) == ["empty"]
    hourly_calls = [r for r, i in book.calls if i is Interval.HOURLY]
    assert hourly_calls == [(listed,)]
    daily = pl.read_parquet(parts / "daily" / "2026-01.parquet")
    assert set(daily["strike"].to_list()) == {12.0}
    assert set(daily.columns) >= {"ric", "name", "stage", "expiry", "first_need", "bar_start"}
    assert pl.read_parquet(parts / "hourly" / "2026-01.parquet").height == 1


def test_gp23_a_kept_month_is_never_asked_again(parts: Path) -> None:
    ns = [need(12.0, date(2026, 1, 5))]
    book = Book(set())
    assert h.pull_month(h.Counting(book), "2026-01", h.groups(ns), TODAY) is not None
    asked = len(book.calls)
    assert h.pull_month(h.Counting(book), "2026-01", h.groups(ns), TODAY) is None
    assert len(book.calls) == asked


def test_gp23_near_expiry_a_miss_is_asked_in_the_other_spelling(parts: Path) -> None:
    recent = need(12.0, date(2026, 11, 30), date(2026, 12, 4))
    other = h.spelled(recent, TODAY, other=True)
    assert other is not None
    assert other != h.spelled(recent, TODAY, other=False)
    side = h.pull_month(h.Counting(Book({other})), "2026-11", h.groups([recent]), TODAY)
    assert side is not None
    assert (side["contracts_answered"], side["respelled"], side["misses"]) == (1, 1, {})


def test_gp23_the_last_weeks_expiry_is_its_friday_not_the_last_cached_session() -> None:
    cfg = h.sources.config()
    got = h.needs({"F": date(2026, 11, 30)}, date(2026, 12, 7), cfg, TODAY)
    weekly = {n.contract.expiry for n in got if n.stage == "W7"}
    assert weekly == {date(2026, 12, 4), date(2026, 12, 11)}
    assert all(n.last <= date(2026, 12, 7) for n in got)


def test_gp23_probe_weeks_expire_on_their_own_last_session() -> None:
    asks = h.probe_asks(["F"], TODAY)
    assert {a.expiry for a in asks if a.week_open == date(2026, 3, 30)} == {date(2026, 4, 2)}
