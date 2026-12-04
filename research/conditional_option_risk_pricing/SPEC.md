# Backtest specification: Conditional Option Risk Pricing (CORP)

The PO's specification, received 2026-12-04. A personal research project, not course work. It is the
source of truth for everything under `research/conditional_option_risk_pricing/`; PO answers amend
it in the **Decisions** section at the end, which each change cites as `CR-nn`. The course's specs
and decisions (`TD`, `LD`, `WD`, `DEC`) decide nothing here.

**Scope:** use the repository strictly as a data acquisition and backtesting environment. No
dashboard, signal engine or production infrastructure. The site's results page was built and then
removed after the result (PO, CR-19); the results live in `results/`.
The deliverable is the financial results, not another implementation proposal: if the strategy
works, there is evidence to build it; if not, it is rejected.

## 1. Objective

Develop and backtest an options strategy that identifies discrepancies between the quoted price of an
option spread and its estimated real-world expected payoff. The strategy must:

- generate positive net options returns after realistic execution costs;
- support both bullish and bearish opportunities;
- have defined maximum losses;
- require minimal discretionary intervention;
- demonstrate profitability on historical data not used for strategy selection.

Do not optimize for directional accuracy or win rate in isolation. Optimize for net expectancy,
return on capital and drawdown.

## 2. Data requirements

Reuse the existing LSEG data acquisition client and `LSEG-DATA-GUIDE.md`.

| Parameter | Requirement |
| --- | --- |
| Backtest period | January 2018 – December 2026, through the latest completed session |
| Underlying warmup data | 2008 onward, if available |
| Primary instrument | XSP |
| Alternative instrument | SPXW, P.M.-settled contracts |
| Additional validation universe | SPY, QQQ, IWM |
| Frequency | Daily initially |
| Target expiration | 28–35 DTE |
| Evaluation frequency | Weekly |
| Option fields | BID, ASK, IV, delta, open interest, trade price |
| Underlying fields | Daily OHLCV |
| Additional data | VIX, VIX3M, Treasury rates |
| Contract information | Strike, expiration, multiplier, settlement convention |

- Prefer XSP: European-style, cash-settled, about one-tenth the size of SPX. This simplifies
  expiration accounting and eliminates early-assignment risk.
- If XSP's historical coverage is insufficient, use SPXW to test the economic hypothesis, but report
  its greater capital requirements separately.
- SPY, QQQ and IWM need separate early-assignment and physical-settlement handling. Do not assume
  they behave like cash-settled index options.
- Do not assume the existing equity option RIC builder supports index options. Verify this with a
  small data acquisition test first.

## 3. Strategy hypothesis

The options market prices future outcomes using risk-neutral probabilities, which incorporate risk
aversion, hedging demand, supply and demand, and other risk premia. We independently estimate a
real-world probability distribution from historical returns conditioned on current circumstances,
and compare that distribution's expected payoff against the actual executable price of an option
spread. The hypothesis is that some parts of the options surface may offer more favourable
compensation for risk than others. We do not assume every expensive option should be sold or every
cheap option bought.

## 4. The independent probability distribution

### Step A: forecast volatility

Daily log returns `r_t = ln(S_t / S_{t−1})`; exponentially weighted daily variance
`v_t = 0.94·v_{t−1} + 0.06·r_t²`, initialized from the first 60 available daily returns. For an
expiration `H` trading sessions away, `σ_H = sqrt(H·v_t)`. Do not tune the decay.

### Step B: historical standardized outcomes

For every historical observation `i`: `z_{i,H} = ln(S_{i+H} / S_i) / sqrt(H·v_i)`. Use only
observations whose forward windows completed before the current decision timestamp. Keep a rolling
ten-year history where available, with a minimum five-year warmup.

### Step C: the current terminal price distribution

`Ŝ_{T,i} = S_t · exp(z_{i,H} · σ_H)`: thousands of plausible terminal prices that keep history's fat
tails, asymmetry and extreme moves rather than assuming normal returns.

