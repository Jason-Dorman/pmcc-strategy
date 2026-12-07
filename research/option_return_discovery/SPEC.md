# Option-return discovery (ORD): research protocol

The PO's mandate, received 2026-12-04 ("Autonomous Quantitative Strategy Discovery"): find a
demonstrably profitable, executable, systematic options strategy, judged by independently
reproducible backtests, or report that none was found. A personal research project, not course
work; the course's specs and decisions (`TD`, `LD`, `WD`, `DEC`) and CORP's (`CR`) decide nothing
here. Decisions are the `ORD-nn` entries at the end.

**This file was written before any option return in the new panels was computed.** Sections 1 to
8 are the pre-registration; they change only through a dated `ORD` entry that says whether any
result had been seen.

**Status (2026-12-04): finished. Verdict: NO VALIDATED STRATEGY FOUND.** The final test ran once,
on the three frozen finalists (C08, C18, C04), and none passed §7. 18 of the 30 configurations
were spent; the rest can't be judged on an unseen period. The account is in
[FINDINGS.md](FINDINGS.md), and the figures are in [results/REPORT.md](results/REPORT.md).

## 1. Question and verdict

Is there a configuration, chosen by chronological development and validation, whose final-test
results on data not used to choose it meet §7? The verdict is exactly one of
**CANDIDATE STRATEGY VALIDATED HISTORICALLY** or **NO VALIDATED STRATEGY FOUND**.

## 2. Data (`pull.py`, `just ord-pull`)

LSEG daily bars, 2018 to the last completed session (the probe, ORD-02, found no option history
before 2016–2017). Option fields: bid, ask, mid, last trade, open interest, implied volatility,
delta (sparse before 2023). All quotes are the final bid and ask LSEG reports for the day; never
claimed as the NBBO.

| Panel | Underlyings | Decisions | Contracts |
| --- | --- | --- | --- |
| `spx` | SPXW (European, cash-settled, PM) | each week's first session | Fridays ~9 and ~30 days out and the monthly ~60 days out; puts −10% to 0, calls 0 to +5% |
| `etf` | SPY, QQQ, IWM, TLT, GLD, XLE, XLF, EEM | weekly | ATM call and put and ±5% ~30 days out; ATM pair ~60 days out |
| `stocks` | ~90 S&P 100 members of early 2018 (`universe.py`) | the session after each monthly expiry | next monthly: ATM call, put, ±5%; following monthly: ATM pair |
| `events` | the same stocks | 5 sessions before each earnings report | ATM call and put of the first expiry after the report |

Also: stocks' and ETFs' unadjusted and split-adjusted closes; ex-dividend dates and amounts;
actual quarterly earnings report dates; S&P 500, its total-return index, VIX, VIX3M and 3-month
T-bills (CORP's cache). Raw quotes stay in the gitignored `data_cache/ord/` (CORP CR-11's
licensing rule applies); published results are aggregate.

**Known data limitations, fixed now:** the stock universe is reconstructed from memory, and eight
names that were acquired or restructured are left out (survivorship, `universe.py`); earnings
dates are the actual report dates, which are usually, but not always, announced weeks ahead (a
small look-ahead risk for the event family); only the strikes in the table were pulled, so a
strategy can't use any other.

## 3. Periods

| Period | Decisions | Use |
| --- | --- | --- |
| Development | 2018-01 to 2022-12 | feature analysis, strategy construction, accounting checks; any number of looks |
| Validation | 2023-01 to 2024-12 | each configuration run **once**; selection |
| Final test | 2025-01 to the last completed expiry (Nov 2026) | the frozen finalists, **once** |

- Purge: a trade is in a period only if it enters and exits inside it.
- Each period runs as its own fresh account.
- **Not pristine:** the S&P 500's options over all three periods were already examined by CORP
  (2026-12-04, SPXW verticals; its final test was 2025–2026). Any SPX finalist's final test is
  reported as "previously examined data". The ETF, single-stock and event panels have not been
  examined in this repository (the PMCC and wheel used QQQ, TSLA and NVDA, hourly, 2024–2026; QQQ
  is labelled the same way).
