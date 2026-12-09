# GPC-01 Phase 2: data quality

This file records what the data can and can't support. Part 1 is stage 0, the bounded LSEG
probe the PO approved (GP-14). Part 2 is what Phase 1's corrections found, and how GP-23 changed
it. Parts 3 to 5 are the hourly window, step 1 and stage T (GP-23 §3, §4; GP-25), each written
after it ran. Part 6 counts the gaps the runs met (GP-23 §6), from `just gpc2 run`.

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
- **After GP-23 (American stress, net settlement), 14 of 565 rows break a check**
  (`../SPEC.md` GP-23):
  - the three calendar breaks below are gone: the American tree never values the deep-ITM back
    call below intrinsic;
  - the three quote anomalies remain (flagged, not rejected: GP-23 §2);
  - the six cross-strike breaks remain, moving by cents: each short leg's own IV sits above its
    long neighbour's (XLF's $55 put at 21.0% against its $54.5 at 18.2%), and a parallel shift
    keeps that gap, so the spread is priced above its width before expiry. It is an IV
    inconsistency between strikes, not an exercise effect;
  - five new breaks of $0.04 to $0.18 (XLY S09 and S11, XLU S11 and S12, XLV S12), a day after
    −30%: the European model's below-intrinsic deep-ITM puts had hidden them.
  - Phase 1's group counts became 77 E, 271 I, 170 H and 47 U (from 65, 161, 292 and 47): the
    122 rows GP-21's gross rule had moved to H left it.
- **P1-1, the reconciliation, before GP-23.** 12 of 565 rows broke a check. They fall into three kinds, listed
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

## 3. The hourly window (GP-23 §3; pulled 2026-12-08)

