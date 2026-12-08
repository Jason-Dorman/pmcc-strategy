# GPC-01 Phase 1: capital and margin

This file covers what each structure needs in capital under the three account configurations,
what it puts at risk, and what borrowing against the core portfolio would add. The rules are in
`SPEC.md` §8. The per-position figures are in `results/positions.csv`, and the fits, groups and
scenario C stress are in `results/screen.csv`.

**Everything here is illustrative.** The real holdings, their marginability, the options approval
level and Schwab's house requirements are not yet known (mandate §3; GP-03). Nothing here
recommends moving money or using margin.

## 1. The rules applied

| | A: $3,000 standalone | B: $14,000 Reg T, $3,000 sleeve, no debit | C: B plus borrowing against the core |
| --- | --- | --- | --- |
| Account | Margin-enabled, never borrows (PO, GP-03) | Reg T margin | Reg T margin |
| Long options ≤ 9 months | 100% of cost | 100% | 100% |
| Long options > 9 months | 100% | 100% | 75% of cost (25% borrowed) |
| Stock (covered call) | 100% | 100% | 50% initial; 30% maintenance |
| Short put | Cash-secured: strike × 100 − premium | Naked: premium + 20% of S − OTM amount, minimum premium + 10% of K; the premium received is applied | As B |
| Short call (strangle) | Not permitted | Naked, as for puts (10% of S minimum) | As B |
| Defined-risk spreads | Debit, or width × 100 − credit | Same | Same |
| Calendar, diagonal, PMCC | Debit (+ strike gap if the long strike is above the short) | Same | Same |
| Fits when | Requirement ≤ $3,000 | Requirement ≤ $3,000 **and** a put assignment's cash (strike × 100; none for XSP, which is cash-settled) ≤ $3,000 | Requirement ≤ $10,700, the excess equity over the core's 30% maintenance |
| Interest | None | None | 11.5% a year on any debit (illustrative) |

XSP's naked requirement uses 15% of the underlying (broad index), not 20%. Fills are at the mid
plus $0.65 a contract (GP-07). The premium received counts toward every requirement.

## 2. One unit's requirement

The medians are taken across the names each family was built on. "Fits" counts the names whose
one unit fits the scenario: A and B against the $3,000 sleeve, and C against the $10,700 of excess
equity. The worst stress is the worst P&L across `SPEC.md` §7's grid, including an unchanged
market.

| ID | Family | A | B | C | Fits A / B / C | Worst stress | ÷ sleeve | ÷ $14,000 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| S01 | Cash-secured put | $11,171 | $1,778 | $1,778 | 4 / 4 / 34 | $2,681 | 89% | 19.2% |
| S02 | Covered call | $11,610 | $11,610 | $5,743 | 4 / 4 / 24 | $3,396 | 113% | 24.3% |
| S03 | Wheel | $11,171 | $1,778 | $1,778 | 4 / 4 / 34 | $2,681 | 89% | 19.2% |
| S04 | Baseline PMCC | $2,451 | $2,451 | $2,451 | 19 / 19 / 29 | $1,202 | 40% | 8.6% |
| S05 | Long ITM call | $2,576 | $2,576 | $1,932 | 19 / 19 / 33 | $1,321 | 44% | 9.4% |
| S06 | Calendar | $361 | $361 | $361 | 34 / 34 / 34 | $277 | 9% | 2.0% |
| S07 | Diagonal | $1,254 | $1,254 | $1,254 | 27 / 27 / 35 | $1,060 | 35% | 7.6% |
| S08 | Debit spread | $201 | $201 | $201 | 35 / 35 / 35 | $201 | 7% | 1.4% |
| S09 | Credit spread | $349 | $349 | $349 | 35 / 5 / 35 | $349 | 12% | 2.5% |
| S10 | Credit spread, narrow | $75 | $75 | $75 | 35 / 5 / 35 | $75 | 2% | 0.5% |
| S11 | Iron condor | $270 | $270 | $270 | 34 / 5 / 34 | $270 | 9% | 1.9% |
| S12 | Iron condor, narrow | $188 | $188 | $188 | 34 / 5 / 34 | $188 | 6% | 1.4% |
| S13 | Short strangle | not permitted | $1,475 | $1,475 | 0 / 4 / 34 | $2,374 | 79% | 17.0% |
| S14 | Long straddle | $728 | $728 | $728 | 29 / 29 / 35 | $538 | 18% | 3.8% |
| S15 | Portfolio hedge | $487 | $487 | $487 | 5 / 1 / 5 | $487 | 16% | 3.5% |

