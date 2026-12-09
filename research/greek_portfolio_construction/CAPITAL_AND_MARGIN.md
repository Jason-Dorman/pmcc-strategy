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
| Fits when | Requirement ≤ $3,000, net settlement cash ≤ $3,000 and, for defined risk, maximum loss ≤ $3,000 (GP-23; §4). Gross assignment cash above $3,000 raises a temporary-debit flag; it doesn't stop the fit | As A | Opening: requirement ≤ $8,500, the initial buying power over the core's 50% Reg T requirement. Holding: maintenance on `D` ≤ $10,700, the excess equity over the core's 30% maintenance |
| Interest | None | None | 11.5% a year on any debit (illustrative) |

XSP's naked requirement uses 15% of the underlying (broad index), not 20%. Fills are at the mid
plus $0.65 a contract (GP-07). The premium received counts toward every requirement.

The same rule binds A and B, and C opens against initial buying power, not the maintenance
excess (GP-21, Phase 2's P1-2 and P1-3). Phase 1's first run applied the assignment rule in B only
and opened C against $10,700. GP-21 then counted every short put's gross strike cash in A and B;
since the PO's GP-23 (2026-12-08) the fit counts only the cash an assignment needs once the
position's own long puts are exercised (§4).

## 2. One unit's requirement

The medians are taken across the names each family was built on. "Fits" counts the names whose
one unit fits the scenario: A and B against the $3,000 sleeve with the settlement rule, and C
against $8,500 to open and $10,700 to hold. The worst stress is the worst P&L across `SPEC.md`
§7's grid, including an unchanged market and, for positions with two expiries, the front and back
shocks.

| ID | Family | A | B | C | Fits A / B / C | Worst stress | ÷ sleeve | ÷ $14,000 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| S01 | Cash-secured put | $11,171 | $1,778 | $1,778 | 4 / 4 / 31 | $2,681 | 89% | 19.1% |
| S02 | Covered call | $11,610 | $11,610 | $5,743 | 4 / 4 / 23 | $3,396 | 113% | 24.3% |
| S03 | 30-day wheel | $11,171 | $1,778 | $1,778 | 4 / 4 / 31 | $2,681 | 89% | 19.1% |
| S03w | Weekly wheel | $11,428 | $2,034 | $2,034 | 4 / 4 / 31 | $3,050 | 102% | 21.8% |
| S04 | 30-day PMCC | $2,451 | $2,451 | $2,451 | 19 / 19 / 28 | $1,200 | 40% | 8.6% |
| S04w | Weekly PMCC | $2,111 | $2,111 | $2,111 | 22 / 22 / 30 | $1,383 | 46% | 9.9% |
| S05 | Long ITM call | $2,576 | $2,576 | $1,932 | 19 / 19 / 29 | $1,320 | 44% | 9.4% |
| S06 | Calendar | $361 | $361 | $361 | 34 / 34 / 34 | $279 | 9% | 2.0% |
| S07 | Diagonal | $1,254 | $1,254 | $1,254 | 27 / 27 / 35 | $1,060 | 35% | 7.6% |
| S08 | Debit spread | $201 | $201 | $201 | 35 / 35 / 35 | $201 | 7% | 1.4% |
| S09 | Credit spread | $349 | $349 | $349 | 35 / 35 / 35 | $349 | 12% | 2.5% |
| S10 | Credit spread, narrow | $75 | $75 | $75 | 35 / 35 / 35 | $75 | 2% | 0.5% |
| S11 | Iron condor | $270 | $270 | $270 | 34 / 34 / 34 | $270 | 9% | 1.9% |
| S12 | Iron condor, narrow | $100 | $100 | $100 | 34 / 34 / 34 | $100 | 3% | 0.7% |
| S13 | Short strangle | not permitted | $1,474 | $1,474 | 0 / 4 / 33 | $2,388 | 80% | 17.1% |
| S14 | Long straddle | $728 | $728 | $728 | 29 / 29 / 35 | $536 | 18% | 3.8% |
| S15 | Portfolio hedge | $487 | $487 | $487 | 5 / 5 / 5 | $487 | 16% | 3.5% |

What the table shows:

- **Defined risk makes requirement equal maximum loss.** For every spread, calendar and debit
  structure, A, B and C are the same number, and it is also the worst stress loss.
  - Margin adds no capacity to them. Their size is set by their width or their debit.
  - Since GP-23 they fit A and B wherever that number fits the sleeve: the credit spreads,
    condors and hedges on every name, where GP-21's gross assignment rule had left them 5 names
    (1 for the hedge).
- **Naked short puts are where margin changes the picture.**
  - In A, a cash-secured put needs the whole strike: a median of $11,171.
  - In B, Reg T needs a median of $1,778: about a sixth.
  - The difference is the capacity that settling an assignment then takes away, in A and B
    alike: an uncovered put needs its strike in cash (§4).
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
GP-21, P1-1). Since GP-23 the stress revalues every American leg with a binomial tree that allows
early exercise (`american.py`), and XSP's European legs with BSM; Greeks stay on BSM. The stress
loss is never clipped to the payoff bound: what it exceeds the bound by is reported as
`model_uncertainty_excess`, model uncertainty rather than a loss the payoff allows.

