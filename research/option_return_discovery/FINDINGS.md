# Option-return discovery: findings

## Verdict: NO VALIDATED STRATEGY FOUND

None of the three frozen finalists passed the final test. All three failed most of its criteria,
and the reason isn't sizing alone: with a $1,000,000 account, where every one could trade, all
three lost money in 2025–2026. Nothing here is a candidate for paper trading.

This file is the written account. Every figure comes from the generated results:

- [`results/REPORT.md`](results/REPORT.md): the ledger, the selection, the final test and the
  benchmarks.
- [`results/discovery.md`](results/discovery.md): the development-period unit returns and sorts.
- [`results/friction.md`](results/friction.md): the same units priced at the mid.
- The ledger, selection and final figures are also in [`results/ledger.json`](results/ledger.json),
  [`results/selection.json`](results/selection.json) and [`results/final.json`](results/final.json).

The protocol was fixed before any result, in [`SPEC.md`](SPEC.md) §1–§8; its decisions are
ORD-01 to ORD-09.

## What was tested

**Data.** LSEG daily bars for 110,100 expired option contracts (112,822 targeted), with bid, ask,
open interest and LSEG's implied volatility, 2018 to November 2026, about 17.6 million rows:

| Panel | Contracts | What |
| --- | --- | --- |
| SPXW | 14,869 | Weekly decisions; ~9-day, ~30-day and next-monthly expiries; a moneyness grid |
| ETFs | 20,613 | SPY, QQQ, IWM, TLT, GLD, XLE, XLF, EEM; weekly decisions |
| Stocks | 56,673 | ~90 S&P 100 members of early 2018; monthly decisions |
| Earnings events | 17,945 | The straddle of the expiry after each report, and its ±6% and ±10% wings (ORD-06) |

The underlyings' unadjusted and split-adjusted closes, dividends and quarterly report dates come
from LSEG too. The S&P 500, VIX, VIX3M, total return and 3-month T-bills come from CORP's cache.

**Execution** (SPEC §4):

- Decide at a session's close, and trade at the next session's close: buy at the ask, sell at the
  bid.
- Fees: $1.00 a contract a leg ($1.70 for SPXW).
- Each leg trades at most the larger of 10 contracts and 10% of its open interest.
- Equity and ETF options leave the session before expiry; SPXW settles at the SPX close.
- Early assignment is modelled. Every position is defined-risk and marked daily at liquidation
  value.

**Search.** 18 of the 30 budgeted configurations, across six research families plus one
portfolio; every one is in the ledger. Before any configuration was spent, the discovery tables
on development data eliminated whole families: calendars (F2), and short flies and condors on
every underlying.

| Family | Configurations | Development (2018–2022) | Validation (2023–2024) |
| --- | --- | --- | --- |
| F1 index variance premium (SPXW put spreads) | C01–C03 (no trade: one spread above the risk budget), C08, C09 | C08 +$84,674, Sharpe 0.46; C09 −$5,372 | C08 +$24,056, 10 trades, none losing |
| F3 relative IV across ETFs | C06, C07, C16 | all negative | not run |
| F4 single-stock cross-section | C14 (GBM long straddles), C15 | C14 +$36,894, Sharpe 0.40; C15 −$93,612 | C14 +$6,407, Sharpe 0.26: failed the gate |
| F5 earnings events | C10–C13 (selling the move, defined risk) | all negative, Sharpe −1.4 to −3.2 | not run |
| F6 conditional direction (SPXW) | C04 (weekly call spread), C05 (GBM), C17 (cheap puts) | C04 +$111,695, C05 +$22,658, C17 +$39,927 | C04 +$67,831, Sharpe 1.12; C05 and C17 failed |
| Portfolio | C18 = C08 + C04 + C14 | +$401,172, Sharpe 0.77, max DD 29% | +$178,035, Sharpe 1.48, max DD 22% |

**Selection.** The gate required, on validation: net > 0, PF ≥ 1.15 and Sharpe ≥ 0.75, after a
positive development result. C08, C18 and C04 passed it and were frozen as finalists, each at
scaled multiple 1.0: every larger multiple pushed validation drawdown past 10%.

## Final test (2025 to Nov 2026, run once)

| Finalist | Trades | Net | CAGR | Sharpe | Max DD | Criteria passed | At $1,000,000 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| C08 | 1 | +$5,677 | 1.2% | 0.71 | 0.7% | 3 of 10 | −$70,434, CAGR −3.7%, DD 19% |
| C18 | 19 | +$5,972 | 1.2% | 0.50 | 2.8% | 4 of 10 | −$287,650, CAGR −16.2%, DD 38% |
| C04 | 0 | $0 | 0% | n/a | 0% | 1 of 10 | −$175,029, CAGR −9.6%, DD 28% |

Every finalist failed the trade count (≥ 50), Sharpe (≥ 1.0), CAGR (≥ 15%), the Holm-adjusted
bootstrap p-value (≤ 0.0167) and the comparison with its family's unconditional structure.

