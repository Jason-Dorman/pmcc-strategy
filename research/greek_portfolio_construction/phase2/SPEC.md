# GPC-01 Phase 2: systematic options strategy comparison

The PO's mandate was received 2026-12-08 in two parts: "GPC-01 Phase 2 — Systematic Options Strategy
Comparison" and its "Capital Allocation Amendment", which replaces the mandate's §5. It is a
personal research project, not course work.

- Decisions continue Phase 1's numbering (`GP-09` on; Phase 1's are in `../SPEC.md`). The course's
  decisions (`TD`, `LD`, `WD`, `DEC`) and the other studies' (`CR`, `ORD`, `FT`, `IF`) decide
  nothing here.
- The original wheel's and PMCC's rule IDs (`W-*`, `E-*`, `G-*`, `X-*`) are cited from the
  archived specs (`docs/archive/wheel/WHEEL-SPEC.md`, `docs/archive/pmcc/PMCC-Backtest-System-Spec.md`)
  because the mandate asks for those rules to be kept. They are cited, not reopened.

**Phase 2 is a historical exploration, not a validation.** It describes how established
structures made or lost money from 2018 to November 2026, which exposures drove the result, what
capital and execution they need, and how they might combine. It selects no winner (mandate §7). A
result here is evidence for the research owner's next decision, not a forecast.

**This file was written on 2026-12-08, before any Phase 2 backtest ran or any Phase 2 P&L was
seen.** The PO's decisions of 2026-12-08 ("Decisions and Protocol Amendments": GP-10, GP-14 to
GP-20) were recorded the same day, before stage 0 was pulled. By then the following had been seen:

- Phase 1's snapshot and its four documents.
- ORD's and CORP's findings: none of their strategies validated. ORD dropped calendars and short
  condors and flies at the discovery stage, and its SPXW put spreads earned little after costs.
  CORP's index credit spreads failed its final test.
- The coverage tables in `results/coverage_*.csv`.

The rules in §3 change only through a dated `GP` entry that says what had been seen by then.

## 1. Restrictions (mandate §1, §8)

- No parameter grid searches, machine learning, directional prediction models or production
  deployment. ORD's and CORP's closed alpha-discovery studies are not reopened.
- Each rule has one value, fixed below. Only execution assumptions (§5) get sensitivity runs.
  Parameters do not.
- Option prices and fills are never fabricated. A contract with no quote produces no fill, and
  its gap is reported (§5.3).
- No LSEG pull beyond the bounded probes runs until the PO approves `DATA_PLAN.md`'s estimate
  (GP-14). Every pull is shown as a `--plan-only` estimate first (CLAUDE.md › LSEG access).
- The archived PMCC and wheel code is not edited. Phase 2 restates their rules at daily
  resolution in research code (§3.1) and reconciles the restatement against the archived engine's
  hourly runs (§3.6).

## 2. Phase 1 corrections (mandate §1)

These are done before any backtest. Each changes Phase 1's code and documents, is recorded as a
dated `GP` entry in `../SPEC.md`, and is followed by a rerun of `just gpc run`.

| ID | Correction | What changes |
| --- | --- | --- |
| P1-1 | Reconcile maximum theoretical loss, modelled stress loss and collateral | Each position reports all three side by side. Checks: a defined-risk position's requirement equals its maximum loss; the stress loss never exceeds the maximum loss; a cash-secured put's requirement is (K − premium) × 100. Rows that break a check are listed, not hidden |
| P1-2 | One assignment rule in every account | The cash an early assignment needs (strike × 100 a short put; none for XSP) is computed the same way in A, B and C. The fit test applies it identically in A and B. Phase 1 applied it in B only (`CAPITAL_AND_MARGIN.md` §4) |
| P1-3 | Initial buying power versus maintenance excess | Opening a position uses initial buying power: equity − 50% of the marginable core (Reg T). Holding it uses maintenance excess: equity − 30% of the core. Phase 1's C used the maintenance excess ($10,700) for both. Both are reported for every allocation in §6 |
| P1-4 | Option quote and underlying price timestamps | Phase 1 priced options at the 15:00–16:00 ET bar's final quote, against the underlying's 16:00 close. Each name's hourly bar on `D` is pulled, and IV and Greeks are re-solved against the underlying's last trade in the same hour. The change in IV and delta is reported |
| P1-5 | The original weekly rules kept apart from the 30-day variants | Phase 1's S03 and S04 are 30-day variants. They are renamed "30-day wheel" and "30-day PMCC". Beside them go S03w (T7 put Δ≈0.30, then a T7 call Δ≈0.30 at or above the cost basis: W-P3, W-C3) and S04w (T180 call Δ≈0.80, T7 short call Δ≈0.30: E-L2, E-L3, E-S3) |
| P1-6 | Independent front- and back-month IV shocks | The stress grid adds (price move; front, back vol points): a crash (−20%; +25, +10), a front-only event (0; +10, 0), a back-only rise (0; 0, +5), front relief (0; −10, 0) and calm (0; −5, −2). They apply to every structure with legs in two expiries (S04, S04w, S06, S07), whose shortest expiry is the front. They are reported beside the parallel shifts and count in the worst stress |
| P1-7 | Adjacent wings only where the condors need them | For S12, the listed strikes one and two steps beyond each S11 short, on `D` (daily and the 15:00 ET bar). This replaces Phase 1's z-level wings, which left S12 identical to S11 in 14 names |
| P1-8 | Rerun the quality checks | Every check in `../DATA_COVERAGE.md`, plus P1-1's reconciliation checks. Phase 1's four documents are updated |

P1-4 and P1-7 needed a small LSEG pull: DATA_PLAN §3.2, stage 0, which ran on 2026-12-08.

**Status (2026-12-08): P1-1 to P1-8 are done.** `../SPEC.md` GP-21 records them and their effect,
and `DATA_QUALITY.md` §2 what they found in the data. Three choices made while implementing them
are in GP-22: C reports an assignment's cash but doesn't gate on it; contracts asked only as
adjacent wings serve S12's wings and nothing else; and the estimate's step classes and call count.

## 3. Strategies

### 3.1 Conventions every strategy shares

- **Decisions** are made at a session's close, from that session's data only. Each strategy runs
  under two fill timings, reported with equal prominence (§5.1, GP-19):
  - *same-close*: fills at the deciding session's quote, the daily bar's final bid and ask. The
    original rules decided at a bar's end and filled on that bar, and this is the daily
    equivalent. It is labelled potentially optimistic: the closing information it decides on and
    the quote it fills at are not shown to be contemporaneous (GP-13);
  - *next-session*: the contracts and the intended trade are frozen at the decision, and fill at
    the next session's quote. Nothing is reselected with later information unless a rule makes
    a new decision.