Of 565 rows, 14 fail a check (12 before the American model); `results/summary.md` lists them:

- **Quotes, 3 rows.** XLI and XLY's narrow credit spreads (S10) take a mid credit larger than
  their width, so their "requirement" is negative and their maximum loss zero. WMT's narrow condor
  (S12) takes $93 on $1 widths. At the natural price each is a debit: the mids don't hold
  together, and a mid fill there isn't credible. Their excess ($19, $37 and $30) is the quote
  problem, not the model's.
- **Cross-strike IVs, 6 rows, unchanged by the American model.** EEM S08, XLF and XLV S10, XLE
  S12, and T S11 and S12 lose $1 to $8 more than their maximum loss in a day-after shock (EEM
  $7.64, XLV $5.83, XLF $2.66, T $2.37, XLE $1.19). In each, the short leg carries a higher IV
  than the long leg beside it (XLF's short $55 put 21.0% against its long $54.5 put 18.2%; T's
  $21.5 put 33.1% against its $21 put 26.4%; EEM's short $62.5 call 41.3% against its long $58
  call 24.5%). Each leg keeps its own IV and the shock shifts them in parallel, so the gap
  survives the shock, and the short leg keeps more time value than its neighbour: the spread is
  then worth more than its width (or a debit spread less than zero). An arbitrage-free surface
  can't do that. The American model moves these by cents, because the effect is in the IVs, not
  in early exercise.
- **Small excesses the American model uncovers, 5 rows, $0.04 to $0.18.** XLY S09 and S11, XLU
  S11 and S12, and XLV S12, a day after a −30% move. The European model priced the deep-ITM puts
  below intrinsic, which hid them. Now the put spread is worth its full width, and either the
  short put's higher IV leaves it a fraction of a cent more time value (XLY S09: 28.4% against
  23.0%), or the condor's call spread still has a few cents of value. The maximum loss assumes
  only one side of a condor can lose at expiry; a day after the shock both sides still have value.
- **Calendars: fixed.** TLT, PFE and VZ S06 lost $6 to $14 more than their debit after a +20%
  move, because the European model valued their deep-ITM back call below intrinsic on these 4% to
  6% yielders. An American call can't fall below intrinsic, and none of them breaks the bound now.
  The front and back shocks don't break it on any row.

Every other defined-risk row's requirement equals its maximum loss, and every cash-secured put's
requirement is the strike less the premium, plus commission. For a position with American shorts
or two expiries, the maximum loss is the payoff at the first short expiry: it leaves out
assignment, financing, legging and forced liquidation, and the row's `max_loss_excludes` says so.
An early assignment on one side of a condor, followed by a move to the other, could cost both
widths.

## 3. Minimum practical account size

