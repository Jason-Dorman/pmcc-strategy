# GPC-01 Phase 2: data plan

This file covers what the existing caches already hold for Phase 2, what is missing, and what it
would take to fetch the rest. The protocol is `SPEC.md`.

- **No pull beyond stage 0 runs until the PO approves this plan (GP-14).**
- Every figure below comes from two commands, which read the caches only:
  - `just gpc2 coverage` writes `results/coverage_*.csv`;
  - `just gpc2 plan` writes `results/acquisition_plan.csv`.

## 1. What the caches hold

### 1.1 Underlyings: complete

| Names | Source | Closes |
| --- | --- | --- |
| F, T, PFE, INTC, TLT, XLF, IWM, SPY, GLD | ORD's `underlying.parquet` (unadjusted and split-adjusted) | 2017-06-02 to 2026-12-03 |
| SOFI | Phase 1's bars (`SOFI.O`) | 2020-12-02 to 2026-12-07; trading as SOFI from 2021-06-01 (before that, the SPAC IPOE) |
| XSP | CORP's `underlying.parquet` | 2007-12-03 to 2026-12-03 |

- **Dividends:** ORD's `dividends.parquet` covers every dividend payer in the groups. GLD and SOFI
  pay none. XSP uses SPY's yield.
- **Rates:** CORP's cache has the 3-month T-bill.
- **Possible cores:** IFA's cache has SPY and AGG with distributions, for GP-15's choices.
- **Result:** no underlying needs a pull.

### 1.2 ORD's option panels: fixed moneyness, not delta

ORD holds ~30-day (`m1`) and ~60-day (`m2`) contracts at fixed moneyness, followed daily to
expiry: ATM and +5% calls, and ATM and −5% puts (`m2` holds ATM only).

- **Decisions:** weekly for ETFs, monthly for stocks.
- **Contracts by name:**

  | Name | m1 contracts | m1 decisions | m2 contracts |
  | --- | ---: | ---: | ---: |
  | SPY | 1,744 | 463 | 634 |
  | IWM | 1,715 | 463 | 558 |
  | GLD | 567 | 274 | 470 |
  | TLT | 401 | 236 | 358 |
  | XLF | 323 | 208 | 308 |
  | INTC | 318 | 105 | 210 |
  | PFE | 260 | 104 | 206 |
  | T | 259 | 105 | 206 |
  | F | 215 | 93 | 174 |

  - SOFI isn't in ORD.
  - F's panel starts 2018-02-20 and misses some months.

ORD can't stand in for Phase 2's legs. Phase 2 picks contracts by delta (§3 of `SPEC.md`), and a
fixed ±5% is a different delta for every name and vol level. ORD has no ~90-day, ~180-day or LEAP
contracts, and no weeklies. Where one of ORD's contracts is the same contract over the same days,
the plan reuses it instead of asking for it (§3).

### 1.3 CORP's XSP chains: a narrow band

CORP holds XSP's weekly-decision chains at 28–35 days: about 13 strikes ($1 apart) around CORP's
own short targets, S ∓ 0.75 × the expected move. The check below counts the decisions where that
band holds a two-sided ~0.20-delta short (model delta from LSEG's IV, since LSEG's `DELTA` is
empty here) with a two-sided wing $5 further out:

| Year | Decisions | Put side | Call side | Both (a condor) |
| --- | ---: | ---: | ---: | ---: |
| 2018 | 49 | 39 | 39 | 32 |
| 2019 | 51 | 38 | 48 | 36 |
| 2020 | 51 | 21 | 40 | 19 |
| 2021 | 46 | 4 | 38 | 3 |
| 2022 | 51 | 31 | 34 | 19 |
| 2023 | 50 | 31 | 26 | 20 |
| 2024 | 51 | 39 | 21 | 19 |
| 2025 | 51 | 21 | 19 | 7 |
| 2026 | 38 | 11 | 12 | 4 |
| All | 438 | 235 (54%) | 277 (63%) | 159 (36%) |

- **Why it falls short:** the band was centred on CORP's strikes, not on delta. When put skew is
  steep, the 0.20-delta put falls at or beyond the band's edge, with no wing (2021: 4 of 46).
- **Consequence:** XSP joins the 30-day pulls (§3), and CORP's contracts are reused where they
  match.

### 1.4 Hourly caches

