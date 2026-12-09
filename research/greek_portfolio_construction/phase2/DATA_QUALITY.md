# GPC-01 Phase 2: data quality

This file records what the data can and can't support. Part 1 is stage 0, the bounded LSEG
probe the PO approved (GP-14). Part 2 is what Phase 1's corrections found, and how GP-23 changed
it. Parts 3 to 5 are the hourly window, step 1 and stage T (GP-23 §3, §4; GP-25), each written
after it ran. Parts 6 to 8 are step 2, step 3 and the top-up (GP-26), part 9 the hole in F's
contracts they found, and part 10 counts the gaps the runs met (GP-23 §6), from `just gpc2 run`.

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

## 6. Step 2: L180 and LEAP (GP-26; pulled 2026-12-09)

- **The plan, shown before the pull:** 7,812 contracts (L180 6,875, LEAP 1,355, overlapping), of
  which 880 were reused and 6,932 asked, 146 of them under adjusted roots; 704 windows, about
  4,550 calls before misses, 25 MB, 7 to 23 minutes. Within the approved 5,733 to 8,209 RIC
  requests.
- **What came back:** 6,239 of 6,932 answered (90%), 1,427 API calls, 2 retried, 24 minutes.
  The retries were dropped connections, each answered on the second try.
- **By year** (asked → answered): 2018 752 → 718; 2019 709 → 639; 2020 1,141 → 853; 2021 939 →
  864; 2022 945 → 887; 2023 735 → 715; 2024 655 → 635; 2025 723 → 691; 2026 333 → 237.
- **The misses (693) are whole-dollar strikes where wider steps list:** none are half-dollar.
  INTC 330, TLT 149, PFE 119, T 38, XLF 22, F 18, SOFI 17. Far expiries list $2.50 or $5 steps
  away from the money, as stage 0 found (§1.2). That settles an open point (§11): the far-expiry
  gaps are unlisted strikes, not unquoted sessions. 122 are unexpired contracts at
  the same off-grid strikes.
- **How deep the bars go:** every name's LEAP bars start at the first need (634 to 669 days
  before expiry), except F's (§9).

## 7. Step 3: W7 (GP-26; pulled 2026-12-09)

- **The plan, shown before the pull:** 43,525 contracts, of which 12,471 were reused (the hourly
  window's and ORD's) and 31,054 asked, 13 under adjusted roots; 2,629 windows, about 2,960
  calls before misses, 3 MB, 31 to 104 minutes. Within the approved 41,028 to 42,234 RIC
  requests once the reused contracts are taken off.
- **What came back:** 29,907 of 31,054 answered (96%), 3,851 API calls, 1 retried, 50 minutes.
- **By year** (asked → answered): 2018 3,376 → 3,305; 2019 3,418 → 3,399; 2020 4,347 → 4,064;
  2021 4,039 → 3,907; 2022 4,299 → 4,007; 2023 3,952 → 3,799; 2024 3,958 → 3,849; 2025 3,642 →
  3,554; 2026 23 → 23 (the hourly window covers the rest of 2026).
- **The misses (1,147) are mostly half-dollar strikes** (927) where whole dollars list: TLT 584,
  F 243, XLF 106, INTC 101, T 67, PFE 30, SOFI 16. F's include the whole of its February and
  March weeklies of 2023 to 2025 (§9).

## 8. The top-up: the runs' own gaps (GP-26; pulled 2026-12-09)

- **What it asks:** each round rebuilds the panels, runs every daily strategy and variant, and
  asks the contracts their gap events name and nothing held or already missed. GP-26 splits
  them into scopes, asked in the PO's order: 1, the band gaps (the 2020-02-24 C1 and C2 entries
  and the 2019-12-23 hedge renewal among them); 2, A2's cost-basis calls and B1r's kept strike;
  3, A5's and A6's longs and calls; 4, A1's and A4's calls over the full window, held for the PO.
- **Round 1's plan:** 15,281 contracts across all four scopes (band gaps 883, A2's cost basis
  2,735, B1r 37, A5 and A6 77, A1 and A4 11,549); 3.8 MB; 15 to 51 minutes. Scopes 1 to 3
  asked 3,732.
- **The rounds:**
  - r1: 3,732 asked, 1,782 answered, 2,486 API calls, 869 seconds;
  - r2: 267 asked (what r1's answers led the paths to), 95 answered, 227 calls, 82 seconds;
  - r3: 15 asked, 1 answered, 17 calls, 5 seconds. Its plan left only 1 B1r and 14 A5 or A6
    contracts outside scope 4: the top-up has converged.
- **By scope** (distinct contracts wanted, then missed):
  - **band gaps:** 1,275, of which 58 missed. The contracts past step 1's band exist and are now
    held, including all those of the 2020-02-24 entries and the 2019-12-23 renewal;
  - **B1r's kept strikes:** 41, none missed;
  - **A5 and A6:** 106, of which 44 missed (whole-dollar strikes on wide-step expiries);
  - **A2's cost basis:** 3,069, of which 2,008 missed. These are calls far above the market on
    the names that fell (TLT at 150 to 165 in 2021–22, INTC at about 54, PFE at about 53, T at
    36.50, SOFI at 15 to 18, F at 12 to 17), about half of them half-dollar. A short-dated
    expiry lists no strike that far out, so W-C3 rightly finds no call there; these are not gaps
    in LSEG.
- **The misses by name** (2,136 requests): TLT 801, T 400, PFE 341, INTC 318, SOFI 134, F 119,
  SPY 19, XLF 2, IWM 2.

## 9. F's adjusted contracts, 2023 to 2025

- **What is missing:** every F contract alive across mid-February of 2023, 2024 and 2025.
  Step 1's and step 2's misses for F's February and March expiries are 17 and 18 (2023), 15
  and 13 (2024), 16 and 13 (2025); W7's weeklies answer until mid-February, then none through
  March (into early April in 2025). F's January LEAPs of 2024 to 2027 start only 231 to 330 days
  before expiry, against 634 to 669 days for every other name.
- **The likely cause:** F paid supplemental dividends in February 2023 ($0.65), 2024 ($0.18)
  and 2025 ($0.15), each above the $0.125 a share at which OCC adjusts the contracts for a
  special cash dividend. When it does, the open
  contracts move to an adjusted root, as T's and PFE's did at their spin-offs (§1.3), and the
  standard root lists only contracts opened after. This is inferred from the pattern, not
  probed.
- **What it does to the runs:** F's L180 medians are 55 to 99 DTE for 2024–26, and A5 and A6 on
  F hold no long from July 2023 to April 2026 (A6 F has 5 cycles and 905 "no selectable long"
  gap events). F's A1, A2 and A4 lose the weeks across each ex-date. No other name shows it.
- **Not pulled:** finding the adjusted root needs a probe, and using it needs the spin-off rule
  of `SPEC.md` §5.4 extended to special dividends. Both are for the PO.

## 10. Gaps in the runs (GP-23 §6)

Counted from the runs' own events (`results/local/gaps.csv`, every variant; the figures here are
the natural, next-session runs of 2026-12-09; `results/summary.md` §8 has them by strategy and
year). A strategy that finds nothing to hold searches again at the next session or decision and
logs each search, so the counts are of searches, not of distinct contracts.