`positions.csv` gives each unit four account sizes. The table below gives their medians across
names, and the smallest across names for the 25% budget:

- **The bare minimum** (`min_account_cash`, `min_account_margin`): the larger of the one-unit
  requirement and, for a margin account, FINRA's $2,000.
- **The risk-budget sizes** (`min_account_stress_5pct`, `_10pct`, `_25pct`): the account at which
  one unit's worst stress loss is 5%, 10% or 25% of equity.

| ID | Family | Bare minimum (margin) | 5% budget | 10% budget | 25% budget | Smallest 25% budget |
| --- | --- | --- | --- | --- | --- | --- |
| S01 | Cash-secured put | $2,000 | $53,611 | $26,806 | $10,722 | $1,081 |
| S02 | Covered call | $11,610 | $67,928 | $33,964 | $13,586 | $1,391 |
| S03w | Weekly wheel | $2,034 | $61,004 | $30,502 | $12,201 | $1,194 |
| S04 | 30-day PMCC | $2,451 | $24,006 | $12,003 | $4,801 | $618 |
| S04w | Weekly PMCC | $2,111 | $27,656 | $13,828 | $5,531 | $571 |
| S05 | Long ITM call | $2,576 | $26,390 | $13,195 | $5,278 | $756 |
| S06 | Calendar | $2,000 | $5,570 | $2,786 | $1,114 | $138 |
| S07 | Diagonal | $2,000 | $21,197 | $10,599 | $4,239 | $453 |
| S08 | Debit spread | $2,000 | $4,016 | $2,008 | $803 | $145 |
| S09 | Credit spread | $2,000 | $6,976 | $3,488 | $1,395 | $159 |
| S11 | Iron condor | $2,000 | $5,402 | $2,701 | $1,080 | $102 |
| S13 | Short strangle | $2,000 | $47,755 | $23,877 | $9,551 | $758 |
| S14 | Long straddle | $2,000 | $10,724 | $5,362 | $2,145 | $295 |
| S15 | Portfolio hedge | $2,000 | $9,746 | $4,873 | $1,949 | $755 |

The 30-day wheel (S03) matches S01. The narrow variants (S10, S12) sit below S09 and S11.

Examples from `positions.csv`:

| Position | Worst stress | 5% | 10% | 25% |
| --- | --- | --- | --- | --- |
| F cash-secured put, $11.50 | $280 | $5,605 | $2,803 | $1,121 |
| IWM iron condor, $5 wings | $369 | $7,372 | $3,686 | $1,474 |
| IWM calendar, $270 | $558 | $11,163 | $5,581 | $2,233 |
| SPY put hedge, $685/$625 | $843 | $16,866 | $8,433 | $3,373 |
| SPY credit spread, $700/$665 | $2,996 | $59,916 | $29,958 | $11,983 |
| NVDA cash-secured put, $120 | $2,504 | $50,081 | $25,040 | $10,016 |
| SPY cash-secured put, $700 | $18,598 | $371,951 | $185,976 | $74,390 |

The same budgets, read against the accounts in this study:

| Budget | Against $14,000 | Rows that fit the sleeve and stay within it | Of them "executable now" |
| --- | --- | --- | --- |
| 5% of $3,000 | $150 | 98 | 8 |
| 10% of $3,000 | $300 | 159 | 24 |
| 5% of $14,000 | $700 | 260 | 45 |
| 25% of $3,000 | $750 | 268 | 48 |
| 10% of $14,000 | $1,400 | 323 | 67 |
| 25% of $14,000 | $3,500 | 348 | 77 |

What the budgets show:

- **The sleeve's own scale.** At 10% of the sleeve ($300), 159 of the 348 rows that fit the
  sleeve stay within it, and 24 of the 77 "executable now" rows.
  - The median "executable now" row has a worst stress of $558. The largest is SPY's $700/$665
    credit spread at $2,996, its whole width less the credit.
  - 348 rows fit the sleeve. Phase 1's first run had 322; GP-21's gross assignment rule cut it
    to 226; GP-23's settlement rule brings back the 122 credit spreads, condors and hedges (§4).
