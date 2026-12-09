# GPC-01 Phase 1: data coverage and limitations

This file lists what the screen rests on, what it measured, what it couldn't measure, and how far
each number can be trusted. The protocol is `SPEC.md`. The generated tables are in
`results/summary.md`.

## 1. Sources

| Source | What it gave | Where |
| --- | --- | --- |
| LSEG snapshot (`just gpc-pull`, 2026-12-08) | Bars, dividends, earnings dates and one session's chains for 35 names | `data_cache/gpc/` (gitignored) |
| Phase 2's stage 0 (`just gpc2-pull`, 2026-12-08) | The underlyings' hourly trades on `D` and the condors' adjacent wings (GP-21) | `data_cache/gpc/` |
| ORD cache (2026-12-04 pull) | Daily ATM and ±5% quotes ~30 and ~60 days out, 2018–2026, for 8 ETFs and ~90 stocks; adjusted closes | `data_cache/ord/` |
| CORP cache (2026-12-04 pull) | 3-month T-bill (the risk-free rate); XSP's and SPXW's weekly chains 2018–2026 | `data_cache/corp/` |
| September probes (2026-09-27) | Strike steps for 12 names, a cross-check | `data_cache/probes/*_20260927.json` |
| PMCC and wheel caches | Hourly NVDA, QQQ and TSLA chains, 2026 | `data_cache/{NVDA,QQQ,TSLA}/` |

No other source was used. Nothing was scraped, and no broker data was used.

## 2. The snapshot

The snapshot session is `D` = 2026-12-07. The pull ran on 2026-12-08 over LSEG's platform
session, in the eight parts of `SPEC.md` §4.2. Phase 2's stage 0 added two parts the same day, for
the corrections in GP-21. Each part's JSON sidecar in `data_cache/gpc/` records
what was asked, what answered and every miss.

| Part | Asked | Found | What the misses are |
| --- | --- | --- | --- |
| Bars (daily, since 2020-12-01) | 35 names, 53 RIC spellings | 35 names | `WMT.N` (WMT trades on Nasdaq now; `WMT.O` answered) |
| Field check | `ACVOL_UNS` on one SPY option | Carried on daily bars | — |
| Reference | Dividends and earnings dates for 34 names | 34 | XSP has neither; it uses SPY's dividend yield |
| Discovery (ATM call per expiry) | 455 name-expiries | 417 | 38. Mostly Feb, Apr, Sep and Dec 2027 for stocks and sector funds (outside their listing cycles), and XSP's Jan 2028 and Jan 2029 (XSP lists December LEAPS) |
| Strike grid | 2,450 contracts | 2,441 | 9 far LEAP strikes on F, SOFI and T that aren't listed |
| Wings | 752 contracts | 424 | 328 offsets that aren't listed at that strike step (a $0.50 or $2.50 offset on a $1 or $5 step): 226 at T30, 102 at the LEAP |
| Depth samples | 35 expired ATM calls, Dec 2024; 35, Dec 2021 | 35; 34 | TSLA's Dec 2021 call: its pre-split strike (above $999.99) can't be spelled in a RIC |
| Closing bar (hourly BID/ASK on `D`) | 2,633 kept contracts | 2,633 | — |
| Underlying hourly (stage 0, P1-4) | 35 names' hourly last trade on `D` | 35 | — |
| Adjacent wings (stage 0, P1-7) | The first and second listed strikes beyond 68 condor shorts: 73 contracts, 33 of them already kept; daily and closing bar | 73 | — |

- **Kept contracts.** Of the 2,673 contracts kept, 2,654 were two-sided on `D`. All 2,654 are
  quoted from the 15:00 ET bar (GP-06).
  - The other 19 had no two-sided quote on `D` at all. They are excluded from every structure.
- **Rounds.** Discovery, grid and wings asked each target's strike rounded to each plausible strike step, in
  turn, and kept the first contract quoted on `D`.
  - `requested` and `answered` in each sidecar count RICs, not targets.
  - `error_batches` counts batches in which LSEG reported an error, almost always a RIC that
    doesn't exist.
  - A real outage raises `ProviderOutageError` in `pmcc.data.fetch` and stops the pull with
    nothing written (CLAUDE.md › LSEG access). No miss here is an outage recorded as "no data".
