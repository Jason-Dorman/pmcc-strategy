"""GPC-01's underlyings (SPEC §3, GP-02), fixed before the snapshot.

Each name has its candidate RIC spellings, asked in order; the pull keeps the spelling with the
most bars. Option roots are the tickers. XSP is the one index: European, cash-settled.
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import final


class Klass(StrEnum):
    BROAD = "broad-market ETF"
    DIVERSIFIER = "diversifier ETF"
    SECTOR = "sector ETF"
    LOW_PRICED = "lower-priced equity"
    LARGE_CAP = "large-cap equity"
    BENCHMARK = "research benchmark"
    INDEX = "index (comparison)"


@final
@dataclass(frozen=True, slots=True)
class Name:
    ticker: str
    klass: Klass
    rics: tuple[str, ...]

    @property
    def root(self) -> str:
        return self.ticker

    @property
    def is_index(self) -> bool:
        return self.klass is Klass.INDEX

    @property
    def is_fund(self) -> bool:
        return self.klass in (Klass.BROAD, Klass.DIVERSIFIER, Klass.SECTOR)

    @property
    def settlement(self) -> str:
        if self.is_index:
            return "European, cash-settled, $100 multiplier"
        return "American, physical (100 shares)"


def _n(ticker: str, klass: Klass, *suffixes: str) -> Name:
    return Name(ticker, klass, tuple(f"{ticker}{s}" for s in suffixes))


ARCA, NYSE, NASDAQ = ".P", ".N", ".O"

NAMES: tuple[Name, ...] = (
    _n("SPY", Klass.BROAD, ARCA, NYSE),
    _n("QQQ", Klass.BROAD, NASDAQ),
    _n("IWM", Klass.BROAD, ARCA, NYSE),
    _n("DIA", Klass.BROAD, ARCA, NYSE),
    _n("EFA", Klass.BROAD, ARCA, NYSE),
    _n("EEM", Klass.BROAD, ARCA, NYSE),
    _n("TLT", Klass.DIVERSIFIER, NASDAQ, ARCA),
    _n("GLD", Klass.DIVERSIFIER, ARCA, NYSE),
    _n("XLF", Klass.SECTOR, ARCA, NYSE),
    _n("XLE", Klass.SECTOR, ARCA, NYSE),
    _n("XLK", Klass.SECTOR, ARCA, NYSE),
    _n("XLV", Klass.SECTOR, ARCA, NYSE),
    _n("XLU", Klass.SECTOR, ARCA, NYSE),
    _n("XLP", Klass.SECTOR, ARCA, NYSE),
    _n("XLI", Klass.SECTOR, ARCA, NYSE),
    _n("XLY", Klass.SECTOR, ARCA, NYSE),
    _n("SMH", Klass.SECTOR, NASDAQ, ARCA),
    _n("KRE", Klass.SECTOR, ARCA, NYSE),
    _n("F", Klass.LOW_PRICED, NYSE),
    _n("BAC", Klass.LOW_PRICED, NYSE),
    _n("T", Klass.LOW_PRICED, NYSE),
    _n("PFE", Klass.LOW_PRICED, NYSE),
    _n("INTC", Klass.LOW_PRICED, NASDAQ),
    _n("VZ", Klass.LOW_PRICED, NYSE),
    _n("KMI", Klass.LOW_PRICED, NYSE),
    _n("SOFI", Klass.LOW_PRICED, NASDAQ),
    _n("AAPL", Klass.LARGE_CAP, NASDAQ),
    _n("MSFT", Klass.LARGE_CAP, NASDAQ),
    _n("JPM", Klass.LARGE_CAP, NYSE),
    _n("XOM", Klass.LARGE_CAP, NYSE),
    _n("KO", Klass.LARGE_CAP, NYSE),
    _n("WMT", Klass.LARGE_CAP, NASDAQ, NYSE),
    _n("NVDA", Klass.BENCHMARK, NASDAQ),
    _n("TSLA", Klass.BENCHMARK, NASDAQ),
    Name("XSP", Klass.INDEX, (".XSP",)),
)

BY_TICKER = {n.ticker: n for n in NAMES}

# The benchmark for beta, and the stand-in for XSP's dividend yield (SPEC §6.1).
MARKET = "SPY"
