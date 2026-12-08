# GPC-01 Phase 1: strategy suitability

This file describes each of the 15 representative structures in `SPEC.md` §6.2 across the 35
underlyings. For each family it covers:

- what the structure is paid for;
- the Greeks it holds;
- what a unit costs and risks;
- where it landed in `SPEC.md` §9's groups, and why.

It ends with the most promising directions for Phase 2, their shortcomings and how to improve
them.

The figures are in `results/positions.csv` (one row per name and structure),
`results/position_scenarios.csv` (the scenario grid for eight names), `results/screen.csv` (fits
and groups) and `results/summary.md`. All of them are one unit, priced at the mid of the 15:00 ET
bar on 2026-12-07 (GP-06, GP-07), in an elevated-vol market (`UNDERLYING_SUITABILITY.md` §1).
Capital figures are illustrative (GP-03).

**Nothing here is a trade recommendation.** The groups sort the opportunity space for Phase 2;
they don't accept or reject anything (mandate §2).

## 1. How to read the groups

| Group | Meaning (SPEC §9) | Rows |
| --- | --- | --- |
| E: potentially executable now | One unit fits the $3,000 sleeve in A or B, every leg has open interest ≥ 100, and the round-trip spread is ≤ 25% of the payoff | 72 |
| I: worth investigating with additional evidence | Fits the sleeve, but a leg's open interest is under 100, the round trip costs more than 25% of the payoff, or the risk is undefined | 250 |
| H: potentially suitable at higher capital | Fits only C's $10,700 of excess equity, i.e. only by borrowing against the core portfolio | 148 |
| U: structurally unsuitable | One unit exceeds every scenario, or a leg had no two-sided quote on the snapshot day | 25 |

The 100-contract and 25% marks sort rows into groups; they are not gates.

- Of the 250 "investigate" rows, 139 fail on both open interest and friction, 71 on friction
  alone, 36 on open interest alone and 4 on undefined risk.
- Of the 25 "unsuitable" rows, 22 exceed even C's capacity (mostly covered calls and PMCCs on
  names above $250). Three lacked a quoted leg: EFA's two condors and INTC's calendar.

"Friction" is the round trip at the natural price (buy at the ask, sell at the bid, both ways),
divided by the position's maximum profit, or by its debit for long premium with no capped
payoff. Entries are priced at the mid (GP-07), so friction measures the cost of liquidity. It is
not deducted from the entry.

## 2. Each family's economics

| ID | Family | Paid for | Greeks at entry | Risk accepted |
| --- | --- | --- | --- | --- |
| S01 | Cash-secured put | Selling insurance against a fall: the variance premium on puts | +Δ, −Γ, +Θ, −vega | The stock's downside below the strike, less the premium. Losses arrive in gaps, when vol is spiking |
| S02 | Covered call | The call's premium, in exchange for the upside above the strike | +Δ (≈ 0.7 of the stock), −Γ, +Θ, −vega | Nearly the whole downside of the stock; capped upside |
| S03 | Wheel | S01, then S02 after an assignment | As S01, then S02 | The stock's downside, realised as an assignment at the strike |
| S04 | Baseline PMCC | The short call's decay, against a deep-ITM LEAP call that stands in for stock at a fraction of the capital | +Δ, −Γ, +Θ, +vega (the LEAP dominates) | The LEAP's debit; falling vol on the long leg; early assignment of the short call before an ex-date |
| S05 | Long ITM call | Equity exposure with the loss floored at the premium; the equity premium, less the option's time value | +Δ (≈ 0.8), +Γ, −Θ (small), +vega | The premium, if the stock is below the strike at expiry |
| S06 | Calendar | Short-dated options decay faster than long-dated ones | ≈0 Δ, −Γ, +Θ, +vega | A large move either way before the short expiry; a fall in back-month vol |
| S07 | Diagonal | As S06, with a directional tilt | +Δ, −Γ, +Θ, +vega | The debit; a sharp fall; a sharp rise caps the gain |
| S08 | Debit spread | Nothing structural: a capped directional position | +Δ, small Γ, −Θ, small +vega | The debit |
| S09 | Credit spread | The put variance premium, with the tail sold back | +Δ, −Γ, +Θ, −vega | Width − credit, if the underlying falls through both strikes |
| S10 | Credit spread, narrow | As S09 at the narrowest listed width | As S09, smaller | As S09, smaller |
| S11 | Iron condor | The variance premium on both sides, both tails capped | ≈0 Δ, −Γ, +Θ, −vega | The wider wing − credit, on a move either way |
| S12 | Iron condor, narrow | As S11, with narrower wings | As S11 | As S11, smaller |
| S13 | Short strangle | The variance premium on both sides, uncapped | ≈0 Δ, −Γ, +Θ, −vega | The put side to the strike; the call side without limit. The requirement grows as the market moves against it |
| S14 | Long straddle | Nothing on average (the variance premium is paid away); convexity | ≈0 Δ, +Γ, −Θ, +vega | The debit, lost to decay if nothing moves |
| S15 | Portfolio hedge | Nothing on average; it pays when the core portfolio falls | −Δ, +vega, −Θ | The debit, lost to decay when nothing happens |

