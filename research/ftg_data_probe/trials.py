"""FTG-01's questions to LSEG, as data: which fields, parameters and queries each part tries.

Every request is small and bounded: a handful of RICs, a fixed window, a capped headline count.
Field names that LSEG's documentation doesn't settle are tried one to a request, so a field LSEG
rejects can't hide the answer of one it accepts.
"""

from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import final

RICS = (
    "AAPL.O",
    "MSFT.O",
    "NVDA.O",
    "AMD.O",
    "AVGO.O",
    "SWKS.O",
    "QCOM.O",
    "MU.O",
    "AMAT.O",
    "LRCX.O",
)
FULL = {"SDate": "2018-01-01", "EDate": "2026-12-01"}


@final
@dataclass(frozen=True, slots=True)
class Records:
    """One `get_data` request. `compare_to`: the trial whose rows this one's are compared with."""

    name: str
    universe: tuple[str, ...]
    fields: tuple[str, ...]
    parameters: dict[str, str] = field(default_factory=dict[str, str])
    compare_to: str | None = None


@final
@dataclass(frozen=True, slots=True)
class Headlines:
    """One news search: `query` between `start` and `end`, at most `count` headlines."""

    name: str
    query: str
    start: datetime
    end: datetime
    count: int = 20


def _utc(day: str) -> datetime:
    return datetime.fromisoformat(day).replace(tzinfo=UTC)


def singles(
    prefix: str, universe: tuple[str, ...], fields: tuple[str, ...], parameters: dict[str, str]
) -> tuple[Records, ...]:
    """One request per field, named `{prefix}:{field}`."""
    return tuple(Records(f"{prefix}:{f}", universe, (f,), parameters) for f in fields)


# 1. Supply chain (the six fields FTG-01 names), now and as of past dates.
SC_FIELDS = (
    "TR.SCRelationship",
    "TR.SCRelationship.ScorgIDOut",
    "TR.SCRelationship.instrument",
    "TR.SCRelationshipConfidenceScore",
    "TR.SCRelationshipFreshnessScore",
    "TR.SCRelationshipUpdateDate",
)
PAIR = ("AAPL.O", "NVDA.O")
SUPPLY_CHAIN: tuple[Records, ...] = (
    Records("sc_all_now", RICS, SC_FIELDS),
    *singles("sc_field", ("AAPL.O",), SC_FIELDS, {}),
    Records("sc_pair_now", PAIR, SC_FIELDS),
    *(
        Records(f"sc_asof_{d}", PAIR, SC_FIELDS, {"SDate": d}, compare_to="sc_pair_now")
        for d in ("2018-06-29", "2021-06-30", "2024-06-28")
    ),
    Records("sc_range", ("AAPL.O",), SC_FIELDS, dict(FULL), compare_to="sc_pair_now"),
    Records(
        "sc_date_property",
        ("AAPL.O",),
        ("TR.SCRelationship", "TR.SCRelationship.date", "TR.SCRelationshipUpdateDate"),
        {"SDate": "2019-06-28"},
    ),
)