- **Quotes:** a contract is two-sided when bid > 0 and ask ≥ bid. The mid is (bid + ask) ÷ 2.
- **Greeks:** Black-Scholes-Merton (Phase 1's `bsm.py`), with each leg's IV solved from its mid.
  - `r` is CORP's 3-month T-bill on the day. `q` is trailing 12-month dividends ÷ the close.
  - A contract whose IV doesn't solve can't be selected that day (the wheel's convention).
- **"Δ≈x"** means the two-sided contract of the chosen expiry and right whose |Δ| is nearest x.
  A tie goes to the further OTM contract.
- **Expiries:**
  - *weekly* is the week's last session.
  - *next monthly* is the first monthly expiry after the decision (third Friday, or the session
    before a holiday).
  - *third monthly* is the third such expiry, about 90 days out.
  - *~180* is the monthly expiry nearest 180 days.
  - *LEAP* is the January monthly nearest 400 days and at least 300 days away (Phase 1's T180
    and LEAP).
- **Schedules:**
  - *week-open* is each week's first session.
  - *monthly* is the window's first session, then the first session after each monthly expiry.
  - *quarterly* is the window's first session, then the first session after the March, June,
    September and December monthly expiries.
- **Size:** the units (contracts, or 100-share lots) each run holds follow §6.4. The original
  rules' "one contract" becomes "the run's units".

### 3.2 Group A: original strategies and stock replacement

Names: F, SOFI, T, PFE, INTC, TLT, XLF. Every strategy starts from the same capital, and idle cash
earns the cash rate (GP-16).

| ID | Strategy | Rules |
| --- | --- | --- |
| A0 | Buy and hold | Buy the most whole shares the capital allows at the window's first close. Dividends are paid into cash on the ex-date. A spin-off's value is credited in cash at its ex-date, from the adjustment factor (§5.4) |
| A1 | Original weekly wheel | The wheel's states and rules W-P1 to W-P4, W-C1 to W-C3 and W-X1 to W-X4, decided at the week-open close. W-T1 becomes "the selected contract's daily quote has a spread ≤ 10% of its mid, or the week is skipped". Hold to expiry, with no rolls (WD-09). Cost basis as in the wheel's spec. Departures, from §5: shares receive dividends, early assignment is modelled, and the test ends with a liquidation (W-X5 also reports the original mark-only ending) |
| A2 | 30-day wheel | A1's rules, except that each option is the next monthly, sold on the monthly schedule (the session after an expiry or assignment), with no spread gate |
| A3 | Cash-secured put writing | On the monthly schedule, sell the next monthly put Δ≈0.30, cash-secured (strike × 100 held). Hold to expiry. If assigned, sell the shares at the next session's close and sell that session's put. Never holds shares overnight by choice |
| A4 | Original baseline PMCC | The baseline's rules E-T1, E-L1 to E-L4, E-S1 to E-S5, G-1, G-2, X-S1, X-S2, X-S4, X-S5, X-L1 and X-L2. The long is the ~180 monthly Δ≈0.80; the short is the weekly OTM Δ≈0.30. Daily adaptations: E-T1's spread tests (long ≤ 3%, short ≤ 10% of mid) apply to the day's quote. X-S1 and X-S2 are checked at each close. X-S3 (spot ≥ short strike − 0.25 × EM, with EM the weekly ATM straddle's mid at entry) is checked at the close of the session before the week's last and buys to close at that close. X-S5's short stock is covered at the next session's close. Order each session: long exits, short exits, short entry |
| A5 | 30-day PMCC | The long is the LEAP Δ≈0.80. The short is the next monthly OTM call Δ≈0.30, on the monthly schedule, with E-S5. Exits: X-S1, X-S2, X-S3 at the session before expiry, X-S4, X-S5, X-L1 (long Δ < 0.50 at a monthly decision). X-L2 becomes "roll when the long has fewer than 180 days left" (Phase 1's S04, which had no roll rule) |
| A6 | Standalone long call | A5's long leg alone: buy the LEAP Δ≈0.80, reset at Δ < 0.50, roll under 180 days |

### 3.3 Group B: volatility term structure

Names: TLT, IWM, SPY, SOFI, GLD, XLF. Calls are used throughout. The legs are Phase 1's S06 and
S07 (GP-04).

| ID | Strategy | Rules |
| --- | --- | --- |
| B1 | ATM calendar, ~30/90 | On the monthly schedule, sell the next-monthly call and buy the third-monthly call at the same strike: the strike nearest the close that both expiries list |
| B2 | Bullish diagonal, ~30/90 | On the monthly schedule, buy the third-monthly call Δ≈0.70 and sell the next-monthly call Δ≈0.30, with the short strike above the long strike |

- **Exit (X-B1):** close both legs at the close of the session before the front expiry.
- **Early exit (X-B2):** close both legs if the short call meets §5.4's early-assignment test.
- **Replacement:** the next monthly decision is the session after the front expiry. One position
  is held at a time.

**B1r, the calendar that keeps its back leg (PO, GP-20):** a secondary variant of B1, a
structural comparison and not a parameter search.

- **Entry:** as B1.
- **At X-B1:** close the front call only, and keep the back call when its expiry falls at least
  21 calendar days after the next front expiry (the fixed buffer, set before any result).
  Otherwise close both legs, as B1 does.
- **The kept back call's strike is kept.** At the next monthly decision, sell the next-monthly
  call at that same strike, not at the new money. If that call has no two-sided quote, or the
  §5.4 test applies to it, close the back call too and open a new B1 position.
- **In practice:** the back leg starts at the third monthly, so it is kept through two front
  cycles and closed with the second front. The buffer keeps the retained call from becoming a
  near-expiry long whose gamma and decay would match the short's.
- **Why:** B1 pays the back leg's spread every month. Keeping it pays that spread once in two
  cycles, and lets the position carry the back month's longer-dated vega across a front cycle.
  The cost is path dependence: the second short sits at the old strike, so the position becomes
  a diagonal whenever the price has moved (bullish if the old strike is now above the money,
  bearish if below), with a delta B1 doesn't have.
- **Capital:** the back call's debit is paid once. Each later front call is a credit against
  it, so the requirement after the first cycle is the back call's remaining cost basis (plus any
  strike gap, none here). The run reports its capital beside B1's.
- **Data:** the second short is an old strike, which may lie outside M30C's band after a large
  move. Such contracts are listed as stage T top-ups (DATA_PLAN §3.4).
- **Measured at each entry:** front and back ATM IV and their ratio, the diagonal's IV gap
  between its legs (skew across strikes and expiries), and each leg's theta. These measures are
  what §7's discussion of term structure, skew and decay rests on.

### 3.4 Group C: defined-risk premium harvesting

Names: XSP, IWM, SPY, TLT.

| ID | Strategy | Rules |
| --- | --- | --- |
| C1 | Put credit spread | On the monthly schedule, sell the next-monthly put Δ≈0.20 and buy the put one width lower |
| C2 | Iron condor | C1, plus a call side: sell the next-monthly call Δ≈0.20 and buy the call one width higher. Managed as one position |

- **Width:** 1.5% of the close, rounded to the nearest listed strike step, and at least two
  steps. That is about $7–10 on SPY and XSP, $3 on IWM and $1.50 on TLT.
  - The width scales with the price, so it means the same across 2018–2026.
  - It is wider than CORP's fixed $5 on XSP (about 1%), so the premium stands well above the
    $2.60 round-trip commission a spread pays (mandate §2, Group C).
- **Take profit (X-C1):** close when the cost to close, at the run's execution level, is at most
  50% of the credit.
- **Time exit (X-C2):** close at the first close with 7 or fewer calendar days to expiry.
- **Assignment (X-C3):** close if a short American leg meets §5.4's early-assignment test.
- **No stop loss.** The width bounds the loss.
- **Replacement:** the next monthly decision.

**Why condors and index put spreads come back (GP-12).** ORD's and CORP's conclusions are taken as
given: neither structure showed an edge after costs. Phase 2 asks different questions: what the
structure's exposures cost, how it behaves inside a portfolio, and what capital it needs. It also
tests different configurations:

- shorts placed by delta and widths scaled to price, where ORD used fixed-moneyness SPXW legs;
- a take-profit and time exit, where ORD and CORP held to expiry;
- ETFs (IWM, TLT) alongside XSP;
- execution at the mid and partial capture, beside the natural price.

A positive result here would not overturn ORD or CORP. It would be one more historical
observation.

### 3.5 Group D: portfolio protection

| ID | Portfolio | Rules |
| --- | --- | --- |
| D0 | Unhedged core | The illustrative core (GP-15), passive |
| D1-50, D1-100 | Core + SPY bear put spreads | On the quarterly schedule, buy the third-monthly SPY put Δ≈0.30 and sell the put Δ≈0.16 (Phase 1's S15). Close at the close of the session before expiry; the next quarterly decision is the next session. The number of spreads aims at 50% or 100% of the core's delta (GP-18) |

**Hedge size (PO, GP-18).** At each renewal, from that decision's quotes only:

- The target is 50% or 100% of the core's positive beta-weighted dollar delta: each holding's
  value × its trailing 252-session beta to SPY, measured at the decision (SPY's is 1; AGG's is
  measured), counted only if the total is positive. SPY's spreads are already in SPY units, so
  no beta is applied to them.
- One spread's hedge is its |dollar delta|: |Δ_long − Δ_short| × 100 × S.
- The count is the whole number of spreads whose achieved ratio is nearest the target, and is
  affordable from the allocation's free cash. Zero is a candidate. It wins when one spread would
  hedge more than twice the target, the fixed meaning of "materially over-hedged".
- Each renewal's achieved hedge ratio is reported.
- A fractional-contract version is a theoretical diagnostic only.

D1's premium is paid from the options allocation. Each hedged portfolio is compared with D0: the
same core and the same allocation, held as an unhedged cash reserve. Reported:

- the cost of protection: premium and commissions paid, less payoffs received, a year, in calm
  years as well as crashes;
- the drawdown reduction, the recovery time, and the effect on compounded return;
- every renewal's achieved hedge ratio.

### 3.6 Hourly equivalents (mandate §4)

Every rule that daily data adapts keeps an hourly version under the same ID with an `h` suffix
(A1h, A4h, A5h, C1h, C2h): the original bar-by-bar rule.

- *Since GP-26,* A1 and A4 run the full window on the daily close, and the hourly comparison is
  A1w and A4w (the same rules over Group A's hourly window only) against A1h and A4h.
- Historical hourly option quotes exist only where they were cached: NVDA's 2026 window (the
  wheel) and NVDA, QQQ and TSLA (the PMCC).
- So A1h and A4h are the archived engine's runs, `results/NVDA/wheel.json` and the PMCC's
  baseline runs.
- **Reconciliation:** A1 and A4 run on NVDA over the same 2026 window, from those caches sampled
  at the 15:00 ET bar. The difference against the hourly runs measures what the daily adaptation
  changes.
- The other `h` strategies are specified but can't run without hourly history. Stage 0 found
  that LSEG keeps hourly bars, for options and underlyings alike, for only about the last 9 to 12
  months (`DATA_QUALITY.md` §1.1). No `h` strategy can run over 2018 to 2026. Whether to pull
  Group A's last ~9 months hourly, before they roll off, is GP-22's question 3.

## 4. Window and data

- **Window:** 2018-01-02 to 2026-11-30, which includes:
  - 2018's February volatility spike and fourth-quarter selloff;
  - the 2020 crash (2020-02-19 to 2020-03-23) and the recovery after it;
  - 2021's bull market;
  - the 2022 bear market (2022-01-03 to 2022-10-12);
  - 2023's recovery, 2024, the April 2025 tariff shock, and 2026.
- **Coverage is reported by structure.** A structure whose legs weren't listed or quoted gets no
  fill for those dates (SOFI before June 2021, for example).
- **Sources:** what the caches hold, the gaps, and the acquisition plan are in `DATA_PLAN.md`.
  Data quality is in `DATA_QUALITY.md`, written after the pull.

## 5. Execution (mandate §4)

### 5.1 Fills

- **Levels:**
  - the mid (an optimistic benchmark);
  - partial capture of 25% and 50% of the half-spread (a buy fills at mid + c × half-spread, a
    sell at mid − c × half-spread);
  - natural: buy at the ask, sell at the bid.
- **Every run reports all four levels.** None of them is "the" result.
- **Two timings, equal prominence (GP-19):** same-close and next-session (§3.1). For the
  next-session run, the decision freezes the contracts, the side and the quantity. The next
  session fills them at that session's quote, at the run's level. If a frozen contract has no
  quote there, the entry is retried on later sessions under §5.3, never reselected. Exits frozen
  the same way fill on the next session at whatever its quote is, retried under §5.3.
- **Commissions:** $0.65 a contract. Stock trades, exercise and assignment cost $0 (GP-03).
- **Stock** fills at the close.

### 5.2 Marks

- Positions are marked daily at the mid.
- A contract without a two-sided quote carries its last valid mid, flagged stale. A stale mark
  never fills. So does a side whose mids would value it outside its possible values (GP-25 ›
  Exits › Marks).

### 5.3 Stale and missing quotes

- **No entry** without a two-sided quote on every leg. The decision is logged as skipped, with
  the reason.
- **A required exit** (take profit, time, roll, reset) without a quote is retried at each close
  until it fills. It fills side by side (the puts, the calls), each side at a price inside its
  payoff (GP-25 › Exits).
- **At expiry**, a position still open settles at intrinsic value against the underlying's
  close.
- The share of stale marks and retried exits is reported by structure.

### 5.4 Assignment, dividends, corporate actions and settlement

- **Expiry:** equity and ETF options are physically settled. An option ITM by $0.01 or more at
  expiry's close is exercised or assigned (OCC auto-exercise). XSP settles in cash at its PM
  settlement, the expiry's close.
- **Early assignment of a short American option:**
  - a call: at the close before an ex-dividend date when ITM and its time value (mid −
    intrinsic) is below the dividend;
  - a put: at a close when ITM and its time value is below K × (1 − e^(−r·τ)), the interest on
    the strike.
- **Assignment against a long option:**
  - A spread or PMCC that is assigned exercises its long leg, or sells or covers the shares, at
    the next close.
  - Any temporary debit in between is recorded, and charged margin interest at 11.5% a year
    (GP-03).
- **Dividends:** shares receive them on the ex-date (ORD's dividends). A short-stock position
  owes them.
- **Spin-offs:** T, ex-date 2022-04-11 (Warner Bros. Discovery; the cached close falls from 24.14 to 19.63 and the adjustment ratio jumps 1.324), and PFE, ex-date 2020-11-17 (Viatris; ratio jump 1.055). Both dates are read from the cache, where the close and the adjustment ratio break.
  - Options open across these dates became adjusted contracts. LSEG keys them under the adjusted
    roots T1 and PFE1 for their whole life, before the ex-date included; the standard root names
    only contracts listed after it (stage 0, `DATA_QUALITY.md` §1.3).
  - Every option strategy closes such positions at the close before the ex-date and resumes at
    the next decision. The closing quotes are read under the adjusted root.
  - Shares receive the spin-off's value in cash, measured by the adjusted-close factor.
- **End of test:** everything is liquidated at the 2026-11-30 close, at each execution level.

### 5.5 Maximum loss and the costs it leaves out (GP-19)

An option-only maximum loss (the payoff bound at the first short expiry) is reported separately
from the modelled stress loss. For multi-expiry and American-style structures it doesn't include:

- assignment: the shares delivered, their gap risk overnight and the dividend owed on short stock;
- financing: margin interest on a temporary debit;
- legging: closing one leg before the other at a worse price;
- forced liquidation: exiting a long-dated leg at its quote, not its model value.

Each is reconciled separately in the run's ledger (assignment and financing as booked cash flows;
legging and liquidation as the difference between the fill and the mid). No figure that leaves
them out is called the position's maximum loss without saying so.

## 6. Capital (the amendment, replacing mandate §5)

### 6.1 Accounts

| ID | Account | Core | Options allocation |
| --- | --- | ---: | ---: |
| R3 | Standalone (reference) | — | $3,000 |
| M3 | Combined $14,000 | $11,000 | $3,000 |
| M5 | Combined $14,000 | $9,000 | $5,000 |
| M7 | Combined $14,000 | $7,000 | $7,000 |
| M9 | Combined $14,000 | $5,000 | $9,000 |
| M11 | Combined $14,000 | $3,000 | $11,000 |
| P14 | Fully passive | $14,000 | — |
| P11 | Core and cash | $11,000 | $3,000 in cash |

- **The options allocation** holds every option position, its collateral and its idle cash. Full
  use of it is never required (amendment).
- **No intentional margin borrowing.**
  - Short puts are fully cash-secured.
  - Spreads, calendars and diagonals need their maximum loss or their debit.
  - Shares are paid in full.
  - An assignment's temporary debit is recorded as P1-2 describes.
- **The core** is the illustrative core of GP-15. It is never the owner's actual holdings.
- **Supplemental (scenario C):** margin and collateral stress against the core. Phase 1's §8 C,
  corrected by P1-3, is run for each allocation. It is never the primary comparison.

### 6.2 What is measured at each allocation

For each allocation, at the sleeve's level and at the whole account's:

- which strategies and names one unit fits;
- the minimum practical capital of each strategy, and of §6.5's combinations;
- returns and risk against P14 and P11;
- the opportunity cost of selling core holdings: the result less P14's over the same days;
- whether a larger allocation adds diversification (strategies, names, Greek exposures) or only
  more of the same exposure;
- whether a strategy could stand in for part of the core's equity exposure, through its average
  beta-weighted delta per dollar of capital.

Taxes are not modelled.

### 6.3 Cash: three buckets (PO, GP-16)

The allocation's cash is always split into:

- **free cash:** not committed; earns the cash rate;
- **reserved collateral:** cash securing a short put (strike × 100) or a spread's width; earns
  the cash rate, once, because it is the same cash, only earmarked;
- **capital spent on positions:** debits paid; earns nothing.

A credit received is free cash until it is reserved. No dollar accrues interest in two buckets.
Every run is made twice: at the 3-month T-bill (CORP's cache) and at zero. Interest on
collateral assumes the broker lets it sit in an interest-bearing sweep or T-bills; that
eligibility is the owner's to confirm.

### 6.4 Units: three sizings (PO, GP-17)

Contracts and share lots are whole numbers, and cash may stay idle. Every run is reported at:

1. **One unit:** one contract or one strategy unit (100 shares for A0 and the wheel's stock),
   where the allocation can afford it.
2. **Capacity:** the most whole units the allocation supports.
3. **Risk-budgeted:** the most whole units whose combined modelled stress loss is at most 10%
   of the allocation's equity at entry. This is a comparison, not a rejection rule and not an
   authorisation to deploy.

For all three, at each entry decision and with that decision's information only:

- the quotes, equity, free cash and stress estimate are those of the decision;
- open positions, reserved collateral and assignment obligations already outstanding are
  subtracted first; committed capital is never reused;
- the stress loss is Phase 1's grid (with P1-6's term-structure shocks for multi-expiry
  structures) applied to the candidate position at the decision's quotes;
- the maximum theoretical loss is reported beside the stress loss, never in place of it (§5.5);
- when no unit fits, the run records zero feasible units for that entry, and the strategy stays
  in the record.

### 6.5 Combinations (PO, GP-17)

Defined before any Phase 2 result was seen; exploratory; no weights are ever re-optimised. Full
multi-strategy optimisation is deferred to a later phase (amendment).

- **K1:** equal capital to three components, each with its own sub-allocation:
  - A2, the 30-day wheel, on F;
  - B1, the ATM calendar, on TLT;
  - C1, the put credit spread, on XSP.

  Chosen by the PO for their history, their different exposures (single-stock delta and short
  put premium, the Treasury term structure, index put skew), their capital needs and their
  settlement (physical; physical; cash). A component that can't fit one contract leaves its
  third idle.
- **K1-SOFI:** K1 with A2 on SOFI in place of F, over SOFI's history (from June 2021), reported
  separately.
- **Reported:** each component and the aggregate; combined Greeks; the components' P&L under
  the same stress scenarios; realised return correlations, daily and weekly, overall and in
  each regime; and drawdown overlap (the share of each component's drawdown days that another
  component spent in drawdown too). Different strategy names are not assumed to diversify.

## 7. Evaluation (mandate §6) and judgement (mandate §7)

### 7.1 Per strategy, name, allocation and execution level

- **Returns:** net return and dollar P&L. Premium received is shown separately from the
  position's total P&L.
- **Profitability:** daily and weekly; the win rate of completed positions where a position has
  a clear end.
- **Ratios:** Sharpe and Sortino (daily, annualised, in excess of T-bills); profit factor over
  completed positions.
- **Drawdown and tails:** maximum drawdown and its recovery time (open if unrecovered); the worst
  day and week; 95% expected shortfall, daily and weekly.
- **Activity and cost:** capital use (committed ÷ allocation, average and peak); trades a year;
  transaction costs (commissions, and the spread paid against the mid).
- **Greek attribution:** daily P&L split into delta (Δ·dS), gamma (½Γ·dS²), theta (Θ·dt) and
  vega (Σ legs ν·dσ), from the previous close's Greeks, plus the residual (actual less their
  sum). Reported per strategy in `GREEK_ATTRIBUTION.md`.
- **Regimes:** each calendar year, and §4's named episodes.
- **Execution sensitivity:** §5.1's four levels, at both timings (same-close and next-session).

### 7.2 Benchmarks

- cash (3-month T-bills);
- the underlying bought and held, with dividends (A0);
- SPY with dividends;
- **similarly exposed passive portfolios** (GP-19), in two forms:
  - *point-in-time:* at each of the strategy's decisions, the passive portfolio holds the dollar
    delta the strategy shows at that decision, the rest in cash, and keeps it until the next
    decision. Only what was observable at the decision is used. This is the comparison.
  - *full-period average:* the strategy's average exposure over the whole window, held
    throughout. It uses the whole window's information, so it is retrospective attribution
    only.

  Exposure is measured once, in the units the comparison needs:
  - against the same underlying, the underlying dollar delta (shares × price), held in the
    underlying itself, with no beta;
  - against the broad market, the beta-weighted dollar delta, held in SPY.

  Beta is applied once, in converting to SPY, never to a delta already in SPY units. Where a
  strategy's result goes beyond what it shares with these portfolios, its return didn't come
  from delta alone.

### 7.3 Judgement

For each strategy, `STRATEGY_COMPARISON.md` and `FINDINGS.md` explain:

- why it made or lost money, and which exposures drove that;
- whether it was consistent across regimes;
- whether its weaknesses are structural or could be addressed;
- what it could complement;
- whether its capital and execution needs are practical.

They state what remains uncertain, and they keep historical exploration apart from prospective
validation. There are no pass/fail thresholds. The research owner chooses what to develop.

## 8. Deliverables and commands

| File | Content | Status |
| --- | --- | --- |
| `SPEC.md` | This protocol | Drafted 2026-12-08 |
| `DATA_PLAN.md` | Cache coverage, gaps and the acquisition plan | Rerun after stage 0, 2026-12-08 |
| `DATA_QUALITY.md` | What the pull returned, and the quote-quality checks | Stage 0, Phase 1's corrections, the hourly window and step 1, 2026-12-08 |
| `FINDINGS.md`, `STRATEGY_COMPARISON.md`, `GREEK_ATTRIBUTION.md` | The results | Rewritten 2026-12-09 from `just gpc2 run` after GP-26's pulls and corrections: Phase 2's final report |
| `results/` | Generated tables and equity curves; never hand-edited | Coverage, plan and the runs (GP-25 lists the files) |

- `just gpc2 coverage` measures what the caches cover, into `results/coverage_*.csv`.
- `just gpc2 plan` gives the acquisition estimate, into `results/acquisition_plan.csv`.
- `just gpc2 run [--only NAMES] [--workers N]` runs every strategy, account, benchmark and
  bootstrap from the caches, into `results/`.
- `just gpc2 audit` runs B1r's audit (GP-26 §4), into `results/b1r_audit.csv`, then rewrites
  `results/summary.md` so its §23 reads it; run it after `just gpc2 run`.
- None of these contacts LSEG.
- `just gpc2-pull --stage S [--plan-only]` is the only Phase 2 command that contacts LSEG, for the
  approved pulls only, into the gitignored `data_cache/gpc2/` (and `data_cache/gpc/` for stage 0),
  never overwriting; a rerun asks nothing whose file exists:
  - `stage0` (GP-14), run once;
  - `hourly`: Group A's hourly window, W7 and L180 (GP-23 §3);
  - `basis`: stage T, the cost-basis calls A1's W-C3 needs in that window, in rounds until the
    runs find no new gap (GP-23 §3; GP-25);
  - `step1`: M30P, M30C, Q90 and H90 (GP-23 §4);
  - `step2`: L180 and LEAP, and `step3`: W7 (GP-26), each refused if its estimate leaves the
    approved range;
  - `topup [--scope N]`: the rounds of contracts the runs found missing, scopes 1 to 3 by
    default; scope 4 awaits the PO (GP-26).

## Decisions

### GP-09 · The Phase 2 mandate and its capital amendment · PO (2026-12-08)

Both documents were received 2026-12-08. The amendment replaces the mandate's §5 with §6.1's
accounts. Nothing in either authorises liquidating holdings or using margin.

### GP-10 · Rules fixed before results · ENG; accepted by the PO (2026-12-08)

§3's rules were written before any Phase 2 backtest. They are conventional, untuned choices:

- The deltas are Phase 1's (0.30 for short premium, 0.80 for long stock replacement, 0.70 and
  0.30 for the diagonal, 0.30 and 0.16 for the hedge), plus 0.20 for Group C.
- The exits are common defaults: 50% take profit, a 7-day time exit, and closing a calendar
  before the front expiry.

**PO (2026-12-08):** accepted as drafted, with two instructions:

- the original weekly strategies stay in scope, as three separate things: the original hourly
  implementations (A1h, A4h, §3.6), their daily adaptations (A1, A4) and the monthly variants
  (A2, A5). Comparing them is one of the study's questions;
- one secondary calendar variant is added: B1r (GP-20).

### GP-11 · The original weekly rules at daily resolution · ENG (2026-12-08)

The original wheel and PMCC were hourly. Historical hourly option quotes for 2018–2026 aren't
cached and may not exist, so A1 and A4 decide at a session's close (§3.1). (Stage 0 confirmed it:
LSEG keeps hourly bars for about the last 9 to 12 months only; GP-22.) The changes:

