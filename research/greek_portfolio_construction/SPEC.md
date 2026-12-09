# GPC-01 — Greek-driven portfolio construction. Phase 1: underlying and strategy suitability

The PO's mandate, received 2026-12-08 ("GPC-01 — Greek-Driven Portfolio Construction, Phase 1:
Underlying and Strategy Suitability"). It is a personal research project, not course work. The
course's decisions (`TD`, `LD`, `WD`, `DEC`) and the other studies' decisions (`CR`, `ORD`, `FT`,
`IF`) decide nothing here; this study's decisions are the `GP-nn` entries at the end. FTG-01,
IFA-01 and MPE-01 stay closed.

**Phase 2** (the systematic strategy comparison, mandate of 2026-12-08) lives in `phase2/`: its
protocol is `phase2/SPEC.md`. Its corrections to Phase 1 (`phase2/SPEC.md` §2) will land here as
dated `GP` entries.

**Phase 1 is a feasibility screen, not a backtest.** It describes the opportunity space: which
underlyings and option structures can be run, what they cost, what Greek exposure they carry, what
capital and margin they need, and what can go wrong. The research owner chooses Phase 2's
candidates. Nothing here is a trade recommendation, and nothing here recommends moving money or
using margin (mandate §3).

**This file was written on 2026-12-08, before the snapshot (§4) was pulled.** Its rules were fixed
before any current quote was seen. They change only through a dated `GP` entry that says what had
been seen at the time.

## 1. Restrictions (from the mandate)

The study does none of the following: strategy backtests, parameter optimisation, machine
learning, new directional signals, large historical options downloads, production deployment, or
changes to existing strategy code. It imports the existing studies' fetch helpers and never edits
them.

## 2. What the study measures

- **Underlyings** (`UNDERLYING_SUITABILITY.md`, `results/underlyings.csv`): price, trading volume,
  historical volatility, beta to SPY, gap and tail moves, dividends, earnings cadence,
  concentration, the option chain's spreads, open interest and volume, strike steps, listed
  expiries, deep-ITM LEAPS, history coverage, multiplier and settlement.
- **Structures** (`STRATEGY_SUITABILITY.md`, `results/positions.csv`,
  `results/position_scenarios.csv`): for each underlying, one representative executable position
  per strategy family (§6). Each position reports its entry at the mid and at the natural price
  (GP-07), Greeks, dollar delta, exposure per dollar committed, maximum loss, and the stress grid
  (§7).
- **Capital** (`CAPITAL_AND_MARGIN.md`, `results/screen.csv`): each position's requirement under
  scenarios A, B and C (§8), the share of equity and of the $3,000 sleeve it puts at risk, its
  minimum practical account size, and its group (§9).
- **Coverage and limitations:** `DATA_COVERAGE.md`.

## 3. Universe (GP-02)

The universe is fixed before the snapshot. It was chosen by category, not by share price or past
returns (mandate §4).

