# GPC-01 Phase 2: Greek attribution

What paid each strategy, and what it paid for, split by Greek (SPEC §7.1). The figures are
`results/summary.md` §6. They come from `just gpc2 run` and cover one unit per cycle over each
strategy's whole window, at natural fills and next-session timing. A1h's fills are on its bar.
The window is 2018-01 to 2026-11, SOFI from June 2021, and Group A's A1, A1h, A4 and A4h from
December 2025 only. Per-level and per-timing rows are in `results/attribution.csv`. A decision
whose contract lay past what step 1 asked is a gap, not a substitute (SPEC GP-25 › The band's
edge), so C1, C2 and D1 count fewer positions than they have decisions.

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
  to the account.
- **Residual** is the actual P&L less everything above. It holds:
  - higher-order terms over a day's move;
  - jumps, and the change in a leg's Greeks within the day;
  - assignment and expiry cash, which is settled at intrinsic, not marked;
  - stale marks.

  It is large where moves are large relative to a short option's remaining life.
- A unit is one contract; for A0 it is 100 shares. A unit's P&L is not an account's: the account
  sizes units per cycle (`STRATEGY_COMPARISON.md`).

## By family

### Short premium: A2, A3, C1, C2 (and A1, A1h)

These sell options and are paid in theta. In every one of them gamma takes most of that theta
back, and execution and commissions take much of the rest.

| | Theta | Gamma | Execution + commission | Unit P&L |
| --- | --- | --- | --- | --- |
| A3 INTC (114 puts) | $9,769 | −$11,325 | −$469 | −$4,876 |
| A3 TLT (118) | $9,916 | −$8,852 | −$494 | −$11 |
| A3 F (101) | $2,223 | −$1,866 | −$161 | $7 |
| C1 SPY (86 spreads) | $1,590 | −$2,216 | −$656 | $298 |
| C1 XSP (65) | $1,284 | −$1,570 | −$1,579 | $176 |
| C2 SPY (80 condors) | $7,727 | −$7,222 | −$1,136 | −$269 |
| C2 XSP (56) | $5,279 | −$6,519 | −$2,320 | −$2,384 |

- **Theta against gamma.** Across the 30-day puts (A3) the two nearly cancel. The variance risk
  premium is visible: theta exceeds gamma on 6 of 7 names (not INTC). The margin is $357 (F)
  to $1,431 (XLF) a unit over nine years, against $2,200 to $10,000 of theta, and execution and
  vega take most of it.
- **The wheel's shares.** A2's result is decided by delta, the shares it is assigned: TLT
  −$5,102, XLF +$2,949, INTC +$1,711. Carry is the shares' dividends: T $1,837, TLT $2,323,
  PFE $1,407.
- **Execution decides the condors.** C2 pays four spreads a cycle. On SPY that costs $1,136 a
  unit, four times the strategy's whole loss; on XSP, whose quotes were wide before 2021,
  $2,320. At mid, C2 on XSP and on SPY make the same 1.4% a year (`summary.md` §5).
- **C1 on SPY** made $298 a unit, less than its delta ($2,075): a bull put spread in a market
  that rose, less its gamma and costs. The residual, −$328, is mostly the early-assigned puts
  settled at intrinsic.
- **Vega** is small and negative for every short-premium structure: implied volatility rose
  while they were short. C1's is −$67 to −$473; the condors' are larger.
- **The crash isn't in C1's or C2's units:** their 2020-02-24 entries on SPY, IWM and XSP lay
  past step 1's band (`STRATEGY_COMPARISON.md`), so the attribution has no March 2020 gamma.

### Calendars and diagonals: B1, B1r, B2

These buy the later expiry and sell the nearer one: long vega, short gamma, paid in theta.

| | Theta | Gamma | Vega | Execution | Carry | Unit P&L |
| --- | --- | --- | --- | --- | --- | --- |
| B1 SPY | $23,718 | −$16,897 | −$4,538 | −$4,984 | −$3,349 | −$434 |
| B1 IWM | $15,099 | −$9,289 | −$5,000 | −$3,066 | −$450 | $537 |
| B1 GLD | $10,833 | −$7,860 | −$4,293 | −$5,468 | $0 | −$9,743 |
| B1r IWM | $11,207 | −$6,522 | −$4,455 | −$1,959 | −$555 | $2,620 |
| B2 SPY | $9,719 | −$17,256 | −$1,627 | −$7,873 | −$2,021 | $3,742 |

- **Theta beats gamma by a wide margin** on every calendar: the structure collects what it is
  built to collect.
- **Vega was a cost, not a gain,** on every name: −$4,538 on SPY, −$5,000 on IWM. Net of the two
  legs, implied volatility moved against the position while it was held. Which leg's moves did
  it (the long back month's falls, or the short front's rises in the spikes) isn't separated
  here.
- **Execution** takes $2,000 to $6,000 a unit: two legs in, two out, each month.
- **Carry is negative on SPY and IWM** (−$3,349 on B1 SPY). The front call is assigned early
  before ex-dividend dates (88 times on SPY), and the short shares owe the dividend. X-B2 tries
  to close before that, but its next-session exit fills the day after the assignment.
- **GLD's B1 lost $9,743** through execution (−$5,468), vega (−$4,293) and a negative residual
  (−$1,376). Why GLD's execution cost so much more than SPY's isn't established; its quotes
  would need a closer look.
- **B2's diagonal is long delta** (its long is Δ≈0.70). On SPY that delta made $14,068 and
  carried the result: B2 SPY is a leveraged long SPY position with a short call against it.

### The PMCC: A4 and A4h (December 2025 onward only)

A year, one to five cycles a name. The long call's delta dominates: INTC +$2,179, SOFI −$872,
F −$178. Execution is large against so few cycles: TLT −$696 on A4, INTC −$629 on A4h. The
sample is too short to separate anything from the year's moves.

### The hedge: D1

The bear put spread on SPY is long gamma and long vega and pays theta: theta −$4,756, gamma
+$4,964, vega +$1,831, delta −$4,664 (SPY rose). It lost $3,358 a unit over 27 renewals, which
is the cost of the protection. Nine of the 36 quarters were band gaps, among them the renewal
of 2019-12-23 that would have held the hedge through the 2020 crash, so the hedge's crash payoff
isn't in this record. What the cost bought is in `STRATEGY_COMPARISON.md` (D0 against D1).

## What this says

- **None of the premium-selling structures earns its theta.** On these names, at these deltas
  and with this execution, the market charged about what the risk cost. The variance premium is
  there, but small against gamma and execution.
- **Execution is a first-order cost.** It is never a rounding error: it is the largest single
  item for the condors, for GLD's and XLF's calendars, and for the PMCC.
- **Delta explains most of the winners:** A2 XLF, C1 SPY, B2 SPY, A4 INTC. Each is compared with
  a delta-matched passive portfolio in `STRATEGY_COMPARISON.md`.
- **Uncertain:**
  - The split uses daily Greeks and LSEG's implied volatility. Where a quote is stale or LSEG
    gives no IV (`Stale days`; C2 TLT 29%), those days fall to the residual.
  - The residual is larger than vega for several strategies, so the split between gamma,
    theta and vega is approximate on days of large moves.