The families split into two groups:

- **Paid to bear risk** (S01–S04, S06, S07, S09–S13). These sell options, so their expected return
  comes from the variance risk premium. They earn small amounts often and lose large amounts
  rarely, and the losses fall in the same months as the core portfolio's.
  - ORD's history (`UNDERLYING_SUITABILITY.md` §5) puts that premium at 0 to +2 vol points on
    average on its names, with IV above later realized vol in 55–72% of months. INTC is the
    exception: −4.8 points, and 50% of months.
  - In the worst 5% of months, realized vol beat IV by 4–37 points.
- **Pay for direction or insurance** (S05, S08, S14, S15). These buy options. Their expected return
  is the underlying's equity premium (S05, S08) or negative (S14, S15). They earn a place by what
  they offset.

## 3. Results by family

Medians across the names each family was built on. "Per $" divides by the capital the position
commits: its requirement in the scenario where it fits.

| ID | Family | E | I | H | U | Capital | Friction | Worst stress ÷ sleeve | Θ per $ (bp/day) | Vega per $ (bp/pt) | $Δ per $ |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| S01 | Cash-secured put | 2 | 2 | 30 | 1 | $11,171 | 17% | 89% | 4.3 | −10.9 | 0.32 |
| S02 | Covered call | 4 | 0 | 20 | 11 | $11,610 | 4% | 113% | 4.1 | −10.4 | 0.72 |
| S03 | Wheel | 2 | 2 | 30 | 1 | $11,171 | 17% | 89% | 4.3 | −10.9 | 0.32 |
| S04 | Baseline PMCC | 2 | 17 | 10 | 6 | $2,451 | 51% | 40% | 11.9 | 74.4 | 2.23 |
| S05 | Long ITM call | 15 | 4 | 14 | 2 | $2,576 | 6% | 44% | −5.9 | 115.2 | 3.39 |
| S06 | Calendar | 10 | 24 | 0 | 1 | $361 | 39% | 9% | 66.5 | 351.6 | 0.74 |
| S07 | Diagonal | 6 | 21 | 8 | 0 | $1,254 | 25% | 35% | 13.9 | 85.8 | 4.90 |
| S08 | Debit spread | 10 | 25 | 0 | 0 | $201 | 26% | 7% | −54.1 | 86.4 | 12.61 |
| S09 | Credit spread | 5 | 30 | 0 | 0 | $349 | 58% | 12% | 32.6 | −96.8 | 4.30 |
| S10 | Credit spread, narrow | 0 | 35 | 0 | 0 | $75 | 202% | 2% | 23.4 | −80.3 | 4.48 |
| S11 | Iron condor | 2 | 32 | 0 | 1 | $270 | 194% | 9% | 71.7 | −177.3 | −0.20 |
| S12 | Iron condor, narrow | 1 | 33 | 0 | 1 | $188 | 222% | 6% | 73.9 | −197.1 | −0.66 |
| S13 | Short strangle | 0 | 4 | 30 | 1 | $1,475 | 34% | 79% | 49.7 | −122.0 | 0.00 |
| S14 | Long straddle | 8 | 21 | 6 | 0 | $728 | 13% | 18% | −154.7 | 382.8 | 0.88 |
| S15 | Portfolio hedge | 5 | 0 | 0 | 0 | $487 | 2% | 16% | −22.2 | 500.2 | −12.74 |