- **Positions.** 35 names × 16 structures, plus S15 on 5 broad names, give 565 rows. Each row of
  `positions.csv` has one unit priced from these quotes.

## 3. What each measure means, and its limits

- **Quotes come from the hourly bar ending at 15:00 ET on `D`** (GP-06), the last full hour
  before the close.
  - The daily bar's final quote can come after the close and is often much wider: 152% against
    35% for EFA's ATM call. It is kept beside the closing quote (`*_daily` columns) and is used only
    for a contract the hourly bar didn't quote (none of the 2,654 two-sided contracts).
  - LSEG doesn't promise that either quote is the NBBO (LDG §4.14).
- **Fills are at the mid, plus $0.65 a contract** (PO, GP-07).
  - The natural entry (buy at the ask, sell at the bid) is reported beside the mid
    (`entry_cash_natural`). The round trip at the natural price is the friction that `SPEC.md` §9
    uses as liquidity evidence.
  - A patient limit order on a liquid name often fills near the mid. On a thin one (XSP's wings,
    most sector funds) it may not fill at all without giving up most of the spread, so mid-based
    figures are optimistic there.
- **Open interest** is LSEG's `OPINT_1` on the snapshot day. Exchanges publish open interest as of
  the previous session's close.
- **Volume** is the mean of `ACVOL_UNS` over the snapshot's window (up to six sessions). A week
  of volume is noisy, and December can be quieter than usual.
- **The underlying's price is its last trade in the same 15:00 ET bar** (GP-21, P1-4), so the
  option quotes and the spot they are solved against are from the same hour. The daily close
  stands in only where that bar is missing; it wasn't missing for any of the 35 names.
  - `results/timestamp_reconciliation.csv` compares the two. The largest price difference is
    0.09% (KRE). The median change in a name's IVs is at most 0.2 vol points, and the largest
    1.2 (KRE). Deltas move by at most 0.01. No row changed group because of it.
- **Greeks** are Black-Scholes-Merton with a continuous dividend yield. The model is European;
  the contracts are American except XSP.
  - Two cases depart from the model the most. The first is deep-ITM puts, where early exercise
    has value. The second is short calls before an ex-dividend date, where early assignment
    becomes likely once the remaining time value is below the dividend. `positions.csv` marks
    the second case (`early_assignment_watch`).
- **Revaluation** (the stress grid, the multi-expiry maximum profit, scenario C's collateral and
  `position_scenarios.csv`) prices American legs with a 200-step Cox-Ross-Rubinstein tree that
  allows early exercise at every step (`american.py`; GP-23), and XSP's European legs with BSM.
  - The dividend is the same continuous yield. A discrete dividend's early-exercise value is
    spread over the year, so a deep-ITM call just before a large ex-date is valued a little low,
    but never below intrinsic.
  - Under BSM the deep-ITM back calls of TLT's, PFE's and VZ's calendars fell below intrinsic in
    the +20% shock, which broke the maximum-loss check; with early exercise they don't.
  - Each leg has its own IV, solved from its mid, so the snapshot's skew is in the Greeks. The
    stress grid then shifts every IV by the same number of points, so it doesn't model the skew
    steepening in a selloff. That understates the losses of short puts in a crash.
  - Because each leg keeps its own IV, adjacent strikes whose mids imply inconsistent IVs (the
    short leg's IV above its long neighbour's) can value a spread beyond its width before expiry.
    Six rows lose $1 to $8 more than their maximum loss that way, under either model; five more
    exceed it by $0.04 to $0.18 a day after a −30% move. `positions.csv` reports each excess as
    `model_uncertainty_excess` and never clips the loss (`CAPITAL_AND_MARGIN.md` §2.1).
  - Positions with more than one expiry also take five term shocks that move the front and back
    months' IVs apart (`SPEC.md` §7). They are fixed shapes, not a model of the term structure.
- **Dividend yield** is the trailing 12-month gross dividends ÷ price. XSP uses SPY's yield.
  The next ex-date is the listed one if LSEG returned it, and otherwise the last ex-date plus the
  median gap.
