# GPC-01 Phase 2: data plan

This file covers what the existing caches already hold for Phase 2, what is missing, and what it
would take to fetch the rest. The protocol is `SPEC.md`.

- **Stage 0 ran on 2026-12-08 (GP-14), through `just gpc2-pull`. No pull beyond it runs until the
  PO approves step 1 of §3.5.**
- Every figure below comes from two commands, which read the caches only:
  - `just gpc2 coverage` writes `results/coverage_*.csv`;
  - `just gpc2 plan` writes `results/acquisition_plan.csv`, using stage 0's measured steps and
    miss rates.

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
- **LSEG keeps hourly bars for only about the last 9 to 12 months** (stage 0, `DATA_QUALITY.md`
  §1.1), for options and underlyings alike. No pull can bring back hourly history for 2018 to
  2025.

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
  - The bands were meant to cover the deltas `SPEC.md` §3 selects, even when implied vol runs
    well above realized (2020). The runs showed they don't always: a credit spread's wing (a
    further 1.5% out) and, when implied vol jumps before realized follows, the short itself can
    lie past them. 263 decisions are such gaps, among them C1's, C2's and D1's last entries
    before the 2020 crash (`DATA_QUALITY.md` §10; SPEC GP-25 › The band's edge).
- **Each contract once.** A contract's daily bars run from the first decision that needs it to
  its expiry (or 2026-12-03). The same contract asked by several decisions is asked once.
- **Steps.** Each name's strike step is measured per month before its band is asked.
  - The estimate's low end assumes the coarse step plus that measurement; its high end asks the
    fine grid outright.
  - The steps are in `config.yaml`, in three classes by days to expiry: near (under 60), mid (60
    to 150) and far (150 and over). Stage 0 confirmed the near steps and found that the mid class
    lists whole dollars only (`DATA_QUALITY.md` §1.2).
- **API calls, not just RICs.** A call carries up to 25 RICs that share one request window, which
  means one name's contracts of one expiry. A RIC that doesn't answer in its batch is asked again
  alone. So calls = Σ over (name, expiry) of ⌈RICs ÷ 25⌉, plus one per miss, plus the step
  measurement's small calls. The miss rates are stage 0's: 1% near, 5% mid, 55% far (the far
  rate is an upper bound).
- **Spin-offs.** T's and PFE's contracts alive on the ex-date are asked under the adjusted roots
  T1 and PFE1, which hold their whole history (`DATA_QUALITY.md` §1.3).
- **Fields:** ORD's: `BID`, `ASK`, `MID_PRICE`, `TRDPRC_1`, `OPINT_1`, `IMP_VOLT`, `DELTA`.
- **Storage:** the gitignored `data_cache/gpc2/`, a file per stage and year. Files are never
  overwritten, and a rerun resumes. An outage aborts and writes nothing for the part in progress
  (CLAUDE.md › LSEG access).
- **Reuse.** A contract ORD or CORP already holds over the days needed is read from their cache,
  not asked again.

### 3.2 Stage 0: done (2026-12-08)

Stage 0 ran under GP-14: 1,146 distinct RICs in 546 API calls (1,430 RICs counting re-asks),
237 seconds. What it found is in `DATA_QUALITY.md` §1.

| Part | Asked | RICs | Answered | Calls | Used for |
| --- | --- | ---: | ---: | ---: | --- |
| 0a Hourly depth | One ATM call ~2 weeks out on SPY and on F, daily and hourly, 1 to 60 months back, with the underlying's hourly bars | 60 | 40 | 60 | §1.4: hourly stops 9 to 12 months back |
| 0b Listings and steps | Four strikes of each stage's expiry, per name and sampled year, on the year's first session; SOFI from 2021-06-14 | 828 | 666 | 369 | `config.yaml`'s steps and miss rates |
| 0c Corporate actions | T's contracts across its 2022-04-11 ex-date and PFE's across 2020-11-17, standard and adjusted roots | 24 | 24 | 2 | §3.1's spin-off rule |
| 0d Phase 1, P1-4 | Each Phase 1 name's hourly bars on `D` = 2026-12-07 | 35 | 35 | 27 | Timestamp reconciliation |
| 0e Phase 1, P1-7 | The first and second listed strikes beyond each S11 short, both sides, 34 names, daily on `D`, then the closing bar for those found | 199 | 146 | 88 | S12's adjacent wings |

The estimate below is rerun with stage 0's steps and miss rates, and counts API calls beside the
RIC requests.

### 3.3 Stages W7 to LEAP

`results/acquisition_plan.csv`; the band and schedule of each are in `config.yaml`. RIC requests
and calls are given as (lower route, higher route): the step-measured route and the fine grid
asked outright, whichever asks fewer RICs first.

| Stage | Serves | Names | Decisions | Contracts | Already cached | RIC requests | API calls | Rows | MB |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| M30P | A2, A3, C1, C2 puts | 10 | 1,038 | 14,704–17,339 | 1,858 | 15,481–16,127 | 1,374–2,367 | 2.5 M | 6.6 |
| M30C | A2, A5, B1, B2, C2 calls | 11 | 1,146 | 17,896–22,972 | 2,180 | 19,323–20,792 | 2,680–1,671 | 3.4 M | 8.8 |
| Q90 | B1, B2 backs | 6 | 606 | 7,994–11,721 | 4 | 9,808–11,717 | 1,384–1,414 | 5.7 M | 14.7 |
| H90 | D1 hedges | 1 | 36 quarters | 348–1,742 | 0 | 456–1,742 | 76–173 | 0.9 M | 2.2 |
| L180 | A4 longs | 7 | 3,084 weeks | 2,826–6,866 | 0 | 4,971–6,866 | 1,460–4,520 | 6.9 M | 17.8 |
| LEAP | A5, A6 longs | 7 | 714 | 564–1,343 | 0 | 762–1,343 | 141–826 | 3.8 M | 9.9 |
| W7 | A1, A4 weekly shorts | 7 | 3,084 weeks | 38,289–43,506 | 1,272 | 41,028–42,234 | 4,902–3,603 | 1.6 M | 4.1 |
| **All** | | | | **82,621–105,489** | **5,314** | **91,829–100,821** | **12,017–14,574** | **24.8 M** | **64.1** |

- **What changed from the first estimate (96,842–104,968 RICs):** Q90 and H90 now ask
  whole-dollar strikes at ~90 days, as stage 0 found listed. Q90 shrinks by about a quarter, and
  H90's step-measured route to 456 RICs. Everything else is unchanged; stage 0 confirmed W7's
  weeklies exist for every name from 2018.
- **Calls:** about 12,000 to 14,600 API calls for about 92,000 to 101,000 RICs. Where the
  measured route asks fewer RICs but more calls (M30C, W7), it's because measuring each month's
  step costs a few small calls.
- **Time:** 92 to 336 minutes at 0.06–0.2 s a RIC. At ORD's ~0.1 s a RIC in batches, about 2.6
  to 2.8 hours. Stage 0's small calls ran at 0.17 s a RIC.
- **Storage:** about 64 MB of parquet, at ORD's measured 7.9 rows per contract-day and 2.6 bytes
  a row.
- **W7 is the largest part (about 42%).** It is the original weekly wheel's and PMCC's shorts, on
  seven names, every week for nine years. GP-14 keeps it in scope.
- **Rows by length of holding:** the ~90-day and longer stages (Q90, L180, LEAP) are about two
  thirds of the rows but a fifth of the requests, because each of their contracts is followed for
  months.

### 3.4 Stage T: top-ups found by the runs

Some contracts depend on the path:

- a wheel's call must be at or above the cost basis, which after a fall can sit far above the
  band (INTC in 2024, SOFI in 2022);
- a PMCC reset can need a strike the band didn't reach;
- B1r keeps its back call and rolls the front to the back's strike, which can sit outside M30C's
  band (`SPEC.md` GP-20).

The backtest stops at the first such decision with a "data gap" record. A stage T pull asks exactly
those contracts, after its own `--plan-only` estimate, and the run resumes. Selection never sees
anything after its decision; the top-up changes only what was fetched. The size is unknown until
the runs, but it is expected to be in the hundreds, not thousands.

### 3.5 Order and stopping points (GP-14)

Each step is its own approval: a `--plan-only` estimate first, then the pull, then the runs it
supports. The PO can stop after any step. A structure whose data wasn't pulled is reported as not
run, never estimated.

| Step | Stages | RIC requests | API calls | Rows | MB | Minutes | Then runs |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| 1 | M30P, M30C, Q90, H90 | 45,068–50,378 | ~5,500–5,600 | 12.5 M | 32.3 | 45–168 | A0, A2, A3, B1, B2, C1, C2, D1, and the benchmarks |
| 2 | L180, LEAP | 5,733–8,209 | 1,601–5,346 | 10.7 M | 27.7 | 6–27 | A5, A6 (with step 1's calls), A4's longs |
| 3 | W7 | 41,028–42,234 | 3,603–4,902 | 1.6 M | 4.1 | 41–141 | A1, A4 |
| 4 | T | hundreds | — | — | — | — | the decisions stopped at a data gap, including B1r |

What ran:

- **Step 1** ran on 2026-12-08 after the PO's approval (GP-23 §4): 46,742 RIC requests, 6,407 API
  calls, 10.8 M rows, 31 MB, 70 minutes (`DATA_QUALITY.md` §4).
- **Stage T** ran for the hourly window's cost-basis calls (`SPEC.md` GP-25; `DATA_QUALITY.md`
  §5).
- **Steps 2 and 3** ran on 2026-12-09 after the PO's approval (`SPEC.md` GP-26), each after its
  own `--plan-only` estimate, both within the table above. Step 2's plan was 7,812 contracts (880
  reused, 6,932 asked, 25 MB, 7 to 23 minutes), and it took 24 minutes. Step 3's plan was 43,525
  contracts (12,471 reused from the hourly window and ORD, 31,054 asked, 3 MB, 31 to 104
  minutes), and it took 50 minutes (`DATA_QUALITY.md` §6, §7).