The capital column is the median of the A requirement (B's for S13). The "worst stress"
column is the worst P&L across `SPEC.md` §7's grid, including an unchanged market, divided by the
$3,000 sleeve. `results/summary.md` has the same table with the medians recomputed on each run.

### 3.1 Stock-backed short premium: S01 cash-secured put, S02 covered call, S03 wheel

The cash-secured put and the wheel are executable on F and SOFI only. They are "investigate" on
T and PFE, and every other name needs C's borrowing capacity or more.

- **Size is the barrier.** A unit carries 100 shares, so the requirement is the notional.
  - Only the four names under $30 fit the sleeve (`UNDERLYING_SUITABILITY.md` §2).
  - The covered call needs the shares themselves: $71,500 for SPY, and still $35,500 at C's 50%
    initial margin.
  - In B, a naked put's Reg T requirement is much smaller ($12,300 for SPY, $1,530 for NVDA).
    B's rule that an assignment mustn't force a debit (`SPEC.md` §8) still keeps it out.
- **The Greeks per dollar are the thinnest in the study:** 4 bp of theta and −11 bp of vega a day
  per dollar committed. The whole notional stands behind a 0.30-delta short.
- **The stress loss is large against the sleeve.** The worst stress is 89% of the sleeve for the
  median put and 113% for the median covered call. For F's put it is $280 (9% of the sleeve); for
  SPY's it is $18,600.
- **Ex-dividend dates.** In 22 of the covered calls, an ex-date falls before the short call's
  expiry. There the call can be assigned early and the dividend lost.
- **The wheel on these names is the repo's own NVDA wheel at another size.** One NVDA unit needs
  $12,000 at assignment, four times the sleeve. The archived wheel study (`docs/archive/wheel/`)
  covers that case.

### 3.2 Stock replacement: S04 PMCC, S05 long ITM call

- **The long ITM call (S05) is the most often executable family** (15 names):
  - funds: EFA, TLT, XLE, XLU, XLP;
  - stocks: F, BAC, T, PFE, INTC, VZ, KMI, SOFI, KO, WMT.

  On these names a deep-ITM LEAP call costs $426 (F) to $2,696 (WMT). Its spread is small
  against its debit (median friction 6%). It carries 3.4 dollars of delta per dollar committed,
  with the loss floored at the premium.
- **The PMCC (S04) sells a 30-day call against that LEAP.** Its median friction is 51%, behind
  only the credit spreads and condors: the round trip on both legs, against the short call's small
  maximum profit.
  - Only INTC and SOFI are "executable now"; 17 rows are "investigate", all on friction.
  - It holds positive vega (the LEAP's vega dominates), so in this elevated-vol snapshot it buys
    vol high while selling a little of it back.
  - Its short call shares S02's ex-dividend problem (22 rows), with an extra risk: an early
    assignment leaves the account short stock against a long call.
- **On SPY, QQQ, MSFT, TSLA, SMH and XSP** the PMCC's LEAP costs $11,000–15,000, more than C can
  carry, so these rows are "unsuitable". The long call alone fits C on SPY, MSFT and TSLA, but
  not on QQQ or XSP.

### 3.3 Term structure: S06 calendar, S07 diagonal

- **The calendar is the cheapest positive-theta structure** (median $361), and it is executable on
  10 names: SPY, QQQ, IWM, TLT, GLD, SOFI, AAPL, KO, NVDA and TSLA.
  - Per dollar it holds +67 bp of theta a day, second only to the condors, and +352 bp of vega a
    vol point, the most of any theta-positive family.
  - It holds **long** vega. That is the opposite of every other theta-positive structure here,
    which makes it the natural complement to credit spreads and condors (§4).
  - It is "investigate" on 24 names, on open interest (17) or friction (22). The T90 back month
    is thinly traded away from the index funds and the largest stocks.
- **The diagonal** tilts the calendar long. It is executable on IWM, TLT, XLF, INTC, KO and NVDA.
  On SPY, QQQ, DIA, SMH, AAPL, MSFT, TSLA and XSP one unit needs $3,059 (AAPL) to $6,749 (SMH),
  above the sleeve.
- **Both are model-dependent.** The back month is valued by BSM at its snapshot IV shifted in
  parallel (`SPEC.md` §7). A collapse in term structure, with front-month vol rising and back-month
  vol falling, would hurt both more than the grid shows.
- **Ex-dividends:** 22 calendars and 22 diagonals have an ex-date before the short call's expiry.

### 3.4 Defined-risk short premium: S09/S10 credit spreads, S11/S12 iron condors

This is where the broad funds come in:

- **Fits everywhere.** Every credit spread and every condor fits the sleeve in A (median $349 and
  $270). The width, not the notional, sets the requirement.
- **Executable:**
  - S09 credit spread: SPY, IWM, TLT, NVDA, XSP.
  - S11 iron condor: SPY and IWM.
  - S12 narrow condor: IWM only, where it is identical to S11.
- **Friction sorts them.** A 30-day 0.30/0.16-delta put spread collects 13–31% of its width as
  credit on 34 of the 35 names, so the round-trip spread is measured against a small payoff.
  - For the credit spread, the round trip is 9–14% of the credit on IWM, SPY, GLD, XSP, QQQ and
    NVDA. It is 26–175% on the stocks and 41–490% on the sector funds.
  - The condor's round trip is 15% of its credit on SPY, 18% on XSP, 23% on IWM and 28% on QQQ,
    and 39% or more elsewhere. XLF's gives 13.7 times its $4.90 credit back to the spread.
- **The narrow variants show the floor.** S10's one-strike-wide put spreads have a median
  friction of 202%. On SPY a $1-wide spread collects $12.50 and costs $53 to trade both ways
  (4.7 times its $11.20 maximum profit). At retail commissions and quoted spreads, the narrowest widths don't pay.
- **S12 is narrow on one side at most.** The wings pull fetched strikes next to the grid's z-levels,
  not next to the condor's shorts. In 14 names S12's legs are the same as S11's, and in the other
  20 only one wing is narrower (`DATA_COVERAGE.md` §5). S10 is the cleaner test of narrow widths.
- **B's assignment rule.** Every short put here is American except XSP's, and B's rule counts the
  cash of an early assignment. Under it only F's, SOFI's, T's and PFE's spreads fit B, along with
  XSP's, whose cash settlement delivers no shares. A judges a
  spread by its width, as a margin-enabled account allows (`CAPITAL_AND_MARGIN.md` §4).
- **Greeks per dollar:** +33 bp of theta and −97 bp of vega a day for the credit spread; +72 and
  −177 for the condor. These are 8–17 times the cash-secured put's per dollar, on the same
  variance premium, because the long wing removes the capital tied up in the tail.

### 3.5 Undefined risk: S13 short strangle

The strangle is never "executable now", and it is not allowed in A.

- **Fits B on four names only:** F, SOFI, T and PFE, where a put assignment fits the sleeve. Even
  there it is "investigate", because the call side's risk is unbounded.
- **Fits only C on 30 names.** On SPY its $11,418 requirement exceeds even C.
- **Its stress profile is the reason.** In scenario C, a single strangle draws a margin call on 14
  of 35 names when the market falls 30%, and the sleeve's levered count on 22
  (`CAPITAL_AND_MARGIN.md` §5).
- **It holds the most negative gamma of any family:** −5.7 shares per $1 move, median.

### 3.6 Long premium: S08 debit spread, S14 straddle, S15 hedge

- **The debit spread (S08) is the cheapest unit in the study** (median $201) and is executable on
  10 names. At 12.6 dollars of delta per dollar it is the most leveraged directional exposure
  here, with the loss capped at the debit.
- **The straddle (S14)** is executable on IWM, TLT, XLF, F, BAC, PFE, AAPL and NVDA.
  - It pays for convexity: −155 bp of theta a day per dollar, against +383 bp of vega and
    +8.7 shares of gamma per $1.
  - Its worst case is an unchanged market: SPY's straddle loses $2,429 of its $3,245 debit if SPY
    is where it started 30 days later.
- **The portfolio hedge (S15)**, a T90 bear put spread on a broad fund, is executable on all five
  names it was built for, at 2% friction.
  - SPY's spread costs $843. It carries −$10,740 of beta-dollar delta, against the illustrative
    core's +$11,000.
  - The day after a −30% fall it gains $3,846, against the core's $3,300 loss. At its March 2027
    expiry, after a −10% fall, it gains $2,754.
  - IWM's costs $189 and pays up to $811; XSP's costs $487 and pays up to $2,513.
  - It is insurance: it loses its debit whenever the market doesn't fall by its expiry, and in
    this snapshot it was bought at elevated IV.

## 4. Greek trade-offs and complementarity

The core portfolio is illustrative: $11,000 at beta 1.0, so +$11,000 of beta-dollar delta. Every
sleeve structure adds to or offsets that. Each pair below sums one unit of each leg's Greeks
(`positions.csv`). The pairs show how Greeks combine; they are not proposed trades.

| Pair | Capital | Beta-$Δ | Θ/day | Vega/pt | Γ (shares/$1) | Worst stress |
| --- | --- | --- | --- | --- | --- | --- |
| IWM condor (S11) + IWM calendar (S06) | $1,003 | −$304 | +$6.55 | +$16.6 | −1.7 | −$927 |
| SPY credit spread (S09) + SPY hedge (S15) | $3,839 | +$727 | +$2.72 | +$20.2 | −0.2 | −$3,839 |
| IWM credit spread (S09) + IWM hedge (S15) | $1,270 | +$2,474 | +$1.86 | −$1.9 | −0.6 | −$1,270 |
| IWM condor (S11) + TLT credit spread (S09) | $448 | −$491 | +$2.74 | −$9.8 | −3.6 | −$448 |
| NVDA diagonal (S07) + NVDA credit spread (S09) | $3,335 | +$17,191 | +$8.28 | +$5.4 | −1.0 | −$2,495 |

What the pairs show:

- **Vega can be neutralised without giving up theta.** The calendar's long vega (+$24.5 a point)
  more than offsets the condor's short vega (−$7.8). The pair keeps +$6.55 a day of theta for
  $1,003 of capital. What remains is short gamma: the pair loses on a large move either way.
- **The hedge turns a short-put position's crash exposure into a cost.** SPY's credit spread
  alone adds $11,467 of beta-dollar delta, as much again as the whole core. With S15 beside it
  the pair is nearly delta-flat (+$727) and long vega. But the two together need $3,839, beyond
  the sleeve, and the hedge spends most of the spread's theta.
- **Cross-asset pairs diversify delta, not vega.** The TLT spread's beta-dollar delta is +$65,
  against IWM's −$557, but both legs are short vega. In a general vol spike both lose.
- **Directional structures stack.** NVDA's diagonal plus a credit spread holds $17,191 of
  beta-dollar delta, 1.6 times the core's, through a name with a beta of 2.2.

Beta-dollar delta as a share of the core, median by family (`beta_dollar_delta_pct_core`):

- **About +20%:** the cash-secured put, the wheel and the debit spread (+21%, +21%, +16%).
- **About +50%:** the covered call (+47%) and the long ITM call (+56%).
- **About zero:** the calendar and the condors.
- **About −56%:** the hedge. SPY's and QQQ's hedges offset −98% and −79%.

Every theta-positive structure here except the calendar and the diagonal is short vega, and
every short-vega structure loses most in a selloff, when the core does too. In this universe the
only structures that gain in that state are S14, S15 and, at the start, the calendar's long back
month.

## 5. Groups across names

`results/summary.md` › "Groups by name and structure" has the full matrix: 35 names by 15
structures. Read across it:

- **IWM** has the most "executable now" rows (8), then F, SOFI and TLT (6 each), then SPY and
  NVDA (5).
- **Sector funds** are almost all "investigate". Six of them have no "executable now" row.
- **Names above $300** (SPY, QQQ, XSP, SMH, MSFT, TSLA) have the most "unsuitable" rows. Their
  covered calls and PMCCs exceed even C.
- **"Higher capital" rows** are mostly stock-backed (S01–S03), stock replacement (S04, S05) or the
  strangle (S13). The rest are diagonals and straddles on names above $300. No credit spread,
  condor, calendar or debit spread has one.

## 6. The most promising directions for Phase 2

The research owner chooses Phase 2's candidates. What follows describes, for each direction, what
the screen found, what it can't yet say, and what evidence would settle it.

### 6.1 Defined-risk index premium (S09, S11) with a tail offset (S15)

- **Why it stands out:**
  - The only premium-selling structures that are executable on the best-quoted chains (SPY, IWM,
    XSP) are the credit spread and the condor. They fit the sleeve at $369–2,996 a unit.
  - The broad funds have the longest record of IV above later realized vol (65–67% of months).
  - The same chains carry S15, the one structure that offsets the core's beta in a crash.
- **Shortcomings:**
  - **Granularity.** One SPY credit spread risks $2,996, the whole sleeve. IWM ($1,081) and XSP
    ($1,668) fit two units or one with room; F's and TLT's fit many but are thin.
  - **The losses come with the core's.** The credit spread is short vega and long delta. Its worst
    month is the core's worst month.
  - **The premium is small after a crash.** ORD's average IV − RV on SPY is +0.4 points, and the
    5th percentile is −11.
  - **American early assignment** on SPY and IWM creates a temporary debit, which B's rule counts.
  - **The condor's friction** is 15% of its credit on SPY, 18% on XSP, 23% on IWM and 39% or more
    outside the broad funds.
- **Improvements:**
  - Test on XSP. It is European and cash-settled, so it has no early assignment and no assignment
    cash, and it is taxed under Section 1256. CORP's cache holds its weekly chains from 2018 to
    2026, so Phase 2 needs no new download.
  - Compare it with SPY on ORD's daily quotes, also cached. Size the width to the sleeve rather
    than to a fixed delta.
  - Measure S15 beside it as one book, not as separate trades.

### 6.2 Term-structure positions (S06 calendar, S07 diagonal) as the vega offset

- **Why:**
  - The calendar is the cheapest theta-positive unit and the only one that is long vega.
  - It is executable on ten names, including SPY, IWM, TLT and NVDA.
  - It is the only clean offset in this universe to the short vega of §6.1 (§4).
- **Shortcomings:**
  - Its value rests on the back month's IV, which the grid shifts in parallel.
  - ORD's history has ~30-day and ~60-day quotes only, so a T30/T90 calendar has no cached
    history. A 30/60 version could be studied from ORD.
  - Its friction (median 39%) is high outside the index funds and the largest stocks.
  - 22 calendars carry an ex-dividend before the short leg's expiry.
- **Improvements:**
  - Study the 30/60-day calendar on ORD's names first.
  - Record each day's term structure (30-, 60- and 90-day ATM IV) going forward, at no LSEG cost
    beyond the existing nightly `vol` pattern, if the PO wants that.
  - Pair it with §6.1's condor and judge the pair's vega, not each leg's.

### 6.3 Low-priced single-name premium (S01–S03 on F, SOFI; T and PFE with more evidence)

- **Why:**
  - These are the only names on which stock-backed short premium fits $3,000 with assignment
    covered.
  - F's and SOFI's chains have open interest in the hundreds at the short put.
  - Their dividends (F 5.0%) and IVs (SOFI 64%) give large premiums per dollar of notional.
- **Shortcomings:**
  - **Concentration.** One assignment puts 38–40% of the sleeve in one company. F's worst day was
    −18.4% and SOFI's −15.4%.
  - **Two names at most.** F's and SOFI's assignments together already use $2,350 of the $3,000.
  - **A high-beta tail.** SOFI's beta is 2.28. Sixteen SOFI puts fit B's margin, but in C a −30%
    market wipes out the whole account.
  - **Thin history.** SOFI has no cached option history. F's ORD record shows IV above later RV
    in only 58% of months, with a 5th percentile of −16 points.
- **Improvements:**
  - Test the wheel on F, T and PFE on ORD's 2018–2026 daily quotes.
  - Measure its correlation with the core's drawdowns, which is what a single-name put adds to
    an equity portfolio.

### 6.4 Stock replacement (S05) on low-priced names and small funds

- **Why:**
  - It is the most often executable family (15 names), with low friction (median 6%).
  - It has a floored loss and 3.4 dollars of delta per dollar.
- **Shortcomings:**
  - It is leverage on beta the core already holds. Its median beta-dollar delta is 56% of the
    core's, so it is not a diversifier.
  - Its long vega was bought in an elevated-vol snapshot.
  - The PMCC version (S04) adds a short call whose friction (median 51%) eats most of its decay.
  - The archived PMCC study (`docs/archive/pmcc/`) already covers that structure on NVDA, QQQ and
    TSLA.
- **Improvements:** If Phase 2 takes it up, the question is the long call against the same
  dollars of stock in the core. That question is about financing and taxes rather than about
  Greeks.

### 6.5 What the screen points away from

- **Covered calls, cash-secured puts and the wheel on anything above about $30.** These need C's
  borrowing capacity or more. Borrowing against the core to carry them exposes the core to margin
  calls in the selloffs where they lose (`CAPITAL_AND_MARGIN.md` §5).
- **Naked strangles.** They fit only through C, they have the highest margin-call counts in its
  stress, and their call side is unbounded.
- **The narrowest widths (S10, S12).** At retail costs their round trip exceeds their payoff.
- **Sector funds, as a class.** That is on this one day's evidence, which `DATA_COVERAGE.md` §3
  explains is the weakest kind. Several sessions of quotes would show whether their 20–65%
  spreads are typical.

## 7. What Phase 1 can't say

- **Paths.** There is no simulation of rolling, assignment or management. A structure's group
  says nothing about its return over time.
- **One day.** The snapshot followed a volatile autumn. Its premiums, spreads and margin figures
  would differ on a calm day.
- **Fills.** Fills are assumed at the mid (GP-07). Every "executable now" row also clears the 25%
  friction mark at the natural price, but thin legs (XSP's wings, the sector funds) would fill
  worse than the mid.
- **The account.** Holdings, marginability, approval level and house rules are unknown. Every
  capital figure is illustrative.

`DATA_COVERAGE.md` lists every limitation in full.
