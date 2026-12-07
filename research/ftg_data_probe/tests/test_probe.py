"""FTG-01's probe: the parts that don't ask LSEG (no network; a fake stands in for lseg-data)."""

# pandas has no type stubs, so pyright strict can't see through it (DEC-83).
# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false

from datetime import date
from typing import Any

import pandas as pd
import pytest

from pmcc.data.lseg.explore import LsegExplore, text
from pmcc.data.provider import ProviderOutageError, TransientError
from research.ftg_data_probe.probe import (
    candidate_strikes,
    decision_day,
    filings_query,
    form_filter,
    legs_for,
    org_filter,
    overlap,
    summary,
)
from research.ftg_data_probe.samples import status_of


class _Named:
    def __init__(self, name: str) -> None:
        self.name = name


class _State:
    def __init__(self, state: str) -> None:
        self.open_state = _Named(state)


class _Sessions:
    def __init__(self, state: str) -> None:
        self._state = state

    def get_default(self) -> _State:
        return _State(self._state)


class _FakeLd:
    """`lseg.data`'s slice `LsegExplore` calls: `get_data` answers `frame`, or raises `error`."""

    def __init__(self, frame: Any = None, error: Exception | None = None, state: str = "Opened"):
        self.session = _Sessions(state)
        self._frame, self._error = frame, error
        self.asked: list[dict[str, Any]] = []

    def get_data(self, **kwargs: Any) -> Any:
        self.asked.append(kwargs)
        if self._error is not None:
            raise self._error
        return self._frame


def test_ftg_text_keeps_a_timestamps_time() -> None:
    assert text(pd.Timestamp("2019-01-29 16:30:00")) == "2019-01-29T16:30:00"
    assert text(float("nan")) is None
    assert text(pd.NaT) is None
    assert text("") is None
    assert text(1.5) == "1.5"


def test_ftg_records_answers_columns_and_text_rows() -> None:
    frame = pd.DataFrame(
        {"Instrument": ["AAPL.O"], "Report Date": [pd.Timestamp("2018-02-01 16:30")]}
    )
    ld = _FakeLd(frame)
    columns, rows = LsegExplore(ld).records(["AAPL.O"], ["TR.EPSActReportDate"], {"Frq": "FQ"})
    assert columns == ["Instrument", "Report Date"]
    assert rows == [["AAPL.O", "2018-02-01T16:30:00"]]
    assert ld.asked[0]["parameters"] == {"Frq": "FQ"}


def test_ftg_records_refused_request_raises_transient_not_no_data() -> None:
    ld = _FakeLd(error=RuntimeError("The access to field(s) denied."))
    with pytest.raises(TransientError, match="access to field"):
        LsegExplore(ld).records(["AAPL.O"], ["TR.SCRelationship"])


def test_ftg_records_closed_session_asks_nothing() -> None:
    ld = _FakeLd(pd.DataFrame(), state="Closed")
    with pytest.raises(ProviderOutageError):
        LsegExplore(ld).records(["AAPL.O"], ["TR.EPSMean"])
    assert ld.asked == []


def test_ftg_summary_counts_rows_with_a_value_beyond_the_instrument() -> None:
    rows = [["AAPL.O", "1", None], ["AAPL.O", None, None], ["NVDA.O", None, "x"]]
    counted = summary(["Instrument", "a", "b"], rows)
    assert counted["n_rows"] == 3
    assert counted["n_filled_rows"] == 2
    assert counted["by_instrument"] == {"AAPL.O": 1, "NVDA.O": 1}
    assert counted["non_null"] == {"Instrument": 3, "a": 1, "b": 1}


def test_ftg_overlap_identical_answers_score_one() -> None:
    rows = [["AAPL.O", "x"], ["AAPL.O", "y"]]
    assert overlap(rows, list(reversed(rows)))["jaccard"] == 1.0
    assert overlap(rows, [["AAPL.O", "x"]])["only_this"] == 1


def test_ftg_candidate_strikes_cover_each_listing_step() -> None:
    strikes = candidate_strikes(98.84)
    assert strikes["atm"] == [99.0, 100.0]
    assert strikes["otm_put"] == [95.0]
    assert strikes["otm_call"] == [105.0]
    assert 13.0 in candidate_strikes(12.82)["atm"]


def test_ftg_legs_spell_big_strikes_in_tenths_with_lower_case_month() -> None:
    rics = [leg[3] for leg in legs_for("AVGO", 1392.24, date(2024, 6, 21))]
    assert "AVGOf212413900.U^F24" in rics  # call, $1,390 in tenths
    assert "AVGOr212413900.U^F24" in rics  # put: its own month letter, the call's in the caret
    small = [leg[3] for leg in legs_for("SWKS", 98.84, date(2018, 6, 15))]
    assert "SWKSF151810000.U^F18" in small


def test_ftg_decision_day_is_the_last_close_a_month_before_expiry() -> None:
    closes = {date(2024, 5, 21): 1.0, date(2024, 5, 22): 1.0, date(2024, 5, 23): 1.0}
    assert decision_day(closes, date(2024, 6, 21)) == date(2024, 5, 22)
    assert decision_day({}, date(2024, 6, 21)) is None


def test_ftg_filings_query_joins_two_filters_with_and() -> None:
    one = filings_query([org_filter("4295905573")], 5)
    two = filings_query([org_filter("4295905573"), form_filter("8-K")], 5)
    assert "filter: {FilingDocument" in one
    assert "AND" not in one
    assert "filter: {AND: [" in two
    assert '"8-K"' in two
    assert "limit: 5" in two


@pytest.mark.parametrize(
    ("error", "word"),
    [
        ("LDError: The access to field(s) denied.", "access_denied"),
        ("ScopeError: Insufficient scope for key=/data/news/v1/headlines", "no_scope"),
        ("LDError: Unable to resolve all requested fields in ['TR.X']", "unknown_field"),
        ("LDError: The 'FQ2020Q3' is unrecognized for parameter 'Period'.", "bad_parameter"),
        ("LDError: The read operation timed out", "timeout"),
        ("something else", "error"),
    ],
)
def test_ftg_status_words_follow_lseg_wording(error: str, word: str) -> None:
    assert status_of({"error": error}) == word


def test_ftg_status_tells_an_empty_answer_from_a_filled_one() -> None:
    assert status_of({"n_filled_rows": 0}) == "empty"
    assert status_of({"n_filled_rows": 3}) == "answered"