- spread gates on the day's quote;
- X-S3 checked a session earlier;
- short stock covered at the next close.

The hourly versions remain as A1h and A4h, reconciled on NVDA's 2026 window (§3.6).

### GP-12 · Revisiting condors, index spreads and calendars · ENG (2026-12-08)

The mandate names these structures. §3.4 records why including them doesn't repeat ORD's and
CORP's failed configurations. §3.3's calendars are 30/90 on ETFs and SOFI, not ORD's SPX 30/60.

### GP-13 · Same-close fills are labelled potentially optimistic · ENG; amended by the PO (2026-12-08)

The original rules filled on the bar that decided, and a daily close is the equivalent. But a
daily bar's final quote can come after the close (GP-06), so the close the decision reads and the
quote it fills at are not shown to be contemporaneous. Same-close results are therefore labelled
potentially optimistic. An after-hours quote is not called conservative because it is wider: it
can be stale or shifted, and its mid can sit on either side of the closing market. Whether it
over- or understates friction on a given day is measured in `DATA_QUALITY.md`, not assumed.
(The first draft called the natural level conservative; the PO struck that, 2026-12-08.)

### GP-14 · The acquisition plan · PO (2026-12-08)

- **Asked:** approve the pull in `DATA_PLAN.md` §3, stage by stage, starting with stage 0?
  The estimate was about 97,000 to 105,000 RIC requests, 27 million rows and 70 MB, 1.6 to 5.8
  hours.