- **What was asked:** Group A's W7 band (the original wheel's weekly puts and calls) and L180
  band (the original PMCC's ~180-day longs), at every week-open from each name's first hourly
  session: 7,450 contracts (W7 6,323, L180 1,127), daily bars first, then hourly bars for the
  contracts that answered. Plus each name's hourly underlying bars.
- **The earliest hourly bar** is 2025-12-08 for all seven names: exactly a year before the pull.
  LSEG keeps a rolling year, so each day's delay would have lost a session. The bounded probe
  (2025-10-01 to 2026-04-01, every second week) found nothing earlier. Its 2026-03-30 sample
  asked Wednesday-dated weeklies, which only TLT lists; the window's start doesn't depend on it.
- **Against the provisional ~4,000 RICs:** 7,450 contracts. The expansion is the PO-directed
  earlier start (December 2025 rather than March 2026) and INTC's volatile 2026, whose bands
  are wide (1,684 of the 5,968 contracts held). It was judged consistent with the approval, not
  a material expansion, and the pull went ahead.
- **What came back:** 5,968 contracts answered (80%), each with daily and hourly bars: 596,071
  daily and 1,796,555 hourly rows, 6.0 MB. 3,082 API calls (the estimate was about 1,800: each
  miss is asked again alone), 15,984 RICs in them, 3 retried calls, 94 answered only in the
  other caret spelling, 2,395 seconds. Transient TLS time-outs were retried and lost nothing.
- **The misses (1,482) are mostly strikes never listed:**
  - 1,038 are INTC half-dollar strikes: the fine grid asks them, and INTC lists whole dollars
    over most of its 2026 range;
  - 349 are unexpired far-dated strikes (L180 longs expiring after the pull) off the listed
    grid, 287 of them INTC's;
  - 95 others, at the edges of the bands.
- **Hourly against daily** (`results/hourly_reconciliation.csv`): on the same contracts and
  sessions, the last hourly bar's quote is the daily bar's final quote. Across the seven names,
  85,201 of 85,686 contract-sessions (99.4%) have their last bar ending at 16:00:
  - F, INTC, PFE, SOFI and T: median mid difference 0, the hourly mid inside the daily spread
    99.4% to 99.9% of the time;
  - XLF: median difference $0.009, inside 99.3%;
  - TLT: median difference $0.008, inside only 75.5%. The daily quote may be a later one: some
    ETF options trade until 16:15, after the last hourly bar ends. Not confirmed with LSEG.
  - The rest (485 contract-sessions) end earlier, when the contract stopped quoting; those
    can differ by dollars (INTC's single 15:00 case by $4.50).

  The daily bar's "close" quote is the 16:00 quote, as GP-13 assumed, except possibly TLT's.
- **What it doesn't hold:** the calls W-C3 needs above the band after an assignment (the cost
  basis can sit above the W7 band's top). Stage T asks those (§5).

## 4. Step 1: M30P, M30C, Q90 and H90 (GP-23 §4; pulled 2026-12-08)

- **The plan, shown before the pull:** 50,348 contracts across the four stages (M30P 17,339,
  M30C 22,972, Q90 11,721, H90 1,742), of which 3,606 were reused from ORD's cache (standard
  roots only) and 46,742 asked, 35 of them under T's and PFE's adjusted roots; 1,248 request
  windows; about 3,500 calls before misses; 31 MB; 47 to 156 minutes. Within the approved
  45,068 to 50,378 RIC requests.
- **What came back:** 42,799 contracts answered (91.6%), 10.8 million daily rows, 31 MB; with
  the reused 3,606, 46,405 contracts. 6,407 API calls carrying 50,683 RICs, no retried calls,
  70 minutes. The calls exceed the approval's ~5,500 to 5,600 because each miss is asked again
  alone (3,943 misses); the RIC requests, rows, storage and time are within it.
- **By year** (asked → answered): 2018 3,093 → 3,078; 2019 3,223 → 3,187; 2020 6,304 → 5,847;
  2021 4,668 → 4,490; 2022 5,754 → 5,499; 2023 4,334 → 4,244; 2024 4,877 → 4,558; 2025 6,777 →
  6,161; 2026 7,712 → 5,735. Wide bands in 2020, 2025 and 2026 (the crash, the tariff shock,
  GLD's and INTC's 2026 moves) asked more strikes, and more of them unlisted.
- **The misses are strikes off the listed grid,** not lost data:
  - 2,592 are half-dollar strikes the fine grid asks where only whole dollars list;
  - 980 are whole-dollar strikes where wider steps list (GLD's $5 steps far from the money,
    for example);
  - 1,977 of all the misses are 2026's: 890 of them GLD's and 783 INTC's;
  - 371 are unexpired contracts (expiring after the pull) at the same off-grid strikes. The
    unexpired spelling works: 122 unexpired GLD contracts and 184 SPY ones answered.
- **The spin-off roots:** 16 T1 and 19 PFE1 contracts answered, for the positions open across
  the ex-dates (2022-04-11 and 2020-11-17). From each ex-date only the standard root is used.
- **By name** (contracts held): SPY 11,670, XSP 6,889, IWM 5,911, GLD 3,957, TLT 3,660, INTC
  3,222, XLF 1,897, PFE 1,797, SOFI 1,412 (from June 2021), T 1,351 and F 1,033.

## 5. Stage T: the cost-basis calls (GP-23 §3, GP-25; pulled 2026-12-08)

- **Why:** after an assignment, A1's and A1h's W-C3 sell no call below the cost basis, and the
  basis can sit above the W7 band's top. The runs' own data-gap weeks name the calls missing:
  each week's expiry, from the basis up to three listed steps past it (W7's `min_steps`).
- **Rounds:** each round asks what the last run's gap weeks need and nothing already held or
  already missed (`hourly.held()` reads the misses back from the sidecars).
  - r1: 1,130 contracts asked, 760 answered (daily and hourly bars), 763 calls carrying 2,364
    RICs, no retries, 398 seconds.
  - r2: 136 contracts asked, none answered, 153 calls, 38 seconds. All 136 were r1's SOFI
    misses asked again: `held()` didn't yet read the misses back. Fixed before r3, and pinned by
    a test.
  - r3's plan: 0 contracts. Stage T has converged.
- **In total:** 1,266 contract requests (1,130 distinct), 760 answered, 916 calls.
- **The misses (370) are calls at strikes never listed:** SOFI 229 (158 half-dollar, 71 whole
  dollar where wider steps list), INTC 87 (85 half-dollar), TLT 34 and T 20 (all half-dollar).
- **What is left:** 204 gap weeks across A1's and A1h's runs, each one a week whose only
  eligible call is at an unlisted strike. They're logged as data gaps (`local/gaps.csv`), not
  filled. This is part of the hourly window's scope (§3): together the two pulls asked 8,580
  contracts against the provisional ~4,000.

## 6. Gaps in the runs (GP-23 §6)

Counted from the runs' own events (`results/local/gaps.csv`, every variant; the figures here are
the natural, next-session runs; `results/summary.md` §8 has them by strategy and year).