NVDA's 2026 window (the wheel's puts and calls) and NVDA, QQQ and TSLA (the PMCC's chains) hold
hourly bars.

- They serve the hourly equivalents A1h and A4h and their reconciliation with the daily
  adaptations (`SPEC.md` §3.6).
- None of Group A's names has hourly option history.

## 2. Coverage by structure

| ID | Structure | Needs | Already cached | Filled by |
| --- | --- | --- | --- | --- |
| A0 | Buy and hold | Closes, dividends | All | — |
| A1 | Original weekly wheel | Weekly puts and calls Δ≈0.30, at or above the cost basis | None | W7, then T |
| A2 | 30-day wheel | ~30-day puts and calls Δ≈0.30 | Only where ORD's ±5% happens to be the chosen strike | M30P, M30C, then T |
| A3 | Put writing | ~30-day puts Δ≈0.30 | As A2 | M30P |
| A4 | Original PMCC | ~180-day calls Δ≈0.80; weekly calls Δ≈0.30 | None | L180, W7 |
| A5 | 30-day PMCC | LEAP calls Δ≈0.80; ~30-day calls Δ≈0.30 | None | LEAP, M30C |
| A6 | Long call | LEAP calls Δ≈0.80 | None | LEAP |
| B1 | Calendar | ~30- and ~90-day ATM calls, same strike | ~30-day ATM calls (ORD) | M30C, Q90 |
| B2 | Diagonal | ~90-day calls Δ≈0.70; ~30-day calls Δ≈0.30 | None | Q90, M30C |
| C1 | Put credit spread | ~30-day puts Δ≈0.20 and one width lower | XSP: part (§1.3) | M30P |
| C2 | Iron condor | C1, plus calls Δ≈0.20 and one width higher | XSP: 36% of weeks | M30P, M30C |
| D1 | SPY hedge | ~90-day SPY puts Δ≈0.30 and Δ≈0.16 | None | H90 |

**Without a pull, Phase 2 can run only A0 and the benchmarks.**

## 3. The acquisition plan

### 3.1 How each stage asks

The design follows ORD's and CORP's pulls, which fetched 110,100 expired contracts in about three
hours on 2026-12-04 (~0.1 s a RIC).

- **A band per decision.** At each decision of the stage's schedule, for each name, the stage
  asks every listed strike of the stage's expiry between S·exp(z_lo·σ·√τ) and S·exp(z_hi·σ·√τ).
  - σ is the trailing 60-session realized vol, floored at 10%.
  - The band is widened to at least `min_steps` strikes each side of the money.
  - The bands are wide enough to cover the deltas `SPEC.md` §3 selects, even when implied vol
    runs well above realized (2020).
- **Each contract once.** A contract's daily bars run from the first decision that needs it to
  its expiry (or 2026-12-03). The same contract asked by several decisions is asked once.
- **Steps.** Each name's strike step is measured per month before its band is asked.
  - The estimate's low end assumes the coarse step plus that measurement; its high end asks the
    fine grid outright.
  - The steps assumed are in `config.yaml`. Stage 0 measures the real ones.
- **Fields:** ORD's: `BID`, `ASK`, `MID_PRICE`, `TRDPRC_1`, `OPINT_1`, `IMP_VOLT`, `DELTA`.
- **Storage:** the gitignored `data_cache/gpc2/`, a file per stage and year. Files are never
  overwritten, and a rerun resumes. An outage aborts and writes nothing for the part in progress
  (CLAUDE.md › LSEG access).
- **Reuse.** A contract ORD or CORP already holds over the days needed is read from their cache,
  not asked again.

### 3.2 Stage 0: probes and Phase 1's corrections (about 1,250 RICs, 1 to 4 minutes)

| Part | Asks | RICs | Why |
| --- | --- | ---: | --- |
| 0a Hourly depth | One ATM monthly on SPY and on F, hourly, on one session of 2018, 2020, 2022, 2024, 2025 and 2026 | ~25 | How far back the hourly equivalents (`SPEC.md` §3.6) could run |
| 0b Listings and steps | For each name in W7, Q90, L180 and LEAP, and each year: the first week's weekly, the third monthly, the ~180 and the LEAP, at the money and one fine step either side; SOFI's first listings from June 2021 | ~750 | Whether 2018's weeklies and LEAPS exist for these names, the real strike steps, and SOFI's start |
| 0c Corporate actions | T's contracts across 2022-04-08 and PFE's across 2020-11-13: the adjusted roots and the new standard ones | ~40 | `SPEC.md` §5.4's rule |
| 0d Phase 1, P1-4 | Each Phase 1 name's hourly bars on `D` = 2026-12-07, in its kept spelling | ~35 | Timestamp reconciliation |
| 0e Phase 1, P1-7 | One and two strike steps beyond each S11 short, both sides, 34 names: daily on `D`, and the hourly bar for those found | ~400 | S12's adjacent wings |

Stage 0's results go in `DATA_QUALITY.md`. They can change the stages below: a missing listing
drops that stage's years for a name, and the measured steps replace the assumed ones. The
estimate is then rerun.

### 3.3 Stages W7 to LEAP

`results/acquisition_plan.csv`; the band and schedule of each are in `config.yaml`.

| Stage | Serves | Names | Decisions | Contracts | Already cached | RIC requests | Contract-days | Rows | MB |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| W7 | A1, A4 weekly shorts | 7 | 3,084 weeks | 38,289–43,506 | 1,272 | 41,028–42,234 | 203,094 | 1.6 M | 4.1 |
| M30P | A2, A3, C1, C2 puts | 10 | 1,038 | 14,704–17,339 | 1,858 | 15,481–16,127 | 322,124 | 2.5 M | 6.6 |
| M30C | A2, A5, B1, B2, C2 calls | 11 | 1,146 | 17,896–22,972 | 2,180 | 19,323–20,792 | 432,457 | 3.4 M | 8.8 |
| Q90 | B1, B2 backs | 6 | 606 | 11,721–15,760 | 4 | 13,535–15,756 | 967,800 | 7.6 M | 19.7 |
| H90 | D1 hedges | 1 | 36 quarters | 1,742 | 0 | 1,742–1,850 | 108,599 | 0.9 M | 2.2 |
| L180 | A4 longs | 7 | 3,084 weeks | 2,826–6,866 | 0 | 4,971–6,866 | 875,827 | 6.9 M | 17.8 |
| LEAP | A5, A6 longs | 7 | 714 | 564–1,343 | 0 | 762–1,343 | 486,802 | 3.8 M | 9.9 |
| **All** | | | | **87,742–109,528** | **5,314** | **96,842–104,968** | **3.4 M** | **26.7 M** | **69.1** |

- **Time:** 97 to 350 minutes at 0.06–0.2 s a RIC. ORD's measured rate (~0.1 s) gives about 2.8
  hours.
- **Storage:** about 70 MB of parquet, at ORD's measured 7.9 rows per contract-day and 2.6 bytes
  a row.
- **W7 is the largest part (40%).** It is the original weekly wheel's and PMCC's shorts, on seven
  names, every week for nine years. If the PO wants a smaller first pass, W7 can be cut to fewer
  names, or its bands narrowed from z ±1.5 to ±1.0, which saves about a third. Either is a scope
  change for the PO.
- **Rows by length of holding:** the ~90-day and longer stages (Q90, L180, LEAP) are about 70% of
  the rows but about a fifth of the requests, because each of their contracts is followed for
  months.

### 3.4 Stage T: top-ups found by the runs

Some contracts depend on the path:

- a wheel's call must be at or above the cost basis, which after a fall can sit far above the
  band (INTC in 2024, SOFI in 2022);
- a PMCC reset can need a strike the band didn't reach.

The backtest stops at the first such decision with a "data gap" record. A stage T pull asks exactly
those contracts, after its own `--plan-only` estimate, and the run resumes. Selection never sees
anything after its decision; the top-up changes only what was fetched. The size is unknown until
the runs, but it is expected to be in the hundreds, not thousands.

### 3.5 Order and stopping points

1. Stage 0, with `DATA_QUALITY.md`'s first part and the rerun estimate.
2. Phase 1's corrections (`SPEC.md` §2), from stage 0's 0d and 0e.
3. M30P and M30C. These alone run A2, A3, C1 and C2, the most capital-accessible structures.
4. Q90 and H90, for Groups B and D.
5. LEAP and L180, for A4 to A6.
6. W7, for A1 and A4's shorts.
7. Stage T as the runs find gaps.

Each step is shown as a `--plan-only` estimate first. The PO can stop after any step. A
structure whose data wasn't pulled is reported as not run, never estimated.

## 4. Limits the pull won't remove

- **Quote timing.** Daily bars carry the day's final bid and ask, which can come after the close
  and be much wider (GP-06). Historical hourly quotes for expired contracts may not exist (stage
  0a will say).
  - So the natural level overstates the friction on some days.
  - `DATA_QUALITY.md` compares the daily quotes' spreads with ORD's history and Phase 1's 15:00
    quotes.
- **Not the NBBO.** LSEG's bid and ask are not proven to be the NBBO (LDG §4.14).
- **No size.** There is no quoted size and no intraday path. Exits fill at a close, not when a
  level is touched (`SPEC.md` §3.6).
- **Unlisted strikes.** An unlisted strike gets no data. Whether that is an unlisted strike or a
  gap in LSEG can't always be told apart; misses are kept in each sidecar.
- **SOFI** starts in June 2021, so its results cover 2021–2026 only, with no 2018 or 2020 regime.