- **By kind** (6,064 events): `data gap` 4,188 (no selectable contract at a decision), `beyond
  the band` 1,387 (the rule's contract may lie past what was asked; SPEC GP-25 › The band's edge),
  `mark rejected` 231, `exit not executable` 122, `no executable quote` 48 with as many `quote
  rejected`, `entry dropped` 40.
- **By year:** 2018 612, 2019 216, 2020 531, 2021 619, 2022 860, 2023 757, 2024 1,040, 2025
  1,031, 2026 398 (to November).
- **By strategy, and what they are:**
  - **A1 (1,834), over the full window:** 1,825 are weeks after an assignment whose cost basis
    lay above the W7 band: the calls held for top-up scope 4 (GP-26), not pulled. A1 then holds
    the shares without a call, as A2 did before the top-up. PFE 357, INTC 351, T 339, TLT 328,
    F 290, SOFI 152, XLF 21.
  - **A2 (148 data gaps, from 394; and 15 dropped entries):** the top-up filled the cost-basis calls that are listed. The 147 left
    are decisions whose calls were asked and aren't listed (§8). The engine still logs them as
    gaps, because a miss leaves no row in the panel; what A2 does is the same either way (no
    call). The top-up asked four of the name's measured steps past the basis, so where a wider
    step lists further out, a listed call beyond those four was not asked (§11).
  - **A4 (829):** 663 `beyond the band` searches for the long (F 285, most of them its 2023–25
    hole, §9; T 160; SOFI 82; PFE 61; XLF 42; INTC 27; TLT 6), and 153 with no selectable long
    at all. Most are A4's longs that top-up scope 4 holds.
  - **A5 and A6 (1,282 each):** 927 sessions with no selectable long, most of them F's from July
    2023 (§9), and 355 `beyond the band`: T's 314 (2018, 2020–22), where the deep in-the-money
    LEAPs quote so wide that even the lowest listed strike computes to Δ≈0.77, below the rule's
    Δ≈0.8, and lower strikes are not listed (the top-up asked them); and F's 38.
  - **C1 (145) and C2 (284):** the band gaps are gone but for 3 and 6 (wings the top-up's misses
    left unlisted); no two-sided quote at the rule's wing (C1 17, C2 39); and the bad quotes of
    before: C2's 156 rejected marks and 66 unexecutable exits (XSP and TLT), C1's 40 rejected
    entries.
  - **B1, B1r, B2 (48, 61, 39):** no strike both expiries list, rejected marks and unexecutable
    exits.
  - **D1 (6):** rejected marks only. Its 2019-12-23 renewal and the six of September 2020 to
    December 2021 now hold their spreads.
- **The 2020 crash is in the record:** C1's and C2's 2020-02-24 entries on SPY (the 303/298 put
  spread), IWM and XSP were taken and held to the crash, and D1's hedge was in place.

## 11. Still open

- Whether LSEG's quotes are the NBBO (LDG §4.14), and the daily final quote's timing (GP-06).
  Neither changed. TLT's daily quote may be later than 16:00 (§3).
- **Top-up scope 4:** A1's and A4's cost-basis calls and longs over the full window (11,336
  contracts in round 3's plan, about 76,000 contract-sessions). Until it is pulled, A1 over the
  full window holds bare shares after most assignments (1,825 weeks), and A4 logs its longs past
  the band. It awaits the PO (GP-26).
- **F's adjusted contracts, 2023 to 2025** (§9): a probe for the adjusted root, and a rule for
  special dividends like the spin-off rule. Both are for the PO.
- **Calls beyond the four steps the top-up asked** past A2's and A1's cost basis, where a wider
  step lists further out. Asking them would extend scope 2's want; it is not authorised.
- **Asked-and-unlisted contracts read as gaps.** The engine's band-edge test sees what the panel
  holds, not what was asked and missed, so T's LEAP longs and A2's unlisted calls are logged as
  gaps though the contracts don't exist. The behaviour is the rule's either way; only the label
  differs.
- **Settled since the last report:** the far-expiry gaps are unlisted strikes (§6); LSEG's daily
  bars for expired contracts go back to 2018 on every name (steps 2 and 3, §6 and §7); the band
  gaps (§8) and the A2 cost-basis question (§8) are pulled.