- Models learn only from trades that exited before the decision they inform (walk-forward,
  expanding window, refit each January); nothing from validation trains a model scored on
  validation, except as that window's own walk-forward allows.

## 4. Execution model

- **Decision** at day `t`'s close on `t`'s data only. **Entry** at the next session's closing
  quotes (a one-session delay): buy at the ask, sell at the bid. A leg without a two-sided quote
  (bid > 0, ask ≥ bid) that day leaves the whole order unfilled, recorded with its reason.
- **Fees:** $1.00 per contract per leg per transaction for equity and ETF options; $1.70 for
  SPXW (commission plus the index-option fee).
- **Exits:** equity and ETF options are closed at the quotes of the session before their expiry
  (no position is held into an exercise decision); SPXW settles at the S&P 500's close on the
  expiry (PM settlement) unless the rule exits earlier. A leg without a two-sided quote on its exit
  day exits on the next day that has one, or settles at intrinsic value at expiry.
- **Marks:** daily at liquidation value (longs at the bid, shorts at the ask), the last quote
  carried over a missing day (counted and reported).
- **Early exercise** (short American legs): a short call is assigned at the close before an
  ex-dividend date when its intrinsic value plus the dividend exceeds its ask; a short put is
  assigned when its ask is within $0.01 of intrinsic value. Assignment closes the leg at intrinsic
  value plus one stock trade at 2 bp.
- **Corporate actions:** no trade whose holding window contains a split (the unadjusted to
  adjusted close ratio changes) or a dividend of 5% of the price or more (special dividends adjust
  listed options).
- **Liquidity** (amended, ORD-05): per leg, at most the larger of 10 contracts and 10% of its
  open interest on the decision day.
- **Risk:** defined-risk structures only (no naked short option; delta hedging with the
  underlying is not used, since it leaves the loss unbounded). Integer contracts, never rounded up
  past a risk limit.
- **Money:** cash and fills in integer cents; estimates and marks as floats.

## 5. Accounts, sizing and benchmarks

- **Base account** $250,000; sensitivity at $50,000, $100,000 and $1,000,000.
- **Base risk:** each configuration states its per-trade maximum loss (a fraction of equity) and
  its cap on aggregate open maximum loss. Edge is measured unlevered (net P&L per dollar of maximum
  loss, per trade), apart from the account's results.
- **Scaled risk** (the financial objectives): the largest multiple in {1, 1.5, 2, 2.5, 3} of the
  base budgets whose validation maximum drawdown stays at or below 10%, chosen before the final
  test.
- **Benchmarks:** S&P 500 total return, 3-month T-bills, an SPY cash-secured at-the-money put-write
  (monthly), and each family's unconditional structure (its configuration without the signal).
- Cash earns nothing in the simulation, so the P&L is the options' alone, and Sharpe is an excess
  return Sharpe for an account whose cash earns bills. Bills are shown beside it.

## 6. Search budget and ledger

- **Budget: 30 strategy configurations**, across these research families:
  - F1, the index variance premium, conditioned (SPXW);
  - F2, term structure and forward variance (SPXW calendars);
  - F3, relative implied volatility across ETFs;
  - F4, the single-stock cross-section (IV against realized volatility, term slope, skew, a
    learned composite);
  - F5, earnings events (pre-announcement run-up; selling the event move);
  - F6, conditional directional and convexity exposure (SPXW spreads).
- A configuration is a complete rule: signal, structure, entry, exit, sizing. Any change to one,
  a parameter included, is a new configuration and counts against the budget. Each is written to
  `results/ledger.json` **before** its validation run, with its development results.
- Feature analysis on development data (rank correlations, sorts, model fits) isn't a
  configuration; it is recorded in `results/discovery.md`.