| Class | Names |
| --- | --- |
| Broad-market ETFs | SPY, QQQ, IWM, DIA, EFA, EEM |
| Diversifier ETFs | TLT, GLD |
| Sector ETFs | XLF, XLE, XLK, XLV, XLU, XLP, XLI, XLY, SMH, KRE |
| Lower-priced equities | F, BAC, T, PFE, INTC, VZ, KMI, SOFI |
| Established large caps | AAPL, MSFT, JPM, XOM, KO, WMT |
| Existing research benchmarks | NVDA, TSLA (with QQQ and SPY above) |
| Index comparison | XSP (Mini-S&P 500: European, cash-settled; outside the mandate's "equities and ETFs", included only as a comparison for its settlement mechanics) |

Equity and ETF options are American-style and physically settled, 100 shares a contract. XSP
options are European-style, cash-settled, with a $100 multiplier.

## 4. Data (GP-01)

### 4.1 Existing caches (no network)

| Cache | Content | Used for |
| --- | --- | --- |
| `data_cache/ord/` | Daily closes since mid-2017 for ~90 stocks and 8 ETFs; daily bid, ask, OI, IV and delta for ATM and ±5% contracts ~30 and ~60 days out, 2018–2026; dividends; earnings dates | Historical spreads, IV against later realized vol, history coverage |
| `data_cache/corp/` | S&P 500, XSP, VIX, 3-month T-bill since Dec 2007; XSP and SPXW weekly chains 2018–2026 | The risk-free rate, XSP history |
| `data_cache/probes/*_20260927.json` | Strike steps and long-dated spreads for 12 names | A cross-check of the snapshot's strike steps |
| `data_cache/{NVDA,QQQ,TSLA}/` | Hourly chains, 2026 | History coverage |

### 4.2 The bounded snapshot (`just gpc-pull`, LSEG, platform session)

Everything lands in the gitignored `data_cache/gpc/`, one file per part, and is never overwritten.
An outage aborts the pull and writes nothing for the part in progress. The pull shows its
`--plan-only` estimate first (CLAUDE.md › LSEG access). Its parts run in this order:

1. **Bars:** each underlying's daily `TRDPRC_1`, `HIGH_1`, `LOW_1` and `ACVOL_UNS` from
   2020-12-01 to the snapshot session, split-adjusted, in every candidate RIC spelling. The
   spelling with the most bars is kept.
2. **Field check:** one live SPY contract (the January 2027 monthly at SPY's close, rounded to
   $5), daily, with `ACVOL_UNS` added to the option fields. If LSEG doesn't carry the field on
   daily option bars, volume is dropped from the option request. It is reported as unavailable;
   it is never recorded as zero.
3. **Reference data:** ex-dividend dates and gross amounts (`TR.DivExDate`,
   `TR.DivUnadjustedGross`) and earnings report dates (`TR.EPSActReportDate`, quarterly), from
   2023.
4. **Discovery:** the ATM call (strike candidates per §4.3) of each expiry in §4.4, on the
   snapshot session. An expiry is "listed" when any candidate answers. If none answers, the
   expiry is recorded as "unconfirmed", not as unlisted: the strike guess may have missed.
5. **Grid:** each tenor's expiry, which is the listed expiry nearest the target DTE (§5), at the
   z-levels of §4.3.
6. **Wings:** strike steps beside the T30 short strikes, and beside the LEAPS deep-ITM call (§4.3).
7. **Depth:** for history coverage, the ATM call of the December 2024 and December 2021 monthly
   expiries, 30 calendar days before expiry, on unadjusted closes.
8. **Closing bar (GP-06):** every contract kept by parts 4 to 6, its hourly `BID` and `ASK` on
   `D`.

Phase 2's stage 0 (`phase2/stage0.py`, `just gpc2-pull`; PO, GP-14) added two parts to the same
cache, for the corrections in GP-21:

- **Underlying hourly (P1-4):** each name's hourly `TRDPRC_1` on `D`, in its kept spelling
  (`underlying_hourly.parquet`).
- **Adjacent wings (P1-7):** the first and second listed strikes beyond each S11 short, both
  sides, daily on `D` and the closing bar (`adjwings.parquet`, `adjwings_closebar.parquet`).
  Only S12's wings use them; every other structure and measure is built from parts 4 to 8.

**The snapshot session `D`** is the last NYSE session before the pull's run date. Option fields are
`BID`, `ASK`, `MID_PRICE`, `TRDPRC_1`, `OPINT_1`, `IMP_VOLT`, `DELTA` and, if part 1 allows,
`ACVOL_UNS`. They are daily bars from `D − 8` calendar days to `D`.

**A contract's quote** is the final bid and ask of its 15:00 to 16:00 ET hourly bar on `D`, the
last quote before the close, when that bid and ask are two-sided. Otherwise it is the daily bar's
final bid and ask on `D`, which can be a quote from after the close (GP-06). Both are reported.
LSEG doesn't promise either is the NBBO (LDG §4.14).

### 4.3 Strike targets

- **z-levels:** a target strike is `K = S · exp(z · σ · √τ)`. `S` is the underlying's close on
  `D`, `τ` is calendar days to expiry ÷ 365, and `σ` is the expiry's ATM implied vol (the
  discovery call's mid, §6.1). If that vol doesn't solve, `σ` is 60-session realized vol, with a
  10% floor. In a lognormal approximation, a put at `z` has `|Δ| ≈ N(z)`, so −0.5 ≈ 0.31,
  −0.75 ≈ 0.23, −1.0 ≈ 0.16 and −1.5 ≈ 0.07.
- **Per tenor:** puts at z ∈ {−1.5, −1.0, −0.75, −0.5, −0.25, 0}, calls at z ∈ {0, 0.25, 0.5,
  0.75, 1.0}, and, at T90, T180 and LEAP only, deep-ITM calls at z ∈ {−0.5, −1.0, −1.5}. T7 asks
  puts at {−1.0, −0.5, 0} and calls at {0, 0.5, 1.0} only.
- **Candidates:** each target is rounded to the listing grid most likely at its price, then to
  coarser and finer grids. They are asked in order, one round each, and the first that answers is
  kept (ORD's method). Under $25 the grids are $0.50, $1 and $2.50; under $100 they are $1, $2.50,
  $5 and $0.50; under $250 they are $2.50, $5, $1 and $10; above that they are $5, $10, $2.50 and
  $25. From T180 on, the order starts coarse.
- **Wings (strike granularity):** at T30, strikes at offsets {0.5, 1, 2, 2.5, 5, 10} below the puts
  kept at z = −0.5 and −0.75, and above the calls kept at z = 0.5 and 0.75. Only offsets between
  0.1% and 5% of `S` are asked, and only those that land on a whole cent. At LEAP, the same
  offsets are asked above the call kept at z = −1.0. The smallest offset that answers is the
  listed step there.

### 4.4 Expiries asked in discovery

These expiries count from Mon 2026-12-07, the expected `D`. A monthly expiry is the third Friday,
or the Thursday before it when that Friday is an NYSE holiday:

- **Weeklies:** Fri 2026-12-11, Thu 2026-12-31 (Fri Jan 1 is a holiday), Fri 2027-01-08.
- **Monthlies:** 2026-12-18, 2027-01-15, 2027-02-19, 2027-03-19, 2027-04-16, 2027-06-17 (Fri Jun
  18 is Juneteenth observed), 2027-09-17 and 2027-12-17.
- **LEAPS:** 2028-01-21 and 2029-01-19.

## 5. Tenors

| Tenor | Target DTE | Chosen expiry |
| --- | --- | --- |
| T7 | 7 | the listed expiry nearest 7 days (a tie goes to the later one) |
| T30 | 30 | nearest 30 |
| T60 | 60 | nearest 60 |
| T90 | 90 | nearest 90 |
| T180 | 180 | nearest 180 |
| LEAP | ≥ 300 | the listed January LEAPS nearest 400 days |

The mandate asks for 7, 30, 60, 90 and 180 DTE. The study reports the exact DTE it got, because
monthly expiries can't land on all of them.

## 6. Pricing, Greeks and representative structures (GP-03, GP-04)

### 6.1 Pricing and Greeks

- **Model:** Black-Scholes-Merton with a continuous dividend yield, European, for IVs and Greeks.
  American early exercise is ignored there, and this is labelled wherever it matters (deep-ITM
  puts, short calls before an ex-dividend date).
- **Revaluation (GP-23):** the stress grid (§7), the multi-expiry maximum profit, scenario C's
  collateral (§8) and the scenario grid value American legs with a 200-step Cox-Ross-Rubinstein
  tree that allows early exercise at every step (`american.py`), on the same continuous yield, so
  no American leg is worth less than its intrinsic value. XSP's legs, European and cash-settled,
  stay on BSM.
- **Inputs:** `S` is the underlying's last trade in the 15:00 ET hourly bar on `D`, the same hour
  as the option quotes (GP-21, P1-4). The daily close is used only where that bar is missing, and
  `results/timestamp_reconciliation.csv` reports what the change moves. `τ` is calendar days ÷ 365. `r` is the 3-month T-bill on
  the cache's last day. `q` is the trailing 12-month gross dividends ÷ `S` (XSP uses SPY's).
- **Implied vol:** each leg's IV is solved from its mid by bisection. A mid outside the model's
  no-arbitrage bounds leaves the IV unsolved; LSEG's `IMP_VOLT` is then used and marked as the
  source. A leg with neither has no Greeks, and the position is marked incomplete.
- **Units:**
  - Delta is in shares (contracts × 100 × Δ); dollar delta is delta × `S`.
  - Beta-weighted dollar delta is dollar delta × the name's 3-year daily beta to SPY.
  - Gamma is the change in delta for a $1 move. Theta is dollars per calendar day. Vega is dollars
    per vol point.
- **Fills (PO, GP-07):**
  - Each option leg fills at its quote's mid, and stock fills at the close.
  - Commissions are $0.65 a contract, $0 for stock, and $0 for exercise or assignment (GP-03; PO,
    2026-12-08).
  - The natural entry, buying at the ask and selling at the bid, is reported beside the mid fill.
  - The round-trip natural spread, Σ (ask − bid) × 100 over the legs, is reported as friction and
    used in §9's grouping as liquidity evidence.

### 6.2 Structures (one unit each, all from the snapshot on `D`)

"Δ≈x" means the listed contract whose model delta is nearest x in absolute value. A tie goes to
the farther OTM contract. Every short leg's strike must differ from its long leg's.

| ID | Family | Legs |
| --- | --- | --- |
| S01 | Cash-secured put | short T30 put Δ≈0.30 |
| S02 | Covered call | 100 shares, short T30 call Δ≈0.30 |
| S03 | 30-day wheel | S01's put; on assignment, 100 shares at its strike and S02's call. Capital is the larger of the two phases'; Greeks are reported for the put phase, and S02 shows the call phase |
| S03w | Weekly wheel | the original wheel's opening leg: short T7 put Δ≈0.30; its call phase, a T7 call Δ≈0.30 at or above the cost basis, is in the note (W-P3, W-C3; GP-21) |
| S04 | 30-day PMCC | long LEAP call Δ≈0.80 (T180 if there's no LEAP), short T30 call Δ≈0.30, short strike above long strike |
| S04w | Weekly PMCC | the original PMCC: long T180 call Δ≈0.80, short T7 call Δ≈0.30, short strike above long strike (E-L2, E-L3, E-S3; GP-21) |
| S05 | Long ITM call | long LEAP call Δ≈0.80 (T180 if there's no LEAP) |
| S06 | Calendar | short T30 call and long T90 call at the same strike: the common strike nearest `S` |
| S07 | Diagonal | long T90 call Δ≈0.70, short T30 call Δ≈0.30 |
| S08 | Debit spread | bull call spread, T30: long Δ≈0.50, short Δ≈0.30 |
| S09 | Credit spread | bull put spread, T30: short Δ≈0.30, long Δ≈0.16 |
| S10 | Credit spread, narrow | S09's short put, long at the nearest lower listed strike from the wings |
| S11 | Iron condor | T30: short put and call Δ≈0.20 (among strikes with a z-level strike beyond them, never a contract asked only as an adjacent wing), long put and call at that next z-level strike out (§4.3) |
| S12 | Iron condor, narrow | S11's shorts, longs at the nearest listed strike out, from the wings and the adjacent wings (§4.2; GP-21) |
| S13 | Short strangle | T30: short put and call Δ≈0.20 (undefined risk; scenarios B and C only) |
| S14 | Long straddle | T30: long call and put at the common strike nearest `S` |
| S15 | Portfolio hedge | bear put spread, T90: long Δ≈0.30, short Δ≈0.16; broad-market names only (SPY, QQQ, IWM, DIA, XSP) |

S13–S15 are mandate §6's "other simple structures with economically justified Greek exposures":
S13 holds short gamma and short vega with no wings, S14 holds long gamma and long vega, and S15 is
the core portfolio's crash insurance.

## 7. Stress and scenario grid

- **Stress (`positions.csv`):** shocks to `S` with a parallel shift in every leg's IV. They are
  −30% (+25 vol points), −20% (+15), −10% (+8), −5% (+4), unchanged (0), +5% (−2), +10% (−3)
  and +20% (−2), plus the name's own worst 5-session move since 2020-12 with the vol shift of the nearest listed
  shock. Each is valued one day after `D` and at the first short leg's expiry; longer-dated legs
  are valued at the shifted IV (§6.1: American legs by the tree, XSP's by BSM). IVs are floored at
  1%. The stress loss is the worst P&L
  across the grid. The unchanged case is there because long premium (straddles, long calls,
  debit spreads) loses most when nothing moves. These are illustrative stresses, not probabilities.
- **Front and back shocks (GP-21, P1-6):** a position with legs in more than one expiry (S04,
  S04w, S06, S07) also takes shocks that move its front expiry's IV and its later expiries' IV
  apart. Each is (price move; front, back vol points): `crash_term` (−20%; +25, +10),
  `front_event` (0; +10, 0), `back_rise` (0; 0, +5), `front_relief` (0; −10, 0) and `calm`
  (0; −5, −2). They are valued like the others and count in the worst stress.
- **Reconciliation (GP-21, P1-1):** each position reports its maximum theoretical loss, its stress
  loss and its requirement side by side, with three checks: a defined-risk position's
  requirement equals its maximum loss; the stress loss doesn't exceed the maximum loss; a
  cash-secured put's requirement is (strike − premium) × 100 plus commission. A row that fails a
  check is listed in `summary.md`, not hidden. For positions with American shorts or legs in more
  than one expiry, the maximum loss is the option payoff at the first short expiry; it excludes
  assignment, financing, legging and forced liquidation, and the row says so. The stress loss is
  never clipped to the payoff bound: what exceeds it is reported as `model_uncertainty_excess`
  (GP-23).
- **Scenario grid (`position_scenarios.csv`):** P&L, delta, gamma, theta and vega at price moves
  of −20%, −10%, −5%, 0, +5%, +10% and +20%, at vol shifts of −5, 0 and +10 points, and at 0 and 7
  days and at the first short expiry. It covers eight representative names, one or two per class:
  SPY, IWM, XSP, XLF, XLE, F, BAC and NVDA (the repository's 500 KB file limit bounds the grid).

## 8. Capital scenarios and margin (GP-03)

The rules are the Reg T and CBOE minimum strategy-based requirements. Schwab's house requirements
may be higher, and the account's options approval level is not yet known, so every figure is
"illustrative, pending the PO's account details" (mandate §3).

- **A — $3,000 standalone, no borrowing, no outside collateral:**
  - The account is margin-enabled but never borrows (PO, 2026-12-08, GP-03), so defined-risk
    spreads are permitted. A pure cash account would allow only long options, cash-secured puts
    and covered calls; the documents note that as a caveat.
  - Every position is fully cash-secured. Its requirement is the cash that covers the worst case:
    the strike × 100 for a short put, the share cost for a covered call, the debit for long
    premium, and width × 100 for a credit spread.
  - In every case the premium received is applied.
  - Undefined-risk short options are not allowed.
- **B — $14,000 Reg T margin account; $3,000 sleeve; no intentional debit:**
  - Defined-risk positions need the same requirement as in A.
  - A naked short option's requirement is the premium + 20% of the underlying (15% for XSP)
    − the OTM amount, with a minimum of the premium + 10% of the strike (put) or of the
    underlying (call).
  - Five measures are kept apart for every position (PO, GP-23): (1) the maximum theoretical
    loss; (2) the initial and maintenance requirements; (3) the gross assignment cash, strike ×
    100 for every short put (`assignment_cash`); (4) the net settlement cash
    (`net_settlement`), what settling every short put's assignment needs once the position's own
    long puts are exercised; (5) temporary funding needs (the temporary-debit flags).
  - Measure 4 pairs each short put with the highest long put left at the same expiry. Covered at
    the same or a higher strike, it needs nothing; covered lower (a credit spread or condor), the
    position's maximum contractual loss; uncovered, its strike × 100. XSP's puts are cash-settled
    and deliver no shares, so measures 3 and 4 are zero for them.
  - A position fits B when its requirement and its net settlement cash fit the sleeve and, for a
    defined-risk structure, so does its maximum loss. A naked put's maximum loss is the stock at
    zero and a strangle's is unbounded; the requirement and the settlement cash bound those.
  - The same rule applies in A (GP-21, P1-2; GP-23). A position that fits but whose gross
    assignment cash exceeds the sleeve is flagged `fits_a_temp_debit` or `fits_b_temp_debit`:
    an early assignment would need a temporary debit until the shares are sold or the long leg
    is exercised. The flag is an operational constraint reported beside the fit, not part of it.
  - FINRA's $2,000 margin-account minimum is met.
- **C — B plus borrowing against the illustrative core portfolio:**
  - The core portfolio is $11,000 of marginable, fully paid securities with beta 1.0 to SPY
    (illustrative).
  - Stock and long options of 9 months or less need 100% of their cost in A and B, and 50% (stock
    only) in C. A long option of more than 9 months needs 75% of its cost in C.
  - Maintenance is 30% of long stock (Schwab's common house rate; FINRA's minimum is 25%).
  - Margin interest is 11.5% a year on any debit (illustrative).
  - Opening a position uses initial buying power: `14,000 − 0.50 × 11,000 = 8,500` (Reg T on the
    core). Holding it uses maintenance excess: `14,000 − 0.30 × 11,000 = 10,700`. A position
    fits C when its requirement fits the first and its maintenance on `D` fits the second (GP-21,
    P1-3).
  - Every fit is also reported at the five core/sleeve splits of Phase 2's capital amendment:
    $11,000/$3,000, $9,000/$5,000, $7,000/$7,000, $5,000/$9,000 and $3,000/$11,000.
  - For each structure, C reports one unit, and the units the $3,000 sleeve would carry at Reg T
    requirements ("levered units"). Both are stressed with the core portfolio falling −10%, −20%
    and −30% alongside the structure's underlying, moved by beta × the market move with §7's vol
    shifts. The study reports the equity left, the maintenance requirement, any margin call and
    whether the core portfolio would have to be sold.
- **Minimum practical account size:**
  - The bare minimum is the larger of the one-unit requirement and, for margin structures, the
    $2,000 minimum.
  - The risk-budget sizes are the account sizes at which one unit's worst stress loss (§7) is 5%,
    10% and 25% of equity. The theoretical maximum loss sits beside them: for a short put or a
    covered call it is the stock going to zero, which would make every budget size a multiple of
    the notional and hide the differences the stress grid shows.
  - These are comparisons, not cutoffs (mandate §8).

## 9. Groups (GP-05)

Each (underlying, structure) row is put in one group, with its reason written beside it. This is a
grouping, not a score: no row is dropped from the record.

1. **Structurally unsuitable under the examined configurations:** a leg has no two-sided quote on
   `D`, or one unit's requirement exceeds every scenario (A and B: the $3,000 sleeve, with the
   settlement rule of §8; C: $8,500 of initial buying power to open, $10,700 of maintenance excess to
   hold).
2. **Potentially suitable at higher capital:** one unit fits only C's borrowing capacity, not the
   $3,000 sleeve in A or B.
3. **Worth investigating with additional evidence:** one unit fits A or B, but the liquidity or the
   risk evidence is thin. Any of these places a row here:
   - a leg's open interest is under 100;
   - the round-trip natural spread is more than 25% of the position's maximum profit (or of its
     debit, for long premium);
   - the risk is undefined (S13).
4. **Potentially executable now:** one unit fits A or B, every leg has open interest of at least 100,
   and the round-trip friction is 25% or less.

The thresholds of 100 contracts and 25% sort rows into groups. They are not quality gates (mandate
§2). Fills are at the mid (GP-07), but the spread still counts here as evidence of liquidity (PO,
2026-12-08). The documents discuss each family's group across underlyings and give the evidence behind it.

## 10. Deliverables and commands

- `just gpc-pull --plan-only` gives the estimate; `just gpc-pull` fetches the snapshot into
  `data_cache/gpc/`.
- `just gpc run` works from the caches only. It writes `results/underlyings.csv`,
  `results/positions.csv`, `results/position_scenarios.csv`, `results/screen.csv`,
  `results/timestamp_reconciliation.csv` and `results/summary.md`, the tables the four documents
  quote.

## Decisions

### GP-01 · Bounded LSEG requests · PO (2026-12-08, the mandate)

The mandate's §5 reads: "Use existing caches and bounded LSEG requests wherever possible."
`just gpc-pull` is that request, sized in §4.2, and shown as a `--plan-only` estimate before it
runs. It is a current snapshot plus two depth samples per name. It is not a historical options
download (mandate §11).

- **Approved (PO, 2026-12-08):** the estimate was about 5,200 RICs (bars 159, field check 2,
  reference 100, discovery 637, grid 3,430, wings 700, depth 148), roughly 5 to 17 minutes.

### GP-02 · The universe · ENG (2026-12-08)

§3's list was chosen by category before any snapshot was taken. Lower-priced names are included
because a $3,000 account can secure a put only below a $30 strike. Large caps and NVDA are
included as comparisons, and XSP for its cash settlement. The PO may add or drop names before
Phase 2.

### GP-03 · Costs, rates and margin assumptions · ENG; costs and scenario A settled by the PO (2026-12-08)

- **Costs (PO, 2026-12-08):** $0.65 a contract; $0 for stock trades, exercise and assignment.
- **Scenario A's account (PO, 2026-12-08):** margin-enabled, never borrowing, so defined-risk
  spreads are allowed and fully cash-secured. A pure cash account is noted as a caveat.
- **Margin rates:**
  - Reg T and CBOE minimums: 20% / 10% for naked equity options, 15% / 10% for broad index
    options, 50% initial for stock, 75% for long options of more than 9 months.
  - Maintenance is 30% of long stock, Schwab's common house rate.
  - Margin interest is 11.5% (illustrative).
- **Rates:** `r` is the 3-month T-bill from CORP's cache.
- **Open:** the real holdings, their marginability and the approval level all wait for the PO
  (mandate §3).
  Until then, every capital figure is labelled illustrative.

### GP-04 · Representative structures · ENG (2026-12-08)

§6.2's legs are conventional, untuned choices (Δ≈0.30 for short premium, Δ≈0.80 for the PMCC's
long leg, 30-day shorts). One representative per family is enough for a feasibility screen. They
are not optimised (mandate §11), and Phase 2 can vary them.

### GP-05 · Grouping rules · ENG (2026-12-08)

§9's rules make the grouping reproducible. Its two thresholds are disclosed conventions. The
documents discuss every family's group, and the evidence stays in `screen.csv`.

### GP-06 · The closing bar's quote · PO (2026-12-08)

- **Seen:** the first run, with daily final quotes only. Its groups, but no write-up.
- **Found:** the daily bar's final bid and ask is often a quote from after the close. Most ETF
  and stock options stop trading at 16:00, and market makers widen their quotes after that.
  - EFA's ATM call read 0.31 bid against a 2.48 mid, and XLF's read 0.37 against a 3.70 ask.
  - SPY's and NVDA's stayed tight.
  - The effect inflated friction and shifted mids.
- **Asked:** add a bounded pull of every kept contract's hourly bid and ask on `D`, and use the
  15:00 ET bar's final quote (the live wheel's convention, LD-21)?
- **Outcome (PO):** yes. The estimate was 2,633 RICs, about 3 to 9 minutes, approved
  2026-12-08. The daily final quote stays the fallback, and both spreads are reported.

### GP-07 · Fills at the mid; the spread stays as liquidity evidence · PO (2026-12-08)

- **Asked:** the first run priced entries at the natural price (buy at the ask, sell at the bid),
  as the mandate's §8 reads ("use actual bid/ask quotes").
- **Outcome (PO):**
  - Every leg fills at its quote's mid, plus commissions. The quote is the closing bar's
    (GP-06).
  - The natural entry is reported beside the mid fill.
  - The round-trip spread keeps counting as liquidity evidence in §9's grouping.
  - This amends mandate §8 for Phase 1: the bid and ask set the mid and measure friction, and
    they are no longer the fill.

### GP-08 · An unchanged-market stress; XSP's cash settlement · ENG (2026-12-08)

- **Seen:** the closing-bar run (GP-06, GP-07), with its groups and per-position figures, while
  the documents were being written.
- **Found:**
  - §7's grid had no unchanged case. Long premium loses most when nothing moves, so SPY's
    straddle showed a worst stress *gain* and a minimum account of $0.
  - XSP's put spreads carried $70,000 of "assignment cash", but XSP is cash-settled and delivers
    no shares.
- **Changed:**
  - §7 adds an unchanged shock (0%, no vol shift).
  - §8's assignment rule no longer binds XSP: its `assignment_cash` is zero. A still secures the
    strike in cash.
- **Effect:** neither change moved a row between groups, because the groups depend on A or B
  fitting and A was unchanged. Long-premium stress figures and minimum account sizes rose.
  XSP's spreads now fit B.

### GP-21 · Phase 1 corrections (Phase 2 SPEC §2, P1-1 to P1-8) · PO (2026-12-08, GP-14)

- **Seen:** Phase 2's mandate §1 and the PO's GP-14, which approved stage 0 and asked for the
  corrections before any Phase 2 outcome is observed.
- **Found:**
  - Maximum loss, stress loss and collateral were reported apart, never tied to each other.
  - The assignment rule bound B only, so a $400 spread on a $600 name fit A but not B.
  - C used the $10,700 maintenance excess to open positions, where Reg T opens against initial
    buying power.
  - Option quotes from the 15:00 ET bar were solved against the underlying's 16:00 close.
  - S03 and S04 were 30-day variants, not the original weekly wheel and PMCC.
  - Every vol shock was parallel, so a calendar's front and back moved together.
  - S12 had no adjacent strikes to use, and matched S11 in 14 names.
- **Changed:**
  - §7 adds the reconciliation checks and the front and back shocks (P1-1, P1-6).
  - §8 applies the assignment rule in A as in B, with temporary-debit flags, and splits C into
    opening and holding capacity, at five core/sleeve splits (P1-2, P1-3).
  - §6.1 solves IVs against the 15:00 ET bar's last trade (P1-4).
  - §6.2 renames S03 and S04 and adds S03w and S04w (P1-5).
  - §4.2 adds stage 0's adjacent wings. Only S12's wing search sees them: every other structure
    and every underlying measure uses Phase 1's contracts, and a contract asked only as an
    adjacent wing is never a condor short (P1-7).
  - `just gpc run` was rerun and the four documents updated (P1-8).
- **Effect:**
  - 135 of the 495 earlier rows changed group. 122 defined-risk rows (S09–S12 credit spreads and
    condors, S15 hedges) moved from E or I to H: their requirement fits the sleeve, but an early
    assignment's cash doesn't, now in A as well as B. 11 of them had been E. 13 rows moved from H
    to U: one unit needs $8,560 to $10,669, above $8,500 but within the old $10,700.
  - S03w and S04w add 70 rows: S03w 3 E, 1 I, 27 H, 4 U; S04w 1 E, 21 I, 8 H, 5 U.
  - Groups now: 65 E, 161 I, 292 H, 47 U (565 rows, against 72, 250, 148 and 25 of 495).
  - P1-4 moved prices by at most 0.09% (KRE) and median IVs by at most 0.2 vol points; no row
    changed group because of it.
  - P1-7: S12's wing is the adjacent listed strike on all 68 sides. Of the 14 names where S12
    matched S11, 13 still match: there S11's next z-level strike already is the adjacent listed
    strike. XLY was a real gap, now filled: S12 is 113/112 on the puts and 122/123 on the calls,
    where S11 is 113/110 and 122/125. Every other row keeps Phase 1's legs; only S12's differ, in
    SPY, XLK, XLV, XLY, SMH and WMT.
  - P1-1: 12 rows fail a check, listed in `summary.md`.
    - **Quotes, 3 rows.** XLI and XLY S10 have a mid credit larger than their width, and WMT S12
      takes $93 on its $1 widths. At the natural price each is a debit: the mids don't hold
      together, and a mid fill there isn't credible.
    - **Model, 6 rows.** EEM S08, XLF and XLV S10, XLE S12, and T S11 and S12 lose $1 to $8 more
      than their maximum loss in a day-after shock. Each leg keeps its own IV, so the model can
      value a spread beyond its width before expiry.
    - **Calendars, 3 rows.** TLT, PFE and VZ S06 lose $6 to $14 more than their debit at the
      front expiry after the +20% shock. These names yield 4% to 6%, and the European model
      values the deep-ITM back call below intrinsic, where an American call can't fall. The front
      and back shocks don't break the bound on any row.

### GP-23 · Assignment cash net of protection; the American stress model · PO (2026-12-08, Phase 2 SPEC GP-23 §1, §5)

- **Seen:** GP-21's results, and `phase2/SPEC.md` GP-22's question 1 on spreads' assignment cash.
  No Phase 2 backtest had run.
- **Decided (PO, `phase2/SPEC.md` GP-23):**
  - §1: five measures are kept apart for every position, in every account: maximum theoretical
    loss, collateral, gross assignment cash, net settlement cash after protection, and temporary
    funding needs. A defined-risk structure isn't "higher capital" because its gross assignment
    notional exceeds the sleeve: its fit rests on the first, second and fourth. The gross cash
    and the temporary-debit flags stay beside the fit as operational constraints.
  - §5: American legs are valued with an American model in the stress estimate; the front and
    back shocks are kept; payoff limits, modelled losses and model uncertainty are reported
    apart, and losses are never clipped to a bound.
- **Changed:**
  - §8 adds `net_settlement` and fits A and B on the requirement, the net settlement cash and,
    for defined risk, the maximum loss. The temporary-debit flags now mark fitting rows whose
    gross cash exceeds the sleeve. C reports both figures and doesn't gate on either (GP-22).
  - §6.1 and §7: revaluation prices American legs with `american.py`'s tree, XSP's with BSM;
    Greeks stay on BSM. `positions.csv` adds `model_uncertainty_excess`, the stress loss beyond
    the payoff bound.
  - `summary.md` adds a table of gross against net assignment cash by structure.
  - ENG: the maximum-loss test applies to defined-risk families only (`margin.DEFINED`). Applied
    to every row, it would have dropped XSP's naked put from B at the larger sleeves (its loss,
    the index at zero, is $68,000) while passing the strangle, whose loss is unbounded. With it
    limited to defined risk, no row outside the spreads and hedges changed its fit.
  - ENG: `underlyings.py` sums ORD's IV−RV gaps in a fixed order; `vrp_mean` had varied in its
    17th digit between runs.