### Step D: conditional market information

Exactly two probability models:

| Model | Historical distribution |
| --- | --- |
| CORP-1 | All eligible standardized historical outcomes |
| CORP-2 | Conditioned on the current market state, shrunk toward CORP-1 |

For CORP-2 the market is **stressed** when both VIX > VIX3M and the underlying is below its 100-day
moving average; otherwise **normal**. With `n` the number of eligible historical observations in the
current state: `w = n / (n + 100)`, `P_final = w·P_conditional + (1 − w)·P_unconditional`. No other
regime classifications in the initial test.

## 5. Four candidate trades

On each weekly evaluation date, select an expiration 28–35 calendar days away, closest to 30 DTE.
Forecast expected move `M = S_t · σ_H`. Select the nearest listed strikes to the put strike
`S_t − 0.75M` and the call strike `S_t + 0.75M`. Width: $5 for XSP; $50 for SPXW. **Amended
(CR-17):** the nearest strike among those whose wing exactly one width farther out is also listed,
both legs quoted two-sided at the decision's close (the nearest executable pair). Evaluate:

- **Bull put credit spread**: sell downside insurance.
- **Bear call credit spread**: sell upside exposure.
- **Bear put debit spread**: buy downside exposure.
- **Bull call debit spread**: buy upside exposure.

The four candidates are both sides of the same two risk exposures; choose the one offering the best
estimated compensation rather than predetermining direction. Defined-risk verticals only; no naked
options.

## 6. Expected profitability of each trade

For every terminal-price scenario, each leg's expiration payoff: calls `max(S_T − K, 0)`, puts
`max(K − S_T, 0)`. Expected payoff of each spread across the distribution:

- debit spreads: `EV = E[payoff] − debit − fees`;
- credit spreads: `EV = credit − E[liability] − fees`.

`Opportunity Score = EV / Maximum Loss`, with maximum loss including applicable fees, both in dollars
at the contract multiplier. Prices: buy at the ask, sell at the bid; $1 per contract per leg per
transaction initially (commissions and exchange fees); additional slippage stress tests.

*Illustrative example (hypothetical, not a result):* a $5-wide put credit spread, credit $1.60 a
share, model liability $0.85: premium $160, maximum loss $342, expected profit +$73, expected return
on risk 21.3%; includes $2 entry fees, settlement fees may apply.

## 7. Entry and exit rules

| Rule | Initial configuration |
| --- | --- |
| Evaluation | First trading session of each week |
| Minimum estimated return on risk | 5% |
| Minimum estimated dollar profit | $5 per spread |
| Position selection | Highest opportunity score |
| Maximum new positions | One per evaluation date |
| Maximum concurrent positions | Four |
| Position risk | Maximum 1% of account equity (conservative; CR-04 adds two more) |
| Aggregate open risk | Maximum 4% of equity (conservative; CR-04) |
| Holding period | Until cash settlement |
| Stop loss | None beyond defined maximum loss |
| Profit target | None |
| Re-entry | Next scheduled evaluation only |

- **Amended (CR-04):** a $50,000 base XSP account, with $10,000 and $25,000 capital sensitivity runs;
  SPXW at ten times each. Three risk configurations (conservative, moderate, aggressive); only the
  conservative one selects the model. Modelling assumptions, not recommended amounts.
- Integer contracts. Never round a position up if that breaks the risk limit.
- **Execution timing (CR-05):** decide at the close of the week's first session from that close's
  quotes; the order fills at the next session's closing quote only if its credit is at least (debit
  at most) the decision's. Contracts and maximum quantity are frozen at the decision. Unfilled orders
  are recorded with their reasons. Never assume execution at a historical price already known when
  the decision was made.
- No dynamic exits in the initial version.

## 8. Backtests