- **The top-up** (step 4, the runs' own gaps) ran on 2026-12-09 in three rounds under GP-26's
  scopes 1 to 3: 4,014 contract requests, 2,730 API calls, 16 minutes (`DATA_QUALITY.md` §8). It
  was not "hundreds", because A2's cost-basis calls alone wanted about 3,000, most of them never
  listed.
- **Not pulled:** scope 4, A1's and A4's cost-basis calls and longs over the full window (11,336
  contracts in round 3's plan), which awaits the PO.

### 3.6 An hourly window: pulled (GP-23 §3)

The PO approved it before step 1, and it ran on 2026-12-08: Group A's W7 and L180 bands from the
first hourly session (2025-12-08), 7,450 contracts asked, 5,968 answered, 3,082 API calls
(`DATA_QUALITY.md` §3). The text below is the plan as it stood before the approval.

#### Before the approval

The hourly equivalents can't span 2018 to 2026 (§1.4). The only hourly data that exists is about
the last 9 to 12 months, and it likely rolls off a session at a time. A pull of Group A's weekly
and ~180-day contracts since March 2026 would be roughly W7's and L180's rate for that span, about
4,000 RICs, at eight hourly bars a session. That is a scale from the plan's per-year rate, not a
computed estimate. It is not in the plan above. It is a
question for the PO (`SPEC.md` GP-22).

## 4. Limits the pull won't remove

- **Quote timing.** Daily bars carry the day's final bid and ask, which can come after the close
  and be much wider (GP-06). Hourly quotes exist only for about the last 9 to 12 months (§1.4), so
  the historical runs can't use a 15:00 ET quote as Phase 1 did.
  - Such a quote can be wider, stale or shifted, so neither the natural level nor the mid can be
    assumed conservative on a given day (GP-13).
  - `DATA_QUALITY.md` compares the daily quotes' spreads with ORD's history and Phase 1's 15:00
    quotes.
- **Not the NBBO.** LSEG's bid and ask are not proven to be the NBBO (LDG §4.14).
- **No size.** There is no quoted size and no intraday path. Exits fill at a close, not when a
  level is touched (`SPEC.md` §3.6).
- **Unlisted strikes.** An unlisted strike gets no data. Whether that is an unlisted strike or a
  gap in LSEG can't always be told apart; misses are kept in each sidecar.
- **SOFI** starts in June 2021, so its results cover 2021–2026 only, with no 2018 or 2020 regime.
- **F's contracts across its 2023–2025 February ex-dates** answer under neither the standard
  root nor any spelling the pulls asked, so F's LEAP- and L180-based runs hold no long from mid
  2023 (`DATA_QUALITY.md` §9).