# 2. Estimates: consensus as of past calculation dates, fixed periods, actuals, revisions,
# detail and guidance.
CONSENSUS = (
    "TR.EPSMean",
    "TR.EPSMean.fperiod",
    "TR.EPSMean.calcdate",
    "TR.EPSMean.periodenddate",
    "TR.RevenueMean",
    "TR.RevenueMean.fperiod",
    "TR.RevenueMean.calcdate",
)
TRIO = ("AAPL.O", "NVDA.O", "MU.O")
FIXED_QUARTER_SPELLINGS = ("FQ2020Q3", "FQ3 2020", "FQ32020", "FQ3FY2020", "2020Q3", "FQ3-2020")
REVISION_CANDIDATES = (
    "TR.EPSNumOfEst",
    "TR.EPSNumIncEstimates",
    "TR.EPSNumDecEstimates",
    "TR.EPSNumUpRevisions",
    "TR.EPSNumDownRevisions",
    "TR.EPSNumRevUp",
    "TR.EPSNumRevDown",
    "TR.EPSMeanChgPct",
    "TR.EPSStdDev",
    "TR.EPSHigh",
    "TR.EPSLow",
)
DETAIL_CANDIDATES = (
    "TR.EPSEstValue",
    "TR.EPSEstValue.date",
    "TR.EPSEstValue.analystname",
    "TR.EPSEstValue.brokername",
    "TR.EPSIndEst",
    "TR.BrokerName",
    "TR.AnalystName",
)
GUIDANCE_CANDIDATES = (
    "TR.GuidanceMeasure",
    "TR.GuidanceLow",
    "TR.GuidanceHigh",
    "TR.GuidanceMean",
    "TR.GuidanceDate",
    "TR.GuidancePeriod",
    "TR.EPSGuidanceLow",
    "TR.RevenueGuidanceLow",
    "TR.CompanyGuidance",
)
SURPRISE_CANDIDATES = ("TR.EPSSurprise", "TR.EPSSurprisePct", "TR.RevenueSurprise")
ACTUALS = (
    "TR.EPSActValue",
    "TR.EPSActValue.date",
    "TR.EPSActValue.fperiod",
    "TR.EPSActValue.periodenddate",
    "TR.RevenueActValue",
    "TR.RevenueActValue.fperiod",
)
ESTIMATES: tuple[Records, ...] = (
    Records("est_now_fq1", RICS, CONSENSUS, {"Period": "FQ1"}),
    Records("est_asof_2019_fq1", TRIO, CONSENSUS, {"Period": "FQ1", "SDate": "2019-03-15"}),
    Records("est_asof_2022_fq1", TRIO, CONSENSUS, {"Period": "FQ1", "SDate": "2022-03-15"}),
    Records(
        "est_daily_fq1_2019",
        ("NVDA.O",),
        ("TR.EPSMean.calcdate", "TR.EPSMean.fperiod", "TR.EPSMean", "TR.EPSNumOfEst"),
        {"Period": "FQ1", "SDate": "2019-01-01", "EDate": "2019-06-30", "Frq": "D"},
    ),
    Records(
        "est_fixed_fy2021_asof",
        PAIR,
        ("TR.EPSMean", "TR.EPSMean.fperiod", "TR.EPSMean.calcdate"),
        {"Period": "FY2021", "SDate": "2020-06-30"},
    ),
    Records(
        "est_fixed_fy2021_weekly",
        ("NVDA.O",),
        ("TR.EPSMean.calcdate", "TR.EPSMean.fperiod", "TR.EPSMean"),
        {"Period": "FY2021", "SDate": "2020-01-01", "EDate": "2021-03-31", "Frq": "W"},
    ),
    *(
        Records(
            f"est_fixed_quarter:{p}",
            ("AAPL.O",),
            ("TR.EPSMean", "TR.EPSMean.fperiod", "TR.EPSMean.calcdate"),
            {"Period": p, "SDate": "2020-06-01"},
        )
        for p in FIXED_QUARTER_SPELLINGS
    ),
    Records("est_actuals", RICS, ACTUALS, {**FULL, "Period": "FQ0", "Frq": "FQ"}),
    *singles("est_revision", ("AAPL.O",), REVISION_CANDIDATES, {"Period": "FQ1"}),
    *singles("est_detail", ("AAPL.O",), DETAIL_CANDIDATES, {"Period": "FQ1"}),
    *singles("est_guidance", ("NVDA.O",), GUIDANCE_CANDIDATES, dict(FULL)),
    *singles(
        "est_surprise",
        ("AAPL.O",),
        SURPRISE_CANDIDATES,
        {"SDate": "2024-01-01", "EDate": "2025-01-01", "Frq": "FQ"},
    ),
)

