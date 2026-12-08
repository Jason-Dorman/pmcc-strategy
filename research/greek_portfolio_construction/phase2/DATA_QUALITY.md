# GPC-01 Phase 2: data quality

This file records what the data can and can't support, before any Phase 2 result is seen.
Part 1 is stage 0, the bounded LSEG probe the PO approved (GP-14). Part 2 is what Phase 1's
corrections found. The parts for the stage pulls are added as each stage runs.

## 1. Stage 0 (2026-12-08)

`just gpc2-pull` ran once. Its tally is in the gitignored `data_cache/gpc2/stage0/tally_*.json`:

| Part | RICs asked | Answered | API calls |
| --- | ---: | ---: | ---: |
| 0a Hourly depth | 60 | 40 | 60 |
| 0b Listings and steps | 828 | 666 | 369 |
| 0c Corporate actions | 24 | 24 | 2 |
| 0d Underlyings' hourly bars on `D` | 35 | 35 | 27 |
| 0e Adjacent condor wings | 199 | 146 | 88 |
| **All** | **1,146** | **911** | **546** |

- **Requests against calls.** The 546 calls carried 1,430 RICs in all: a RIC that doesn't answer
  in its batch is asked again alone, so it is counted twice. The calls are
  - one per batch, plus one per RIC that went unanswered.
  - In 0b, that was 207 asks of four RICs plus 162 solo re-asks: 369 calls.
- **Time:** 237 seconds, about 0.17 s per RIC carried. The calls were small (one to four RICs
  each), so this is slower per RIC than a full pull's batches of 25.
- **Size:** stage 0 asked 1,146 distinct RICs against the ~1,250 approved.

### 1.1 Hourly history: about the last 9 to 12 months only (0a)

One ATM call about two weeks from expiry, on SPY and on F, was asked daily and hourly on one
session 1, 2, 3, 6, 9, 12, 18, 24, 36 and 60 months back. The underlying's hourly bars were asked
on the same session.

| Months back | Session | Option daily | Option hourly bars | Underlying hourly bars (SPY / F) |
| ---: | --- | --- | ---: | --- |
| 1 | 2026-11-06 | yes | 10 | 17 / 10 |
| 2 | 2026-10-07 | yes | 8 | 17 / 10 |
| 3 | 2026-09-04 | yes | 8 | 17 / 10 |
| 6 | 2026-06-05 | yes | 8 | 17 / 10 |
| 9 | 2026-03-06 | yes | 8 | 17 / 10 |
| 12 | 2025-12-05 | yes | 0 | 0 / 0 |
| 18 to 60 | 2025-06-06 to 2021-12-07 | yes | 0 | 0 / 0 |

SPY and F answered identically.

- **Hourly bars stop between 9 and 12 months back,** for the options and for the underlyings
  alike. Daily bars answer at every depth asked, back to December 2021, and ORD's cache already
  holds daily option bars from 2017.
- **The limit looks like a rolling window.** If it is, the hourly bars for any given session go
  away about a year later. An hourly pull for the last year can't be repeated later.
- **What it means for `SPEC.md` §3.6:**
  - The hourly equivalents (A1h, A4h and the other `h` strategies) can't run over 2018 to 2026.
  - At most they could run over about March to November 2026 for Group A's names, if that window
    were pulled now, and on NVDA's cached 2026 window.
  - The daily adaptations are the only versions that can span the nine years.
- **Bars per session:** options have eight hourly bars on a full session (ten on the most recent
  sample). SPY's composite RIC has 17, because it trades outside regular hours, and F has 10.

### 1.2 Listings and strike steps (0b)

At the first session of each year, for each name, stage 0 asked four strikes of the stage's
expiry: one fine step below the centre to two above. It asked them on that one session only.