- **By kind** (1,298 events): `data gap` 632 (no selectable contract at a decision),
  `beyond the band` 263 (the rule's contract lay past what step 1 asked; SPEC GP-25 › The band's
  edge), `mark rejected` 184 (a day's mids outside the side's possible values), `exit not
  executable` 98, `no executable quote` 48 with as many `quote rejected` (an entry priced
  outside its payoff at both its level and natural), `entry dropped` 25 (a frozen entry never
  quoted before the next decision).
- **By year:** 2018 148, 2019 94, 2020 184, 2021 114, 2022 157, 2023 143, 2024 154, 2025 144,
  2026 160 (to November). No year is free of them; 2020 has the most.
- **By name:** TLT 288, XSP 207, XLF 121, T 115, F 107, SOFI 105, PFE 101, SPY 99, IWM 76,
  INTC 68, GLD 11.
- **What they are, mostly:**
  - **A2's cost basis (394 of the 632 data gaps):** after an assignment W-C3 wants a call at or
    above the cost basis, and step 1's M30C band (around the money) often stops below it on the
    names that fell: T 91, F 79, TLT 66, PFE 65, INTC 50, SOFI 33, XLF 10 decisions. A2 then
    holds the shares without a call until the price comes back to the band, so on those names
    it behaves partly as A0. Stage T asked these calls for A1 and A1h only (§5); asking them
    for A2 would be a new pull, which GP-23 doesn't authorise.
  - **The band's edge (263):** C2 100, C1 89, A4 47, D1 9, A3 8, B2 6, A2 4. Step 1's bands were
    sized from trailing 60-session realized volatility (DATA_PLAN §3.1), and a Δ≈0.20 put (C1,
    C2) or Δ≈0.16 put (D1) sits further out when implied volatility runs above realized, as it
    does in put skew and before a crash. A credit spread's wing, a further 1.5% out, often lay
    past the band in calm months too: 226 of the 263 fall outside the named episodes. The ones
    that matter most are inside them:
    - **2020-02-24**, the entry that would have held C1 and C2 through the 2020 crash, on SPY
      (its wing, the 298 strike), IWM and XSP (the Δ≈0.20 short);
    - **2019-12-23**, D1's renewal that would have held its hedge through the same crash, and
      six more D1 renewals from September 2020 to December 2021.

    The first three runs read these as unlisted and took the band's last strike, a narrower
    spread or a nearer delta; every result now treats them as gaps (SPEC GP-25).
  - **A3, C1, C2: no put at the target** (63 for A3) and **no quote at the rule's wing** (C1 15,
    C2 36): the strike was asked but had no two-sided quote that day.
  - **B1, B1r, B2: no strike both expiries list, or no selectable long** (16 to 26 each).
  - **Bad quotes on XSP and TLT:** C2 TLT 67 and C2 XSP 26 rejected marks; C1 XSP 27 and C1 TLT
    13 rejected entries (XSP's quotes were wide in 2018 and 2020); C2 XSP 18 unexecutable exits.
- **In the stress episodes:** the 2020 recovery has the most (C1 53, C2 27, mostly XSP's rejected
  entries), then the 2022 bear market (A2's 42 cost-basis gaps; C2 36). The 2020 crash itself
  has few events (C1 6, C2 7, A2 5, A3 3), but they include the band gaps above, which are why
  neither C1, C2 nor D1 held a position through it. February 2018's spike has C1's 19.

## 7. Still open

- Whether the far-expiry gaps in 1.2 are unlisted strikes or unquoted sessions. A full pull of
  L180 and LEAP settles it, and its sidecars keep every miss.
- How deep LSEG's daily bars go for expired contracts before 2021. ORD's 2017–2026 cache suggests
  far enough, but stage 0 didn't test before December 2021.
- Whether LSEG's quotes are the NBBO (LDG §4.14), and the daily final quote's timing (GP-06).
  Neither changed. TLT's daily quote may be later than 16:00 (§3).
- A2's calls at or above the cost basis outside the M30C band (§6): 394 decisions, most on T,
  F, TLT, PFE and INTC. A pull like stage T's for A2 would settle it; GP-23 doesn't authorise
  one.
- The contracts past step 1's band (§6): 263 decisions, among them C1's and C2's entry before
  the 2020 crash and D1's renewal before it. A top-up of those strikes (each gap's contracts
  from the band's edge to the rule's target, from its decision to expiry) would settle it; it
  is a new pull, not authorised.