- **The whole account's scale.** At 10% of the $14,000 account ($1,400), 67 of the 77 do.
- These are comparisons, not cutoffs (`SPEC.md` §8). The research owner sets the budget.

## 4. Assignment and temporary buying power

An American short put can be assigned at any time, and it is likely to be when it is deep in the
money. Assignment delivers 100 shares for each contract, paid for at the strike.

Since the PO's GP-23 (2026-12-08; `phase2/SPEC.md` GP-23 §1), five measures are kept apart for
every position, in A, B and C alike:

| Measure | Column | What it is |
| --- | --- | --- |
| 1. Maximum theoretical loss | `max_loss` | The option payoff's worst case (§2.1) |
| 2. Collateral | `req_a`, `req_b`, `req_c`, `maint_c_entry` | Initial and maintenance requirements (§1) |
| 3. Gross assignment cash | `assignment_cash` | Strike × 100 for every short put; none for XSP |
| 4. Net settlement cash | `net_settlement` | What settling the assignments needs once the position's long puts are exercised |
| 5. Temporary funding | `fits_a_temp_debit`, `fits_b_temp_debit` | A row that fits, but whose gross assignment would need a temporary debit |

Measure 4, short put by short put, each against the highest long put left at the same expiry:

- covered at the same or a higher strike (the hedge, S15): nothing, since exercising the long
  put delivers the shares at a profit;
- covered at a lower strike (credit spreads and condors, S09–S12): the position's maximum
  contractual loss, its width less the credit;
- uncovered (cash-secured puts, wheels, strangles): the strike × 100, as gross.

XSP is cash-settled: it delivers no shares, so both are zero and its payoff is measure 1.

- **Fit in A and B** rests on measures 1, 2 and 4: the requirement, the net settlement cash and,
  for defined risk, the maximum loss each within the sleeve. A naked put's maximum loss is the
  stock at zero and a strangle's is unbounded, so for them the requirement and the settlement
  cash do the bounding, as before. A defined-risk structure is not "higher capital" because its
  gross assignment notional exceeds the sleeve.
- **Where settlement binds.** An uncovered put's strike cash exceeds $3,000 on 30 of the
  cash-secured puts, 30-day wheels, weekly wheels and strangles each: every name above $30
  except XSP. That still keeps them out of A and B on those names.
- **Temporary debit (measure 5).** 122 rows fit A and B but carry the flag: 30 credit spreads of
  each width, 29 condors of each width and SPY's, QQQ's, IWM's and DIA's hedges. Their gross
  assignment is $3,100 to $70,000.
  - For a spread or condor, an early assignment buys shares on a debit until the long put is
    exercised or the shares are sold. The loss is still bounded by the width.
  - In the hedge the long put has the higher strike, so exercising it against an assignment
    releases cash rather than needing it.
  - Whether Schwab carries such a debit for this account overnight, and at what interest, waits
    for the PO's account details (GP-03). The flags mark the rows it would decide. Phase 2 models
    resolving an assignment both ways (closing the stock and the long option, or exercising the
    long), with financing at 11.5% (GP-23 §1).
  - Under GP-21 the flag also marked uncovered puts and strangles whose Reg T requirement fit
    but whose strike cash didn't (75 rows). Their strike cash is now measure 4, a fit criterion,
    so they no longer carry it.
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
| S01 | Cash-secured put | 1 | 15/35 | 20/35 | 14/35 | $7,353 |
| S02 | Covered call | 1 | 13/35 | 13/35 | 12/35 | $8,480 |
| S03w | Weekly wheel | 1 | 15/35 | 21/35 | 14/35 | $7,291 |
| S04 | 30-day PMCC | 1 | 3/35 | 3/35 | 5/35 | $9,674 |
| S04w | Weekly PMCC | 1 | 2/35 | 2/35 | 9/35 | $9,292 |
| S05 | Long ITM call | 1 | 6/35 | 6/35 | 7/35 | $9,264 |
| S06 | Calendar | 8 | 0/34 | 0/34 | 0/34 | $9,664 |
| S07 | Diagonal | 2 | 0/35 | 0/35 | 5/35 | $8,898 |
| S08 | Debit spread | 14 | 0/35 | 0/35 | 1/35 | $8,140 |
| S09 | Credit spread | 8 | 0/35 | 0/35 | 0/35 | $8,511 |
| S10 | Credit spread, narrow | 38 | 0/35 | 2/35 | 2/35 | $8,047 |
| S11 | Iron condor | 10.5 | 0/34 | 1/34 | 0/34 | $8,864 |
| S12 | Iron condor, narrow | 31 | 0/34 | 3/34 | 1/34 | $8,119 |
| S13 | Short strangle | 2 | 14/35 | 22/35 | 15/35 | $6,892 |
| S14 | Long straddle | 4 | 0/35 | 0/35 | 0/35 | $18,971 |
| S15 | Portfolio hedge | 6 | 0/5 | 0/5 | 0/5 | $20,862 |