What the table shows:

- **Defined risk makes requirement equal maximum loss.** For every spread, calendar and debit
  structure, A, B and C are the same number, and it is also the worst stress loss.
  - Margin adds no capacity to them. Their size is set by their width or their debit.
- **Naked short puts are where margin changes the picture.**
  - In A, a cash-secured put needs the whole strike: a median of $11,171.
  - In B, Reg T needs a median of $1,778: about a sixth.
  - The difference is the capacity that B's assignment rule then takes away (§4).
  - The worst stress of the median put is $2,681. That is 1.5 times its Reg T requirement, and
    89% of the sleeve.
- **Stock costs the same in A and B.** A covered call needs the shares paid for in both. Only C's
  50% initial margin halves it, by borrowing.
- **C's capacity reaches nearly everything.** C is not a sleeve: its $10,700 is the whole
  account's excess equity over the core's maintenance. A position that fits only C is carried by
  the core portfolio (§5).

## 3. Minimum practical account size

`positions.csv` gives each unit four account sizes. The table below gives their medians across
names, and the smallest across names for the 25% budget:

- **The bare minimum** (`min_account_cash`, `min_account_margin`): the larger of the one-unit
  requirement and, for a margin account, FINRA's $2,000.
- **The risk-budget sizes** (`min_account_stress_5pct`, `_10pct`, `_25pct`): the account at which
  one unit's worst stress loss is 5%, 10% or 25% of equity.

| ID | Family | Bare minimum (margin) | 5% budget | 10% budget | 25% budget | Smallest 25% budget |
| --- | --- | --- | --- | --- | --- | --- |
| S01 | Cash-secured put | $2,000 | $53,625 | $26,813 | $10,725 | $1,077 |
| S02 | Covered call | $11,610 | $67,929 | $33,964 | $13,586 | $1,391 |
| S04 | Baseline PMCC | $2,451 | $24,043 | $12,021 | $4,809 | $617 |
| S05 | Long ITM call | $2,576 | $26,427 | $13,214 | $5,285 | $755 |
| S06 | Calendar | $2,000 | $5,540 | $2,770 | $1,108 | $143 |
| S07 | Diagonal | $2,000 | $21,210 | $10,605 | $4,242 | $452 |
| S08 | Debit spread | $2,000 | $4,016 | $2,008 | $803 | $145 |
| S09 | Credit spread | $2,000 | $6,976 | $3,488 | $1,395 | $159 |
| S11 | Iron condor | $2,000 | $5,402 | $2,701 | $1,080 | $102 |
| S13 | Short strangle | $2,000 | $47,473 | $23,736 | $9,495 | $756 |
| S14 | Long straddle | $2,000 | $10,756 | $5,378 | $2,151 | $296 |
| S15 | Portfolio hedge | $2,000 | $9,746 | $4,873 | $1,949 | $755 |

The wheel (S03) matches S01. The narrow variants (S10, S12) sit below S09 and S11.

Examples from `positions.csv`:

| Position | Worst stress | 5% | 10% | 25% |
| --- | --- | --- | --- | --- |
| F cash-secured put, $11.50 | $280 | $5,604 | $2,802 | $1,121 |
| IWM iron condor, $5 wings | $369 | $7,372 | $3,686 | $1,474 |
| IWM calendar, $270 | $558 | $11,162 | $5,581 | $2,232 |
| SPY put hedge, $685/$625 | $843 | $16,866 | $8,433 | $3,373 |
| SPY credit spread, $700/$665 | $2,996 | $59,916 | $29,958 | $11,983 |
| NVDA cash-secured put, $120 | $2,494 | $49,880 | $24,940 | $9,976 |
| SPY cash-secured put, $700 | $18,597 | $371,937 | $185,969 | $74,387 |

The same budgets, read against the accounts in this study:

| Budget | Against $14,000 | Rows that fit the sleeve and stay within it | Of them "executable now" |
| --- | --- | --- | --- |
| 5% of $3,000 | $150 | 94 | 8 |
| 10% of $3,000 | $300 | 155 | 23 |
| 5% of $14,000 | $700 | 244 | 41 |
| 25% of $3,000 | $750 | 252 | 44 |
| 10% of $14,000 | $1,400 | 300 | 63 |
| 25% of $14,000 | $3,500 | 322 | 72 |