- **Outcome (PO):**
  - Stage 0 is approved, including the probes and the data for Phase 1's corrections.
  - After stage 0: complete the Phase 1 corrections; recalculate the estimates; report the
    actual hourly and daily historical coverage; distinguish RIC requests from actual API calls;
    present the updated staged plan.
  - The full historical download waits for a separate approval.
  - Order when approved: M30P, M30C, Q90 and H90 first, then the longer-dated and weekly stages.
    Strategies a completed stage supports are run and reported without waiting for the rest.
  - The original weekly wheel and PMCC stay in scope (GP-10).

### GP-15 · The illustrative core and the passive benchmark · PO (2026-12-08)

- **Primary core:** SPY with distributions reinvested.
- **Secondary core:** 60/40 SPY/AGG, rebalanced annually (on the window's first session of each
  year). IFA's cache has both, with distributions.
- **The same core** is used for P14, P11, the M accounts and D0/D1 within a run.
- Both are illustrative portfolios, never the owner's actual holdings. The core holds fractional
  units: it stands in for a diversified portfolio, not one ETF lot.

### GP-16 · Cash and collateral · PO (2026-12-08)

- Two scenarios: the 3-month T-bill, and zero.
- Free cash, reserved collateral and capital spent are kept apart; no dollar earns interest
  twice (§6.3).
