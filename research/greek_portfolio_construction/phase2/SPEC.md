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
seen.** By then the following had been seen:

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
| P1-6 | Independent front- and back-month IV shocks | The stress grid adds shifts of (front, back) vol points: (+25, +10) crash, (+10, 0) front-only event, (0, +5) back-only, (−10, 0) front relief, (−5, −2) calm. These apply to every multi-expiry structure (S04, S04w, S05, S06, S07). Each is reported beside the parallel shifts |
| P1-7 | Adjacent wings only where the condors need them | For S12, the listed strikes one and two steps beyond each S11 short, on `D` (daily and the 15:00 ET bar). This replaces Phase 1's z-level wings, which left S12 identical to S11 in 14 names |
| P1-8 | Rerun the quality checks | Every check in `../DATA_COVERAGE.md`, plus P1-1's reconciliation checks. Phase 1's four documents are updated |

P1-4 and P1-7 need a small LSEG pull: DATA_PLAN §3, stage 0.

## 3. Strategies

### 3.1 Conventions every strategy shares

- **Decisions** are made at a session's close, from that session's data only.
  - Fills are at that close's quote: the daily bar's final bid and ask (GP-13).
  - The original rules decided at a bar's end and filled on that bar, and this is the daily
    equivalent.
  - A sensitivity run fills at the next session's close instead (§5.1).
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
- **Size:** the units (contracts, or 100-share lots) each run holds follow §6.3. The original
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
| D1 | Core + SPY bear put spreads | On the quarterly schedule, buy the third-monthly SPY put Δ≈0.30 and sell the put Δ≈0.16 (Phase 1's S15). Close at the close of the session before expiry; the next quarterly decision is the next session. The number of spreads follows GP-18 |

D1's premium is paid from the options allocation. Reported for D1 against D0:

- the cost of protection: premium paid less payoffs received, a year;
- the drawdown reduction, the recovery time, and the effect on compounded return;
- each spread's initial hedge ratio: its dollar delta ÷ the core's beta-weighted dollar value.

### 3.6 Hourly equivalents (mandate §4)

Every rule that daily data adapts keeps an hourly version under the same ID with an `h` suffix
(A1h, A4h, A5h, C1h, C2h): the original bar-by-bar rule.

- Historical hourly option quotes exist only where they were cached: NVDA's 2026 window (the
  wheel) and NVDA, QQQ and TSLA (the PMCC).
- So A1h and A4h are the archived engine's runs, `results/NVDA/wheel.json` and the PMCC's
  baseline runs.
- **Reconciliation:** A1 and A4 run on NVDA over the same 2026 window, from those caches sampled
  at the 15:00 ET bar. The difference against the hourly runs measures what the daily adaptation
  changes.
- The other `h` strategies are specified but can't run without hourly history. Stage 0 measures
  how far back LSEG keeps hourly bars for expired options.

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
- **Timing sensitivity:** every strategy also runs with its fills at the next session's close.
- **Commissions:** $0.65 a contract. Stock trades, exercise and assignment cost $0 (GP-03).
- **Stock** fills at the close.

### 5.2 Marks

- Positions are marked daily at the mid.
- A contract without a two-sided quote carries its last valid mid, flagged stale. A stale mark
  never fills.

### 5.3 Stale and missing quotes

- **No entry** without a two-sided quote on every leg. The decision is logged as skipped, with
  the reason.
- **A required exit** (take profit, time, roll, reset) without a quote is retried at each close
  until it fills.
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
- **Spin-offs:** T on 2022-04-08 (WarnerBros. Discovery) and PFE on 2020-11-13 (Viatris).
  - Options open across these dates became adjusted contracts.
  - Every option strategy closes such positions at the close before the ex-date and resumes at
    the next decision.
  - Shares receive the spin-off's value in cash, measured by the adjusted-close factor.
  - Stage 0 checks the listings around both dates.
- **End of test:** everything is liquidated at the 2026-11-30 close, at each execution level.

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
- the minimum practical capital of each strategy, and of §6.4's combinations;
- returns and risk against P14 and P11;
- the opportunity cost of selling core holdings: the result less P14's over the same days;
- whether a larger allocation adds diversification (strategies, names, Greek exposures) or only
  more of the same exposure;
- whether a strategy could stand in for part of the core's equity exposure, through its average
  beta-weighted delta per dollar of capital.

Taxes are not modelled.

### 6.3 Units (GP-17)

Contracts and share lots are whole numbers. Cash may stay idle. A run's unit count is fixed by
GP-17's sizing rule at each entry.

### 6.4 Combinations (GP-17)

These are combinations defined before any result, not optimised. Full multi-strategy optimisation
is deferred to a later phase (amendment).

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
- **Execution sensitivity:** §5.1's four levels and the next-close timing.

### 7.2 Benchmarks

