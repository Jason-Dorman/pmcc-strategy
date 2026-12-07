# Institutional flow alignment (IFA-01): screening protocol

The PO's mandate, received 2026-12-07 ("IFA-01 — Institutional Flow Alignment: Initial
Screening"): a lightweight exploratory screen of whether mechanically motivated institutional
flow proxies predict later equity returns. A personal research project, not course work; the
course's decisions (`TD`, `LD`, `WD`, `DEC`) and the other studies' (`CR`, `ORD`, `FT`) decide
nothing here. Decisions are the `IF-nn` entries at the end. FTG-01 stays closed.

**This is a screen, not strategy validation.** Its only output is whether any hypothesis merits
a more rigorous investigation (§9).

**This file was written on 2026-12-07, before any data for it was pulled and before any outcome
was computed.** Sections 1 to 9 are the pre-registration; they change only through a dated `IF`
entry that says whether any outcome had been seen.

## 1. Restrictions (from the mandate)

No new options downloads, no machine learning, no parameter grid search, no dashboard, no
production change. Every threshold below is fixed here, once; none is chosen by looking at
returns. No period is a pristine holdout: 2018–2026 were seen in CORP, ORD and FTG-01 and are
known market history (§8).

## 2. Data

- **Instruments:** SPY, QQQ, IWM (equity), AGG, TLT, IEF (bonds), VIX (`.VIX`, index), and the
  S&P 500 index (`.SPX`), pulled only to cross-check SPY's opens (§2.3).