# 3. Earnings dates and times.
EVENT_CANDIDATES = (
    "TR.EventStartDate",
    "TR.EventStartTime",
    "TR.EventLastUpdate",
    "TR.EventTitle",
    "TR.EventType",
)
TIME_CANDIDATES = (
    "TR.ExpectedReportDate",
    "TR.EPSActReportTime",
    "TR.EPSActReportDate.time",
    "TR.EPSActValue.timestamp",
    "TR.EPSActValue.announcetime",
)
EVENTS: tuple[Records, ...] = (
    Records(
        "ev_report_dates_annual",
        RICS,
        ("TR.EPSActReportDate", "TR.EPSActValue.fperiod"),
        {**FULL, "Frq": "FQ"},
    ),
    Records(
        "ev_report_dates_quarterly",
        RICS,
        ("TR.EPSActReportDate", "TR.EPSActValue.fperiod", "TR.EPSActValue.periodenddate"),
        {**FULL, "Period": "FQ0", "Frq": "FQ"},
    ),
    Records(
        "ev_revenue_report_dates_quarterly",
        ("AAPL.O", "NVDA.O"),
        ("TR.RevenueActReportDate", "TR.RevenueActValue.fperiod"),
        {**FULL, "Period": "FQ0", "Frq": "FQ"},
    ),
    *singles("ev_event", ("AAPL.O",), EVENT_CANDIDATES, {**FULL, "EventType": "RES"}),
    *singles("ev_time", ("AAPL.O",), TIME_CANDIDATES, {**FULL, "Frq": "FQ"}),
)

# 4. Earnings releases and transcripts: identifiers, news windows, filings.
IDS = Records("doc_ids", RICS, ("TR.OrganizationID", "TR.CommonName"))
NEWS: tuple[Headlines, ...] = (
    Headlines(
        "news_aapl_res_recent", "R:AAPL.O AND Topic:RES", _utc("2026-10-01"), _utc("2026-12-07")
    ),
    *(
        Headlines(f"news_aapl_res_{s[:4]}", "R:AAPL.O AND Topic:RES", _utc(s), _utc(e))
        for s, e in (
            ("2019-01-28", "2019-02-01"),
            ("2021-01-26", "2021-01-30"),
            ("2023-02-01", "2023-02-05"),
            ("2025-01-29", "2025-02-02"),
        )
    ),
    Headlines(
        "news_nvda_res_recent", "R:NVDA.O AND Topic:RES", _utc("2026-08-01"), _utc("2026-12-07")
    ),
    Headlines(
        "news_aapl_transcript_recent",
        "R:AAPL.O AND transcript",
        _utc("2026-07-01"),
        _utc("2026-12-07"),
    ),
    Headlines(
        "news_aapl_transcript_2023",
        "R:AAPL.O AND transcript",
        _utc("2023-01-15"),
        _utc("2023-03-01"),
    ),
    Headlines(
        "news_aapl_bsw_recent", "R:AAPL.O AND Source:BSW", _utc("2026-07-01"), _utc("2026-12-07")
    ),
    Headlines(
        "news_nvda_gnw_recent", "R:NVDA.O AND Source:GNW", _utc("2026-07-01"), _utc("2026-12-07")
    ),
)
FILING_WINDOWS = (("2019-01-01", "2019-03-01"), ("2025-10-01", "2026-12-01"))
FILING_TEXT_QUERIES = ("earnings call transcript",)

# 5. Prices and option quotes.
PRICE_START = date(2018, 1, 1)
OPTION_EXPIRIES = (
    date(2018, 6, 15),
    date(2020, 6, 19),
    date(2022, 6, 17),
    date(2024, 6, 21),
    date(2026, 3, 20),
)
DAYS_OUT = 30
UNADJUSTED_CLOSES = Records(
    "unadjusted_closes",
    RICS,
    ("TR.PriceClose.date", "TR.PriceClose"),
    {**FULL, "Frq": "D", "Adjusted": "0"},
)
SPLIT_CHECKS = (
    ("NVDA.O", date(2021, 7, 14), date(2021, 7, 27)),
    ("NVDA.O", date(2024, 6, 3), date(2024, 6, 14)),
    ("AVGO.O", date(2024, 7, 8), date(2024, 7, 19)),
    ("LRCX.O", date(2024, 9, 26), date(2024, 10, 8)),
)