- **Effect on the groups:** 123 of 565 rows changed group. Now 77 E, 271 I, 170 H, 47 U (65,
  161, 292 and 47 before).
  - 122 rows left H, exactly those GP-21's gross rule had put there: S09 30, S10 30, S11 29,
    S12 29 and S15's SPY, QQQ, IWM and DIA hedges. 11 went to E (the credit spread on SPY, IWM,
    TLT and NVDA; the condor on SPY and IWM; the narrow condor on IWM; the four hedges) and 111
    to I, on friction or open interest. All 122 carry the temporary-debit flag ($3,100 to
    $70,000 gross).
  - VZ's diagonal (S07) moved from I to E: valued with early exercise, its T90 call on a 6%
    yielder lifts the modelled maximum profit from $183 to $189, which brings its round trip
    from 25.6% to 24.9% of it.
  - Uncovered puts and strangles are unchanged: their net settlement is their strike cash. 75 of
    them (19 S01, 19 S03, 17 S03w, 20 S13) fit B's Reg T requirement but not that cash; under
    GP-21 they carried the temporary-debit flag, now they don't, because the cash is a fit
    criterion.
- **Effect on the reconciliation:** 14 rows fail a check, against 12.
  - Fixed: the three calendars (TLT, PFE, VZ S06). The tree doesn't value the deep-ITM back call
    below intrinsic.
  - Unchanged, quotes: XLI and XLY S10 and WMT S12, whose mids imply a credit at or above the
    width.
  - Unchanged, cross-strike IVs: EEM S08, XLF and XLV S10, XLE S12, T S11 and S12, by $1.19 to
    $7.64. In each the short leg's IV is above its long neighbour's (XLF $55 put 21.0% against
    $54.5 put 18.2%; EEM's short call 41.3% against its long call 24.5%). Each leg keeps its own
    IV, and a parallel shift keeps the gap, so before expiry the short leg holds more time value
    than its neighbour and the spread is worth more than its width. Early exercise doesn't touch
    that, so these persist under the American model, moving by cents.
  - New, $0.04 to $0.18: XLY S09 and S11, XLU S11 and S12, XLV S12, a day after −30%. The
    European model had valued the deep-ITM puts below intrinsic, which hid them. Now the put
    spread is worth its full width, and a short put with the higher IV (XLY) or the condor's call
    spread, still worth a few cents, puts the total just over the bound.
  - The excess is reported, not clipped: `model_uncertainty_excess` in `positions.csv` and the
    "Model excess" column in `summary.md`.
- **Documents:** `CAPITAL_AND_MARGIN.md` §1–5, `STRATEGY_SUITABILITY.md` §1, §3–6,
  `UNDERLYING_SUITABILITY.md` §2, §3, §6 and `DATA_COVERAGE.md` §3, §5 updated to the rerun.