| Expiry kind | Names | Asks | Listed (any strike answered) | Measured step |
| --- | --- | ---: | ---: | --- |
| Weekly (the week's last session) | Group A, 2018 to 2026 | 60 | 60 | $0.50 for every name and year |
| Next monthly | 11 names, 2018 to 2026 every other year | 53 | 53 | $0.50 below about $150 (GLD $1 at $398); $1 for SPY, IWM, XSP |
| Third monthly (~75 days) | Group B | 28 | 28 | $1 throughout (no $0.50 strikes); SPY $5 in 2026, SOFI unclear in 2022 |
| ~180 days at 0.8 × spot | Group A | 33 | 26 | mostly $1, sometimes $2; 12 asks answered one strike or none |
| LEAP at 0.8 × spot | Group A | 33 | 28 | $1 to $3; 17 asks answered one strike or none |

- **Weeklies exist for all seven Group A names from 2018,** including F, T, PFE and INTC.
  SOFI's first weekly was answered on its first sampled session, 2021-06-14. W7's years don't need
  cutting.
- **Near the money, the guessed steps were right.** Whole-dollar strikes answered every time at
  weekly and monthly expiries. Half-dollar strikes missed on 2 of 452 asks.
- **At ~75 days, strikes are listed on whole dollars only.** The half-dollar asks all missed
  (36% of the asks), and whole-dollar asks missed 5%. The plan now uses a "mid" step class from
  60 to 150 days (`config.yaml`).
- **Far expiries are a caveat, not a finding.** At ~180 days and at the LEAP, 36% and 55% of the
  whole-dollar asks had no bar on the session asked.
  - That isn't proof the strike wasn't listed. Phase 1's cache holds F's Jan 2027 $12 and $13
    calls, yet both went unanswered on 2026-01-02.
  - A far contract can have no bar on a given session, perhaps because it wasn't quoted that day.
  - A full pull asks each contract over its whole life, so it would see any session that has a
    bar. The plan's high end asks the fine grid and counts these misses as extra calls.
- **T and PFE across their spin-offs.** Some far asks crossed T's 2022 and PFE's 2020 spin-off
  dates: T's 2022 LEAP and ~180-day, PFE's 2020 LEAP. They went unanswered under the standard
  root, which 1.3 explains.

### 1.3 Corporate actions: the old contracts move to an adjusted root (0c)

T's 2022-05-20 contracts and PFE's 2020-12-18 contracts were asked across each ex-date, ±14 days,
under the standard root and under the adjusted roots T1 and PFE1.

| Name | Ex-date | Standard root's first bar | Adjusted root's bars |
| --- | --- | --- | --- |
| T | 2022-04-11 | 2022-04-12 | the whole window, from 2022-03-28 |
| PFE | 2020-11-17 | 2020-11-18 | the whole window, from 2020-11-03 |

- **A contract listed before the ex-date is keyed under the adjusted root for its whole life,**
  its history before the ex-date included. The standard root names only contracts listed after.
- **The ex-dates are the cache's.** T's close falls from 24.14 to 19.63 on 2022-04-11, and its
  adjustment ratio jumps 1.324. PFE's ratio jumps 1.055 on 2020-11-17. `SPEC.md` §5.4 had 2022-04-08
  and 2020-11-13, which were the record or distribution dates; it now has the ex-dates.
- **For the pull:** a contract alive on an ex-date is asked under T1 or PFE1, and a contract
  listed after it under the standard root. The request count doesn't change.
- **Deliverable:** after the ex-date an adjusted contract delivers 100 shares plus the spin-off's
  shares. That is §5.4's rule, applied from the ex-date.

### 1.4 Phase 1's corrections (0d, 0e)

- **0d:** all 35 names' hourly bars on `D` = 2026-12-07 answered in Phase 1's spellings. XSP's
  hourly is the index, `.XSP`.
- **0e:** the two-pass wing search found the first listed strike beyond every S11 short, both
  sides, in all 34 names with a condor. It asked 199 RICs, 146 answered, and 73 hourly closing bars
  followed for those found.

## 2. What Phase 1's corrections found

Phase 1's own documents carry the details (`../SPEC.md` GP-21, `../results/summary.md`). The data
points are these.

- **P1-4, quote and price timing.**
  - The underlying's last trade in the 15:00 ET bar and its daily close differ by at most 0.09%
    (KRE), then 0.05% (PFE), and less for every other name.
  - Re-solving every contract against that last trade moves each name's median IV by at most 0.2
    vol points, and any one contract's by at most 1.2 points (KRE). No delta moves by more than
    0.013.
  - The timing mismatch Phase 1 carried was immaterial on `D`. It may not be on a volatile day.
- **P1-7, adjacent wings.**
  - S12's wing is now the first listed strike beyond the short on all 68 sides.
  - In 13 names S11 and S12 are the same, because S11's next z-level strike already is the
    adjacent listed strike.
  - Phase 1 had 14 such names and read the identity as a missing wing. In 13 it wasn't. XLY was a
    real gap: its S12 now uses the 112 put and 123 call, against S11's 110 and 125.
  - Contracts asked only as adjacent wings serve S12's wings and nothing else. Let into the chain,
    they had moved five condor shorts off the strikes the wings were found for, and changed seven
    S09 and S13 legs. Phase 1's other structures and measures are unchanged by P1-7: the only
    legs that differ from Phase 1's run are S12's in SPY, XLK, XLV, XLY, SMH and WMT.
- **P1-1, the reconciliation.** 12 of 565 rows break a check. They fall into three kinds, listed
  in `../results/summary.md`:
  - **Quote anomalies (3 rows).**
    - In XLI S10 and XLY S10, the credit at the mid exceeds the spread's width, which no consistent
      quotes allow.
    - WMT S12's mid credit is $93 on a $1 width.
    - At natural prices all three are debits.
    - A mid fill is not credible for these, and Phase 2 will meet the same thing in history.
      §3.1's quote filter doesn't catch it, so it is an open point for the PO (`SPEC.md` GP-22).
  - **A model artifact (6 rows: EEM S08, XLF S10, XLE S12, XLV S10, T S11 and S12).** For a
    spread in one expiry, the day-after stress loses a few dollars more than the width less the
    credit. Each leg keeps its own IV under a parallel shift, which can price a spread above its
    width. The payoff bound holds at expiry.
  - **A dividend artifact (3 rows: TLT, PFE and VZ calendars).**
    - Under the parallel +20% shock, the calendar loses more than its debit.
    - The model is European, and on these 4–6% dividend yields it values the deep-ITM back call
      below intrinsic. An American call is worth at least intrinsic, so the real loss is bounded
      by the debit.
    - P1-6's term-structure shocks break no row.
    - Phase 2 values American legs the same way, so §5.4's early-exercise rule matters for
      calendars on dividend payers.

## 3. Still open

- Whether the far-expiry gaps in 1.2 are unlisted strikes or unquoted sessions. A full pull of
  L180 and LEAP settles it, and its sidecars keep every miss.
- How deep LSEG's daily bars go for expired contracts before 2021. ORD's 2017–2026 cache suggests
  far enough, but stage 0 didn't test before December 2021.
- Whether LSEG's quotes are the NBBO (LDG §4.14), and the daily final quote's timing (GP-06).
  Neither changed.