# Follow-ups the first answers raised: analyst detail in the past, a fixed quarter's path to its
# report, whether per-share values can come unadjusted for later splits, and the three requests
# that timed out the first time (a timeout says nothing about the field).
DETAIL = (
    "TR.EPSEstValue",
    "TR.EPSEstValue.date",
    "TR.EPSEstValue.fperiod",
    "TR.EPSEstValue.brokername",
)
FOLLOW_UP: tuple[Records, ...] = (
    Records("fu_detail_asof_2019", ("AAPL.O",), DETAIL, {"Period": "FQ1", "SDate": "2019-03-15"}),
    Records(
        "fu_detail_range_2019q1",
        ("AAPL.O",),
        DETAIL,
        {"Period": "FQ32019", "SDate": "2019-01-01", "EDate": "2019-03-31"},
    ),
    Records(
        "fu_revenue_detail_asof_2019",
        ("NVDA.O",),
        ("TR.RevenueEstValue", "TR.RevenueEstValue.date", "TR.RevenueEstValue.fperiod"),
        {"Period": "FQ1", "SDate": "2019-03-15"},
    ),
    Records(
        "fu_fixed_quarter_daily",
        ("AAPL.O",),
        (
            "TR.EPSMean.calcdate",
            "TR.EPSMean.fperiod",
            "TR.EPSMean",
            "TR.EPSNumOfEst",
            "TR.RevenueMean",
        ),
        {"Period": "FQ32020", "SDate": "2020-05-01", "EDate": "2020-08-15", "Frq": "D"},
    ),
    Records(
        "fu_eps_adjusted_0",
        ("NVDA.O",),
        ("TR.EPSMean", "TR.EPSMean.fperiod"),
        {"Period": "FQ1", "SDate": "2019-03-15", "Adjusted": "0"},
    ),
    Records(
        "fu_eps_actual_adjusted_0",
        ("NVDA.O",),
        ("TR.EPSActValue", "TR.EPSActValue.fperiod"),
        {"Period": "FQ0", "SDate": "2019-03-15", "Adjusted": "0"},
    ),
    *singles(
        "fu_retry",
        ("AAPL.O",),
        ("TR.EPSNumIncEstimates", "TR.EPSNumDecEstimates"),
        {"Period": "FQ1"},
    ),
    *singles(
        "fu_retry_guidance",
        ("NVDA.O",),
        ("TR.GuidanceMeasure", "TR.GuidanceDate"),
        {"SDate": "2024-01-01", "EDate": "2025-01-01"},
    ),
)

# Guidance's value fields and more revision names: each candidate beside the two guidance fields
# that answered, in a one-month window, so its rows line up with theirs.
GUIDANCE_VALUE_CANDIDATES = (
    "TR.GuidanceLowValue",
    "TR.GuidanceHighValue",
    "TR.GuidanceMeanValue",
    "TR.GuidanceValue",
    "TR.GuidanceMeasureCode",
    "TR.GuidanceUnit",
    "TR.GuidanceCurrency",
    "TR.GuidanceText",
    "TR.GuidancePeriodType",
    "TR.GuidanceFiscalPeriod",
    "TR.GuidanceType",
    "TR.GuidanceMeasure.fperiod",
)
MORE_REVISION_CANDIDATES = (
    "TR.EPSNumUpRev",
    "TR.EPSUpRevisions",
    "TR.NumberOfUpRevisions",
    "TR.EPSNumberOfUpRevisions",
)
FOLLOW_UP_2: tuple[Records, ...] = (
    *(
        Records(
            f"fu2_guidance:{c}",
            ("NVDA.O",),
            ("TR.GuidanceDate", "TR.GuidanceMeasure", c),
            {"SDate": "2024-05-20", "EDate": "2024-05-24"},
        )
        for c in GUIDANCE_VALUE_CANDIDATES
    ),
    *singles("fu2_revision", ("AAPL.O",), MORE_REVISION_CANDIDATES, {"Period": "FQ1"}),
)

# NVDA's June 2024 monthly expired after its 10:1 split (2024-06-10): its contracts are spelled at
# the split strike, so the strikes the pre-split price suggests (~$950) don't answer. These ask the
# post-split spellings, from the decision day through expiry.
SPLIT_OPTION_RICS = (
    "NVDAF212409500.U^F24",
    "NVDAR212409500.U^F24",
    "NVDAF212410000.U^F24",
    "NVDAR212490000.U^F24",
)
SPLIT_OPTION_WINDOW = (date(2024, 5, 20), date(2024, 6, 22))