What the budgets show:

- **The sleeve's own scale.** At 10% of the sleeve ($300), 155 of the 322 rows that fit the sleeve
  stay within it, and 23 of the 72 "executable now" rows.
  - The median "executable now" row has a worst stress of $605. The largest is SPY's credit spread
    at $2,996.
- **The whole account's scale.** At 10% of the $14,000 account ($1,400), 63 of the 72 do.
- These are comparisons, not cutoffs (`SPEC.md` §8). The research owner sets the budget.

## 4. Assignment and temporary buying power

An American short put can be assigned at any time, and it is likely to be when it is deep in the
money. Assignment delivers 100 shares for each contract, paid for at the strike.

- **In A** (margin-enabled, never borrows), a cash-secured put already holds that cash.
  - A defined-risk spread is judged by its width. An early assignment of its short leg would buy
    the shares on a temporary debit until the long put is exercised or the shares are sold.
- **In B** the rule is stricter (`SPEC.md` §8): an assignment mustn't force a debit beyond the
  sleeve. A row fails it when strike × 100 exceeds $3,000. That happens on:
  - 30 of the cash-secured puts and wheels;
  - 30 of the credit spreads (S09, S10) and 29 of the condors (S11, S12);
  - 30 strangles and 4 of the 5 hedges.

  These are every name above $30 except XSP, which is cash-settled (`SPEC.md` §8). This is why
  the credit spreads and condors fit A on 34–35 names but B on 5.
- **The asymmetry is in the rules, not in the risk.** The same early assignment would need the
  same temporary buying power in A. A margin-enabled account would carry it as a short debit.
  - Whether Schwab permits that for this account, and at what interest, waits for the PO's
    account details (GP-03).
  - Until then, the A and B columns show the range.
- **Calls and dividends.** 174 rows hold a short call with an estimated ex-dividend date before
  the short leg's expiry (`early_assignment_watch`). That is 21–22 each of the covered calls,
  PMCCs, calendars, diagonals, debit spreads, condors and strangles.
  - When the call's remaining time value is below the dividend, its holder can exercise the day
    before the ex-date to capture it.
  - The account then delivers 100 shares it holds (S02), or goes short 100 shares against a long
    call (S04, S06–S08, S11–S13). The short shares owe the dividend and need margin of their own.
- **The wheel's second phase.** S03's capital is the larger of its two phases' (`SPEC.md` §6.2).
  After an assignment the sleeve holds 100 shares at the strike: for F, $1,150 (38% of the
  sleeve) in one company.
- **XSP** is European and cash-settled. Nothing is assigned early and no shares are delivered. At
  expiry the account pays the intrinsic value in cash, which for a spread is bounded by its width.

## 5. Scenario C: borrowing against the core portfolio

C's capacity is the account's excess equity: $14,000 − 30% × $11,000 = $10,700 (`SPEC.md` §8).

**Borrowing happens in only two families:**

- **Covered calls (S02):** C finances half the shares at 50% initial margin. The median loan is
  $5,867, which costs about $675 a year at 11.5%.
- **Long calls with more than nine months to run (S05):** C finances 25% of the debit. The median
  loan is $644, about $74 a year.

Every other structure uses C's capacity as collateral, not as a loan. Its requirement is
covered by the core portfolio's excess equity, and no debit or interest arises until something
goes wrong.

**The collateral stress.** `screen.csv` stresses each structure alongside the core:

- The core falls 10%, 20% and 30%.
- The structure's underlying falls by its beta times that move, with `SPEC.md` §7's vol shift.
- Two sizes are tested: one unit, and the "levered" count the $3,000 sleeve carries at Reg T
  requirements.

The table repeats `results/summary.md`'s:

