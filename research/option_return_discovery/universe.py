"""The research's underlyings, fixed before any data was read (SPEC §3).

**Single stocks:** the S&P 100's members at the start of 2018, as best the agent could list them
from memory (no point-in-time membership file was available), so the universe is chosen before the
period it is tested on, not from today's winners. Excluded up front, with the reason:

- acquired, taken private or restructured during the period, whose delisted RICs and option
  roots weren't mapped: TWX, MON, CELG, AGN, RTN, DWDP, FOXA, WBA (survivorship: these leave the
  sample, so the panel slightly over-represents survivors; ORD-03);
- BRK.B (its option root's spelling isn't known).

Strikes of $1,000 or more are spelled in tenths with a lower-case month letter, as SPXW's are
(the probe, ORD-02: AMZN and GOOGL answer before their 2022 splits), so BKNG stays in.
A stock's RIC is the first of `rics` with the longest history (moved listings keep their history
under the current RIC: HON.O, EXC.O, WMT.O, META.O, RTX.N).

Roots change with tickers: FB became META (options from 2022-06-09), UTX became RTX (2020-04-03).
"""

from dataclasses import dataclass
from datetime import date
from typing import final


@final
@dataclass(frozen=True, slots=True)
class Stock:
    ticker: str
    rics: tuple[str, ...]  # exchange RICs to ask for the stock's own bars, in order
    roots: tuple[tuple[date, str], ...] = ()  # (from, root) when the option root changed

    def root_on(self, day: date) -> str:
        root = self.ticker
        for start, name in self.roots:
            if day >= start:
                root = name
        return root


def _s(ticker: str, *suffixes: str, roots: tuple[tuple[date, str], ...] = ()) -> Stock:
    return Stock(ticker, tuple(f"{ticker}{s}" for s in suffixes), roots)


NYSE, NASDAQ = ".N", ".O"

STOCKS: tuple[Stock, ...] = (
    _s("AAPL", NASDAQ),
    _s("ABBV", NYSE),
    _s("ABT", NYSE),
    _s("ACN", NYSE),
    _s("AIG", NYSE),
    _s("ALL", NYSE),
    _s("AMGN", NASDAQ),
    _s("AMZN", NASDAQ),
    _s("AXP", NYSE),
    _s("BA", NYSE),
    _s("BAC", NYSE),
    _s("BIIB", NASDAQ),
    _s("BK", NYSE, ""),
    _s("BKNG", NASDAQ),
    _s("BLK", NYSE),
    _s("BMY", NYSE),
    _s("C", NYSE),
    _s("CAT", NYSE),
    _s("CHTR", NASDAQ),
    _s("CL", NYSE),
    _s("CMCSA", NASDAQ),
    _s("COF", NYSE),
    _s("COP", NYSE),
    _s("COST", NASDAQ),
    _s("CSCO", NASDAQ),
    _s("CVS", NYSE),
    _s("CVX", NYSE),
    _s("DHR", NYSE),
    _s("DIS", NYSE),
    _s("DUK", NYSE),
    _s("EMR", NYSE),
    _s("EXC", NASDAQ, NYSE),
    _s("F", NYSE),
    Stock("META", ("META.O", "FB.O"), ((date(2000, 1, 1), "FB"), (date(2022, 6, 9), "META"))),
    _s("FDX", NYSE),
    _s("GD", NYSE),
    _s("GE", NYSE),
    _s("GILD", NASDAQ),
    _s("GM", NASDAQ, NYSE),
    _s("GOOGL", NASDAQ),
    _s("GS", NYSE),
    _s("HAL", NYSE),
    _s("HD", NYSE),
    _s("HON", NASDAQ, NYSE),
    _s("IBM", NYSE),
    _s("INTC", NASDAQ),
    _s("JNJ", NYSE),
    _s("JPM", NYSE),
    _s("KHC", "", NASDAQ, NYSE),
    _s("KMI", NYSE),
    _s("KO", NYSE),
    _s("LLY", NYSE),
    _s("LMT", NYSE),
    _s("LOW", NYSE),
    _s("MA", NYSE),
    _s("MCD", NYSE),
    _s("MDLZ", NASDAQ),
    _s("MDT", NYSE),
    _s("MET", NYSE),
    _s("MMM", NYSE),
    _s("MO", NYSE),
    _s("MRK", NYSE),
    _s("MS", NYSE),
    _s("MSFT", NASDAQ),
    _s("NEE", NYSE),
    _s("NKE", NYSE),
    _s("ORCL", NYSE),
    _s("OXY", NYSE),
    _s("PEP", NASDAQ),
    _s("PFE", NYSE),
    _s("PG", NYSE),
    _s("PM", NYSE),
    _s("PYPL", NASDAQ),
    _s("QCOM", NASDAQ),
    Stock("RTX", ("RTX.N", "UTX.N"), ((date(2000, 1, 1), "UTX"), (date(2020, 4, 3), "RTX"))),
    _s("SBUX", NASDAQ),
    _s("SLB", NYSE),
    _s("SO", NYSE),
    _s("SPG", NYSE),
    _s("T", NYSE),
    _s("TGT", NYSE),
    _s("TXN", NASDAQ),
    _s("UNH", NYSE),
    _s("UNP", NYSE),
    _s("UPS", NYSE),
    _s("USB", NYSE),
    _s("V", NYSE),
    _s("VZ", NYSE),
    _s("WFC", NYSE),
    _s("WMT", NASDAQ, NYSE),
    _s("XOM", NYSE),
)

# ETFs: liquid, physically settled, American (SPEC §3). Index options: SPXW (European, cash).
ETFS: tuple[Stock, ...] = (
    _s("SPY", ".P"),
    _s("QQQ", NASDAQ),
    _s("IWM", ".P"),
    _s("TLT", NASDAQ),
    _s("GLD", ".P"),
    _s("XLE", ".P"),
    _s("XLF", ".P"),
    _s("EEM", ".P"),
)
