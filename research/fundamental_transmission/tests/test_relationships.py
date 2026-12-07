"""Relationship rules (SPEC §3), pinned to passages from the filings themselves."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import polars as pl
import pytest

from research.fundamental_transmission.relationships import (
    Filing,
    classify,
    evidence,
    mentioned,
    revenue_share,
    sentences,
)

SWKS_APPLE = (
    "In fiscal 2019 , 2018 , and 2017 , Apple, through sales to multiple distributors, contract "
    "manufacturers and direct sales for multiple applications including smartphones, tablets, "
    "desktop and notebook computers, watches and other devices, in the aggregate accounted for "
    "51 % , 47 % , and 39 % of the Company's net revenue, respectively."
)
AVGO_APPLE = (
    "We believe aggregate sales to Apple Inc., through all channels, accounted for approximately "
    "20% of our net revenue for fiscal year 2019 and approximately 25% for fiscal year 2018 ."
)
LRCX_MICRON = (
    "Customers accounting for greater than 10% of total revenues in fiscal year 2018 included "
    "Intel Corporation; Micron Technology, Inc.; Samsung Electronics Company, Ltd.; SK hynix "
    "Inc.; and Toshiba, Inc."
)
NVDA_MICRON = "We purchase memory from Micron Technology, Inc., SK Hynix Inc., and Samsung."
AMD_GROUP = (
    "Collectively, Sony Interactive Entertainment LLC, Microsoft Corporation and HP Inc. "
    "accounted for approximately 44% of our consolidated net revenue for the year ended "
    "December 30, 2017."
)


@pytest.mark.parametrize(
    ("passage", "counterparty", "alias", "kind"),
    [
        (SWKS_APPLE, "AAPL", "Apple", "customer"),
        (AVGO_APPLE, "AAPL", "Apple", "customer"),
        (LRCX_MICRON, "MU", "Micron", "customer"),
        (NVDA_MICRON, "MU", "Micron", "supplier"),
        (
            "Our principal competitor in the discrete graphics market is Nvidia and they are "
            "considered the market share leader.",
            "NVDA",
            "Nvidia",
            "competitor",
        ),
        (
            "Microsoft, Windows, DirectX and Xbox One are either registered trademarks or "
            "trademarks of Microsoft Corporation in the United States and/or other countries.",
            "MSFT",
            "Microsoft",
            "other",
        ),
        (
            "Mercedes Johnson was the Senior Vice President and Chief Financial Officer of Avago "
            "Technologies Limited, a supplier of analog interface components.",
            "AVGO",
            "Avago",
            "other",
        ),
        (
            "Additionally, certain of our direct and indirect customers and licensees, including "
            "Apple Inc., have pursued litigation or arbitration against us.",
            "AAPL",
            "Apple",
            "other",
        ),
    ],
)
def test_classify_reads_the_passage(passage: str, counterparty: str, alias: str, kind: str) -> None:
    sentence = next(iter(sentences(passage)))
    assert classify(sentence, counterparty, alias) == kind


def test_company_suffix_periods_do_not_split_a_sentence() -> None:
    assert len(list(sentences(LRCX_MICRON))) == 1
    assert len(list(sentences("Sales to Apple Inc. rose. Margins fell."))) == 2


def test_revenue_share_is_the_current_figure_after_the_name() -> None:
    assert revenue_share(SWKS_APPLE, "Apple") == (pytest.approx(0.51), None)
    assert revenue_share(AVGO_APPLE, "Apple") == (pytest.approx(0.20), "approximately")


def test_revenue_share_reads_a_bound_stated_before_the_name() -> None:
    assert revenue_share(next(iter(sentences(LRCX_MICRON))), "Micron") == (
        pytest.approx(0.10),
        "greater than",
    )


def test_revenue_share_never_assigns_a_groups_figure_to_one_company() -> None:
    assert revenue_share(AMD_GROUP, "Microsoft") == (None, None)


def test_unknown_exposure_stays_unknown() -> None:
    assert revenue_share(NVDA_MICRON, "Micron") == (None, None)


def test_a_tax_rate_is_not_a_revenue_share() -> None:
    tax = (
        "The effective tax rate of 1% benefit was less than the estimated annual rate of 11% "
        "provision, primarily from decreased royalty revenues from Apple's contract manufacturers."
    )
    assert classify(tax, "AAPL", "Apple") == "customer"
    assert revenue_share(tax, "Apple") == (None, None)


def test_a_filer_never_links_to_itself() -> None:
    assert mentioned("Apple sells iPhones; Qualcomm supplies modems.", "AAPL") == [
        ("QCOM", "Qualcomm")
    ]


def _filing(ticker: str, form: str, accession: str, accepted: datetime) -> Filing:
    return Filing(ticker, "0", form, accession, accepted, "", "", Path("."))


def test_evidence_lapses_at_the_filers_next_filing_of_the_same_kind() -> None:
    t0 = datetime(2019, 11, 14, 21, tzinfo=UTC)
    filings = [
        _filing("SWKS", "10-K", "k1", t0),
        _filing("SWKS", "10-Q", "q1", t0 + timedelta(days=80)),
        _filing("SWKS", "10-K", "k2", t0 + timedelta(days=370)),
    ]
    found = pl.DataFrame(
        {
            "filer": ["SWKS", "SWKS"],
            "counterparty": ["AAPL", "AAPL"],
            "type": ["customer", "customer"],
            "revenue_share": [0.51, None],
            "accession": ["k1", "q1"],
            "accepted_utc": [t0, t0 + timedelta(days=80)],
            "passage": ["a", "b"],
        }
    )
    out = evidence(filings, found)
    rows = {r["accession"]: r for r in out.iter_rows(named=True)}
    assert rows["k1"]["valid_to"] == t0 + timedelta(days=370)  # the next 10-K, not the 10-Q
    assert rows["q1"]["valid_to"] == t0 + timedelta(days=370)  # the next periodic filing
    assert rows["k1"]["supplier_ticker"] == "SWKS"
    assert rows["k1"]["customer_ticker"] == "AAPL"
