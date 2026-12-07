"""Timestamp alignment and look-ahead prevention (SPEC §4 to §6)."""

from datetime import UTC, date, datetime, timedelta

import numpy as np
import polars as pl
import pytest

from research.fundamental_transmission.events import (
    Brokers,
    Calendar,
    Consensus,
    Links,
    Prices,
    Reports,
    revision,
    source_events,
    standardized,
)
from research.fundamental_transmission.lseg_pull import next_label, period_parameter
from research.fundamental_transmission.normalize import (
    detail_aligned,
    et_to_utc,
    misaligned_analysts,
    utc_stamp,
)

# Mon 2019-01-28 … Fri 2019-02-01, then Mon 2019-02-04.
DAYS = [date(2019, 1, 28) + timedelta(days=d) for d in (0, 1, 2, 3, 4, 7, 8, 9, 10, 11, 14)]
CAL = Calendar.of(DAYS)


def utc(*args: int) -> datetime:
    return datetime(*args, tzinfo=UTC)


# ── time zones ──────────────────────────────────────────────────────────────────────────────


def test_report_times_are_eastern_and_follow_daylight_saving() -> None:
    assert et_to_utc("2019-01-29T16:30:00") == utc(2019, 1, 29, 21, 30)  # EST, UTC-5
    assert et_to_utc("2019-07-30T16:30:00") == utc(2019, 7, 30, 20, 30)  # EDT, UTC-4


def test_report_time_with_a_zone_is_refused() -> None:
    with pytest.raises(ValueError, match="zone-less"):
        et_to_utc("2019-01-29T16:30:00+00:00")


def test_analyst_times_are_utc_as_given() -> None:
    assert utc_stamp("2019-01-29T21:34:00") == utc(2019, 1, 29, 21, 34)


# ── entry ───────────────────────────────────────────────────────────────────────────────────


def test_after_close_release_enters_at_the_next_sessions_close() -> None:
    tau = et_to_utc("2019-01-29T16:30:00")
    i1 = CAL.first_close_after(tau)
    assert i1 is not None
    assert CAL.days[i1] == date(2019, 1, 30)
    i0 = CAL.last_close_before(tau)
    assert i0 is not None
    assert CAL.days[i0] == date(2019, 1, 29)


def test_before_open_release_enters_the_same_day() -> None:
    i1 = CAL.first_close_after(et_to_utc("2019-01-29T07:01:00"))
    assert i1 is not None
    assert CAL.days[i1] == date(2019, 1, 29)


def test_release_exactly_at_the_close_waits_for_the_next_close() -> None:
    i1 = CAL.first_close_after(et_to_utc("2019-01-29T16:00:00"))
    assert i1 is not None
    assert CAL.days[i1] == date(2019, 1, 30)


def test_friday_release_enters_monday() -> None:
    i1 = CAL.first_close_after(et_to_utc("2019-02-01T16:05:00"))
    assert i1 is not None
    assert CAL.days[i1] == date(2019, 2, 4)


# ── consensus ───────────────────────────────────────────────────────────────────────────────


def _consensus(rows: list[tuple[str, str, date, float]]) -> Consensus:
    return Consensus.of(
        pl.DataFrame(
            [
                {
                    "ticker": t,
                    "fperiod": q,
                    "calc_date": d,
                    "rev_mean": m,
                    "rev_sd": 1.0,
                    "eps_mean": m / 100,
                    "eps_sd": 0.01,
                    "rev_n": 10.0,
                }
                for t, q, d, m in rows
            ]
        )
    )


def test_consensus_on_the_event_date_is_never_used() -> None:
    c = _consensus(
        [
            ("AAPL", "FY2019Q1", date(2019, 1, 28), 100.0),
            ("AAPL", "FY2019Q1", date(2019, 1, 29), 999.0),  # same day as the release
        ]
    )
    row = c.strictly_before("AAPL", "FY2019Q1", date(2019, 1, 29))
    assert row is not None
    assert row["rev_mean"] == 100.0


def test_stale_consensus_is_missing_not_carried_forward() -> None:
    c = _consensus([("AAPL", "FY2019Q1", date(2019, 1, 10), 100.0)])
    assert c.strictly_before("AAPL", "FY2019Q1", date(2019, 1, 29)) is None


def test_consensus_is_matched_by_absolute_period() -> None:
    c = _consensus(
        [
            ("AAPL", "FY2019Q1", date(2019, 1, 28), 100.0),
            ("AAPL", "FY2019Q2", date(2019, 1, 28), 50.0),
        ]
    )
    row = c.strictly_before("AAPL", "FY2019Q2", date(2019, 1, 29))
    assert row is not None
    assert row["rev_mean"] == 50.0