- **LSEG** (`pull.py`, platform session; `just ifa-pull`): daily OPEN, HIGH, LOW, CLOSE
  (`OPEN_PRC`, `HIGH_1`, `LOW_1`, `TRDPRC_1`) and volume (`ACVOL_UNS`), split-adjusted (LSEG's
  default), from 2006-10-02 (a warm-up for §3's 20-session and month-end features) to 2026-12-04;
  unadjusted closes; ex-dates and gross amounts of every distribution (`TR.DivExDate`,
  `TR.DivUnadjustedGross`) from 2006; and fund launch dates (`TR.FundLaunchDate`) where LSEG
  answers. Each RIC spelling is asked; the one with the longest history is used. Raw answers are
  kept under the gitignored `data_cache/ifa/`, never overwritten. The existing CORP, ORD and FTG
  caches hold closes only (no opens), ETFs only from 2016–2017, and no AGG or IEF, so they can't
  serve this screen; CORP's S&P 500 closes are used only as a cross-check.
- **Coverage report** (`data.py` → `results/coverage.csv`): each instrument's documented
  inception, LSEG's launch date (if answered), first and last bar, bar count, and the sessions
  with a missing bar or field against the reference tape (§2.2).

### 2.1 Total-return adjustment

LSEG's bars are split-adjusted, not dividend-adjusted. For each distribution with ex-date `e`
(moved to the first session on or after it) and gross amount `D_e`, with `U` the unadjusted close
of the session before `e`:

    f_e = 1 − D_e / U_{e−1}
    P̃_t = P_t × Π_{e > t} f_e        (every price field P of session t)

so a holding from session `a`'s open to session `b`'s close earns every distribution with
`a < e ≤ b`, and none whose ex-date is the entry session itself (the open is already ex). VIX
and the S&P 500 index are not adjusted. Fixed after the pull showed them, before any outcome
(IF-02):

- Distributions sharing an ex-date (income and capital-gain components) are summed.
- A distribution already in LSEG's bars is skipped: one whose ex-date is a step in the ratio of
  unadjusted to adjusted close (LSEG adjusts some special distributions as capital changes).
- A distribution with no amount is not imputed. Outcome windows that span its ex-date
  (`a < e ≤ b`) are dropped and counted; features crossing it use the unadjusted change, and
  the count of affected sessions is reported.

### 2.2 Sessions

The reference tape is SPY's bars. It is checked against `configs/calendar_history.yaml` and
`configs/calendar.yaml` from 2014 and against CORP's S&P 500 closes from Dec 2007; a
disagreement is reported, not patched. A missing bar or field in any series drops only the
observations that need it, and each drop is counted.

### 2.3 Opens

Entry is at the open, so the open must be the regular-session open. Check: on each session, the
ratio SPY open / S&P 500 open against SPY close / S&P 500 close; sessions where they differ by
more than 0.5% are counted and reported. A large count is a data finding, reported, not fixed.

## 3. Common definitions

Sessions are indexed `t` on the reference tape. All prices are total-return adjusted (§2.1);
`O`, `C` are open and close. Features use SPY unless stated, and only closes up to and including
session `t`.

- **Forward return (the outcome):** `R_{t,h} = C_{t+h} / O_{t+1} − 1`, for horizon `h` ∈ {1, 3,
  5} sessions: the signal is known at the close of `t`, entry is at the next session's open, exit
  at the close of the `h`-th session held. Primary horizon `h = 1`.
- **Signed return:** `s_t · R_{t,h}` for a signal `s_t ∈ {−1, 0, +1}`; observations with
  `s_t = 0` are inactive.
- **Targets:** SPY (primary), QQQ, IWM. Signals are always computed from SPY (and AGG); the same
  signal is evaluated on each target.
- **One-session return** `rev_t = C_t / C_{t−1} − 1`; **momentum** `mom_t = C_t / C_{t−20} − 1`;
  **realized volatility** `σ_t = √252 · stdev(ln(C_k / C_{k−1}), k = t−19 … t)` (sample stdev);
  `VIX_t` its close.
- **Month-end** `ME`: the last session of a calendar month. `m(t)`: the last session of the month
  before `t`'s month.

## 4. Hypotheses and their signals

All thresholds `τ` are the **80th percentile of the feature's absolute value over development
signal dates** (2007–2017, §6), computed from the feature alone (never from returns). A signal
active 20% of development sessions is a fixed, untuned convention.

### IFA-A: portfolio rebalancing

A hypothetical 60/40 SPY/AGG portfolio reset to 60/40 at each month-end close:

    G^E_t = C^SPY_t / C^SPY_{m(t)},  G^B_t = C^AGG_t / C^AGG_{m(t)}
    w_t = 0.6 G^E_t / (0.6 G^E_t + 0.4 G^B_t),   d_t = w_t − 0.6
    s^A_t = −sign(d_t) if |d_t| ≥ τ_A, else 0

Rebalancing sells the overweight sleeve, so an equity overweight (`d > 0`) predicts a negative
equity return. A proxy for positioning, not observed positioning.

### IFA-B: volatility targeting

A portfolio holding `E_t = min(0.10 / σ_t, 1.5)` of equity (10% annualized target; the 150% cap
is the S&P 500 Daily Risk Control indices' convention, fixed, not varied):

    ΔE_t = E_t − E_{t−1}
    s^B_t = sign(ΔE_t) if |ΔE_t| ≥ τ_B, else 0

A cut in required exposure (`ΔE < 0`) is selling, predicting a negative return. "Beyond ordinary
volatility and momentum" is the regression in §5.2, which controls for `σ_t`, `VIX_t`, `mom_t`
and `rev_t`.

### IFA-C: month-end settlement pressure

The settlement cycle `k` in force: T+3 before 2017-09-05, T+2 from 2017-09-05, T+1 from
2024-05-28. A trade settles `k` business days later, so the last session whose trades settle by
month-end is the **deadline** `D = ME − k sessions` (`k` as in force on `D`). Business days are
taken as NYSE sessions; the settlement holidays that are NYSE sessions (Columbus Day, Veterans
Day) never fall within three sessions of a month-end in the sample.

    s^C_t = −1 if session t+1 is a deadline D, else 0

Investors raising cash for month-end sell through the deadline, so the deadline session's return
is predicted negative (entry at D's open, the signal known at the close before).

### IFA-D: flow alignment

    n_t = #{X ∈ {A, B, C} : s^X_t ≠ 0}
    s^D_t = sign(s^A_t + s^B_t + s^C_t) if n_t ≥ 2 and every active vote has the same sign, else 0

Agreement is not independence: §5.5 measures the proxies' correlations.

## 5. Measures

Each signal is evaluated for each target, horizon and period (§6).

### 5.1 Descriptive (on active observations)

Observation count and opportunities per year (active observations ÷ the period's years);
directional accuracy (`s·R > 0`) beside its baseline `p_long · P(R > 0) + p_short · P(R < 0)` on
the period's sessions; mean and median signed return; standard deviation, the 1st, 5th, 25th,
75th, 95th and 99th percentiles, the worst, and the 5% expected shortfall; by year (of entry);
long and short separately; and the mean net of round-trip costs of 5, 10, 25 and 50 basis points
(one round trip per observation).

### 5.2 Improvement over benchmarks

- **Unconditional:** `excess = mean(s·R) − (p_long − p_short) · mean(R)`, `mean(R)` over all the
  period's sessions; plus the always-long mean.
- **Momentum** `s = sign(mom_t)` and **reversal** `s = −sign(rev_t)`: their mean signed returns
  on the signal's own active sessions, and over all sessions.
- **The primary statistic, `b`:** over all the period's sessions,

      R_{t,h} = a + b · s^X_t + c₁ mom_t + c₂ rev_t + c₃ σ_t + c₄ VIX_t + ε

  `b > 0` is the hypothesized sign for every signal.

### 5.3 Uncertainty

- **Overlap:** Newey–West (Bartlett) standard errors with lag `L = h + 4` for `b`, and for means
  and accuracy on the time-ordered active observations (overlapping windows are within `h − 1`
  positions; the extra 5 lags allow for autocorrelation). Two-sided p-values, Student's `t` with
  `n − k` degrees of freedom.
- **Multiple comparisons:** the **primary family** is `b` for {A, B, C, D} × {SPY, QQQ, IWM} ×
  {1, 3, 5} × {four periods} = 144 tests, reported with Benjamini–Hochberg q-values. The **primary
  tests** are SPY, `h = 1`, development, for each of A–D: Holm-adjusted across those four. The
  **secondary family** (§5.4) gets its own BH q-values.

### 5.4 Secondary analyses (pre-declared, reported in full)

- **A-window:** IFA-A restricted to signals on the last five sessions of a month (`ME−4 … ME`),
  when monthly rebalancers act.
- **A-continuous, B-continuous:** §5.2's regression with `s^X` replaced by `−d_t` (A) or `ΔE_t`
  (B), each divided by its development standard deviation.
- **C-relief:** `s = +1` when `t = D` (long from the session after the deadline).
- **C deadline vs calendar:** over sessions `ME−4 … ME`, open-to-close return (`h = 1`) on
  dummies for the offset from month-end and a deadline dummy (`t+1 = D`); since `D`'s offset moves
  with the regime (−3, −2, −1), its coefficient is the settlement-specific effect beyond the
  calendar. Within one period the deadline sits at a single offset, so this regression is
  identified only across regimes: it alone is fitted over the whole sample, 2007–2026 (IF-02).
  Plus the mean return by offset `ME−5 … ME+3` within each regime, and the turn-of-month window
  (`ME … ME+3`).
- **A-IEF, A-TLT:** IFA-A with IEF or TLT as the bond sleeve (robustness; not used in §9).
- **D's increment:** each of A, B, C on its active sessions split into those where D is active
  (confirmed) and those where it isn't; and D's metrics beside each proxy's.

### 5.5 Feature correlations

Over development sessions, Pearson and Spearman correlations among `−d_t`, `ΔE_t`, the deadline
indicator, `mom_t`, `rev_t`, `σ_t` and `VIX_t`, and among `s^A`, `s^B`, `s^C`; and how often two
proxies are active together and agree, against the rate expected if they were independent.

## 6. Periods

| Period | Dates |
| --- | --- |
| Development | 2007-01-01 – 2017-12-31 |
| Evaluation 1 | 2018-01-01 – 2022-12-31 |
| Evaluation 2 | 2023-01-01 – 2024-12-31 |
| Evaluation 3 | 2025-01-01 – 2026-12-04 |

An observation belongs to a period only if its entry and exit sessions both fall in it (edge
observations are dropped). Each period is reported separately; none is pooled.

## 7. Outputs

`just ifa run` (from the cache only) writes `results/summary.json` (every number),
`results/REPORT.md` (the tables), `results/coverage.csv` and `results/correlations.csv`.
`FINDINGS.md` summarizes them, including every failure.

## 8. Limits known in advance

No period is out of sample in the strict sense: 2018–2026 is known history and was the sample of
the other studies. The flows are proxies built from public prices, not observed positions. SPY,
QQQ and IWM are highly correlated, so the three targets are not three independent tests. Opens
and closes are LSEG's consolidated values; no intraday or auction data checks them beyond §2.3.

## 9. Verdict rule

A hypothesis **merits a more rigorous investigation** if all three hold for SPY at `h = 1`:

1. development `b > 0` with Holm-adjusted p < 0.10 (§5.3's four primary tests);
2. `b > 0` in at least two of the three evaluation periods;
3. the development mean signed return net of a 10 bp round trip is positive.

A **weak lead** (named, not a merit): any primary-family test with development BH q < 0.10,
`b > 0`, and `b > 0` in at least two of the three evaluation periods for the same target and
horizon. Otherwise the hypothesis **does not merit** further work, and the findings say so.

## Decisions

- **IF-01** (2026-12-07, before any data was pulled): the protocol above. The existing caches
  lack opens and AGG/IEF, so a new daily pull of the seven instruments plus `.SPX` (no options)
  is made under the mandate's "obtain daily adjusted OHLCV history from 2007 onward".
- **IF-02** (2026-12-07, after the pull, before any outcome was computed; only coverage had been
  looked at): §2.1's three distribution rules. LSEG answered no amount for 27 ex-dates, all in
  2026–2027; it adjusts QQQ's bars for its 2014-02-27 and 2023-12-27 distributions; AGG and IEF
  list two or three components on some ex-dates. `TR.FundLaunchDate` was denied on the platform
  key, so inception dates are the issuers' (§2's coverage report says which is which). Also: the
  deadline-vs-calendar regression (§5.4) is fitted over 2007–2026, where alone it is identified;
  the period table's dates are entry and exit dates, as §6's text says.