- Interest on collateral depends on the broker's eligibility rules and the instrument holding
  the cash; that stays a caveat on every result.

### GP-17 · Sizing and the combinations · PO (2026-12-08)

- **Sizing:** three versions, one unit, capacity and risk-budgeted at 10% (§6.4), each using only
  the decision's information, net of open positions, collateral and assignment obligations.
  Zero feasible units is a result, not a reason to drop a strategy. Maximum theoretical loss is
  reported apart from stress loss.
- **Combinations:** K1 (A2 on F, B1 on TLT, C1 on XSP, equal capital, separate sub-allocations)
  and K1-SOFI over SOFI's history (§6.5), chosen by the PO before any Phase 2 outcome. No weights
  are optimised after the fact. The first draft's friction-based selection rule is withdrawn.

### GP-18 · The hedge's size · PO (2026-12-08)

- **Instrument:** SPY bear put spreads, as proposed.
- **Size:** the fixed $5,000 core threshold is replaced by exposure targets of 50% and 100% of
  the core's positive beta-weighted dollar delta, met in whole, affordable contracts from
  point-in-time deltas, with zero when one spread would over-hedge materially (§3.5 fixes that
  as more than twice the target). Achieved ratios are reported; the fractional version is a
  diagnostic only.
- **Comparison:** the same core with the same allocation held as an unhedged cash reserve. The
  cost of protection is measured in every year, not only its payoff in crashes.

### GP-19 · Execution, benchmark and loss-reconciliation amendments · PO (2026-12-08)

- Next-session fills have at least equal prominence with same-close fills. The decision freezes
  the contracts and the trade; nothing is reselected with later information unless a rule makes
  a new decision (§3.1, §5.1).
- Same-close execution is labelled potentially optimistic, and an after-hours quote is not
  called conservative merely for being wider (GP-13).
- The delta-matched benchmark becomes two: point-in-time (the comparison) and full-period
  average (retrospective attribution only). Same-underlying comparisons use underlying dollar
  delta; broad-market ones use beta-weighted dollar delta; beta is applied once (§7.2).
- For multi-expiry and American-style structures, the option-only maximum loss is not taken to
  include assignment, financing, legging or forced-liquidation costs; each is reconciled
  separately (§5.5). Phase 1's correction P1-1 applies the same rule to the snapshot.
- No automatic performance rejection thresholds. The $14,000 scenarios stay as specified; no
  liquidation, margin borrowing or live trading is authorised.

### GP-20 · B1r, the calendar that keeps its back leg · PO (2026-12-08); buffer ENG

- **Asked by the PO:** a secondary calendar that keeps the back-month call when the front is
  closed, if the back call has enough time left to cover the next front expiry, at its original
  strike; else close and replace both. A fixed buffer, set before any result.
- **Set (ENG, 2026-12-08, before any Phase 2 result):** the buffer is 21 calendar days between
  the next front expiry and the back call's expiry (§3.3). With a third-monthly back leg, that
  keeps the back through two front cycles.
- A structural comparison with B1, not a parameter search: the buffer is not varied.

### GP-22 · After stage 0: implementation choices and open questions · ENG (2026-12-08)

- **Seen:** stage 0's results (`DATA_QUALITY.md` §1) and Phase 1's rerun after its corrections
  (§2). No Phase 2 backtest has run.
- **Engineering choices made (the PO can overrule):**
  - *Scenario C and assignment.* P1-2 applies the assignment rule to A and B alike, as asked. C
    reports the same assignment cash but doesn't gate on it: a margin account can carry assigned
    stock at 50% initial margin. Phase 1's screen has the cash per row.
  - *Adjacent wings.* Contracts asked only as adjacent wings serve S12's wings and nothing else.
    Let into the chain, they had moved five condor shorts off the strikes the wings were found
    for, and changed seven S09 and S13 legs.
  - *Steps and calls.* The estimate uses a third step class (60 to 150 days, whole dollars) and
    stage 0's miss rates. It counts API calls per shared request window (one name and expiry, up
    to 25 RICs) plus one per miss (`DATA_PLAN.md` §3.1).
- **Questions for the PO, each with a recommendation:**
  1. *Assignment cash for spreads in Phase 2's fit and sizing.*
     - Phase 1's strict rule counts strike × 100 for every short put, even with a long put below
       it. That moved 122 snapshot rows (spreads, condors, the hedge) out of "executable now" and
       "worth investigating".
     - It is plainly too strict for S15, the hedge: its long put is the higher strike, so
       exercising it settles an assignment of the short at a profit. Yet SPY's, QQQ's, IWM's and
       DIA's hedges are now "suitable at higher capital" on $24,500 to $62,500 of assignment cash.
     - In Phase 2, §6.1 already reserves a spread's maximum loss and records an assignment's
       temporary debit with interest (§5.4).
     - **Recommendation:** keep that for Phase 2. In Phase 1's screen, count a short put covered
       by a long put at the same or a higher strike (same expiry) as needing no assignment cash.
       Keep the strict figure and the temporary-debit flags beside it. This changes the S15
       hedges' group and no other row, and it waits for the PO's answer.
  2. *Mid quotes no consistent market allows.* Three snapshot rows show a mid credit at or above
     the spread's width (`DATA_QUALITY.md` §2). §3.1's quote test (bid > 0, ask ≥ bid) passes them.
     - **Recommendation:** at the mid and partial-capture levels, skip any entry whose mid credit
       is at least its width (or whose mid debit is zero or less). Log it as "no executable quote"
       that day. The natural level is unaffected.
  3. *An hourly window.* Hourly bars exist only for about the last 9 to 12 months, and likely
     roll off.
     - A pull of Group A's weekly and ~180-day contracts since March 2026 would be about 4,000
       RICs (`DATA_PLAN.md` §3.6).
     - It would let A1h and A4h run on Group A's names over those months, beside NVDA's cached
       window.
     - **Recommendation:** yes, as its own small approved step, soon. Without it, keep the
       hourly reconciliation on NVDA's 2026 window only (§3.6).
  4. *Step 1 of the staged pull* (`DATA_PLAN.md` §3.5).
     - M30P, M30C, Q90 and H90: 45,068 to 50,378 RIC requests in about 5,500 to 5,600 API calls,
       12.5 million rows, 32 MB, 45 to 168 minutes.
     - **Recommendation:** approve it as the next step, with its `--plan-only` estimate shown
       before it runs.

**Answered by the PO, 2026-12-08: GP-23.**

### GP-23 · GP-22's answers, the hourly window, step 1 and the backtests · PO (2026-12-08)

- **Seen:** what GP-22 lists. No Phase 2 backtest had run and no Phase 2 P&L had been seen. The
  answers were recorded before the hourly pull and step 1 ran.