- **Deflated Sharpe:** 0.35 for C08 and 0.27 for C18, against the six validation trials (C04
  can't be computed).
- **Benchmarks over the same months:**

  | Benchmark | CAGR | Sharpe | Max DD |
  | --- | --- | --- | --- |
  | S&P 500 total return | 14.3% | 0.86 | 18.7% |
  | 3-month T-bills | 4.0% | n/a | n/a |
  | SPY cash-secured ATM put-write (collateral earning nothing) | 9.7% | 1.54 | 3.2% |

  Every finalist did worse than all three.

## Why nothing validated

1. **On single stocks, ETFs and earnings, the cost of trading is the loss.**
   - Crossing the quoted spread at entry and exit costs 10–27% of a structure's maximum loss on
     earnings events, against 0.7–4% on SPXW structures (`friction.md`).
   - At the mid without fees, earnings structures are about zero on both sides. The long
     straddle across the report returns −0.05% a trade, the ±10% short fly +0.6%.
   - At the quotes, both sides lose: −11% and −14%. The options are roughly fairly priced; it's
     the round trip that loses.
   - Single stocks and ETFs show the same pattern. On stocks the round trip costs 7–38% of maximum
     loss. At the mid the stock structures sit near zero or slightly above: the short fly −0.4% a
     trade, the short put spread +3.9%, the straddle +2.7%, calendars +4–5%. At the quotes they
     lose 6–37%. ETF short put spreads go from +0.3% at the mid to −7.1% at the quotes.
   - Every quintile of every single-stock feature was negative for every structure (`discovery.md`),
     and a learned combination (C14, C15) didn't find a positive one that survived validation.
2. **On the index, the premium after costs is thin and tied to the period.**
   - SPXW short put spreads earned +0.9% a trade on development data (+1.6% at the mid). That
     doesn't fund the tail: the unconditional version (C09) lost money.
   - Selling at-the-money gamma (flies, condors) lost even at the mid: −18% a trade for the
     ~30-day fly in 2018–2022.
   - Conditioning on a high variance premium (C08) helped on development data. But its 10
     validation trades are too few to separate skill from 2023–2024's calm, and its one final
     trade was a single sale on 7 April 2025.
3. **The finalists that survived were mostly market beta.**
   - C04 (a weekly ATM/+3% call spread) is a leveraged bet on the index's drift. Its validation
     Sharpe of 1.12 came from 2023–2024, when the S&P 500 returned 26% a year with a Sharpe of
     1.86.
   - The same structure returned −27% a trade on average in 2026.
   - C18's validation drawdown (22%) already exceeded the mandate's 15%.
4. **One SPXW contract outgrew the account (ORD-09).**
   - At $250,000 the risk budgets of C04 (2%) and C08 (7%) no longer fit one contract as SPX
     rose, so the finalists barely traded in the final period.
   - This was not fixed after validation, since the rules forbid that. The $1,000,000 runs show
     the outcome would have been negative anyway.

## Faults found and how they were handled

- **ORD-07: a validation pass on incomplete data.**
  - The SPX unit table was cached from a partial panel (2018–2022) while the pull was still
    running. The first validation pass therefore gave C04, C05, C08 and C17 zero trades, and
    C18 only C14's.
  - The table is now refused when incomplete, and was rebuilt from the full panel; its
    2018–2022 rows are identical. Those five runs were voided in the ledger (kept, with the
    reason) and ran once more.
  - Only runs that had made no trade could be voided. C14's validation run had made trades, so
    it stands.
- **ORD-08: the gate's profit factor.** A profit factor with no losing trade was stored as null
  and read as 0, which failed C08's gate against the pre-registered rule. It was found after the
  validation figures were seen. The gate was corrected to match the rule and recomputed from the
  stored figures; only C08's verdict changed. Even counted as a pass, C08 failed the final test.

## Data limitations

- **Daily closing quotes only.** No intraday quotes, and so no fills inside the spread.
- **No pristine SPX test period.** SPX options in 2025–2026 had already been examined by the
  earlier CORP research.
- **Survivorship in the stock universe.** It is the S&P 100 as of early 2018, minus names later
  acquired or without options history (TWX, MON, CELG, AGN, RTN, DWDP, FOXA, WBA, BRK.B).
- **A subset of each chain.** Only the pulled moneyness labels exist, not whole chains. The stocks
  have monthly decisions only, and the events only ±6% and ±10% wings.
- **Untimed earnings.** LSEG gives the report date but not whether it falls before the open or
  after the close. The E−1 to E+1 window covers both, and an event whose E+1 falls on or after
  its expiry is dropped.
- **LSEG's implied volatility and deltas are used as sent**, not recomputed.
- **Some gaps.** About 2.4% of targeted contracts never answered, and some marks are stale
  (counted in each trade record).

## Why the search stopped with 12 configurations unspent

The final test has run, and the data ends in November 2026. Any new configuration could now be
judged only on periods already examined, and the protocol never calls such a result out of sample
(SPEC §7). The remaining budget can't produce a validated candidate under these rules, so it
wasn't spent.

## What a further study would need

These are directions, not results; each would need its own pre-registration and a period nobody
has examined, which means data after November 2026 or forward paper trading.

- **Smaller contracts.** XSP, a tenth of SPX's size, would remove the granularity problem for
  index structures.
- **Fills inside the quoted spread.** Limit orders, for example, would need intraday quotes to
  model honestly. The friction table shows fill quality decides most of these structures.
