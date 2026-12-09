# GPC-01 Phase 2: Greek attribution

What paid each strategy, and what it paid for, split by Greek (SPEC §7.1). The figures are
`results/summary.md` §6, from `just gpc2 run` on 2026-12-09.

- **The unit:** one unit per cycle over each strategy's whole window, at natural fills and
  next-session timing; A1h and A4h fill on their bar. Per-level and per-timing rows are in
  `results/attribution.csv`.
- **The window:** 2018-01 to 2026-11, and SOFI from June 2021. A1, A4, A5 and A6 run the full
  window. A1w, A4w, A1h and A4h run the hourly window only (December 2025 onward).
- **Gaps:** a decision whose contract wasn't asked is a gap, not a substitute (SPEC GP-25). Since
  GP-26's top-up the band gaps are filled, so C1, C2 and D1 include the 2020 crash.

## How it is measured

- Each day's P&L on the options held is split using the previous close's Greeks:
  - delta: Δ·dS, plus the shares' own move;
  - gamma: ½Γ·dS²;
  - theta: Θ·dt;
  - vega: ν·dσ, from each leg's change in implied volatility.
- **Execution** is the spread paid against the mid at each fill. **Commission** is $0.65 a
  contract.
- **Carry** is dividends on shares held, less dividends owed on short shares, plus margin
  interest on a temporary debit. Interest on idle cash is not part of the unit P&L; it belongs
  to the account (`results/summary.md` §20 separates the two).
- **Residual** is the actual P&L less everything above. It holds:
  - higher-order terms over a day's move;
  - jumps, and the change in a leg's Greeks within the day;
  - assignment and expiry cash, and rolls, which are settled at intrinsic or traded, not marked;
  - stale marks.

  It is large where moves are large relative to an option's remaining life.
- A unit is one contract; for A0 it is 100 shares. A unit's P&L is not an account's: the account
  sizes units per cycle, and an affordable unit may be fewer than the ledger's cycles
  (`STRATEGY_COMPARISON.md`).

## By family

### Short premium: A1, A2, A3, C1, C2

These sell options and are paid in theta. In every one, gamma takes most of that theta back, and
execution and commissions take much of the rest.

| | Theta | Gamma | Execution + commission | Unit P&L |
| --- | --- | --- | --- | --- |
| A3 INTC (116 puts) | $9,797 | −$11,328 | −$472 | −$4,864 |
| A3 TLT (121) | $10,073 | −$9,029 | −$502 | −$368 |
| A3 F (102) | $2,227 | −$1,868 | −$163 | $8 |
| C1 SPY (107 spreads) | $1,956 | −$2,750 | −$838 | $858 |
| C1 XSP (104) | $2,236 | −$2,694 | −$2,430 | −$243 |
| C2 SPY (101 condors) | $10,033 | −$9,800 | −$1,529 | −$1,467 |
| C2 XSP (95) | $10,172 | −$12,113 | −$4,389 | −$4,944 |

- **Theta against gamma.** Across the 30-day puts (A3) the two nearly cancel. Theta exceeds gamma
  on 6 of 7 names (not INTC), by $359 (F) to $1,442 (XLF) a unit over nine years, against
  $2,200 to $10,000 of theta. Vega and execution take most of the margin.
- **The crash is in now.** C1's and C2's 2020-02-24 entries held through March 2020, and their
  gamma includes it. C2's gamma exceeds its theta on XSP by $1,941, and C1's on every equity
  name.
- **The wheels' shares.** A2's result is decided by delta, the shares it is assigned: TLT
  −$5,043, XLF +$2,932, INTC +$1,438. Carry is the shares' dividends: T $1,837, TLT $2,323, PFE
  $1,407. A1 over the full window is the same: TLT −$6,972 of delta, and INTC's theta ($3,973)
  less than its gamma (−$4,185).
- **Execution decides the condors:** C2 pays four spreads a cycle, $1,529 a unit on SPY and $4,389
  on XSP, whose quotes were wide before 2021.
- **C1 on SPY** made $858 a unit, less than its delta ($3,865): a bull put spread in a market
  that rose, less gamma and costs.
- **Vega** is small and negative for every short-premium structure (C1 −$22 to −$377).

### Calendars and diagonals: B1, B1r, B2

These buy the later expiry and sell the nearer one: long vega, short gamma, paid in theta.

| | Theta | Gamma | Vega | Execution | Carry | Unit P&L |
| --- | --- | --- | --- | --- | --- | --- |
| B1 SPY | $23,718 | −$16,897 | −$4,538 | −$4,984 | −$3,349 | −$434 |
| B1 IWM | $15,099 | −$9,289 | −$5,000 | −$3,066 | −$450 | $537 |
| B1 GLD | $10,833 | −$7,860 | −$4,293 | −$5,468 | $0 | −$9,743 |
| B1r SPY | $15,855 | −$10,107 | −$1,018 | −$3,317 | −$3,552 | $5,260 |
| B1r IWM | $10,142 | −$5,599 | −$3,886 | −$1,826 | −$584 | $2,040 |
| B2 SPY | $10,302 | −$18,058 | −$1,895 | −$8,063 | −$2,021 | $5,141 |

