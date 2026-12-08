# GPC-01 Phase 1: data coverage and limitations

This file lists what the screen rests on, what it measured, what it couldn't measure, and how far
each number can be trusted. The protocol is `SPEC.md`. The generated tables are in
`results/summary.md`.

## 1. Sources

| Source | What it gave | Where |
| --- | --- | --- |
| LSEG snapshot (`just gpc-pull`, 2026-12-08) | Bars, dividends, earnings dates and one session's chains for 35 names | `data_cache/gpc/` (gitignored) |
| ORD cache (2026-12-04 pull) | Daily ATM and ±5% quotes ~30 and ~60 days out, 2018–2026, for 8 ETFs and ~90 stocks; adjusted closes | `data_cache/ord/` |
| CORP cache (2026-12-04 pull) | 3-month T-bill (the risk-free rate); XSP's and SPXW's weekly chains 2018–2026 | `data_cache/corp/` |
| September probes (2026-09-27) | Strike steps for 12 names, a cross-check | `data_cache/probes/*_20260927.json` |
| PMCC and wheel caches | Hourly NVDA, QQQ and TSLA chains, 2026 | `data_cache/{NVDA,QQQ,TSLA}/` |

No other source was used. Nothing was scraped, and no broker data was used.

## 2. The snapshot

The snapshot session is `D` = 2026-12-07. The pull ran on 2026-12-08 over LSEG's platform
session, in the eight parts of `SPEC.md` §4.2. Each part's JSON sidecar in `data_cache/gpc/` records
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

- **Kept contracts.** Of the 2,633 contracts kept, 2,615 were two-sided on `D`. All 2,615 are
  quoted from the 15:00 ET bar (GP-06).
  - The other 18 had no two-sided quote on `D` at all. They are excluded from every structure.
- **Rounds.** Discovery, grid and wings asked each target's strike rounded to each plausible strike step, in
  turn, and kept the first contract quoted on `D`.
  - `requested` and `answered` in each sidecar count RICs, not targets.
  - `error_batches` counts batches in which LSEG reported an error, almost always a RIC that
    doesn't exist.
  - A real outage raises `ProviderOutageError` in `pmcc.data.fetch` and stops the pull with
    nothing written (CLAUDE.md › LSEG access). No miss here is an outage recorded as "no data".
- **Positions.** 35 names × 14 structures, plus S15 on 5 broad names, give 495 rows. Each row of
  `positions.csv` has one unit priced from these quotes.

## 3. What each measure means, and its limits

- **Quotes come from the hourly bar ending at 15:00 ET on `D`** (GP-06), the last full hour
  before the close.
  - The daily bar's final quote can come after the close and is often much wider: 152% against
    35% for EFA's ATM call. It is kept beside the closing quote (`*_daily` columns) and is used only
    for a contract the hourly bar didn't quote (none of the 2,615 two-sided contracts).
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
- **Greeks** are Black-Scholes-Merton with a continuous dividend yield. The model is European;
  the contracts are American except XSP.
  - Two cases depart from the model the most. The first is deep-ITM puts, where early exercise
    has value. The second is short calls before an ex-dividend date, where early assignment
    becomes likely once the remaining time value is below the dividend. `positions.csv` marks
    the second case (`early_assignment_watch`).
  - Each leg has its own IV, solved from its mid, so the snapshot's skew is in the Greeks. The
    stress grid then shifts every IV by the same number of points, so it doesn't model the skew
    steepening in a selloff. That understates the losses of short puts in a crash.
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
  - 22 of the 25 rows exceed even C's $10,700 at one unit: a capital finding.
  - 3 lacked a quoted leg on `D`: EFA's two condors and INTC's calendar. That is a data finding.
    A contract with no quote on one day doesn't make a structure impossible; another day's quotes
    may well complete it.
- **The narrow condor (S12) is narrow on one side at most.**
  - The wings part asked for strikes next to the grid's z-level strikes (`SPEC.md` §4.3). The
    condor's 0.20-delta shorts sometimes fall on a z-level strike that wasn't given wings.
  - Where no nearer strike was fetched, S12 uses S11's wing. In 14 names S12 is identical to S11,
    and in the other 20 only one side is narrower.
  - S10, the narrow put spread, is the cleaner test of narrow widths.
  - A Phase 2 that studies narrow condors should fetch the strikes next to each short directly.
- **XSP's assignment.** XSP is cash-settled, so a short put's `assignment_cash` is zero and B's
  assignment rule doesn't bind it (`SPEC.md` §8). The cash-secured requirement in A still holds
  the strike, which covers the worst case at settlement.