def test_source_surprise_uses_only_pre_event_consensus() -> None:
    actuals = pl.DataFrame(
        {
            "ticker": ["AAPL"],
            "fperiod": ["FY2019Q1"],
            "report_utc": [et_to_utc("2019-01-29T16:30:00")],
            "revenue_actual": [104.0],
            "eps_actual": [1.0],
            "conflict": [False],
        }
    )
    c = _consensus(
        [
            ("AAPL", "FY2019Q1", date(2019, 1, 28), 100.0),
            ("AAPL", "FY2019Q1", date(2019, 1, 29), 104.0),
        ]
    )
    ev = source_events(actuals, c).row(0, named=True)
    assert ev["consensus_date"] == date(2019, 1, 28)
    assert ev["z_rev"] == pytest.approx(4.0)  # (104 − 100) / max(1, 0.005·100)


def test_standardized_surprise_floors_the_dispersion_and_clips() -> None:
    assert standardized(101.0, 100.0, 0.0, 0.005) == pytest.approx(2.0)
    assert standardized(200.0, 100.0, 1.0, 0.005) == 10.0
    assert standardized(1.0, 0.0, None, 0.01) is None
    assert standardized(None, 100.0, 1.0, 0.005) is None


# ── the target's quarter and its revision window ────────────────────────────────────────────


def test_target_quarter_comes_from_reports_strictly_before_tau() -> None:
    tau = utc(2019, 1, 29, 21, 30)
    reports = Reports(
        {"SWKS": [(utc(2018, 11, 8, 21), "FY2018Q4"), (tau, "FY2019Q1"), (utc(2019, 2, 5), "x")]}
    )
    assert reports.next_quarter("SWKS", tau) == "FY2019Q1"  # a report at τ itself isn't known
    assert reports.next_quarter("SWKS", tau + timedelta(minutes=1)) == "FY2019Q2"


def test_revision_window_stops_before_the_targets_own_report() -> None:
    c = _consensus(
        [
            ("SWKS", "FY2019Q1", date(2019, 1, 28), 100.0),
            ("SWKS", "FY2019Q1", date(2019, 1, 31), 101.0),
            ("SWKS", "FY2019Q1", date(2019, 2, 4), 90.0),  # after its own report
        ]
    )
    base = c.strictly_before("SWKS", "FY2019Q1", date(2019, 1, 29))
    assert base is not None
    own = et_to_utc("2019-02-01T16:05:00")
    row, capped = revision(c, "SWKS", "FY2019Q1", base, date(2019, 2, 5), own)
    assert capped
    assert row is not None
    assert row["rev_mean"] == 101.0


def test_revision_is_missing_when_no_calculation_follows_the_base() -> None:
    c = _consensus([("SWKS", "FY2019Q1", date(2019, 1, 28), 100.0)])
    base = c.strictly_before("SWKS", "FY2019Q1", date(2019, 1, 29))
    assert base is not None
    assert revision(c, "SWKS", "FY2019Q1", base, date(2019, 2, 5), None) == (None, False)


def test_fiscal_labels_roll_over_the_year() -> None:
    assert next_label("FY2019Q4") == "FY2020Q1"
    assert period_parameter("FY2019Q2") == "FQ22019"


# ── broker revisions ────────────────────────────────────────────────────────────────────────


def _brokers(rows: list[tuple[datetime, str, float | None, bool]]) -> Brokers:
    return Brokers({("SWKS", "FY2019Q1"): sorted(rows)})


def test_broker_revisions_count_only_after_tau_and_before_the_end() -> None:
    tau, end = utc(2019, 1, 29, 21, 30), utc(2019, 2, 5, 5)
    b = _brokers(
        [
            (utc(2019, 1, 10), "A", 100.0, False),
            (utc(2019, 1, 10), "B", 100.0, False),
            (utc(2019, 1, 29, 20), "B", 90.0, False),  # before τ: the new prior, not a response
            (utc(2019, 1, 30, 9), "A", 105.0, False),  # up
            (utc(2019, 2, 6), "B", 50.0, False),  # after the window
        ]
    )
    nrr, n = b.net_revision_ratio("SWKS", "FY2019Q1", tau, end)
    assert n == 2
    assert nrr == pytest.approx(0.5)


