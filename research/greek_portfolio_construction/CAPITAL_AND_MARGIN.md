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
| Fits when | Requirement ≤ $3,000 **and** a put assignment's cash (strike × 100; none for XSP, which is cash-settled) ≤ $3,000 | As A | Opening: requirement ≤ $8,500, the initial buying power over the core's 50% Reg T requirement. Holding: maintenance on `D` ≤ $10,700, the excess equity over the core's 30% maintenance |
| Interest | None | None | 11.5% a year on any debit (illustrative) |

XSP's naked requirement uses 15% of the underlying (broad index), not 20%. Fills are at the mid
plus $0.65 a contract (GP-07). The premium received counts toward every requirement.

The assignment rule binds A as it binds B, and C opens against initial buying power, not the
maintenance excess (GP-21, Phase 2's P1-2 and P1-3). Phase 1's first run applied the assignment
rule in B only and opened C against $10,700.

## 2. One unit's requirement

The medians are taken across the names each family was built on. "Fits" counts the names whose
one unit fits the scenario: A and B against the $3,000 sleeve with the assignment rule, and C
against $8,500 to open and $10,700 to hold. The worst stress is the worst P&L across `SPEC.md`
§7's grid, including an unchanged market and, for positions with two expiries, the front and back
shocks.

| ID | Family | A | B | C | Fits A / B / C | Worst stress | ÷ sleeve | ÷ $14,000 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| S01 | Cash-secured put | $11,171 | $1,778 | $1,778 | 4 / 4 / 31 | $2,681 | 89% | 19.1% |
| S02 | Covered call | $11,610 | $11,610 | $5,743 | 4 / 4 / 23 | $3,396 | 113% | 24.3% |
| S03 | 30-day wheel | $11,171 | $1,778 | $1,778 | 4 / 4 / 31 | $2,681 | 89% | 19.1% |
| S03w | Weekly wheel | $11,428 | $2,034 | $2,034 | 4 / 4 / 31 | $3,050 | 102% | 21.8% |
| S04 | 30-day PMCC | $2,451 | $2,451 | $2,451 | 19 / 19 / 28 | $1,202 | 40% | 8.6% |
| S04w | Weekly PMCC | $2,111 | $2,111 | $2,111 | 22 / 22 / 30 | $1,381 | 46% | 9.9% |
| S05 | Long ITM call | $2,576 | $2,576 | $1,932 | 19 / 19 / 29 | $1,321 | 44% | 9.4% |
| S06 | Calendar | $361 | $361 | $361 | 34 / 34 / 34 | $278 | 9% | 2.0% |
| S07 | Diagonal | $1,254 | $1,254 | $1,254 | 27 / 27 / 35 | $1,060 | 35% | 7.6% |
| S08 | Debit spread | $201 | $201 | $201 | 35 / 35 / 35 | $201 | 7% | 1.4% |
| S09 | Credit spread | $349 | $349 | $349 | 5 / 5 / 35 | $349 | 12% | 2.5% |
| S10 | Credit spread, narrow | $75 | $75 | $75 | 5 / 5 / 35 | $75 | 2% | 0.5% |
| S11 | Iron condor | $270 | $270 | $270 | 5 / 5 / 34 | $270 | 9% | 1.9% |
| S12 | Iron condor, narrow | $100 | $100 | $100 | 5 / 5 / 34 | $100 | 3% | 0.7% |
| S13 | Short strangle | not permitted | $1,474 | $1,474 | 0 / 4 / 33 | $2,374 | 79% | 17.0% |
| S14 | Long straddle | $728 | $728 | $728 | 29 / 29 / 35 | $536 | 18% | 3.8% |
| S15 | Portfolio hedge | $487 | $487 | $487 | 1 / 1 / 5 | $487 | 16% | 3.5% |

What the table shows:

- **Defined risk makes requirement equal maximum loss.** For every spread, calendar and debit
  structure, A, B and C are the same number, and it is also the worst stress loss.
  - Margin adds no capacity to them. Their size is set by their width or their debit.
- **Naked short puts are where margin changes the picture.**
  - In A, a cash-secured put needs the whole strike: a median of $11,171.
  - In B, Reg T needs a median of $1,778: about a sixth.
  - The difference is the capacity that the assignment rule then takes away, in A and B alike
    (§4).
  - The worst stress of the median put is $2,681. That is 1.5 times its Reg T requirement, and
    89% of the sleeve.
- **Stock costs the same in A and B.** A covered call needs the shares paid for in both. Only C's
  50% initial margin halves it, by borrowing.
- **C's capacity reaches most rows.** C is not a sleeve: its $8,500 to open is the whole account's
  initial buying power over the core's Reg T requirement, and its $10,700 to hold is the excess
  over the core's maintenance. A position that fits only C is carried by the core portfolio (§5).
- **The weekly variants (S03w, S04w) need about what the 30-day ones do.** The weekly put's median
  Reg T requirement is $2,034, against $1,778 for the 30-day put. The weekly PMCC's T180 long
  makes its median debit $2,111, against $2,451 for the 30-day PMCC's LEAP.

### 2.1 Maximum loss, stress loss and collateral, side by side

`positions.csv` reports each row's maximum theoretical loss (`max_loss_theoretical`), its worst
stress loss (`stress_loss`) and its requirement (`requirement_b`), with three checks (`SPEC.md` §7;
GP-21, P1-1). Of 565 rows, 12 fail one; `results/summary.md` lists them:

- **Quotes, 3 rows.** XLI and XLY's narrow credit spreads (S10) take a mid credit larger than
  their width, so their "requirement" is negative. WMT's narrow condor (S12) takes $93 on $1
  widths. At the natural price each is a debit: the mids don't hold together, and a mid fill
  there isn't credible.
- **Model, 6 rows.** EEM S08, XLF and XLV S10, XLE S12, and T S11 and S12 lose $1 to $8 more than
  their maximum loss in a day-after shock. Each leg keeps its own IV, so the model can value a
  spread beyond its width before expiry.
- **Calendars, 3 rows.** TLT, PFE and VZ S06 lose $6 to $14 more than their debit at the front
  expiry after a +20% move. These names yield 4% to 6%, and the European model values the
  deep-ITM back call below intrinsic, where an American call can't fall.

Every other defined-risk row's requirement equals its maximum loss, and every cash-secured put's
requirement is the strike less the premium, plus commission. For a position with American shorts
or two expiries, the maximum loss is the payoff at the first short expiry: it leaves out
assignment, financing, legging and forced liquidation, and the row's `max_loss_excludes` says so.

## 3. Minimum practical account size

`positions.csv` gives each unit four account sizes. The table below gives their medians across
names, and the smallest across names for the 25% budget:

- **The bare minimum** (`min_account_cash`, `min_account_margin`): the larger of the one-unit
  requirement and, for a margin account, FINRA's $2,000.
- **The risk-budget sizes** (`min_account_stress_5pct`, `_10pct`, `_25pct`): the account at which
  one unit's worst stress loss is 5%, 10% or 25% of equity.

| ID | Family | Bare minimum (margin) | 5% budget | 10% budget | 25% budget | Smallest 25% budget |
| --- | --- | --- | --- | --- | --- | --- |
| S01 | Cash-secured put | $2,000 | $53,611 | $26,806 | $10,722 | $1,076 |
| S02 | Covered call | $11,610 | $67,929 | $33,964 | $13,586 | $1,391 |
| S03w | Weekly wheel | $2,034 | $61,001 | $30,500 | $12,200 | $1,194 |
| S04 | 30-day PMCC | $2,451 | $24,043 | $12,021 | $4,809 | $618 |
| S04w | Weekly PMCC | $2,111 | $27,625 | $13,813 | $5,525 | $574 |
| S05 | Long ITM call | $2,576 | $26,427 | $13,214 | $5,285 | $756 |
| S06 | Calendar | $2,000 | $5,562 | $2,781 | $1,112 | $144 |
| S07 | Diagonal | $2,000 | $21,200 | $10,600 | $4,240 | $453 |
| S08 | Debit spread | $2,000 | $4,016 | $2,008 | $803 | $145 |
| S09 | Credit spread | $2,000 | $6,976 | $3,488 | $1,395 | $159 |
| S11 | Iron condor | $2,000 | $5,402 | $2,701 | $1,080 | $102 |
| S13 | Short strangle | $2,000 | $47,473 | $23,736 | $9,495 | $755 |
| S14 | Long straddle | $2,000 | $10,730 | $5,365 | $2,146 | $295 |
| S15 | Portfolio hedge | $2,000 | $9,746 | $4,873 | $1,949 | $755 |

The 30-day wheel (S03) matches S01. The narrow variants (S10, S12) sit below S09 and S11.

Examples from `positions.csv`:

| Position | Worst stress | 5% | 10% | 25% |
| --- | --- | --- | --- | --- |
| F cash-secured put, $11.50 | $280 | $5,598 | $2,799 | $1,120 |
| IWM iron condor, $5 wings | $369 | $7,372 | $3,686 | $1,474 |
| IWM calendar, $270 | $558 | $11,162 | $5,581 | $2,232 |
| SPY put hedge, $685/$625 | $843 | $16,866 | $8,433 | $3,373 |
| SPY credit spread, $700/$665 | $2,996 | $59,916 | $29,958 | $11,983 |
| NVDA cash-secured put, $120 | $2,496 | $49,912 | $24,956 | $9,982 |
| SPY cash-secured put, $700 | $18,598 | $371,951 | $185,976 | $74,390 |

The same budgets, read against the accounts in this study:

| Budget | Against $14,000 | Rows that fit the sleeve and stay within it | Of them "executable now" |
| --- | --- | --- | --- |
| 5% of $3,000 | $150 | 50 | 7 |
| 10% of $3,000 | $300 | 91 | 22 |
| 5% of $14,000 | $700 | 155 | 39 |
| 25% of $3,000 | $750 | 162 | 42 |
| 10% of $14,000 | $1,400 | 208 | 57 |
| 25% of $14,000 | $3,500 | 226 | 65 |

What the budgets show:

- **The sleeve's own scale.** At 10% of the sleeve ($300), 91 of the 226 rows that fit the sleeve
  stay within it, and 22 of the 65 "executable now" rows.
  - The median "executable now" row has a worst stress of $558. The largest is IWM's diagonal
    at $1,971.
  - 226 rows fit the sleeve, not Phase 1's first 322, because the assignment rule now binds A
    (§4).
- **The whole account's scale.** At 10% of the $14,000 account ($1,400), 57 of the 65 do.
- These are comparisons, not cutoffs (`SPEC.md` §8). The research owner sets the budget.

## 4. Assignment and temporary buying power

An American short put can be assigned at any time, and it is likely to be when it is deep in the
money. Assignment delivers 100 shares for each contract, paid for at the strike.

- **In A and B alike** (`SPEC.md` §8; GP-21): an assignment mustn't force a debit beyond the
  sleeve. A row fails when strike × 100 exceeds $3,000. That happens on:
  - 30 of the cash-secured puts, 30-day wheels and weekly wheels each;
  - 30 of the credit spreads (S09, S10) and 29 of the condors (S11, S12);
  - 30 strangles and 4 of the 5 hedges.

  These are every name above $30 except XSP, which is cash-settled (`SPEC.md` §8). This is why
  the credit spreads and condors fit A and B on 5 names. Phase 1's first run applied the rule in B
  only, so they fit A on 34–35 names; 122 rows moved to "higher capital" when it was applied in A.
- **Temporary debit.** A row whose requirement fits the sleeve but whose assignment cash doesn't
  is flagged `fits_a_temp_debit` or `fits_b_temp_debit` in `screen.csv`. That is 30 credit
  spreads of each width, 29 condors of each width and 4 hedges, in A and B; and in B only, 19
  cash-secured puts and 30-day wheels each, 17 weekly wheels and 20 strangles, whose Reg T
  requirement fits but whose strike doesn't.
  - For a spread, an early assignment buys shares on a debit until the long put is exercised or
    the shares are sold. The loss is still bounded by the width.
  - In the hedge (S15) the long put has the higher strike, so exercising it against an assignment
    would release cash, not need it. The rule still counts the short strike's cash.
  - Whether Schwab carries such a debit for this account, and at what interest, waits for the PO's
    account details (GP-03). The flags show the rows it would decide.
- **Calls and dividends.** 175 rows hold a short call with an estimated ex-dividend date before
  the short leg's expiry (`early_assignment_watch`). That is 21–22 each of the covered calls,
  30-day PMCCs, calendars, diagonals, debit spreads, condors and strangles, and one weekly PMCC.
  - When the call's remaining time value is below the dividend, its holder can exercise the day
    before the ex-date to capture it.
  - The account then delivers 100 shares it holds (S02), or goes short 100 shares against a long
    call (S04, S04w, S06–S08, S11–S13). The short shares owe the dividend and need margin of their
  own.
- **The wheel's second phase.** S03's capital is the larger of its two phases' (`SPEC.md` §6.2),
  and S03w's call phase is in its note.
  After an assignment the sleeve holds 100 shares at the strike: for F, $1,150 (38% of the
  sleeve) in one company.
- **XSP** is European and cash-settled. Nothing is assigned early and no shares are delivered. At
  expiry the account pays the intrinsic value in cash, which for a spread is bounded by its width.

## 5. Scenario C: borrowing against the core portfolio

C opens positions against initial buying power: $14,000 − 50% × $11,000 = $8,500. It holds them
against the excess equity over maintenance: $14,000 − 30% × $11,000 = $10,700 (`SPEC.md` §8;
GP-21).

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
| S03w | Weekly wheel | 1 | 15/35 | 21/35 | 14/35 | $7,293 |
| S04 | 30-day PMCC | 1 | 3/35 | 3/35 | 5/35 | $9,646 |
| S04w | Weekly PMCC | 1 | 2/35 | 2/35 | 9/35 | $9,290 |
| S05 | Long ITM call | 1 | 6/35 | 6/35 | 7/35 | $9,265 |
| S06 | Calendar | 8 | 0/34 | 0/34 | 0/34 | $9,664 |
| S07 | Diagonal | 2 | 0/35 | 0/35 | 5/35 | $8,899 |
| S08 | Debit spread | 14 | 0/35 | 0/35 | 1/35 | $8,140 |
| S09 | Credit spread | 8 | 0/35 | 0/35 | 0/35 | $8,539 |
| S10 | Credit spread, narrow | 38 | 0/35 | 2/35 | 2/35 | $8,058 |
| S11 | Iron condor | 10.5 | 0/34 | 1/34 | 0/34 | $8,859 |
| S12 | Iron condor, narrow | 31 | 0/34 | 3/34 | 1/34 | $8,140 |
| S13 | Short strangle | 2 | 14/35 | 22/35 | 14/35 | $6,896 |
| S14 | Long straddle | 4 | 0/35 | 0/35 | 0/35 | $18,863 |
| S15 | Portfolio hedge | 6 | 0/5 | 0/5 | 0/5 | $20,494 |

The 30-day wheel (S03) matches S01.

Some cases from `screen.csv`:

- **IWM cash-secured put, one unit.** In a −30% market, IWM falls 32%. Equity falls to $3,183
  against a maintenance requirement of about $13,900: a **margin call of $10,697**.
  - The naked put's requirement rises with its value, and the core's maintenance falls only
    slightly.
  - The call would have to be met by depositing cash or by selling core holdings after a 30%
    fall.
- **NVDA cash-secured put, one unit.** −30% gives a margin call of $7,167. It is $992 already at
  −20%.
- **SOFI cash-secured puts, 16 units.** Sixteen units fit B's Reg T margin within the sleeve
  ($185 each). At −20% the account draws a margin call of $8,412. At −30%, with SOFI's beta of
  2.28, equity is **negative** (−$1,203).
- **F cash-secured puts, 16 units.** A margin call of $2,798 at −30%.
- **SPY credit spread, one unit.** No margin call at any shock. Equity at −30% is $7,818: the core's
  $3,300 loss plus the spread's $2,882 the next day, short of its $2,996 maximum.
- **SPY hedge, three units.** Equity *rises* to $22,239 at −30%. The three put spreads gain more
  than the core loses.

**The pattern.** At one unit, margin calls come from three sources:

- **Naked shorts:** the cash-secured put, the wheel and the strangle. Their requirement grows as
  the market falls.
- **Stock:** the covered call.
- **The largest long calls:** the PMCCs and long call on SPY, QQQ, SMH, MSFT, TSLA and XSP, whose
  LEAPs cost $9,000–15,000. Their loss in a −30% market, added to the core's, leaves less equity
  than the core's maintenance.

Defined-risk structures can lose their whole requirement, but no more, and their requirement
doesn't grow as the market falls. None calls margin at one unit. At the levered count, a few
narrow spreads on cheap names (76–312 units: XLF, XLV, XLE, T, WMT) do: their combined loss passes
the sleeve.

The counts cover all 35 names, including rows whose one unit exceeds C (`screen.csv` stresses
them anyway).

**Opening and holding at each split.** Phase 2's capital amendment splits the $14,000 five ways
between the core and the sleeve. `screen.csv` reports one unit's fit at each (GP-21, P1-3); the
table counts the names where it fits. A/B: the sleeve covers the requirement and an assignment's
cash. C: initial buying power covers opening it and maintenance excess covers holding it.

| ID | 11k/3k A/B | 11k/3k C | 9k/5k A/B | 9k/5k C | 7k/7k A/B | 7k/7k C | 5k/9k A/B | 5k/9k C | 3k/11k A/B | 3k/11k C |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| S01 | 4 | 31 | 9 | 33 | 13 | 34 | 16 | 34 | 18 | 34 |
| S02 | 4 | 23 | 8 | 24 | 13 | 24 | 14 | 24 | 17 | 24 |
| S03 | 4 | 31 | 9 | 33 | 13 | 34 | 16 | 34 | 18 | 34 |
| S03w | 4 | 31 | 8 | 31 | 13 | 33 | 14 | 34 | 18 | 34 |
| S04 | 19 | 28 | 24 | 29 | 26 | 29 | 28 | 30 | 29 | 32 |
| S04w | 22 | 30 | 25 | 31 | 28 | 33 | 30 | 33 | 33 | 35 |
| S05 | 19 | 29 | 24 | 31 | 25 | 32 | 28 | 34 | 29 | 35 |
| S06 | 34 | 34 | 34 | 34 | 34 | 34 | 34 | 34 | 34 | 34 |
| S07 | 27 | 35 | 29 | 35 | 35 | 35 | 35 | 35 | 35 | 35 |
| S08 | 35 | 35 | 35 | 35 | 35 | 35 | 35 | 35 | 35 | 35 |
| S09 | 5 | 35 | 10 | 35 | 14 | 35 | 16 | 35 | 18 | 35 |
| S10 | 5 | 35 | 10 | 35 | 14 | 35 | 16 | 35 | 18 | 35 |
| S11 | 5 | 34 | 10 | 34 | 14 | 34 | 16 | 34 | 18 | 34 |
| S12 | 5 | 34 | 10 | 34 | 14 | 34 | 16 | 34 | 18 | 34 |
| S13 | 4 | 33 | 9 | 34 | 13 | 34 | 16 | 35 | 20 | 35 |
| S14 | 29 | 35 | 34 | 35 | 35 | 35 | 35 | 35 | 35 | 35 |
| S15 | 1 | 5 | 1 | 5 | 1 | 5 | 1 | 5 | 1 | 5 |

- A larger sleeve brings in names step by step: the short puts, spreads and condors fit on 4–5
  names at $3,000 and on 18 at $11,000. The binding constraint for most of them is the
  assignment's cash, not the requirement.
- C barely moves across the splits. A smaller core frees buying power, but most rows already fit
  at $8,500.
- The hedge fits A/B on one name, XSP, at every split: it is cash-settled, and the other four's
  short strikes need $24,500 to $62,500 on assignment.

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
