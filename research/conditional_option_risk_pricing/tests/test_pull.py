"""The pull's weeks, expiries, bands and rows, end to end over a fake provider."""

from collections.abc import Sequence
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import polars as pl
import pytest

from pmcc.data.provider import Interval, NoDataError, RawHistory, raw_schema
from research.conditional_option_risk_pricing import pull
from research.conditional_option_risk_pricing.settings import load


def _sessions(start: date, end: date) -> list[date]:
    days: list[date] = []
    d = start
    while d <= end:
        if d.weekday() < 5:
            days.append(d)
        d += timedelta(days=1)
    return days


def test_week_starts_take_each_iso_week_first_session() -> None:
    days = [date(2018, 1, 2), date(2018, 1, 3), date(2018, 1, 9), date(2018, 1, 15)]
    assert pull.week_starts(days, date(2018, 1, 1), date(2018, 1, 31)) == [
        date(2018, 1, 2), date(2018, 1, 9), date(2018, 1, 15)
    ]  # fmt: skip


def test_expiry_candidates_order_nearest_thirty_then_earlier() -> None:
    trade = load().trade
    t = date(2018, 1, 8)  # Monday
    sessions = set(_sessions(t, t + timedelta(days=40)))
    got = pull.expiry_candidates(sessions, t, trade)
    assert got[0] == date(2018, 2, 7)  # 30 days, a Wednesday
    assert got[1:3] == [date(2018, 2, 6), date(2018, 2, 8)]  # 29 and 31: the earlier first
    assert all(28 <= (d - t).days <= 35 for d in got)


def test_band_rounds_outward_on_the_step() -> None:
    assert pull.band(2601.3, 2648.2, 25.0) == (2600.0, 2625.0, 2650.0)
    assert pull.band(250.5, 253.0, 1.0) == (250.0, 251.0, 252.0, 253.0)


class FakeProvider:
    """Answers the RICs in `listed` with a bid and ask on every session; anything else is
    unlisted. It never fails otherwise, so the fetch's retries never sleep."""

    def __init__(self, sessions: Sequence[date], listed: set[str]) -> None:
        self.sessions = sessions
        self.listed = listed

    def history(
        self, rics: Sequence[str], fields: Sequence[str], start: date, end_exclusive: date,
        interval: Interval,
    ) -> RawHistory:  # fmt: skip
        known = [r for r in rics if r in self.listed]
        if not known:
            raise NoDataError("no data", ("TS.Interday.UserRequestError.70005",))
        rows = [
            (d, r, f, v)
            for r in known
            for d in self.sessions
            if start <= d < end_exclusive
            for f, v in (("BID", 1.0), ("ASK", 1.2))
        ]
        frame = pl.DataFrame(rows, schema=raw_schema(Interval.DAILY), orient="row")
        return RawHistory(Interval.DAILY, frame)


def test_pull_year_keeps_each_contract_from_decision_to_expiry(tmp_path: Path) -> None:
    config = load()
    inst = config.instruments["SPXW"]
    days = _sessions(date(2012, 1, 2), date(2018, 3, 30))
    closes = np.full(len(days), 2700.0) * np.exp(np.sin(np.arange(len(days)) / 7) / 100)
    underlying = pl.DataFrame({"day": days, "SPX": closes, "XSP": closes / 10})
    # Only Fridays are listed expiries, and only $25 strikes are listed.
    listed: set[str] = set()
    for e in days:
        if e.weekday() != 4:
            continue
        for k in range(2000, 3500, 25):
            for right in (pull.Right.CALL, pull.Right.PUT):
                listed.update(pull.rics_for(inst, e, right, float(k), date(2026, 12, 4)))
    provider = FakeProvider(days, listed)
    done = pull.pull_year(
        provider, inst, config.trade, underlying, 2018, date(2026, 12, 4),
        config.model.ewma_lambda, config.model.ewma_init_returns,
    )  # fmt: skip
    weeks = done.sidecar["weeks"]
    with_expiry = [w for w in weeks if w["expiry"]]
    assert with_expiry, "some week must find a Friday expiry"
    assert all(date.fromisoformat(w["expiry"]).weekday() == 4 for w in with_expiry)
    rows = done.rows
    assert rows.filter(pl.col("day") < pl.col("decision")).height == 0
    assert rows.filter(pl.col("day") > pl.col("expiry")).height == 0
    assert set(rows["strike"].to_list()) <= {float(k) for k in range(2000, 3500, 25)}
    assert (
        rows.select("decision", "right", "strike").unique().height
        == rows.select("decision", "right", "strike", "ric").unique().height
    )  # one RIC form per contract
    out = tmp_path / "SPXW" / "2018.parquet"
    pull.write_new(rows, out, done.sidecar)
    assert pl.read_parquet(out).height == rows.height
    with pytest.raises(FileExistsError):
        pull.write_new(rows, out, done.sidecar)
