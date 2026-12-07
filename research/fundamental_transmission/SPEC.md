# Fundamental transmission (FTG-01): research protocol

The PO's mandate, received 2026-12-07 ("FTG-01 — Fundamental Transmission Discovery"): test
whether unexpected earnings information travels predictably along documented economic
relationships into other companies' analyst expectations and later stock returns. A personal
research project, not course work; the course's decisions (`TD`, `LD`, `WD`, `DEC`) and the other
studies' (`CR`, `ORD`) decide nothing here. Decisions are the `FT-nn` entries at the end.

This is an alpha-discovery experiment: no options, no sizing, no strategy. Its question is
whether a measurable information advantage exists and whether more research is justified.

**This file was written on 2026-12-07, before any revision or return outcome was computed** (the
LSEG and EDGAR pulls were still running). Sections 1 to 9 are the pre-registration; they change
only through a dated `FT` entry that says whether any outcome had been seen.

## 1. Question and verdicts

Each hypothesis in §8 gets exactly one verdict: **supported**, **unsupported** or
**insufficient data**, by the rule in §8.4. No threshold, horizon or sample rule is tuned after
outcomes are seen; a failing result is reported as it is.

## 2. Universe and sources

- **Names (fixed):** AAPL, MSFT, NVDA, AMD, AVGO, SWKS, QCOM, MU, AMAT, LRCX (`universe.py`):
  the FTG-01 probe's ten, chosen in 2026, so today's survivors (§10).
- **Benchmarks:** SPY (market); SOXX for the eight semiconductor names, XLK for AAPL and MSFT
  (sector).
- **LSEG** (`lseg_pull.py`, platform session): I/B/E/S quarterly actuals with report times,
  daily consensus (mean, standard deviation, count) for each name's FQ1 and FQ2, broker-level
  estimates with UTC timestamps, and daily split-adjusted OHLC plus unadjusted closes, 2016–Dec
  2026 (estimates from 2017). Fields and parameters are those the probe found working
  (`../ftg_data_probe/FEASIBILITY.md`).
- **SEC EDGAR** (`edgar.py`): every 10-K and 10-Q the ten filed from 2017-01-01 to 2026-11-30
  (the primary document, as filed), the filing lists (acceptance time, form, 8-K items) and XBRL
  company facts.
- **Not used:** LSEG's supply-chain fields (denied on the platform key, and the desktop session
  could not be opened on 2026-12-07: FT-02); news, transcripts and the events calendar (denied);
  option quotes (out of scope); any language model's knowledge of what happened later.

## 3. Relationships (`relationships.py`)

Relationships come **only** from the text of the filings, as filed, never from present-day
knowledge.

- **Evidence:** a sentence in filer F's 10-K or 10-Q that names another universe company C (an
  alias in `universe.py`, whole word, case-sensitive) and states a customer or supplier
  relationship by the keyword rules fixed in `relationships.py`. Each piece of evidence keeps:
  filer, counterparty, type (`customer`: C buys from F; `supplier`: C sells to F; `competitor`
  and `other` are kept but never used as links), the expected direction of transmission (+1 for
  customer and supplier links: good news for one is good news for the other), any revenue share
  stated in the same sentence (else **unknown**, never imputed), the fiscal period the filing
  covers, accession number, URL, acceptance time (UTC) and the passage itself.
- **Validity:** evidence is usable for an event only if its filing was accepted strictly before
  the event's announcement time. It lapses when F's next filing of the same kind is accepted (a
  10-K's at the next 10-K; a 10-Q's at the next 10-Q or 10-K), whether or not that filing repeats
  it; if F files no such filing, after 400 days (10-K) or 120 days (10-Q). A pair (source S,
  target T) is **linked** at time τ if any valid customer or supplier evidence between them, in
  either company's filings, holds at τ.
- **Exposure:** the most recent valid revenue share stated for the pair, recorded separately for
  the target's side (T sells to S: the share of T's revenue from S) and the source's side.
- **Rules are fixed before outcomes.** The keyword rules may be corrected only from the audit of
  passages (precision, DATA_QUALITY), before any outcome is computed; every change is logged.

## 4. Point-in-time rules

- Report times (`TR.EPSActValue.date`): US Eastern wall clock, localised to America/New_York and
  held in UTC. Analyst estimate times: UTC as given. EDGAR `acceptanceDateTime`: UTC (FT-03).
- **Consensus before an event:** the latest calculation date **strictly before** the event's ET
  date, for the absolute fiscal period being reported (rows matched by period, never position).
  No such row within 10 calendar days → the surprise is missing, never filled.
- **Splits:** I/B/E/S per-share values are restated to today's share basis, as are LSEG's
  default (split-adjusted) prices; surprises and revisions are ratios or are scaled by the
  adjusted price, so the two bases agree. Unadjusted closes give each split factor, checked
  against the known splits.
- **Restatement:** each I/B/E/S revenue actual is compared with the first value the company filed
  in XBRL for the same quarter; a gap over 1% is flagged and reported; a sample is audited.