| ID | Family | Median levered units | Margin call at −30%, 1 unit | Margin call at −30%, levered | Sleeve exhausted at −20%, levered | Median equity left at −30%, levered |
| --- | --- | --- | --- | --- | --- | --- |
| S01 | Cash-secured put | 1 | 15/35 | 20/35 | 14/35 | $7,387 |
| S02 | Covered call | 1 | 13/35 | 13/35 | 12/35 | $8,480 |
| S04 | Baseline PMCC | 1 | 3/35 | 3/35 | 5/35 | $9,647 |
| S05 | Long ITM call | 1 | 6/35 | 6/35 | 7/35 | $9,265 |
| S06 | Calendar | 8 | 0/34 | 0/34 | 0/34 | $9,665 |
| S07 | Diagonal | 2 | 0/35 | 0/35 | 5/35 | $8,899 |
| S08 | Debit spread | 14 | 0/35 | 0/35 | 1/35 | $8,140 |
| S09 | Credit spread | 8 | 0/35 | 0/35 | 0/35 | $8,539 |
| S10 | Credit spread, narrow | 38 | 0/35 | 2/35 | 2/35 | $8,056 |
| S11 | Iron condor | 10.5 | 0/34 | 1/34 | 0/34 | $8,859 |
| S12 | Iron condor, narrow | 15.5 | 0/34 | 2/34 | 0/34 | $8,265 |
| S13 | Short strangle | 2 | 14/35 | 22/35 | 14/35 | $6,891 |
| S14 | Long straddle | 4 | 0/35 | 0/35 | 0/35 | $18,863 |
| S15 | Portfolio hedge | 6 | 0/5 | 0/5 | 0/5 | $20,494 |

The wheel (S03) matches S01.

Some cases from `screen.csv`:

- **IWM cash-secured put, one unit.** In a −30% market, IWM falls 32%. Equity falls to $3,183
  against a maintenance requirement of about $13,900: a **margin call of $10,697**.
  - The naked put's requirement rises with its value, and the core's maintenance falls only
    slightly.
  - The call would have to be met by depositing cash or by selling core holdings after a 30%
    fall.
- **NVDA cash-secured put, one unit.** −30% gives a margin call of $7,164. It is $988 already at
  −20%.
- **SOFI cash-secured puts, 16 units.** Sixteen units fit B's Reg T margin within the sleeve
  ($185 each). At −20% the account draws a margin call of $8,420. At −30%, with SOFI's beta of
  2.28, equity is **negative** (−$1,206).
- **F cash-secured puts, 16 units.** A margin call of $2,806 at −30%.
- **SPY credit spread, one unit.** No margin call at any shock. Equity at −30% is $7,818: the core's
  loss plus the spread's full $2,996.
- **SPY hedge, three units.** Equity *rises* to $22,238 at −30%. The three put spreads gain more
  than the core loses.

**The pattern.** At one unit, margin calls come from three sources:

- **Naked shorts:** the cash-secured put, the wheel and the strangle. Their requirement grows as
  the market falls.
- **Stock:** the covered call.
- **The largest long calls:** the PMCC and long call on SPY, QQQ, SMH, MSFT, TSLA and XSP, whose
  LEAPs cost $9,000–15,000. Their loss in a −30% market, added to the core's, leaves less equity
  than the core's maintenance.

Defined-risk structures can lose their whole requirement, but no more, and their requirement
doesn't grow as the market falls. None calls margin at one unit. At the levered count, a few
narrow spreads on cheap names (76–151 units: XLF, XLV, XLE, T) do: their combined loss passes the
sleeve.

The counts cover all 35 names, including rows whose one unit exceeds C (`screen.csv` stresses
them anyway).

**The impact on the core portfolio:**

- In C, the core is the collateral. A margin call is met by selling core holdings at the bottom
  of the move, or by adding cash.
- The core's own maintenance is 30% of its value. The structures in the margin-call rows add a
  requirement that grows as the market falls, while the core's value falls with it.
- Scenario C's borrowing is the mandate's question, not a proposal. Nothing here recommends using
  margin or moving money (mandate §3).

## 6. What would change these figures

- **The real account.** The holdings and their marginability set the core's maintenance and
  therefore C's capacity. So does any concentration: Schwab raises maintenance on concentrated or
  volatile positions. The illustrative core is $11,000 of beta-1.0 securities at 30%.
- **The options approval level.** It decides which rows are permitted at all. A level without
  spreads would leave A with only long options, cash-secured puts and covered calls (GP-03).
- **House requirements.** These are Reg T and CBOE minimums. A broker's requirements are often
  higher, especially for naked options on volatile names.
- **The vol regime.** A naked put's requirement includes its premium. Elevated IV on the snapshot
  day raises requirements and stress losses alike, and a calm day would show smaller ones.
- **Margin interest.** 11.5% is illustrative. The broker's rate for the account's debit tier
  would replace it.