- **Theta beats gamma by a wide margin** on every calendar: the structure collects what it is
  built to collect.
- **Vega was a cost, not a gain,** on every name: implied volatility moved against the position
  while it was held.
- **Execution** takes $350 (SOFI) to $8,000 (B2 SPY) a unit: two legs in and two out, each
  month. B1r halves the
  back leg's share of it by keeping the call.
- **Carry is negative on SPY and IWM.** The front call is assigned early before ex-dividend dates,
  and the short shares owe the dividend; X-B2's next-session exit fills the day after.
- **B1r SPY's unit made $5,260, but its account lost money.** One unit per cycle is not what the
  account could hold. Risk-budgeted it fitted a unit in few cycles (72 no-fit), and those cycles
  lost.
- **B1r GLD's kept call is a diagonal:** delta +$5,658 in gold's rally, against execution
  −$3,715 and vega −$3,188, so the unit lost $2,601.
- **B2's diagonal is long delta** (its long is Δ≈0.70). On SPY that delta made $15,598 and carried
  the result, a leveraged long SPY position with a short call against it.

### Long calls: A4, A5, A6

A long Δ≈0.7–0.8 call, with a weekly (A4) or monthly (A5) short call against it, or none (A6).
They are long delta and long vega, and pay theta.

| | Delta | Gamma | Theta | Vega | Execution | Residual | Unit P&L |
| --- | --- | --- | --- | --- | --- | --- | --- |
| A4 INTC (39) | $1,972 | −$5,449 | $4,392 | −$3,722 | −$2,577 | $4,738 | −$880 |
| A4 TLT (35) | −$4,235 | −$105 | $104 | −$2,226 | −$2,698 | $1,738 | −$7,665 |
| A5 INTC (11) | $1,708 | −$1,687 | $845 | −$3,108 | −$1,372 | $3,823 | $134 |
| A6 INTC (11) | $1,019 | $2,204 | −$1,815 | −$3,121 | −$970 | $3,482 | $786 |
| A5 XLF (10) | $2,461 | −$722 | $219 | −$3,910 | −$1,809 | $4,136 | $302 |
| A6 XLF (10) | $2,275 | $579 | −$1,220 | −$3,391 | −$1,375 | $3,883 | $737 |
| A6 F (6) | $955 | $133 | −$170 | −$1,154 | −$284 | $898 | $370 |

- **A4 lost money per unit on every name** over the full window, −$709 (SOFI) to −$7,665 (TLT).
  The weekly short calls collect theta (INTC $4,392) but give back gamma, and vega and execution
  take the rest.
- **Delta is all of A6's profit.** Where A6 made money (F, INTC, XLF), its delta exceeded the
  whole result. Vega was a large cost on every name (−$424 to −$3,391): implied volatility fell
  while the LEAPs were held.
- **The short calls cost A5 money.** Against A6, A5 swaps long gamma for short gamma and negative
  theta for small positive theta, and pays more execution (INTC −$1,372 against −$970). It
  trailed A6 per unit on six of seven names.
- **The residual is as large as vega** for A5 and A6 ($76 to $4,136 a unit). It holds the rolls:
  a LEAP is sold and the next bought at traded prices, and the change in its Greeks between
  closes on a large move falls here. The split is approximate for these strategies.

### The hedge: D1

The bear put spread on SPY is long gamma and long vega, and pays theta. Over 36 renewals: delta
−$4,816 (SPY rose), gamma +$6,290, theta −$7,395, vega +$2,851, execution −$741. It lost $4,749 a
unit, which is the cost of the protection. With the 2019-12-23 renewal now held, its gamma and
vega include the 2020 crash's payoff. What the cost bought at the account level is in
`STRATEGY_COMPARISON.md` (D0 against D1).

## What this says

- **None of the premium-selling structures earns its theta.** On these names, at these deltas
  and with this execution, the market charged about what the risk cost. The variance premium is
  there, but it is small against gamma and execution, and smaller still once the 2020 crash is
  in the record.
- **Execution is a first-order cost.** It is the largest single item for the condors, for GLD's
  and XLF's calendars, and for the PMCC and LEAP structures.
- **Delta explains the winners:** A5 and A6 INTC and F, A2 XLF, C1 SPY and B2 SPY. Each
  is compared with a delta-matched passive portfolio in `STRATEGY_COMPARISON.md`, and most are
  behind it.
- **Uncertain:**
  - The split uses daily Greeks and LSEG's implied volatility. Where a quote is stale or LSEG
    gives no IV (`Stale days`; C2 TLT 28%), those days fall to the residual.
  - The residual exceeds vega for several strategies (A4, A5, A6, B1, C2 XSP), so the split
    between gamma, theta and vega is approximate on days of large moves.