- **1. Assignment cash (Q1): approved, widened.** Five measures are kept apart for every position,
  in every account, the same way:
  1. the maximum theoretical option-position loss;
  2. initial and maintenance collateral;
  3. gross assignment cash (strike × 100 a short put; none for XSP);
  4. net economic settlement exposure after protection: a short put covered by a same-expiry
     long put at the same or a higher strike needs none, because exercising the long settles it;
     an ordinary credit spread's is its maximum contractual loss;
  5. temporary funding and margin needs (the temporary-debit flags).

  A defined-risk structure is not classed as needing more permanent capital because its gross
  assignment notional exceeds the options allocation: its fit is judged on measures 1, 2 and 4.
  Gross assignment cash and the temporary-debit flags stay as separate operational constraints,
  reported beside the fit. Phase 1's screen is regrouped on this rule.
  - Resolving an assignment is modelled two ways: closing the stock and selling the protective
    option at the next close, against exercising the long option. The comparison counts the
    lost extrinsic value, financing at 11.5%, commissions and the spread paid. Real feasibility
    depends on the broker's options approval and house requirements. XSP stays cash-settled and
    European.
- **2. Quote quality (Q2): approved, as strategy-level validation.** For fixed-payoff,
  same-expiry structures (verticals, condors), at each execution level separately:
  - a fill whose credit exceeds the contractual maximum payoff (the width) is rejected;
  - a non-positive debit where the payoff bounds rule it out is rejected;
  - a fill that is zero-risk or economically implausible (a mid credit at or above 90% of the
    width, or a debit at or below 10% of a debit structure's maximum payoff) is flagged;
  - if the mid or a partial-capture fill is invalid but the natural fill is valid, the natural
    result is kept and the difference disclosed.
  - WMT's $93 credit on a $100 width is suspicious, not impossible: it is flagged, not rejected.
  - Every rejected or flagged quote is kept, with its timestamp and reason. No executable
    arbitrage is ever built from inconsistent or asynchronous leg quotes.
- **3. The hourly window (Q3): approved, before step 1.** Group A's hourly option and
  underlying history is preserved: the contracts the original weekly wheel (A1h) and PMCC (A4h)
  need, from the earliest hourly bar LSEG still holds, oldest first.
  - A bounded probe finds each name's earliest hourly date first; the names aren't assumed
    alike.
  - A computed `--plan-only` estimate comes first. The pull proceeds if it is reasonably
    consistent with the ~4,000-RIC figure, and returns to the PO only for a material expansion
    of scope, storage or provider usage.
  - It keeps every timestamp, the bid and ask, contract metadata and coverage, and the same
    contracts' daily bars, so the hourly rules and the daily adaptations can be reconciled on
    the same dates and contracts. No new intraday experiment is added.
- **4. Step 1 (Q4): approved.** M30P, M30C, Q90 and H90, after the hourly window, on the same
  terms: `--plan-only` first, proceed if materially consistent with 45,068–50,378 RIC requests,
  ~5,500–5,600 calls and ~32 MB. Compatible caches are reused, progress is checkpointed, the
  provider's limits respected, and an unavailable contract isn't asked again. The pull logs RIC
  counts, API calls, retries, misses, elapsed time and storage. B1r's needs count in the
  data-gap accounting. **Steps 2 and 3 stay in scope but are not authorised.**
- **5. Stress model.** Before the stress estimate sizes anything (§6.4's risk budget):
  - American legs are valued with an American model, not a European one below intrinsic;
  - inconsistent cross-strike prices from independent leg IVs are investigated;
  - the front/back vol and skew stresses are kept;
  - theoretical payoff limits, operational losses and model uncertainty are reported apart.
    Losses are never clipped to a bound to pass a check.
  - Historical quotes stay the basis of execution and valuation wherever they exist.
- **6. Data integrity.** T1 and PFE1 are kept. A historical RIC's name is distinguished from the
  deliverable on each date: a post-spin-off deliverable never applies before the ex-date. Every
  contract is selectable from point-in-time information only, and a missing quote is never read
  as an unlisted contract. Data gaps are reported by year, name and strategy, with the stress
  periods shown.
- **7. The backtests.** After step 1: A0, A2, A3, B1, B1r (as its data allows), B2, C1, C2,
  D0/D1, K1 and K1-SOFI, and the benchmarks (cash, passive, point-in-time exposure-matched).
  The original hourly strategies and their daily reconciliation run where the hourly window
  supports them. Every approved allocation and sizing is kept. Results are reported as each
  group completes.
- **8. Restrictions.** No automatic rejection thresholds; no parameter is changed after a result
  is seen; the closed prediction studies stay closed. The research build is called fully verified
  only after the complete quality checks.

### GP-24 · Compounding and capital growth · PO (2026-12-08)

- **Seen:** as GP-23. Received while the hourly window was being pulled, before any backtest ran.
- **The objective.** GPC-01's end is consistent, profitable, scalable capital growth. Greek
  management and risk-premium harvesting are means to it, not substitutes for profit.
- **Added to §7.1, for every run:**
  - CAGR and the geometric mean monthly return;
  - the share of profitable trades, weeks and months;
  - the Calmar ratio (CAGR ÷ maximum drawdown);
  - return on committed capital (P&L ÷ average committed capital) and on total account equity;
  - rolling 3-, 6- and 12-month compounded returns (their distribution: worst, median, best,
    and the share below zero);
  - drawdown recovery and time under water (the share of days below the previous peak, and the
    longest spell);
  - the incremental return and risk of each larger allocation over the next smaller one
    (§6.1's ladder R3 → M3 → … → M11).
- **Fixed units against reinvestment.** Beside §6.4's fixed sizings, a *reinvesting* run
  re-sizes at each entry to the capacity (or the risk budget) of the equity at that decision, so
  profits compound. Its rule is §6.4's, applied to current equity; it is not tuned. Sizing is
  never chosen to maximise the historical compounded return.
- **Milestones.** The historical path to $10,000, $25,000, $50,000 and $100,000 from each
  starting allocation, where reached.
- **Milestone simulation**, only where a strategy has enough observations (at least 36 months of
  daily returns from a reinvesting run):
  - a stationary block bootstrap of the reinvesting run's daily returns (mean block 21 sessions,
    so a month's dependence is kept), 10,000 paths of up to 20 years, fixed seed;
  - the returns resampled are those of the whole-contract, cost-inclusive, capital-constrained
    run, so contract granularity, commissions, spreads and the allocation's limits are in them;
  - reported: the distribution of the time to each milestone, the probability of not reaching
    it within 20 years, and the probability of a 25% and a 50% fall from a running peak (capital
    impairment).
  - It is a resampling of one historical period, not a forecast. A short favourable period is
    not extrapolated: a strategy with under 36 months, or whose history doesn't include a stress
    episode, is reported as historical path only.
- **No new data.** The evaluation stays holistic; there is no automatic rejection threshold.

### GP-25 · How the runs are built and evaluated · ENG (2026-12-08)

- **Seen:** a smoke test of TLT on ORD's data alone (before step 1), then the first full run.
  Everything below was fixed before that run, except the exit and mark corrections in "Exits",
  which its outliers exposed (a capped condor making several times its credit; a credit spread closed
  for a profit at an impossible mid), and "The band's edge", which a check of the third run's
  capacity-sized losses exposed (IWM's January 2018 put spreads were $1 wide where §3.4 makes
  them $2). They are bugs against §1, §3.4, §5.3, §5.4 and GP-23 §2 and §6, not rule changes:
  no threshold, parameter or rule was tuned, and every result was regenerated.
- **Unit ledgers, then accounts.** Each (strategy, name, level, timing) is simulated once, per
  unit, with every cash flow attributed to its cycle. `account.py` then sizes each cycle at its
  decision under §6.4's sizings (one, capacity and risk-budgeted; fixed on the starting capital or
  reinvesting on current equity) at each allocation and cash rate. A cycle that fits no unit is
  recorded with zero units (`zero_unit_cycles`).
- **A data gap doesn't stop a run.** A decision with no selectable contract is logged (`data
  gap`, `beyond the band`, `no executable quote`, `entry dropped`, `liquidated stale`, `quote rejected`, and at
  exits `exit at natural` and `exit not executable`; `mark rejected` for a day's marks) and the
  run waits for its next decision.
  `results/local/gaps.csv` counts them by strategy, name, year, episode and variant (GP-23 §6).
- **The band's edge (GP-23 §6).** Step 1's bands were asked by delta from a trailing realized
  vol, so a rule's contract can lie past what was asked; a contract never asked is not read as
  unlisted. The first three runs did: C1's and C2's wing took the nearest cached strike when the
  strike one width out wasn't cached, a narrower spread than §3.4's (15 of IWM's 100 C1 entries,
  24 of SPY's 103, 48 of TLT's 106, 30 of XSP's 95), and a "Δ≈x" pick at the band's last strike
  stood in for one that may lie past it. Now:
  - *The wing* is the strike one width out. Never asked by that day (past the band), the side is
    logged `beyond the band`; asked but without a two-sided quote that day, `data gap`. Either
    way the entry waits for the next decision. Only a strike the listed grid itself skips (asked
    strikes lie past it) takes the listed strike nearest it.
  - *A "Δ≈x" pick* at the edge of what was asked is tested against the next strike past it, one
    listed step toward the target, priced with the pick's own IV (BSM, §3.1). If that strike was
    never asked by that day and would sit nearer the target, the pick is logged `beyond the band`
    and not made. A strike asked but unquoted that day is unselectable under §3.1, so the edge
    pick stands.
  - Every daily strategy's "Δ≈x" goes through the test (A1's, A2's, A3's, A4's, B2's, C1's, C2's
    and D1's). A1h's and A4h's hourly searches don't: their bars' quotes, not the daily chain,
    choose the contract.
  - The gaps are filled only by a new pull, which wasn't authorised then; GP-26's top-up
    asked them.
- **Credit structures entered at a debit, and debits at zero or less, are skipped** at that level
  (GP-23 §2); the natural level is tried next, and a natural fill is flagged.
- **Exits** (§5.3, GP-23 §2):
  - *Side by side.* An exit fills a side (the puts, the calls) when every leg of the side has a
    two-sided quote; a side with a leg unquoted waits and is retried at each later session. The
    first run filled an exit only when every leg was quoted, so one far-OTM wing quoted only at
    a $0.01 ask held a condor's in-the-money side open for days (SPY, March 2020: its short put
    was assigned early meanwhile). No leg is closed apart from its side, so no exit legs.
  - *Inside the payoff.* A side's exit price must lie within what the side can be worth: its
    payoff with every option at intrinsic at the first expiry (a put spread's close costs between
    zero and its width). Net short calls leave it unbounded below, and net long calls or several
    expiries above; a long dated at or after every short dominates it, so a same-strike
    calendar's close can't cost money (XLF's 2024-03-14 front call quoted 0.70/4.25 did, in the
    first run). The price is the run's level's or else natural's (logged `exit at natural`). Neither valid: the exit isn't filled and is retried (`exit not
    executable`), and expiry settles it at intrinsic. X-C1's take-profit test reads the same
    validated price. The first run filled XSP's 2021-01-27 close at a mid where the long put
    quoted above the short (5.13/11.50 against 6.81/7.30), a manufactured profit.
  - *After an early assignment* (§5.4), C1 and C2 close what remains with X-C3, and D1 sells its
    long, at the next close with the shares. The first run kept the long alone: a protective put
    held naked after its short was assigned (SPY's condor made $2,615 on a $283 maximum loss).
  - *Marks.* A side whose day's mids would value it outside what it can be worth (the same
    range) keeps its last marks that day, flagged stale and logged `mark rejected`, as §5.2
    treats a contract without a two-sided quote. In the first run one day's XSP mids valued a
    $4-wide put spread at −$5.92 a share (2018-02-13), and K1's capacity-sized C1 XSP sleeve
    showed a 169% drawdown that was never realised.
  - A same-close exit left unfilled is queued and retried from the next session, as a
    next-session one is; an exit left holding nothing (its legs expired or settled) is dropped,
    so the cycle ends.
- **A1, A1h, A4 and A4h** run over Group A's hourly window only (from its first hourly session,
  2025-12-08), at every level, allocation and sizing. (GP-26: since step 3, A1 and A4 run the
  full window, and A1w and A4w keep this comparison.)
  - A1 is the daily form (W-T1 on the day's quote; decisions only at week-opens). A1h searches
    the week-open session's hourly bars, solving each bar's Δ from its mid and the underlying's
    bar, and fills at the first passing bar's quote.
  - A4 is §3.2's daily form. A4h is the original bar by bar: E-T1 searched over each session's
    bars (the long's every session until it passes, the short's on the week-open session),
    X-S1 and X-S2 on every bar after the short's entry, X-S3 at the last bar ending by 15:00 ET
    on the short's expiry, X-L1 and X-L2 at the week-open's first bar where the long quotes, and
    a reset's re-entry on the session's later bars.
  - In both hourly forms, expiry, assignment and marks are daily, and a bar without the
    underlying's trade is skipped. They have no next-session timing: the bar's own quote is the
    fill, as in the original rules.
  - *E-L2, point in time.* "The monthly nearest 180 days" is taken among the monthly expiries
    quoted that day. F lists a month only about two months ahead (its July 2026 options first
    quote on 2026-05-14), so the calendar's nearest monthly often didn't exist; the nearest
    listed one is what a trader could buy. The L180 band asked the calendar's expiry, so for
    such names the cache holds the listed alternative only where an earlier week's band had
    asked it.
- **Stage T.** After an assignment, W-C3 wants calls at or above the cost basis, which can sit
  above the W7 band. The needs come from the runs' own `data gap` weeks (every variant of A1 and
  A1h), each the calls from the floor's strike to three steps past it, at W7's step; a round
  repeats until no new gap appears (at most three). It is within GP-23 §3's approval ("the
  contracts the original weekly wheel ... need"), and small.
- **The assignment-resolution diagnostic (GP-23 §1)** is recorded at every early assignment of a
  protected short leg: close the stock and sell the long, against exercising the long, both at
  that close's quotes, with the lost extrinsic value and a day's financing at 11.5%
  (`results/assignment_resolution.csv`). The run itself closes the stock at the next session,
  and C1, C2 and D1 close the rest of the structure with it ("Exits").
- **The episodes** (§4), fixed in `config.yaml` before any result: 2018's February spike
  (01-26 to 02-09), 2018's fourth quarter (10-03 to 12-24), the 2020 crash (02-19 to 03-23) and
  recovery (03-24 to 08-18), the 2022 bear market (01-03 to 10-12), and the April 2025 tariff
  shock (04-02 to 04-08). They feed the episode returns, K1's regime correlations, the gap counts
  and the bootstrap's eligibility.
- **What the bootstrap resamples (GP-24),** chosen before results: the next-session timing, the
  p50 and natural levels, the capacity- and risk-budgeted reinvesting sizings, at $3,000 and
  $7,000, on the T-bill; A0's one variant; and K1's aggregate at the same settings. A run is
  eligible with at least 36 months that contain a whole episode. Beside GP-24's falls from a
  peak, it reports the chance of ever falling to 75% and 50% of the start. Caveat: the returns
  resampled are the historical run's at its historical equity; at a much larger balance the
  same strategy holds more contracts, so the contract granularity of a resampled $50,000 path is
  the historical run's, not its own.
- **Calmar** is reported as empty when the maximum drawdown is under 0.1% (a run that never
  traded), where the ratio means nothing.
- **Accounts:** the core is GP-15's (SPY, and 60/40 SPY/AGG rebalanced each January), scaled to
  $14,000 less the allocation; P14 and P11 at both cash rates; D0 and D1 at each allocation,
  core and cash rate, with each renewal's achieved ratio and the cost of protection each year
  (D0's reserve less D1's sleeve, in dollars); K1 and K1-SOFI at every level, timing,
  allocation (a third each), sizing and cash rate, with their correlations by regime (of
  returns in excess of the cash interest, so two sleeves idle in cash show none rather than a
  perfect one; a session one component lacks is dropped from all, and its interest carries
  into the next kept session) and their drawdown overlap. K1's "same stress" figure is the sum of each open component's own worst
  grid loss, an upper bound on a common scenario's loss, not a common-scenario revaluation.
- **Results files.** Committed in `results/`: `summary.md` (the generated tables),
  `attribution.csv`, `bootstrap.csv`, `passive.csv`, `hedge.csv` and `hourly_reconciliation.csv`.
  In the gitignored `results/local/`, because they carry LSEG quotes or run to megabytes (as
  CORP's, ORD's and FTG's trade-level files do), regenerated by `just gpc2 run`: `runs.parquet`
  (every sized run), `curves.parquet` (month-end equity), `cycles.parquet`, `events.parquet`,
  `gaps.csv`, `capital_ladder.csv`, `hedge_renewals.csv`, `k1_*.csv`, `k1-sofi_*.csv`,
  `assignment_resolution.csv` and `hourly_reconciliation.parquet`.

### GP-26 · Completing Phase 2: the top-ups, Steps 2 and 3, B1r's audit and the compounding review · PO (2026-12-09); implementation ENG

- **Seen:** every result of GP-25's runs, `FINDINGS.md`, `STRATEGY_COMPARISON.md` and
  `GREEK_ATTRIBUTION.md` as of 2026-12-08, then the PO's "GPC-01 Phase 2 — Completion and
  Targeted Review" (2026-12-09). The review restates the objective: consistent profitability,
  frequent wins, capital-efficient compounding and scalability; risk structuring is a means to
  them, not a substitute. It closes Phase 2: no new research cycle, no parameter optimisation, no
  new directional model, no live trading, and no automatic rejection threshold.
- **1. Missing-data top-ups (PO: approved).** The contracts the existing rules needed and the
  caches lacked are asked, and nothing else; no narrower spread or alternative contract stands in
  for a missing one.
  - *What wants a contract.* Every daily run records each gap as a `want` (`sim.py`): the
    decision, the expiry and right, and the candidate strikes. A pick past the band's edge wants
    the strikes on the fine step from the edge to three steps past where "Δ≈x" would lie (BSM at
    the pick's own IV, `engine.target_strike`), and a spread's short one width further, so its
    wing is asked with it. A missing wing wants the strikes to it. A1's and A2's W-C3 wants the
    calls from the cost basis's floor (rounded down to the fine step) to four steps past it, and
    a call picked at the new band's edge wants more in the next round. B1r's second short wants
    its kept strike.
  - *Rounds* (`topup.py`; `just gpc2-pull --stage topup`). The panels are rebuilt, every daily
    strategy runs in every variant from the caches, the wants are pooled, and each wanted
    contract that no cache holds from its first need, and no pull has missed, is asked from that
    decision to its expiry; then again, because a filled gap moves the path (a new entry, a new
    assignment), until a round finds nothing new (at most three). This is the PO's "directly
    resulting path-dependent top-ups". Files: `data_cache/gpc2/topup/r{n}/`, never overwritten.
  - *Scopes, in the PO's priority* (`topup.scope`). Each wanted contract takes the
    highest-priority scope that wants it: 1, the band gaps the review named (C1's and C2's
    2020-02-24 entries, D1's renewals, and the rest of GP-25's 263, A4's 47 among A4w's); 2,
    A2's cost-basis calls and B1r's kept strikes; 3, A5's and A6's longs (step 2); 4, A1's and
    A4's over the full window (step 3), mostly A1's W-C3 calls from 2018 to 2025.
  - *What round 1 planned:* 15,281 contracts, 4,845 wanting decisions. By scope: 883, 2,772
    (2,735 A2's, 37 B1r's), 77 and 11,549. Scopes 1 to 3 (3,732 contracts) are what the review
    named and were asked (`--scope 3`, the default). Scope 4 is stage T over eight more years,
    three times the rest, so it is held for the PO's review as a material expansion; until then
    A1's and A4's full-window runs log those decisions as data gaps, as A2's were.
  - *What the rounds asked* (2026-12-09): r1 3,732 contracts (1,782 answered), r2 267 (95), r3
    15 (1); 2,730 API calls, 16 minutes. Round 3's plan left 15 contracts outside scope 4, so the
    top-up converged. The band gaps were filled but for 58 unlisted strikes; 2,008 of A2's 3,069
    cost-basis calls are not listed (`DATA_QUALITY.md` §8).
  - *Counts reconciled.* GP-25's run logged 263 `beyond the band` decisions (natural,
    next-session): 216 in step 1's bands (C2 100, C1 89, D1 9, A3 8, B2 6, A2 4) and 47 of A4's
    in the hourly window's L180 and W7 bands. A2's cost-basis gaps were 394, not the 389
    `STRATEGY_COMPARISON.md` gave. The 204 A1 and A1h gap weeks were stage T's, at strikes no
    expiry lists (`DATA_QUALITY.md` §5, §10).
- **2. Step 2 (PO: approved): L180 and LEAP**, so A5 and A6 run, and A4 over the full window.
  - *A5* is §3.2's: the long is the January monthly quoted that day at least 300 days away and
    nearest 400 (the LEAP stage's rule in `config.yaml`), Δ≈0.80; the short is the next monthly
    OTM call Δ≈0.30 on the monthly schedule, with E-S5. No spread gate, as A2 has none. X-L1 at
    a monthly decision, X-L2 a roll under 180 days.
  - *A6* is A5 without the short.
  - They are compared with A5, buy-and-hold of the name, cash and the point-in-time
    exposure-matched benchmark, over identical dates.
- **3. Step 3 (PO: approved): W7**, so A1 and A4 run over the full window, 2018 to 2026.
  - The hourly comparisons are kept apart: *A1w* and *A4w* are A1 and A4 over the hourly window
    only (from 2025-12-08), against A1h and A4h, as GP-25 ran them. Stage T's cost-basis calls are
    asked for the full window by the top-up.
- **4. B1r's audit** (`audit.py`; `just gpc2 audit` → `results/b1r_audit.csv`,
  `results/local/b1r_paths.csv`). Every B1r variant runs with its state checked at each close
  (one front at a time; each short covered by a later-dated long at its strike; shorts never
  above longs; shares held one session at most; a back held alone only when kept), and every
  allocation and sizing is checked: a retained back's units against its calendar's, the account's
  P&L against its cycles' sized flows plus interest, ruin and negative cash; and the worst cycles
  of the $7,000 capacity- and risk-sized paths are split by source (fills, settlement, shares,
  financing, the retention transfer), which must add back. Three bugs against §3.3 and §6.4 were
  found and fixed; no rule was changed:
  - *The keep was unsized.* Keeping the back when the front was bought back in the money spent
    cash the account didn't hold. GLD's capacity-sized run bought back fronts at $770 a unit while
    each calendar was worth $120, and borrowed the difference. Now a kept back ends its calendar's
    cycle at the back's exit value, and a new cycle retains it at that value
    (`Cycle.continues`). That cycle is sized as any other, never above the calendar's units, so
    a unit the account can't fund is closed as B1 would close it.
  - *A partial close was validated alone.* Closing the front only priced it without its back,
    so an expiry-day quote far outside the calendar's possible values filled. Now a side's
    partial close is checked against the side's remaining legs, as GP-25 › Exits does.
  - *X-B2 was not followed after an early assignment.* The back was kept after the front was
    assigned; §3.3 closes both. Now an assignment always ends the position.
- **5. Compounding and profitability (§7.1, added).** Every run also reports: the window's first
  and last session; positions (completed cycles that held a unit), winners and losers with the
  win rate; the average winner and loser, the payoff ratio and the profit factor; profitable
  weeks and months with their counts; the cash interest earned and paid; trading P&L (the
  account's P&L less the interest its cash earned); the CAGR of the same capital in cash at the
  T-bill over the same dates, and the strategy's CAGR less it; and less the point-in-time
  exposure-matched benchmark's, buy-and-hold of the name's (`bench_hold_*`, dividends to cash),
  and SPY's (total return). Two conventions, applied to every measure:
  - *The starting capital is the first observation.* Returns, drawdowns and each year's first
    return start from it, so a first session's loss counts.
  - *Ruin absorbs.* From the first session equity is at or below zero, every measure reads zero:
    a return of −100% once, then nothing, never a recovery compounded from negative equity. The
    lowest equity and any debt at the end are reported beside.
- **6. The bootstrap (GP-24), kept as a diagnostic.**
  - It resamples the historical run's daily returns and does not recompute affordability,
    contract quantities, collateral or risk budgets at each simulated capital level, so its
    milestone probabilities are not evidence of operational scalability. A state-aware
    compounding simulator is deferred.
  - The starting capital is each path's first peak; a run that was ruined resamples its returns
    up to and including the −100% day; and a path at zero stays there.
  - Reported beside GP-24's: the probability of ruin, and for each milestone the probability
    of a 25% and a 50% fall from a running peak before the path first reaches it (a path that
    never does counts its whole horizon), separately from the full-horizon falls.
- **7. What the completion found** (`FINDINGS.md`, the final report):
  - The audit's checks all pass after the fixes: 0 state breaks over 100,656 unit-sessions, no
    retained cycle above its units, every P&L reconciled, no ruin. The paths that lose most of
    an account do so by the strategy's own losses, at capacity sizing.
  - The remaining ruins are legitimate: C1 and C2 capacity-sized in February 2018 and March 2020
    (each cycle puts the allocation at its maximum loss), and A4 SOFI capacity-sized in 2022 (the
    whole account in long calls through a 75% fall, the last buybacks and commissions drawing
    $4–$51 below zero).
  - Two data limits the pulls found, both for the PO: F's contracts across its 2023–2025
    supplemental dividends answer under no spelling asked (`DATA_QUALITY.md` §9); and T's deep
    in-the-money LEAPs quote so wide that the lowest listed strike computes below Δ0.8 (§10).
  - The engine's band-edge test reads the panel, not the misses, so a contract asked and not
    listed is still logged as a gap; the rule's behaviour is the same either way.
- **Results files, added to GP-25's.** `b1r_audit.csv` is committed. `local/b1r_paths.csv` is
  gitignored with the other trade-level files. `just gpc2 audit` rewrites `summary.md` after
  writing them, so its §23 reads the audit; run it after `just gpc2 run`.