| ID | Strategy | Purpose |
| --- | --- | --- |
| B1 | Unconditional bull put credit spread | Downside risk-premium benchmark |
| B2 | Unconditional bear call credit spread | Upside risk-premium benchmark |
| B3 | Unconditional iron condor | Direction-neutral benchmark |
| S1 | CORP-1 | Empirical probability-based selection |
| S2 | CORP-2 | Conditional probability-based selection |
| S3 | CORP-2, credit spreads only | Whether buying options adds value |

All in the same framework, with equivalent maximum-risk allocation and execution assumptions for the
benchmarks (CR-07: the same dynamic strike selection and widths, no EV filter). If the model can't beat a simple systematic strategy, its complexity isn't justified.

## 9. Validation methodology

| Period | Years | Use |
| --- | --- | --- |
| Development | 2018–2022 | Implement, verify accounting, assess coverage, find methodological errors |
| Validation | 2023–2024 | Select one of S1–S3 (CR-08's rule); freeze it |
| Final test | 2025–2026 | Evaluate the frozen configuration once, with no further optimization |

The model may update its historical distribution as observations arrive; the rules don't change.
Purge trades whose holding periods overlap the boundaries. If coverage is insufficient, report it
rather than moving the boundaries to favourable dates.

## 10. Performance metrics

The primary output is a financial performance report: net profit; total return; CAGR; maximum
drawdown on daily marked equity; Sharpe; Sortino; Calmar; profit factor; expectancy; win rate;
average win and loss with their ratio; worst trade, month and year; trades per month and year;
average and peak capital at risk; transaction costs (commissions and bid/ask); return on risk.

Mark daily equity at historical liquidation quotes where available. If they're missing, disclose the
gap; never present settlement-only drawdown as mark-to-market drawdown. Compare with SPY buy-and-hold,
Treasury bills and the three options benchmarks. Report each year separately (2020, 2022 and other
distinct environments).

**Added (CR-10):** return on capital actually risked; average capital utilization; cash balance and
idle capital; trade opportunities against completed trades; skips for insufficient capital apart
from skips for insufficient estimated edge, and unfilled orders with their reasons; estimated
expected profit against realized profit by opportunity-score bucket (does the model find better
trades, or only collect general market exposure?); and each of the four spread types apart.

## 11. Stress tests (after freezing; never used to pick a new winner)

Double transaction costs; an additional 5% adverse premium slippage; 14–21 DTE; 45–60 DTE; removing
the five most profitable trades; a monthly block bootstrap; bullish and bearish apart; credit and
debit apart; alternative instruments.

## 12. Acceptance criteria (set before seeing results; amended by CR-09)

Two categories, reported independently, on the final test of the frozen strategy.

**Economic edge**

| Metric | Minimum |
| --- | --- |
| Net expectancy | Positive |
| Net profit with doubled transaction costs | Positive |
| Profit factor | 1.25 |
| Net profit excluding the five most profitable trades | Positive |
| Closed trades | 50 |
| 95% block-bootstrap interval for net expectancy | Lower bound above zero |
| Benefit over the simpler benchmarks | Demonstrable |

**Financial performance**

| Metric | Target |
| --- | --- |
| CAGR | 15% or more |
| Sharpe ratio | 1.0 or more |
| Maximum drawdown | 15% or less |

A strategy may show positive expectancy without meeting the financial objective. Neither outcome
authorizes live deployment. If no S1–S3 configuration is profitable in validation, the result is
**NO VALIDATED STRATEGY** (CR-08); no winner is manufactured by further optimization.

## 13. Deliverables

```
research/conditional_option_risk_pricing/
├── SPEC.md
├── data_acquisition.py
├── data_validation.py
├── volatility_forecast.py
├── probability_distribution.py
├── spread_pricing.py
├── strategy.py
├── backtest.py
├── robustness_tests.py
├── results/
│   ├── all_trades.csv
│   ├── daily_equity.csv
│   ├── annual_performance.csv
│   ├── strategy_comparison.csv
│   ├── data_coverage.csv
│   ├── robustness_results.csv
│   ├── equity_curve.png
│   ├── drawdown_curve.png
│   └── REPORT.md
└── tests/
```

Every simulated trade carries its contract identifiers, historical entry quotes, fill assumptions,
forecast distribution summary, expected P&L, maximum risk and realized P&L. Preserve the PMCC, wheel,
live wheel and thesis code and workflows; reuse the data utilities without changing their trading
logic. Never commit credentials; check LSEG's licensing before committing historical market data to
the public repository.

Left out on purpose: machine learning, news sentiment, GEX, momentum, autocorrelation and DRIFT.

---

## Decisions

Status `ASK` (open, with a recommendation), `SETTLED` (PO, dated) or `ENG` (an engineering choice
the PO may overrule).

### CR-01 · The coverage probe comes first · ENG

`data_acquisition.py probe` (`just corp-probe`) asks LSEG, on daily bars only (hourly reaches back
about a year, PMCC DEC-07): the underlyings' and VIX/VIX3M/T-bill series' reach from 2008; and for
sample expiries (the first Friday of February and August each year from 2018, and the third Friday
too for XSP), which RIC spelling answers for XSP, SPXW, SPY, QQQ and IWM, then whether the
at-the-money pair and a §5-shaped spread pair (~4% out, at the spec's width) carry a two-sided quote
on the entry day and each session to expiry. It reuses the repo's session and batched fetch, so an
outage writes nothing. Raw option quotes stay in the gitignored `data_cache/`.

### CR-02 · The research code is a package beside `pmcc` · ENG

`research/` is importable from the root (`python -m research.conditional_option_risk_pricing…`). It
reuses `pmcc.data` (session, fetch, provider port) and never imports `lseg.data` or `pandas` itself.
`pytest` and `pyright` include it, so `just check` covers it.

### CR-03 · This research may contact LSEG · SETTLED (PO, 2026-12-04)

`data_acquisition.py` (the probe and the pull) joins CLAUDE.md › LSEG access, from the PO's machine,
with the platform credentials in the gitignored `.env` or a signed-in Workspace.

### CR-04 · Capital and risk configurations · SETTLED (PO, 2026-12-04)

- **Asked:** 1% of $25,000 is $250, but a $5-wide XSP credit spread risks about $300–450 (the
  spec's own example, $342), so at $25,000 the credit spreads and B1–B3 could never trade.
- **Outcome:** XSP accounts $50,000 (base), $10,000 and $25,000 (sensitivity); SPXW accounts ten
  times each ($500,000, $100,000, $250,000), so the same rules bind identically. Three risk
  configurations, each per position / aggregate open: **conservative** 1% / 4%, **moderate**
  2% / 8%, **aggressive** 5% / 20%. Only conservative selects the model; the others measure
  capital-allocation sensitivity. Skips for insufficient capital are reported apart from skips for
  insufficient estimated edge.

### CR-05 · Execution on daily bars · SETTLED (PO, 2026-12-04)

Decide at the close of the week's first session, from its closing quotes. The order fills at the
next session's closing quote (buy at the ask, sell at the bid) only if the spread's net credit is at
least, or its net debit at most, the decision's. The contracts and the maximum quantity are frozen
at the decision; the fill is checked against the risk limits again at its own prices, and nothing is
substituted with the execution session's information. Unfilled orders are recorded with their
reasons.

### CR-06 · Selection when the best candidate can't trade · SETTLED (PO, 2026-12-04)

The highest score among the candidates passing §7's minimums (5% return on risk, $5). If that one
can't be sized, no trade that week; no fall-back to the next.

### CR-07 · Benchmarks B1–B3 · SETTLED (PO, 2026-12-04)

The same dynamic strike selection (§5's `S_t ± 0.75M`, nearest listed) and widths as the
candidates, which does not mean the same absolute strikes every week. Entered without the EV filter,
under the same execution, sizing, fees and aggregate risk limits. The iron condor's maximum risk is
the wider wing's width less the total net credit, plus fees.

### CR-08 · Model selection · SETTLED (PO, 2026-12-04)

The highest validation Sharpe among S1–S3 with positive validation net profit, under the
conservative configuration; none profitable → **NO VALIDATED STRATEGY**. The selection is frozen
before the final test is evaluated, and no parameter changes after it is seen.

### CR-09 · Acceptance in two categories · SETTLED (PO, 2026-12-04)

Economic edge and financial performance, reported independently (§12 as amended).

### CR-10 · Additional reporting · SETTLED (PO, 2026-12-04)

§10's added list. The expected-against-realized comparison by score bucket is the key one.

### CR-11 · Periods, fees, licensing, charts, page, process · SETTLED (PO, 2026-12-04)

- **Periods:** each of development, validation and final test runs as its own fresh account; no
  entry whose expiry crosses the period's end (the purge).
- **Fees:** $1 per contract per leg at entry; nothing at cash settlement.
- **Licensing:** raw quotes, trade-level quote records and other possibly restricted LSEG data stay
  local (gitignored) unless redistribution is explicitly permitted. Published results are aggregate
  and derived. So `all_trades.csv`, which carries each trade's contracts and quotes, stays local
  (gitignored); the committed results are the daily marked equity (account values only), the
  aggregate tables, the charts and REPORT.md.
- **Charts:** matplotlib, in a research-only dependency group, for §13's PNGs.
- **Page:** one route linked in the site's nav: the verdict, the strategy comparison and annual
  tables, equity and drawdown charts, coverage and the stress tests. No dashboard polish.
  **Superseded by CR-19:** the page was removed.
- **SPY, QQQ, IWM:** last, as §11's "alternative instruments", after the XSP/SPXW results.
- **Process:** this file holds the research's decisions; no BUILD-PLAN items; CLAUDE.md and the
  README get command rows only.

### CR-13 · The probe's result, the pull, and the primary instrument · ENG (2026-12-04)

- **Probe** (`data_cache/probes/corp_probe_20261204T170518.json`): LSEG's daily history reaches
  Dec 2007 for the S&P 500, `.XSP`, VIX, VIX3M, SPY, QQQ, IWM and the 3-month T-bill
  (`US3MT=RR`, `MID_YLD_1`); `.VXV` and `.IRX` don't answer. Expired options answer daily from
  2018 for every instrument, in the caret form with an upper-case call letter: XSP and the ETFs
  as the equity builder spells them (strike in cents), SPXW with a lower-case month letter and
  the strike in tenths. XSP's early-2018 quotes are thin (legs without a bid, placeholder 10.00
  asks, 55–73% of sessions two-sided on the sampled legs); from mid-2018 they are as complete
  as SPXW's (98–100%). `DELTA` is populated only in recent years; IV and open interest
  throughout. The strategy uses neither.
- **Pull** (`pull.py`, `just corp-pull`): for each week's first session, the expiry is the first
  session 28 to 35 days out, nearest 30 and a tie earlier, whose at-the-money call has a bar on
  the decision; then every strike in a band around §5's targets, on the instrument's step (XSP
  $1, SPXW 5 points), padded enough that the band can't change §5's choice. Daily bars from the
  decision to the expiry. The fetch parameters are in `config.yaml`'s `pull` blocks.
- **H** counts the S&P 500 tape's sessions after the decision through the expiry. The calendar
  is known in advance, so this isn't look-ahead (the two unscheduled closures in the span, Dec 5
  2018 and Jan 9 2025, were announced days ahead).
- **The primary instrument**, fixed before any backtest result: **XSP if, in every period, at
  least 90% of its weeks have all four candidates executable at the decision's quotes;
  otherwise SPXW**, with the other run as §11's alternative instrument (`data_validation.py`).

### CR-14 · Cash and the risk-free rate · ENG (2026-12-04)

Cash earns nothing in the simulation, so the P&L is the options' alone (§1: "net options
returns"). Sharpe and Sortino are computed on those returns, which equals an excess-return ratio
for an account whose cash earns T-bills. T-bills are reported beside them as the hurdle.

### CR-15 · "Demonstrable benefit over the benchmarks" · ENG (2026-12-04)

§12 doesn't define it. Fixed before any result: the selected strategy's final-test Sharpe
**and** net profit both exceed each of B1 to B3's, at the same account and risk configuration.

### CR-16 · Smaller engineering choices · ENG (2026-12-04)

- **Strike ties:** the nearest listed strike to a target; a tie goes farther out of the money.
- **Marks:** a credit spread at what it costs to buy back (inner at the ask, wing at the bid), a
  debit spread at what it fetches (inner at the bid, wing at the ask), clamped to [0, width]. A
  day without a two-sided quote on a leg carries the last mark, counted stale and reported.
- **Settlement:** at the index's close on the expiry date (PM settlement: `.SPX` for SPXW,
  `.XSP` for XSP).
- **Stress costs:** doubled costs move each leg two half-spreads from its mid and double the
  fee; slippage lowers the realized credit 5% (raises the debit 5%) after the fill's limit check.
- **The bootstrap** resamples whole entry months, 10,000 draws, seed 535; the statistic is the
  mean P&L a trade.
- **Final-test reporting:** only the selected strategy and B1 to B3 run on the final period;
  S1 to S3 not selected aren't shown there.
- **Money** in the account is integer cents; estimates (EV, scores) are floats.

### CR-17 · The nearest executable pair · SETTLED (PO, 2026-12-04)

- **Asked** (on the development period's coverage, before any validation or final-test run):
  §5's "nearest listed strike" often has no listed wing exactly one width away (SPXW lists 5-point
  strikes near the money but only some farther out: 4810 but not 4860), or its wing has no bid
  (common on XSP). Taken literally, 23–63% of SPXW's weeks and 11–44% of XSP's lost some
  candidates. The options: the nearest executable pair; the nearest listed pair; the literal
  rule; or the nearest wing at a varying width.
- **Outcome:** the nearest executable pair (recommended): the inner strike nearest the target
  among those whose wing exactly one width farther out is listed, both legs two-sided at the
  decision's close. The width stays exactly $5 or $50, and only the decision's own quotes are
  used. The same rule for S1 to S3 and B1 to B3 (`strategy.nearest_pair`).
- CR-13's coverage measure counts weeks with all four candidates executable under this rule.

### CR-18 · The run, and what changed after the final test · ENG (2026-12-04)

- **The run** (`just corp-run`, 2026-12-04, from the cache pulled that day through Dec 3 2026):
  primary SPXW by CR-13's rule (XSP's final-period coverage 71% < 90%); **S1 selected and frozen**
  (`results/selection.json`) before the final test; on the final test S1 fails both CR-09
  categories. The figures are in `results/REPORT.md`.
- **Changed after the final test was seen, presentation only:** T-bills' Sharpe, Sortino and
  Calmar now read n/a (a near-riskless series' ratio is meaningless), and a drawdown of zero prints
  0.0%, not −0.0%. No rule, threshold, selection or trade changed; the re-run reproduced the
  frozen selection (the guard refuses a different one).

### CR-19 · The results page is removed · SETTLED (PO, 2026-12-04)

The strategy failed its final test, and the PO doesn't want it on the site permanently. The
`#/corp` page, its home tile and nav entry, its colour roles, `pmcc export`'s `corp.json` (its
model, index field and schema) and their docs and tests are removed, back to their state before
commit 73fab08. `report.py` no longer writes `corp.json`. The research code, `results/` and this
spec stay as the record of the result.

### CR-12 · Priority · SETTLED (PO, 2026-12-04)

1. Verify data availability. 2. Acquire and validate. 3. Build the backtester. 4. Run development and
validation. 5. Freeze the selection. 6. Run the final test. 7. Run robustness and capital
sensitivity. 8. Publish the page. Nothing on production execution, dashboard polish or new strategy
families until financial results exist.