- cash (3-month T-bills);
- the underlying bought and held, with dividends (A0);
- SPY with dividends;
- a **similarly exposed passive portfolio**: the strategy's average beta-weighted dollar delta
  held in the underlying, the rest in cash, rebalanced monthly. Where a strategy's result goes
  beyond what it shares with this portfolio, the exposure didn't come from delta alone.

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
| `DATA_PLAN.md` | Cache coverage, gaps and the acquisition plan | Drafted 2026-12-08 |
| `DATA_QUALITY.md` | What the pull returned, and the quote-quality checks | After the pull |
| `FINDINGS.md`, `STRATEGY_COMPARISON.md`, `GREEK_ATTRIBUTION.md` | The results | After the runs |
| `results/` | Generated tables and equity curves; never hand-edited | Coverage and plan so far |

- `just gpc2 coverage` measures what the caches cover, into `results/coverage_*.csv`.
- `just gpc2 plan` gives the acquisition estimate, into `results/acquisition_plan.csv`.
- Neither contacts LSEG.

## Decisions

### GP-09 · The Phase 2 mandate and its capital amendment · PO (2026-12-08)

Both documents were received 2026-12-08. The amendment replaces the mandate's §5 with §6.1's
accounts. Nothing in either authorises liquidating holdings or using margin.

### GP-10 · Rules fixed before results · ENG (2026-12-08)

§3's rules were written before any Phase 2 backtest. They are conventional, untuned choices:

- The deltas are Phase 1's (0.30 for short premium, 0.80 for long stock replacement, 0.70 and
  0.30 for the diagonal, 0.30 and 0.16 for the hedge), plus 0.20 for Group C.
- The exits are common defaults: 50% take profit, a 7-day time exit, and closing a calendar
  before the front expiry.

The PO may overrule any of them before the runs start.

### GP-11 · The original weekly rules at daily resolution · ENG (2026-12-08)

The original wheel and PMCC were hourly. Historical hourly option quotes for 2018–2026 aren't
cached and may not exist, so A1 and A4 decide at a session's close (§3.1). The changes:

- spread gates on the day's quote;
- X-S3 checked a session earlier;
- short stock covered at the next close.

The hourly versions remain as A1h and A4h, reconciled on NVDA's 2026 window (§3.6).

### GP-12 · Revisiting condors, index spreads and calendars · ENG (2026-12-08)

The mandate names these structures. §3.4 records why including them doesn't repeat ORD's and
CORP's failed configurations. §3.3's calendars are 30/90 on ETFs and SOFI, not ORD's SPX 30/60.

### GP-13 · Same-close fills, with a next-close sensitivity · ENG (2026-12-08)

The original rules filled on the bar that decided. A daily close is the equivalent. The daily
bar's final quote can come after the close and be wider (GP-06). That makes the natural level
conservative and the mid noisier: `DATA_QUALITY.md` measures both effects.

### GP-14 · The acquisition plan · ASK

- **Question:** approve the pull in `DATA_PLAN.md` §3, stage by stage, starting with stage 0?
- **Estimate:** about 97,000 to 105,000 RIC requests, about 27 million rows and 70 MB, taking 1.6
  to 5.8 hours (about 2.8 at ORD's measured rate).
- **Recommendation:** run stage 0 first (about 1,250 RICs, a few minutes), then the remaining
  stages in `DATA_PLAN.md` §3.5's order, each shown as a `--plan-only` estimate first.

### GP-15 · The illustrative core and the passive benchmark · ASK

- **Question:** what is the illustrative core, and so P14?
- **Recommendation:** SPY with dividends. It matches Phase 1's beta-1.0 core, and margin stress
  C keeps working. A 60/40 SPY/AGG core is the alternative (IFA's cache holds both, with
  distributions).
- **Units:** the core holds fractional units. It stands in for a diversified portfolio, not one
  ETF lot.

### GP-16 · What idle cash and collateral earn · ASK

- **Question:** what interest do idle cash and collateral earn?
- **Recommendation:** the 3-month T-bill (CORP's cache), on both idle cash and the cash securing
  puts. A cash-secured put's collateral can sit in a money-market fund or T-bills.
- **Sensitivity:** a 0% run.

### GP-17 · Units within an allocation, and the combinations · ASK

- **Question:** how many units does a run hold, and which combinations are defined?
- **Recommendation on units:** two sizings for every run.
  - *Capacity:* the most units whose requirement fits the allocation. This shows what a larger
    allocation adds in exposure.
  - *Budgeted:* the most units whose combined §2 stress loss (Phase 1's grid, plus P1-6) is at
    most 10% of the allocation. This shows what it adds at constant risk.
- **Recommendation on combinations:** one per allocation of M3 to M11: the allocation split
  equally among A2, B1 and C1, each on its group's name with the lowest Phase 1 round-trip
  friction among the names whose unit fits its share. The choice rests on Phase 1's snapshot,
  not on Phase 2's results. Combinations are reported as exploratory.

### GP-18 · The hedge's instrument and size · ASK

- **Question:** which instrument does D1 use, and how many spreads?
- **Recommendation:** SPY, which is more liquid than XSP (Phase 1 found XSP's wings thin).
  - Hold one spread whenever the core is at least $5,000, and none below that, since one spread's
    dollar delta exceeds a $3,000 core's.
  - Report each renewal's hedge ratio.
  - Add a scaled view, without contract rounding, to separate the economics from the rounding.