- **Analyst estimates:** identical rows collapse to one; a broker with two different values at
  the same minute is ambiguous and skipped; a row with no value marks a stopped estimate. The
  estimates are used only if their value, time and broker columns line up row by row: at most 5%
  of named analysts under more than one broker within one answer (FT-05).
- **Guidance fields** are not used (rows of separately padded fields can't be joined by
  position: FEASIBILITY §2).
- No document, estimate or price dated after a decision time enters that decision. Missing data
  is flagged, never replaced with later data.

## 5. Source events and surprise

- **Events:** every quarterly report of the ten with an ET report date from 2018-01-01 to
  2026-11-30. Announcement time τ is the report time.
- **Standardized revenue surprise** (primary): z_rev = (A − M) / max(SD, 0.005·|M|), clipped to
  [−10, 10], where A is the I/B/E/S revenue actual and M, SD the consensus mean and standard
  deviation at the calculation date of §4. (SD missing: the floor alone.)
- **EPS surprise** (secondary, explanatory): z_eps = (A − M) / max(SD, 0.01·|M|), clipped to
  [−10, 10]; missing when the denominator is zero.

## 6. Targets and outcomes

- **Pairs:** each source event × each of the other nine names (the target).
- **Target fiscal period P:** the quarter after the target's latest quarter reported before τ
  (its next report; knowable at τ). The same absolute period throughout.