- **Earnings dates** are LSEG's past report dates (`TR.EPSActReportDate`). The next one is
  estimated as the last date plus 91 days. That estimate can be off by a week or more, so treat
  "earnings before the horizon" as a flag to check, not a date.
- **Realized vol and beta** come from the snapshot's split-adjusted daily closes since
  2020-12-01. The worst 5-session move is measured over that whole window, so it includes the
  2022 bear market but not 2020's crash.
- **IV against later realized vol** (`vrp_*` in `underlyings.csv`) pairs ORD's ATM ~30-day IV at
  each decision date with the realized vol of the 21 sessions after it, 2018–2026. ORD covers
  only its names. It is a descriptive average of past compensation: it is not a backtest of any
  structure, and it says nothing about the timing or size of the losses that come with it.

## 4. What wasn't measured

- **The account's real terms.** Holdings, their marginability, the options approval level and
  Schwab's house requirements wait for the PO (mandate §3; SPEC GP-03). Every capital figure is
  illustrative.
- **Intraday liquidity and depth.** One end-of-day quote per contract can't show the quoted
  size, the spread during the day, or how quickly a spread widens in a selloff.
- **Spreads under stress.** Every friction figure is measured on one December day, after a
  volatile autumn (`UNDERLYING_SUITABILITY.md` §1). ORD's
  2018–2026 history (`ord_atm30_spread_median_all`) is the only longer view, and only for ATM
  contracts.
- **Ex-ante event risk for funds.** Sector ETFs have no earnings of their own, but their largest
  holdings do. Fund concentration (the weight of the top holdings) wasn't pulled.
- **Taxes.** XSP's index options are Section 1256 contracts (60/40 treatment), and ETF and equity
  options are not. This can matter for a small account but is outside the mandate.
- **Paths.** Phase 1 doesn't simulate rolling, assignment, re-entry or management rules, so it
  says nothing about how a strategy performs over time. That is Phase 2's job.

## 5. Ambiguities kept in the record

- **An expiry that discovery couldn't confirm is not proof it isn't listed.** Discovery asks the
  ATM call at up to four rounded strikes. A miss can mean the month isn't in the name's listing
  cycle (common for Feb, Apr, Sep and Dec 2027 on stocks and sector funds) or that the guessed
  strike isn't listed. `discovery.json`'s `missing` list keeps every miss.
- **"Structurally unsuitable" has two different causes.** `screen.csv` gives each row's reason.
  - 44 of the 47 rows exceed even C at one unit: they can't open within its $8,500 of initial
    capacity. That is a capital finding.
  - 3 lacked a quoted leg on `D`: EFA's two condors and INTC's calendar. That is a data finding.
    A contract with no quote on one day doesn't make a structure impossible; another day's quotes
    may well complete it.
- **The narrow condor (S12) uses the adjacent listed strikes** (GP-21, P1-7).
  - Phase 1's wings part asked for strikes next to the grid's z-level strikes (`SPEC.md` §4.3),
    not next to the condor's shorts. Stage 0 fetched the first and second listed strikes beyond
    each short directly, and S12's wing is now the adjacent listed strike on all 68 sides.
  - In 13 names S12's legs are still the same as S11's: there S11's next z-level strike already
    is the adjacent listed strike.
  - XLY was a real gap, now filled. Its S11 is 113/110 on the puts and 122/125 on the calls; its
    S12 is now 113/112 and 122/123.
  - Only S12's wing search sees the adjacent contracts. Every other structure and every
    underlying measure uses Phase 1's contracts, so no other row's legs changed.
- **Mids that don't hold together** (P1-1). Three rows fail the reconciliation because of their
  quotes, not the model: XLI's and XLY's narrow put spreads take a mid credit larger than their
  width, and WMT's narrow condor takes $93 on its $1 widths. At the natural price each is a debit.
  `CAPITAL_AND_MARGIN.md` §2.1 lists all 14 rows that fail a check.
- **XSP's assignment.** XSP is cash-settled, so a short put's gross `assignment_cash` and its
  `net_settlement` are both zero (`SPEC.md` §8; GP-23). The cash-secured requirement in A still
  holds the strike, which covers the worst case at settlement.