def test_ambiguous_and_stopped_estimates_are_skipped() -> None:
    tau, end = utc(2019, 1, 29, 21, 30), utc(2019, 2, 5, 5)
    b = _brokers(
        [
            (utc(2019, 1, 10), "A", 100.0, False),
            (utc(2019, 1, 10), "B", 100.0, False),
            (utc(2019, 1, 30, 9), "A", 95.0, True),  # two values at one minute
            (utc(2019, 1, 30, 9), "A", 110.0, True),
            (utc(2019, 1, 30, 10), "B", None, False),  # stopped
        ]
    )
    nrr, n = b.net_revision_ratio("SWKS", "FY2019Q1", tau, end)
    assert n == 2
    assert nrr == 0.0


def test_broker_fields_joined_out_of_order_are_detected() -> None:
    # The sub-fields of a windowed answer came back in independent orders: every analyst under
    # every broker. Joining them by row would pair values with the wrong broker (FT-05).
    shuffled = {
        ("k", "SWKS", analyst, broker)
        for analyst in ("Ellis", "Roy", "Arcuri")
        for broker in ("B. RILEY", "STONEX", "UBS")
    }
    analysts, misaligned = misaligned_analysts(shuffled)
    assert (analysts, misaligned) == (3, 3)
    assert not detail_aligned({"analysts": analysts, "analysts_misaligned": misaligned})


def test_aligned_broker_fields_pass_and_hidden_analysts_are_ignored() -> None:
    rows = {
        ("k", "SWKS", "Ellis", "B. RILEY"),
        ("k", "SWKS", "Roy", "STONEX"),
        ("k", "QCOM", "Roy", "STONEX"),
        ("k", "SWKS", "Permission Denied", "UBS"),
        ("k", "SWKS", "Permission Denied", "STONEX"),
        ("j", "SWKS", "Ellis", "NEW FIRM"),  # a move between answers is not a misalignment
    }
    analysts, misaligned = misaligned_analysts(rows)
    assert (analysts, misaligned) == (4, 0)
    assert detail_aligned({"analysts": analysts, "analysts_misaligned": misaligned})
    assert not detail_aligned({"analysts": 0, "analysts_misaligned": 0})


# ── relationships ───────────────────────────────────────────────────────────────────────────


def _links(accepted: datetime, lapses: datetime) -> Links:
    return Links(
        [
            {
                "supplier_ticker": "SWKS",
                "customer_ticker": "AAPL",
                "valid_from": accepted,
                "valid_to": lapses,
                "revenue_share": 0.47,
                "accession": "k",
            }
        ]
    )


def test_a_relationship_filed_after_tau_is_not_known_at_tau() -> None:
    tau = utc(2019, 1, 29, 21, 30)
    assert (
        not _links(tau + timedelta(seconds=1), tau + timedelta(days=300))
        .at("AAPL", "SWKS", tau)
        .linked
    )
    assert not _links(tau, tau + timedelta(days=300)).at("AAPL", "SWKS", tau).linked


def test_a_lapsed_relationship_is_not_used() -> None:
    tau = utc(2019, 1, 29, 21, 30)
    assert (
        not _links(tau - timedelta(days=400), tau - timedelta(days=1))
        .at("AAPL", "SWKS", tau)
        .linked
    )


def test_link_roles_and_exposure_sides() -> None:
    tau = utc(2019, 1, 29, 21, 30)
    links = _links(tau - timedelta(days=60), tau + timedelta(days=300))
    from_apple = links.at("AAPL", "SWKS", tau)
    assert from_apple.role == "target_supplies_source"
    assert from_apple.target_share == 0.47
    from_skyworks = links.at("SWKS", "AAPL", tau)
    assert from_skyworks.role == "source_supplies_target"
    assert from_skyworks.target_share is None
    assert from_skyworks.source_share == 0.47


# ── prices ──────────────────────────────────────────────────────────────────────────────────


def test_excursions_point_in_the_predicted_direction() -> None:
    n = len(DAYS)
    close = np.full(n, 100.0)
    high, low = np.full(n, 104.0), np.full(n, 97.0)
    p = Prices({"X": close}, {"X": high}, {"X": low})
    assert p.excursions("X", 0, 3, +1) == (pytest.approx(0.04), pytest.approx(-0.03))
    assert p.excursions("X", 0, 3, -1) == (pytest.approx(0.03), pytest.approx(-0.04))
    assert p.ret("X", 0, n) != p.ret("X", 0, n)  # past the data: NaN, never a guess