- **Sessions:** NYSE sessions (SPY's daily bars). s₁ is the first session whose 16:00 ET close is
  strictly after τ (and after every input, all of which are public by τ). s_h = s₁ + (h − 1).
- **Revision outcomes** (P's consensus, from the calculation date before τ, c₀, to the latest
  calculation date on or before s_h, c_h):
  - **revenue revision** R_rev(h) = M_rev(P, c_h) / M_rev(P, c₀) − 1 (primary);
  - EPS revision R_eps(h) = (M_eps(P, c_h) − M_eps(P, c₀)) / adjusted close on c₀ (secondary);
  - broker net revision ratio NRR(h): brokers whose latest revenue estimate for P in
    (τ, end of s_h] is above their last estimate before τ, minus those below, over the brokers
    with an estimate before τ (secondary).
  - If T reports P on or before s_h, c_h is capped at the last calculation date before T's report
    date and the pair is flagged `own_report`; if the cap is not after c₀, the outcome is missing.
  - Horizons: **5 sessions (primary)**; 1, 3, 10 (secondary).
- **Return outcomes:** entry at s₁'s close (split-adjusted), exit at the close h sessions later.
  Raw, market-adjusted (minus SPY's) and sector-adjusted (minus SOXX's or XLK's) returns.
  Horizons: **3 sessions (primary)**; 1, 5, 10 (secondary). Maximum favourable and adverse
  excursions from the highs and lows of the h sessions after entry, in the predicted direction.
- **Prediction:** sign(direction × z_rev); none when z_rev is 0. Signed return = prediction ×
  return.
- **Contamination (diagnostic only, never an exclusion rule):** T reported its own earnings, or
  filed an 8-K, between the source's last close before τ and the horizon's end. Results are shown
  with and without these pairs, but the verdict uses all pairs, since which events are
  contaminated is not known at entry.

## 7. Benchmarks (returns, 3 sessions; and the revision equivalents where they apply)

1. **Unconditional:** the target's mean market-adjusted return over the same entries, long only;
   and over every session in the period.
2. **Surprise without relationships:** all pairs, signed by sign(z_rev).
3. **Source's initial reaction:** signed by the sign of the source's market-adjusted return from
   its last close before τ to s₁'s close.
4. **Sector momentum:** signed by the sign of the target's sector ETF return over the 20 sessions
   ending at s₁.
5. **Historical correlation:** signed by sign(source reaction) × sign(correlation of the two
   names' daily returns over the 250 sessions ending before τ).
6. **Matched unlinked companies:** the same source event's unlinked targets, signed by
   sign(z_rev): the control for "is the documented link what carries the signal?".

## 8. Hypotheses and tests

Two-way cluster-robust standard errors by source event and by entry date (s₁); confidence
intervals from Student's t with (fewer clusters − 1) degrees of freedom; the effective sample
size reported is the number of distinct entry dates.

| ID | Hypothesis | Sample | Statistic (must be > 0) |
| --- | --- | --- | --- |
| **H1** (primary, fundamental) | Linked targets' consensus moves with the source's revenue surprise | linked pairs | slope b of R_rev(5) on direction × z_rev |
| H1b | …and more where the documented exposure is larger | linked pairs with a target-side revenue share | slope on z_rev × share |
| H2 | The link adds information beyond the surprise itself | all pairs | b₂ in R_rev(5) = a + b₁·z + b₂·z·L + b₃·L |
| **H3** (primary, returns) | Linked targets drift in the surprise's direction after entry | linked pairs | mean signed market-adjusted 3-session return |
| H4 | The link adds return information beyond the benchmarks | all pairs | b₂ in r_mkt(3) = a + b₁·z + b₂·z·L + b₃·L + c₁·reaction + c₂·momentum + c₃·corr×reaction |

(z = z_rev; L = linked; direction is +1 for every customer and supplier link.)

### 8.4 Verdict rule

- **Insufficient data** if the development or the validation period has fewer than **20**
  distinct entry dates among the hypothesis's eligible linked pairs.
- **Supported** if the statistic is positive with a 95% interval excluding zero in **both**
  development and validation, and the retrospective period's estimate is not significantly
  negative.
- **Unsupported** otherwise.

Secondary horizons, z_eps, NRR, raw and sector-adjusted returns, directional accuracy, means and
medians, quantiles, excursions, and the splits by year, source, target, bullish and bearish are
reported for interpretation and never change a verdict.

## 9. Periods

| Period | Source events | Use |
| --- | --- | --- |
| Development | 2018-01 to 2022-12 | estimates and diagnostics |
| Validation | 2023-01 to 2024-12 | chronological validation, the same tests once |
| Retrospective | 2025-01 to 2026-11 | a historical evaluation, **not** an untouched test |

The hypotheses have no fitted parameters: every period uses the same fixed definitions.
**Not pristine:** 2018–2026 earnings events of AAPL, MSFT, QCOM and the other names were already
examined by ORD (option-return discovery, 2026-12-04), and the author knows the market's history
in these years. Any finding needs prospective validation on events after 2026-12-07 before any
use.

## 10. Known limitations, fixed now

- **Universe:** ten large technology companies chosen in 2026, today's survivors, so the network
  is small and the results don't generalise beyond it.
- **Relationships:** only what filers chose to name in periodic filings; most customers are
  anonymous ("Customer A"), so the network is sparse and biased toward the largest, named links.
- **Timing:** daily bars only; the entry is the first close after the release, so the target's
  first reaction is not captured, by design.
- **Expected report dates** have no history (FEASIBILITY §3): contamination flags use realised
  dates and are diagnostics only.
- **Prices** are split- but not dividend-adjusted (a small bias across ex-dividend days).

## Decisions

Status `SETTLED` (PO, dated) or `ENG` (an engineering choice the PO may overrule).

### FT-01 · The research may contact LSEG and EDGAR · SETTLED (PO, 2026-12-07)

The mandate grants LSEG access and names SEC EDGAR as the relationship source. The PO approved
the full LSEG pull (actuals, consensus, prices: 24 requests; analyst detail: 376 requests,
~15–75 min by `--plan-only`) on 2026-12-07. EDGAR's documents need a declared contact
(`www.sec.gov/Archives` refuses a generic client name); the PO set `SEC_USER_AGENT` in the
gitignored `.env`, which the recipe sources and nothing prints. `data.sec.gov` is asked with a
generic name.

### FT-02 · The desktop session could not be opened · ENG (2026-12-07)

`just ftg-probe --part supply_chain --part events --part documents --session desktop` aborted
before any request: Workspace was not running (`OpenState.Closed`). LSEG's supply-chain,
events-calendar and filings fields stay untested on the desktop entitlement, and the study uses
EDGAR (§3) instead, as the mandate provides.

### FT-03 · EDGAR's acceptance time is UTC · ENG (2026-12-07)

The submissions API stamps `acceptanceDateTime` with a `Z`. Apple's results 8-Ks (item 2.02,
2023–2026) are accepted at 20:30Z in summer and 21:30Z in winter: 16:30 ET, Apple's release time.
So the stamp is UTC, as labelled.

### FT-04 · Committed results are derived only · ENG (2026-12-07)

As CORP's CR-11 and ORD's ledgers: raw LSEG values (consensus levels, broker estimates, actuals,
prices) stay in the gitignored cache and `results/local/`. The committed event-level CSVs carry
derived quantities only (standardized surprises, percentage revisions, returns, flags), and the
relationship evidence carries public SEC passages.

### FT-05 · The broker estimates are misaligned and not used · ENG (2026-12-07)

Found after the verdicts had been computed without the broker estimates (the build had run with
`--no-detail` while the pull finished); the change removes one secondary measure and can't change
a verdict (§8.4). The 376 windowed answers (`TR.RevenueEstValue` and `TR.EPSEstValue` with
`.date`, `.brokername`, `.analystname`, SDate/EDate) return their sub-fields in independent
orders: 12,523 of 12,751 named analysts (98%) appear under more than one broker within a single
answer, and nearly every (broker, minute) carries several values. Joining them by row would pair
estimates with the wrong broker and time (§4: never join by position). So the build checks the
alignment (`normalize.detail_aligned`, at most 5% of analysts under several brokers) and, failing
it, uses no broker estimate; the net revision ratio (§6) is missing, recorded in
`results/detail_check.json` and the report. A request shape that keeps the fields aligned (one
date per request, or one broker per request) would be a new LSEG pull, for the PO to approve.