The 30-day wheel (S03) matches S01.

Some cases from `screen.csv`:

- **IWM cash-secured put, one unit.** In a −30% market, IWM falls 32%. Equity falls to $3,102
  against a maintenance requirement of about $13,960: a **margin call of $10,860**.
  - The naked put's requirement rises with its value, and the core's maintenance falls only
    slightly.
  - The call would have to be met by depositing cash or by selling core holdings after a 30%
    fall.
- **NVDA cash-secured put, one unit.** −30% gives a margin call of $7,250. It is $1,041 already
  at −20%.
- **SOFI cash-secured puts, 16 units.** Sixteen units fit B's Reg T margin within the sleeve
  ($185 each). At −20% the account draws a margin call of $8,544. At −30%, with SOFI's beta of
  2.28, equity is **negative** (−$1,274).
- **F cash-secured puts, 16 units.** A margin call of $2,806 at −30%.
- **SPY credit spread, one unit.** No margin call at any shock. Equity at −30% is $7,737: the core's
  $3,300 loss plus the spread's $2,963 the next day, short of its $2,996 maximum.
- **SPY hedge, three units.** Equity *rises* to $22,651 at −30%. The three put spreads gain more
  than the core loses.

These figures moved slightly from GP-21's (IWM's call by $163, SOFI's equity by $71), because
the American model values the puts a little higher than the European one did. No count in the
table above changed except one more strangle (XLK) exhausting the sleeve at −20%.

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
table counts the names where it fits. A/B: the sleeve covers the requirement, the net settlement
cash and, for defined risk, the maximum loss (GP-23). C: initial buying power covers opening it
and maintenance excess covers holding it.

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
| S09 | 35 | 35 | 35 | 35 | 35 | 35 | 35 | 35 | 35 | 35 |
| S10 | 35 | 35 | 35 | 35 | 35 | 35 | 35 | 35 | 35 | 35 |
| S11 | 34 | 34 | 34 | 34 | 34 | 34 | 34 | 34 | 34 | 34 |
| S12 | 34 | 34 | 34 | 34 | 34 | 34 | 34 | 34 | 34 | 34 |
| S13 | 4 | 33 | 9 | 34 | 13 | 34 | 16 | 35 | 20 | 35 |
| S14 | 29 | 35 | 34 | 35 | 35 | 35 | 35 | 35 | 35 | 35 |
| S15 | 5 | 5 | 5 | 5 | 5 | 5 | 5 | 5 | 5 | 5 |

- A larger sleeve brings in names step by step for the uncovered short premium: the short puts
  and strangles fit on 4 names at $3,000 and on 17–20 at $11,000. The binding constraint for most
  of them is the strike's settlement cash, not the requirement.
- The credit spreads, condors and hedges fit A/B on every name at every split: their requirement,
  maximum loss and net settlement are all their width less the credit (or their debit).
- C barely moves across the splits. A smaller core frees buying power, but most rows already fit
  at $8,500.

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
