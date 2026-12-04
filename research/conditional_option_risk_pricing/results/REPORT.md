# CORP backtest report

**Verdict:** S1 selected; on the final test it fails the economic-edge test and fails the financial-performance test.

Generated from `report.py`; every figure is read from the run. Hypothetical results from historical data, not a forecast; neither outcome authorizes live trading (CR-09).

## Data coverage

Primary instrument: **SPXW** (CR-13's rule). Share of weeks with all four candidates executable at the decision:

| Instrument | development | validation | final |
|---|---|---|---|
| XSP | 87.4% | 90.5% | 71.0% |
| SPXW | 90.8% | 83.8% | 90.0% |

## Development (2018 to 2022)

| Strategy | Net profit | CAGR | Max DD | Sharpe | Sortino | Profit factor | Trades | Expectancy | Win rate | Return on risk |
|---|---|---|---|---|---|---|---|---|---|---|
| B1 | $-25,092 | -1.0% | 6.7% | -0.35 | -0.44 | 0.74 | 114 | $-220 | 77.2% | -5.3% |
| B2 | $-11,823 | -0.5% | 6.7% | -0.17 | -0.24 | 0.87 | 117 | $-101 | 71.8% | -2.5% |
| B3 | $-41,967 | -1.7% | 9.5% | -0.60 | -0.74 | 0.67 | 117 | $-359 | 56.4% | -10.4% |
| S1 | $119,680 | 4.4% | 15.4% | 0.38 | 0.82 | 1.36 | 116 | $1,032 | 31.9% | 25.3% |
| S2 | $112,228 | 4.1% | 15.4% | 0.36 | 0.78 | 1.34 | 116 | $967 | 31.0% | 23.6% |
| S3 | $-14,949 | -0.6% | 4.2% | -0.41 | -0.54 | 0.61 | 33 | $-453 | 66.7% | -11.7% |

## Validation (2023 to 2024)

| Strategy | Net profit | CAGR | Max DD | Sharpe | Sortino | Profit factor | Trades | Expectancy | Win rate | Return on risk |
|---|---|---|---|---|---|---|---|---|---|---|
| B1 | $17,360 | 1.7% | 2.4% | 0.69 | 0.96 | 2.10 | 45 | $386 | 88.9% | 9.3% |
| B2 | $-54,698 | -5.6% | 12.6% | -1.60 | -2.06 | 0.29 | 43 | $-1,272 | 46.5% | -34.0% |
| B3 | $-25,969 | -2.6% | 7.0% | -0.91 | -1.25 | 0.50 | 34 | $-764 | 50.0% | -23.2% |
| S1 | $39,132 | 3.9% | 6.0% | 0.59 | 0.94 | 1.69 | 30 | $1,304 | 46.7% | 35.6% |
| S2 | $-8,992 | -0.9% | 6.1% | -0.15 | -0.21 | 0.84 | 27 | $-333 | 40.7% | -9.2% |
| S3 | $-4,432 | -0.4% | 3.0% | -0.29 | -0.43 | 0.66 | 11 | $-403 | 63.6% | -11.2% |

## Selection

**S1** (CR-08: highest validation Sharpe among S1 to S3 with positive net profit), frozen before the final test.

## Final test (2025 to 2026)

| Strategy | Net profit | CAGR | Max DD | Sharpe | Sortino | Profit factor | Trades | Expectancy | Win rate | Return on risk |
|---|---|---|---|---|---|---|---|---|---|---|
| S1 | $-62,792 | -6.8% | 13.4% | -0.89 | -1.25 | 0.37 | 36 | $-1,744 | 16.7% | -52.5% |
| B1 | $20,886 | 2.2% | 2.2% | 0.86 | 1.27 | 2.73 | 42 | $497 | 92.9% | 12.0% |
| B2 | $-7,919 | -0.8% | 4.5% | -0.32 | -0.41 | 0.82 | 43 | $-184 | 65.1% | -5.1% |
| B3 | $-13,581 | -1.4% | 5.2% | -0.46 | -0.59 | 0.73 | 39 | $-348 | 51.3% | -10.7% |

## Buy-and-hold and T-bills, same starting cash

| Period · series | Net | CAGR | Max DD | Sharpe |
|---|---|---|---|---|
| development · S&P 500 total return | $277,928 | 9.3% | 33.8% | 0.51 |
| development · 3-month T-bills | $33,295 | 1.3% | 0.0% | n/a |
| validation · S&P 500 total return | $292,564 | 26.0% | 9.9% | 1.86 |
| validation · 3-month T-bills | $54,023 | 5.3% | 0.0% | n/a |
| final · S&P 500 total return | $145,909 | 14.3% | 18.7% | 0.86 |
| final · 3-month T-bills | $39,825 | 4.1% | 0.0% | n/a |
| full span · S&P 500 total return | $1,083,175 | 13.8% | 33.8% | 0.77 |
| full span · 3-month T-bills | $138,438 | 2.8% | 0.0% | n/a |

## Acceptance (CR-09)

**Economic edge: FAIL**

| Criterion | Value | Target |  |
|---|---|---|---|
| Net expectancy | -1,744.222 | > 0 | fail |
| Net profit with doubled costs | -73,015.500 | > 0 | fail |
| Profit factor | 0.370 | >= 1.25 | fail |
| Net profit without the top five trades | -98,568.000 | > 0 | fail |
| Closed trades | 36 | >= 50 | fail |
| Bootstrap 95% lower bound, expectancy | -3,023.662 | > 0 | fail |
| Beats B1 to B3 on Sharpe and net profit | no | all three (CR-15) | fail |

**Financial performance: FAIL**

| Criterion | Value | Target |  |
|---|---|---|---|
| CAGR | -0.068 | >= 15% | fail |
| Sharpe | -0.889 | >= 1.0 | fail |
| Maximum drawdown | 0.134 | <= 15% | pass |

## Robustness (§11)

| Strategy | Net profit | CAGR | Max DD | Sharpe | Sortino | Profit factor | Trades | Expectancy | Win rate | Return on risk |
|---|---|---|---|---|---|---|---|---|---|---|
| doubled costs | $-73,016 | -7.9% | 15.4% | -1.37 | -1.69 | 0.20 | 31 | $-2,355 | 12.9% | -69.7% |
| adverse slippage | $-68,236 | -7.4% | 14.5% | -0.97 | -1.35 | 0.35 | 36 | $-1,895 | 16.7% | -54.6% |
| alternative instrument | $-6,241 | -6.7% | 13.3% | -2.26 | -2.68 | 0.00 | 18 | $-347 | 0.0% | -100.0% |

Monthly block bootstrap of net expectancy: $-1,744 a trade, 95% interval $-3,024 to $604 (18 months, 10,000 draws).

Without the five best trades: $-98,568.

14 to 21 and 45 to 60 DTE: not run; their chains aren't pulled yet.

## Expected against realized, by opportunity score (CR-10)

| Score | Trades | Expected / trade | Realized / trade | Realized return on risk |
|---|---|---|---|---|
| 5% to 10% | 9 | $301 | $-2,316 | -67.6% |
| 10% to 15% | 7 | $461 | $-1,674 | -49.9% |
| 15% to 20% | 4 | $669 | $-3,508 | -100.0% |
| 20% to 30% | 1 | $874 | $-3,186 | -100.0% |
| 30%+ | 15 | $4,461 | $-867 | -27.1% |

## By spread type, direction and side

| Kind | Trades | Net | Expectancy | Win rate |
|---|---|---|---|---|
| bear call credit | 4 | $-2,348 | $-587 | 50.0% |
| bull call debit | 30 | $-57,580 | $-1,919 | 10.0% |
| bull put credit | 2 | $-2,864 | $-1,432 | 50.0% |

| Direction | Trades | Net | Expectancy | Win rate |
|---|---|---|---|---|
| bearish | 4 | $-2,348 | $-587 | 50.0% |
| bullish | 32 | $-60,444 | $-1,889 | 12.5% |

| Credit | Trades | Net | Expectancy | Win rate |
|---|---|---|---|---|
| False | 30 | $-57,580 | $-1,919 | 10.0% |
| True | 6 | $-5,212 | $-869 | 50.0% |

## Activity (CR-10)

| Evaluations | Opportunities | Orders | Filled | Skipped: capital | Skipped: edge | Unfilled |
|---|---|---|---|---|---|---|
| 100 | 71 | 70 | 36 | 1 | 22 | 34 |

## Capital sensitivity (CR-04)

| Run | Net | CAGR | Max DD | Sharpe | Trades | Skipped: capital |
|---|---|---|---|---|---|---|
| S1 · SPXW · $500,000 · conservative | $-62,792 | -6.8% | 13.4% | -0.89 | 36 | 1 |
| S1 · SPXW · $500,000 · moderate | $-119,578 | -13.3% | 25.6% | -0.78 | 36 | 1 |
| S1 · SPXW · $500,000 · aggressive | $-273,623 | -33.9% | 57.1% | -0.77 | 36 | 1 |
| S1 · SPXW · $100,000 · conservative | $-212 | -0.1% | 4.0% | -0.01 | 8 | 52 |
| S1 · SPXW · $100,000 · moderate | $-18,633 | -10.2% | 19.6% | -0.87 | 30 | 14 |
| S1 · SPXW · $100,000 · aggressive | $-48,617 | -29.4% | 51.0% | -0.71 | 31 | 12 |
| S1 · SPXW · $250,000 · conservative | $-20,048 | -4.3% | 9.4% | -0.60 | 30 | 14 |
| S1 · SPXW · $250,000 · moderate | $-57,156 | -12.7% | 24.3% | -0.77 | 35 | 4 |
| S1 · SPXW · $250,000 · aggressive | $-130,996 | -32.1% | 54.8% | -0.74 | 36 | 1 |
| B1 · SPXW · $500,000 · conservative | $20,886 | 2.2% | 2.2% | 0.86 | 42 | 2 |
| B1 · SPXW · $500,000 · moderate | $41,772 | 4.3% | 4.4% | 0.85 | 42 | 2 |
| B1 · SPXW · $500,000 · aggressive | $120,124 | 11.9% | 11.8% | 0.88 | 42 | 2 |
| B1 · SPXW · $100,000 · conservative | $0 | 0.0% | 0.0% | n/a | 0 | 92 |
| B1 · SPXW · $100,000 · moderate | $0 | 0.0% | 0.0% | n/a | 0 | 92 |
| B1 · SPXW · $100,000 · aggressive | $20,886 | 10.4% | 11.0% | 0.84 | 42 | 2 |
| B1 · SPXW · $250,000 · conservative | $0 | 0.0% | 0.0% | n/a | 0 | 92 |
| B1 · SPXW · $250,000 · moderate | $20,886 | 4.3% | 4.4% | 0.85 | 42 | 2 |
| B1 · SPXW · $250,000 · aggressive | $59,272 | 11.7% | 8.8% | 0.99 | 42 | 2 |
| B2 · SPXW · $500,000 · conservative | $-7,919 | -0.8% | 4.5% | -0.32 | 43 | 2 |
| B2 · SPXW · $500,000 · moderate | $-19,284 | -2.0% | 10.2% | -0.36 | 43 | 2 |
| B2 · SPXW · $500,000 · aggressive | $-59,897 | -6.4% | 26.4% | -0.34 | 43 | 2 |
| B2 · SPXW · $100,000 · conservative | $0 | 0.0% | 0.0% | n/a | 0 | 91 |
| B2 · SPXW · $100,000 · moderate | $0 | 0.0% | 0.0% | n/a | 0 | 91 |
| B2 · SPXW · $100,000 · aggressive | $-7,919 | -4.2% | 21.3% | -0.25 | 43 | 2 |
| B2 · SPXW · $250,000 · conservative | $0 | 0.0% | 0.0% | n/a | 0 | 91 |
| B2 · SPXW · $250,000 · moderate | $-7,919 | -1.7% | 8.8% | -0.30 | 43 | 2 |
| B2 · SPXW · $250,000 · aggressive | $-38,088 | -8.3% | 25.5% | -0.52 | 43 | 2 |
| B3 · SPXW · $500,000 · conservative | $-13,581 | -1.4% | 5.2% | -0.46 | 39 | 3 |
| B3 · SPXW · $500,000 · moderate | $-32,365 | -3.4% | 13.1% | -0.41 | 39 | 3 |
| B3 · SPXW · $500,000 · aggressive | $-92,355 | -10.1% | 31.7% | -0.38 | 39 | 3 |
| B3 · SPXW · $100,000 · conservative | $0 | 0.0% | 0.0% | n/a | 0 | 90 |
| B3 · SPXW · $100,000 · moderate | $-1,704 | -0.9% | 1.8% | -1.37 | 1 | 89 |
| B3 · SPXW · $100,000 · aggressive | $-13,012 | -7.0% | 26.0% | -0.38 | 39 | 3 |
| B3 · SPXW · $250,000 · conservative | $-3,706 | -0.8% | 3.0% | -0.56 | 4 | 83 |
| B3 · SPXW · $250,000 · moderate | $-11,177 | -2.4% | 10.0% | -0.38 | 39 | 3 |
| B3 · SPXW · $250,000 · aggressive | $-45,005 | -9.8% | 30.2% | -0.40 | 39 | 3 |

## Whole span (2018 to the last session)

| Strategy | Net profit | CAGR | Max DD | Sharpe | Sortino | Profit factor | Trades | Expectancy | Win rate | Return on risk |
|---|---|---|---|---|---|---|---|---|---|---|
| S1 | $73,889 | 1.6% | 19.8% | 0.19 | 0.37 | 1.14 | 185 | $399 | 30.8% | 9.6% |
| B1 | $15,540 | 0.3% | 6.7% | 0.14 | 0.18 | 1.13 | 206 | $75 | 82.5% | 1.8% |
| B2 | $-75,464 | -1.8% | 17.0% | -0.61 | -0.82 | 0.64 | 199 | $-379 | 64.8% | -9.8% |
| B3 | $-74,112 | -1.8% | 15.2% | -0.60 | -0.76 | 0.67 | 190 | $-390 | 54.2% | -11.7% |

![Equity](equity_curve.png)

![Drawdown](drawdown_curve.png)
