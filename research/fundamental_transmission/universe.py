"""The fixed universe, its identifiers, benchmarks and the study's periods (SPEC §2, §8).

The ten names are the FTG-01 probe's, chosen in 2026 (a current-universe, survivorship-exposed
choice: SPEC §10). Aliases are the spellings other filers use for a company in a 10-K or 10-Q;
they find mentions, they decide nothing about the relationship (`relationships.py`).
"""

from dataclasses import dataclass
from datetime import date
from typing import final


@final
@dataclass(frozen=True, slots=True)
class Company:
    ticker: str
    ric: str
    ciks: tuple[str, ...]  # ten-digit, zero-padded; Broadcom's predecessor filed until 2018
    aliases: tuple[str, ...]  # case-sensitive whole words
    sector_etf: str  # the ETF ticker of the sector adjustment (SPEC §6)


COMPANIES: tuple[Company, ...] = (
    Company("AAPL", "AAPL.O", ("0000320193",), ("Apple",), "XLK"),
    Company("MSFT", "MSFT.O", ("0000789019",), ("Microsoft",), "XLK"),
    Company("NVDA", "NVDA.O", ("0001045810",), ("NVIDIA", "Nvidia"), "SOXX"),
    Company("AMD", "AMD.O", ("0000002488",), ("Advanced Micro Devices", "AMD"), "SOXX"),
    Company("AVGO", "AVGO.O", ("0001730168", "0001649338"), ("Broadcom", "Avago"), "SOXX"),
    Company("SWKS", "SWKS.O", ("0000004127",), ("Skyworks",), "SOXX"),
    Company("QCOM", "QCOM.O", ("0000804328",), ("Qualcomm", "QUALCOMM"), "SOXX"),
    Company("MU", "MU.O", ("0000723125",), ("Micron",), "SOXX"),
    Company("AMAT", "AMAT.O", ("0000006951",), ("Applied Materials",), "SOXX"),
    Company("LRCX", "LRCX.O", ("0000707549",), ("Lam Research",), "SOXX"),
)
BY_TICKER = {c.ticker: c for c in COMPANIES}
BY_RIC = {c.ric: c for c in COMPANIES}
TICKERS = tuple(c.ticker for c in COMPANIES)
RICS = tuple(c.ric for c in COMPANIES)

# Benchmarks: the market and the two sector ETFs, each with the RIC spellings to try in order.
ETF_RICS: dict[str, tuple[str, ...]] = {
    "SPY": ("SPY.P", "SPY"),
    "SOXX": ("SOXX.O", "SOXX"),
    "XLK": ("XLK.P", "XLK"),
}
MARKET = "SPY"

# Data spans. Prices start early enough for the 250-session correlation before the first event.
PRICES_FROM = date(2016, 6, 1)
ESTIMATES_FROM = date(2017, 1, 1)
FILINGS_FROM = date(2017, 1, 1)
EVENTS_FROM = date(2018, 1, 1)
EVENTS_TO = date(2026, 11, 30)
DATA_TO = date(2026, 12, 5)  # exclusive: the last completed session before the pull is 12-04


@final
@dataclass(frozen=True, slots=True)
class Period:
    name: str
    first: date
    last: date


PERIODS: tuple[Period, ...] = (
    Period("development", date(2018, 1, 1), date(2022, 12, 31)),
    Period("validation", date(2023, 1, 1), date(2024, 12, 31)),
    Period("retrospective", date(2025, 1, 1), EVENTS_TO),
)


def period_of(day: date) -> str | None:
    """The study period a source event's date falls in, or None outside them all."""
    for p in PERIODS:
        if p.first <= day <= p.last:
            return p.name
    return None