- The search stops when the budget is spent or a finalist passes §7. It is never extended to find
  a passing backtest.

## 7. Selection, final test and acceptance (fixed before any result)

- **Validation gate:** development net P&L > 0, and validation net P&L > 0, profit factor ≥ 1.15
  and Sharpe ≥ 0.75 at base risk.
- **Finalists:** up to three gated configurations, the highest validation Sharpe first; at most
  one per family. Frozen to `results/selection.json` (configuration, its hash and the code's)
  before the final test; the final test refuses to run on anything else.
- **Final-test acceptance**, every one required, for CANDIDATE STRATEGY VALIDATED HISTORICALLY:

| Criterion | Threshold |
| --- | --- |
| Closed trades | ≥ 50 |
| Net expectancy per trade | > 0 |
| Profit factor | ≥ 1.25 |
| Net P&L at doubled costs (§8) | > 0 |
| Net P&L without the best 5 trades (or best 5%, the larger) | > 0 |
| Block-bootstrap one-sided p-value of mean daily return | ≤ 0.05 / number of finalists (Holm) |
| Sharpe (scaled risk) | ≥ 1.0 |
| Maximum drawdown (scaled risk, liquidation marks) | ≤ 15% |
| CAGR (scaled risk) | ≥ 15% |
| Beats its family's unconditional structure on Sharpe and net P&L | yes |

- Also reported, not gating: the deflated Sharpe ratio over every configuration run on validation;
  annual returns; the T-bill and S&P 500 comparison; the account-size sensitivity.
- Nothing is changed after the final test is seen, and a changed rule's results are never called
  out of sample.

## 8. Cost and robustness tests (finalists, after freezing; never used to choose)

Doubled costs (each leg filled two half-spreads from the mid, fees doubled); optimistic fills at
a quarter-spread from the mid (reported, never relied on); a two-session delay; no best 5 trades;
account size; each year apart; the circular block bootstrap (21-session blocks, 10,000 draws,
seed 535) of daily returns and of trade P&L by entry month.

---

## Decisions

Status `SETTLED` (PO, dated) or `ENG` (an engineering choice the PO may overrule).

### ORD-01 · The research may contact LSEG · SETTLED (PO, 2026-12-04)

The mandate grants LSEG's history for this research. `probe.py` and `cli.py pull` contact it from
the PO's machine with the platform credentials in the gitignored `.env`. The PO approved the four
panels' pull (about 125,000 contracts, 2–7 hours by `--plan-only`) on 2026-12-04. The probe
(~3 min) and the underlying and reference pull (~4 min) had already run without a `--plan-only`
first, past CLAUDE.md's 2-minute rule; the PO was told.

### ORD-02 · What the probe found · ENG (2026-12-04)

`data_cache/probes/ord_probe_20261204T190802.json`:
- single-stock options answer daily from 2018 in the caret form, cents and an upper-case month
  letter; strikes of 1,000 or more in tenths with a lower-case letter (AMZN, GOOGL before their
  2022 splits); 91–100% of sessions two-sided at the money;
- `adjustments="unadjusted"` returns the prices of the day (AAPL 4.0× before its 2020 split); the
  default adjusts for splits only, not dividends;
- SPXW answers from 2017 and SPY from 2016; nothing from 2012–2014;
- ex-dividend dates and amounts answer (`TR.DivExDate`, `TR.DivUnadjustedGross`); quarterly
  earnings report dates need `Period=FQ0, Frq=FQ` with the date range (without `Period` they come
  back annual; that first file is kept as `earnings_fiscal_year_wrong_params.parquet`, unused);
  `TR.EventStartDate` is denied;
- moved listings keep their history under the current RIC (HON.O, EXC.O, WMT.O, META.O, RTX.N,
  GM.O, KHC).

### ORD-03 · The universe · ENG (2026-12-04)

`universe.py`: S&P 100 members of early 2018 from memory, minus TWX, MON, CELG, AGN, RTN, DWDP,
FOXA, WBA (acquired, taken private or restructured) and BRK.B; plus eight ETFs.

### ORD-04 · Models · SETTLED (PO, 2026-12-04)

"There are no ML restrictions for this": CLAUDE.md's no-ML rule doesn't apply to this research.
scikit-learn joins the research dependency group, for regularized linear, logistic and tree
ensemble models.

### ORD-05 · The open-interest rule · ENG (2026-12-04)

§4 first required open interest of 50 or more in every leg. On the development period's SPXW units
(seen: development unit returns only, before any configuration or validation run) it refused
25–40% of the ~30-day structures: a weekly listed a few weeks earlier often has an open interest in
the tens while it is quoted two-sided at a normal width. Open interest measures positions, not the
size a quote will fill. Now each leg may trade the larger of 10 contracts and 10% of its open
interest; the quoted spread already prices thin contracts.

### ORD-06 · Wings for the event panel · SETTLED (PO, 2026-12-04)

- **Seen first:** development-period event units only (2018–2022). Long at-the-money straddles
  across the announcement (E−1 to E+1) lost 12.7% a trade (t ≈ −6.5 across dates, negative in
  every year); the pre-announcement run-up (E−4 to E−1) lost 9.3%. No configuration had run.
- **Asked:** selling the event move needs defined-risk wings, which the panel lacked.
- **Outcome:** pull the ±6% and ±10% put and call wings of each event's contract
  (`--family eventwings`, 12,792 contracts by `--plan-only`, after the main pull), into
  `data_cache/ord/eventwings/`, loaded with the events panel.

### ORD-07 · A validation pass that saw no SPX data · ENG (2026-12-04)

- **Fault:** the cached SPX unit table (`data_cache/ord/derived/spx_units.parquet`) was built at
  15:25, while the pull was still writing 2023–2026, so it held 2018–2022 only. The first
  validation pass gave C04, C05, C08 and C17 zero trades, and C18 only C14's.
- **Fix:** `units()` now refuses a cached table that lacks a year its panel holds, and refuses to
  build from a panel with a gap. The partial table is kept, renamed
  `spx_units_partial_2018-2022.parquet`. The rebuilt table's 2018–2022 rows are identical to it,
  so every development result stands.
- **Ledger:** `cli void-val` set those five runs aside under `val_void`, with the reason, and they
  ran once more on the complete table. It voids only a run that made no trade, or a portfolio
  whose member was voided. A run that traded carried information and stands: C14's did.

### ORD-08 · The gate's profit factor when nothing lost · ENG (2026-12-04)

`_clean` stores an infinite profit factor as null, and the gate read null as 0. That failed C08's
validation (10 trades, none losing) against §7's "profit factor ≥ 1.15", which an infinite factor
meets. The gate now reads null with trades and a 100% win rate as infinite. The gates were
recomputed from the stored figures, with no run, and only C08's changed. The fix brings the code
into line with the pre-registered rule; it was found after the validation figures were seen, and
is recorded here for that reason.

### ORD-09 · One contract outgrew the risk budget · ENG (2026-12-04), not changed

- **Effect:** §5 sizes on per-trade risk, and an SPXW structure is one indivisible contract.
- **Seen:** after validation, the median ATM/+3% call spread risked about $3,400 in 2018, $5,600 in
  2023 and $8,600–10,100 in 2025–26, against C04's $5,000 (2% of $250,000). The −3%/−7% put spread
  outgrew C08's 7% the same way.
- **Consequence:** in validation C04 traded only when the spread was cheap (30 of 105 weeks). In
  the final test C04 made no trade, C08 one, and C18 nineteen.
- **Decision:** the configurations were not redefined. That would be a change made after
  validation was seen, and the budget rule (§6) forbids extending the search to rescue a
  candidate. The final test's $1,000,000 account, where one contract fits, shows what they would
  have done.
