# GPC-01 Phase 1: underlying suitability

This file describes each of the 35 underlyings in `SPEC.md` §3 as a vehicle for option
structures in a small account. It covers what a contract costs, how well its chain is quoted, and
what can go wrong with it. Every figure comes from `results/underlyings.csv` and
`results/summary.md`, which `just gpc run` generates from the caches. The protocol is `SPEC.md`,
and the limits of each measure are in `DATA_COVERAGE.md`.

This is a description, not a ranking. No underlying is accepted or rejected here. The groups
(`SPEC.md` §9) apply to an underlying *and* a structure together, and `STRATEGY_SUITABILITY.md`
discusses them.

## 1. The snapshot day

Every chain measure comes from one session, `D` = **Monday 2026-12-07**, quoted from the hourly
bar ending at 15:00 ET (GP-06). IVs are solved against the underlying's last trade in the same bar
(GP-21).

The session followed a volatile autumn:

- 60-day realized vol was above its one-year level for 23 of the 35 names: SPY's was 20% against
  15%, NVDA's 79% against 51%, and INTC's 106% against 87%.
- 20-day realized vol was higher still: NVDA's 127%, SMH's 88%, QQQ's 43%.
- 30-day ATM implied vol sat *below* 60-day realized vol on most ETFs (IV/HV60 0.75–0.95). On 10
  of the 16 single stocks it sat above (1.03–1.39).

As a result, option prices, and therefore premiums, requirements and stress figures, are those of
an elevated-vol market. A calmer day would show smaller premiums, tighter spreads and smaller
requirements for naked shorts. The relative picture across names should hold better than any one
dollar figure.

## 2. What sets a name apart in a $3,000 sleeve

Three properties decide most of what follows:

1. **Contract notional** (price × 100). It sets the cash a short put needs if it is assigned, the
   cost of 100 shares, and the size of every Greek per contract.
   - Only four names have a 0.30-delta put whose assignment fits $3,000: F ($1,150), SOFI
     ($1,200), T ($2,200) and PFE ($2,800).
   - SPY and XSP need $70,000.
   - A spread's long put settles its assignment, so for credit spreads, condors and hedges the
     strike cash is an operational flag (a temporary debit), not a capital need (GP-23).
2. **The chain's quoted spread**, measured as (ask − bid) ÷ mid. It sets the cost of every round
   trip, and it weighs most on structures with small credits and narrow widths.
3. **Strike step.** A fine step ($0.50–$1) lets a defined-risk structure be built small; a coarse
   one ($5) forces a wider, larger unit.

### 2.1 Notional and steps

| Class | Names | Contract notional | Step near the 0.30Δ put |
| --- | --- | --- | --- |
| Broad-market ETFs | SPY, QQQ, IWM, DIA, EFA, EEM | $5,800 (EEM) – $72,100 (SPY) | $0.50–$3 |
| Diversifiers | TLT, GLD | $8,100; $34,600 | $0.50; $1 |
| Sector ETFs | XLF … KRE | $4,400 (XLU) – $42,300 (SMH) | $0.50–$3 |
| Lower-priced equities | F, SOFI, T, PFE, KMI, BAC, VZ, INTC | $1,200 – $5,600 | $0.50–$1 |
| Large caps | AAPL, MSFT, JPM, XOM, KO, WMT | $9,600 – $45,900 | $1–$5 |
| Benchmarks | NVDA, TSLA | $13,100; $36,800 | $5 |
| Index comparison | XSP | $72,200 | $1 |

### 2.2 Quoted spreads on the snapshot

The table gives the ATM call about 30 days out, at the 15:00 ET bar. The last column is the
median of ORD's daily ATM ~30-day spreads over the past 12 months (2018–2026 cache), where ORD
covers the name.

| Name | ATM spread ~30d | ORD 12-month median | Reading |
| --- | --- | --- | --- |
| SPY | 1% | 0.5% | Tightest in the universe |
| NVDA | 2% | — | Tightest single stock |
| QQQ, IWM, TLT, GLD | 2% | 1–3% | Tight |
| XSP | 3% | — | Tight at the money; thin away from it (below) |
| AAPL, DIA, INTC, TSLA | 5% | 2–4% | Tight |
| MSFT, SMH, XLF, XOM | 8–11% | 3–17% | Moderate |
| XLE, KO, F, PFE, XLP, BAC, VZ, EEM | 14–18% | 5–15% | Moderate to wide |
| XLU, XLI, XLY, JPM, XLV, XLK, T, KMI | 20–30% | 6–16% | Wide |
| EFA, SOFI, KRE, WMT | 35–68% | 5% (WMT) | Very wide on `D` |

Three cautions:

- **One session's spread can mislead.** WMT's 68% and JPM's 22% come from ATM contracts with open
  interest of 20 and 67, quoted 2.75/5.60 and 8.50/10.55 at 15:00. ORD's medians for the same
  names over 12 months are 4.5% and 5.8%. The more liquid neighbouring strikes were tighter
  (WMT's $130 call: 1.70/2.35).
- **The daily bar's final quote is worse for thin funds.** It can come after the close, which is
  why GP-06 uses the closing bar. EFA's daily final spread was 152% and XLP's 152%, against 35% and
  16% at 15:00.
- **For low-priced names, percentage spreads overstate the cost.** On a $0.40 option, one $0.05
  tick is 12%. In dollars, F's and SOFI's spreads are among the smallest in the universe.

### 2.3 Open interest

The figures below are open interest at the 0.30-delta put ~30 days out (`results/summary.md`).

- **Deep:** SPY (5,202) and NVDA (2,363). XLF, F, BAC, SOFI and INTC hold 290–900.
- **Thin:** DIA (2), XLU (4), XLK (7), EEM (8), KO (12) and XLV (24) hold under 30 contracts at the
  strike a short put would use. XLI and XLY had no open interest recorded at the target, so the
  column is blank for them.
- **XSP:** 398 at the 0.30-delta put, but only 11 at the deep-ITM LEAP call and 12 at the
  ATM call ~30 days out. XSP is quoted well, but few contracts are open away from the most traded strikes.

## 3. Class by class

### 3.1 Broad-market ETFs: SPY, QQQ, IWM, DIA, EFA, EEM

- **SPY and QQQ have the best chains in the study.** SPY's spreads are 1%, its open interest is
  deep and three weeklies are listed. QQQ's spreads are 2%. Their notionals ($72,000 and $64,000)
  rule out cash-secured puts, covered calls and the wheel at any size the sleeve can hold, and
  they make even one LEAP call cost $11,800–13,900. SPY is "executable now" for five structures:
  the calendar, the debit spread, the credit spread, the condor and the hedge. An early
  assignment of the spreads' American short put would need $62,500–70,000 for a day or so, until
  the long put is exercised: each of those rows carries the temporary-debit flag (GP-23). QQQ's
  calendar, debit spread and hedge are "executable now"; its spreads and condors are
  "investigate" on friction.
- **IWM is the most practical broad-market name for this account.** Its notional is $27,000, its
  step at the short put is $0.50, its spread is 2%, and its options carry the same market beta
  (1.08) as SPY. Eight of its rows are "executable now", the most of any name: calendar, diagonal,
  debit spread, straddle, credit spread, both condors and the hedge. The spreads, condors and
  hedge carry the temporary-debit flag: an assignment would need $24,500–26,300 until the long
  put is exercised.
- **DIA's chain is thin.** Its 30-day spread is 5% (10% on the daily final quote) and its open
  interest is 2 at the short put. Only its hedge is "executable now". It offers nothing that SPY
  doesn't.
- **EFA and EEM are cheap but poorly quoted.** EFA ($102) has open interest of 893 at the put but
  a 35% ATM spread. EEM ($58) has an 18% spread and open interest of 8. Their 60-day vols
  (17% and 33%) and betas (0.75 and 0.96) add some diversification to a US core, but each would
  need several days of quotes before it could be judged.

### 3.2 The index comparison: XSP

XSP gives SPY's exposure with different mechanics:

- **European, cash-settled.** There is no early assignment and no shares to finance. A short put's
  gross assignment cash and net settlement are zero (`SPEC.md` §8), so its spreads carry no
  temporary-debit flag. Its credit spread and hedge are "executable now", as SPY's are since
  GP-23; under GP-21's gross rule they were the only ones of their kind.
- **Broad-index margin.** A naked put needs 15% of the underlying instead of 20%. One naked
  0.30-delta put needs $8,600, against $12,300 for SPY's.
- **Section 1256 tax treatment.** Its gains are taxed 60/40 (`DATA_COVERAGE.md` §4).

Its weaknesses are listing and depth:

- It has no January LEAPS. Its LEAP here is December 2027 (December 2028 wasn't asked).
- Open interest drops to 11–95 contracts on the deep-ITM call and the condor's wings.
- Its legs fill at the mid only in the model (GP-07). A live order on an 11-lot open interest
  would likely give up more.

CORP's cache already holds XSP's weekly chains from 2018 to 2026, so a Phase 2 study of
defined-risk structures on XSP needs no new download.

### 3.3 Diversifiers: TLT, GLD

- **TLT is the cleanest small-notional name in the universe.** Its notional is $8,100, its step
  is $0.50, its spread is 2%, and it has deep open interest (10,821 at the deep-ITM LEAP call).
  Its beta to SPY is 0.08 and its 60-day vol is 12%, the lowest here.
  - Six of its structures are "executable now": long call, calendar, diagonal, debit spread,
    straddle and credit spread. The credit spread's assignment would need $7,900 until its long
    put is exercised (the temporary-debit flag).
  - It is the name whose Greeks least duplicate the core portfolio's.
  - Its 4.1% dividend yield matters for short calls: an ex-date falls before every T30 short.
- **GLD ($346) is well quoted (2%) but large.** Its beta to SPY is 0.32. The one "executable now"
  row is the calendar. The debit spread and the credit spread are "investigate" on open interest.

### 3.4 Sector ETFs: XLF, XLE, XLK, XLV, XLU, XLP, XLI, XLY, SMH, KRE

The sector funds are the weakest class on quote quality:

- Spreads at the 0.30-delta put run 8–65%. Open interest at that strike is under 30, or not
  recorded, for seven of the ten.
- Most rows land in "investigate" on open interest or friction, or in "higher capital": the
  stock-backed rows and the strangles. Their spreads and condors fit the sleeve but are
  "investigate" on friction or open interest.
  Six funds have no "executable now" row: XLK, XLV, XLI, XLY, SMH and KRE.
- The exceptions:
  - **XLF** ($56, $0.50 step, open interest 776 at the put): three "executable now" rows
    (diagonal, debit spread, straddle).
  - **XLE, XLU, XLP:** the long ITM call only.
- **SMH** behaves like a second NVDA. Its beta is 2.06, its 60-day vol 65%, and it had 40 days
  with a move over 5% in three years. Its $42,000 notional also puts it with SPY for size.
- **KRE**'s IV was 1.75 × its 60-day realized vol, the highest ratio here. KRE's history has the
  sharpest gaps of any fund: −12.3% in one day and −25.8% in five. Its chain prices that tail.

ORD's history covers XLF and XLE. Their medians are 11% and 10% over 2018–2026, and 17% and
15% over the past 12 months. The other sector funds have no cached option history, so their
spreads rest on this one day.

### 3.5 Lower-priced equities: F, SOFI, T, PFE, BAC, VZ, KMI, INTC

These are the only names on which an uncovered put's assignment, and so the cash-secured put,
fits the sleeve:

- **F, SOFI, T and PFE** fit both cash-secured puts and covered calls in $3,000.
  - F ($12) and SOFI ($13) have seven "executable now" rows each, including the cash-secured put,
    the covered call and both wheels.
  - Their credit spreads and condors are the only ones whose gross assignment cash also fits the
    sleeve (XSP's has none), but they are "investigate" on friction.
  - T and PFE fit, but their open interest and spreads place most rows in "investigate".
- **The price of that fit is single-name risk.**
  - F's worst day since December 2020 was −18.4% and SOFI's −15.4%. SOFI's beta to SPY is 2.28
    and its 60-day vol 54%.
  - One assigned F put is 38% of the sleeve, and the sleeve then holds one company.
  - Their high dividend yields (F 5.0%, T 4.8%, PFE 5.9%, VZ 5.8%) lift put premiums and make
    early assignment of short calls more likely before ex-dates. T's and VZ's next ex-dates are
    estimated at 2027-01-08, the T30 expiry.
- **BAC, VZ, KMI** ($33–49) need $3,200–4,700 at assignment: just above the sleeve.
- **INTC** was in a post-shock regime:
  - It fell 28.6% on 2026-10-30. Its 60-day vol is 106% and its IV 74%.
  - ORD's history gives it the only clearly negative average of IV minus later realized vol in
    the study: −4.8 points, with IV above realized vol in only 50% of months.
  - Its chain is liquid (5% spread, open interest 9,144 at the deep-ITM LEAP call).
  - Its 30-day PMCC is one of the two "executable now" 30-day PMCC rows, and its weekly PMCC
    the only "executable now" weekly one.
- **Their spreads look wide in percentage terms** (16–49% at the money for most, 3–8% in ORD's
  long history), but in dollars they are a few cents to a few dimes (§2.2).

### 3.6 Large caps: AAPL, MSFT, JPM, XOM, KO, WMT

- **AAPL and MSFT** have tight chains: spreads of 5% and 8%, and deep LEAP open interest. Their
  $35,000–46,000 notionals put every stock-backed structure out of reach.
- **AAPL** has three "executable now" rows (calendar, debit spread, straddle). MSFT has none: its
  calendar and debit spread use a leg with open interest of 69, its credit spreads and condors
  are "investigate" on friction (35% of the payoff at best), and its straddle ($3,806) is just
  above the sleeve.
- **JPM, XOM, KO, WMT:** their snapshot spreads (11–68%) are much wider than their ORD history
  (4.5–6% over 12 months), so their rows are mostly "investigate".
- **KO** stands out as a defensive name: beta −0.03 over three years, worst five-session move only
  −8.2%, and a VRP history close to the index funds' (IV above realized vol in 67% of months).

### 3.7 Research benchmarks: NVDA, TSLA

- **NVDA has the best single-stock chain in the universe.** Its spread is 2%, its open interest
  2,363 at the short put and 6,146 at the deep-ITM LEAP call, its step $5.
  - Its notional is $13,100, below SPY's.
  - Its beta to SPY is 2.19, its 60-day vol 79%, and it had 57 days with a move over 5% in three
    years.
  - Five of its structures are "executable now": calendar, diagonal, debit spread, straddle and
    credit spread. The credit spread carries the temporary-debit flag ($12,000 gross); its
    condors are "investigate" on friction.
  - Its cash-secured put needs $12,000 at assignment, so it fits only C.
- **TSLA** ($368) has tight spreads (5%) but a $36,800 notional. Its beta is 2.23, its worst day
  −15.4%, and it had 95 days with a move over 5%. Two rows are "executable now": calendar and
  debit spread.

The wheel's live NVDA trading, which runs outside this study, is a reminder that one unit of
NVDA's wheel is four times the sleeve.

## 4. Events

- **Earnings.** No name's estimated next earnings date falls before the T30 expiry (2027-01-08).
  The January season starts on 2027-01-12 (JPM) and 2027-01-13 (BAC). Every T60, T90 and LEAP leg
  spans at least one report:
  - the calendars' and diagonals' long legs;
  - the PMCC's and long calls' LEAPS;
  - the T90 hedge.

  The estimates add 91 days to the last report, so treat them as flags (`DATA_COVERAGE.md` §3).
- **Ex-dividend dates before T30.** 22 names have one:
  - every ETF except GLD (which pays none);
  - T, VZ, JPM and WMT among the stocks;
  - XSP, which carries SPY's dividend in its forward price but, being European, can't be
    assigned early.

  On the American names, these are the positions where a short call can be assigned early
  (`positions.csv`, `early_assignment_watch`).
- **Tail moves in the record.** Since December 2020, the worst one-day moves are:
  - INTC −28.6%, F −18.4%, NVDA −17.0%, SOFI −15.4%, TSLA −15.4% and KRE −12.3%;
  - −5.9% for SPY and −3.4% for TLT.

  The stress grid adds each name's worst five-session move (−6.5% for TLT, −43.2% for INTC) to
  the fixed shocks (`SPEC.md` §7).

## 5. History available for Phase 2

| Coverage | Names |
| --- | --- |
| ORD daily ATM and ±5% quotes, 2018–2026 | SPY, QQQ, IWM, EEM, TLT, GLD, XLF, XLE, F, BAC, T, PFE, INTC, VZ, KMI, AAPL, MSFT, JPM, XOM, KO, WMT |
| CORP weekly chains, 2018–2026 | XSP (and SPXW) |
| Hourly chains, 2026 (PMCC and wheel caches) | NVDA, QQQ, TSLA |
| None cached | DIA, EFA, XLK, XLV, XLU, XLP, XLI, XLY, SMH, KRE, SOFI |

The two expired depth samples answered for every name: one expired ATM call per name, December
2024 and December 2021. The exception is TSLA's December 2021 call: its pre-split strike can't be
spelled in a RIC. LSEG therefore keeps expired option history for every name in the universe, and
a Phase 2 download is possible for any of them.

For ORD's names, IV minus later realized vol averaged 0 to +2 vol points over 2018–2026 (INTC:
−4.8). IV was above later realized vol in 50–72% of months, and the 5th percentile was −4 to −37
points:

| Name | Mean IV − RV | Share IV > RV | 5th percentile |
| --- | --- | --- | --- |
| XLF | +1.9 | 72% | −9 |
| SPY | +0.4 | 67% | −11 |
| KO | +0.6 | 67% | −10 |
| IWM | +1.0 | 65% | −9 |
| TLT | +0.5 | 61% | −4 |
| F | +1.2 | 58% | −16 |
| INTC | −4.8 | 50% | −37 |

This is a description of past compensation, not a test of any structure (`DATA_COVERAGE.md` §3).
The mean is small because a few crash months offset many calm ones. The share and the 5th
percentile describe that trade-off better than the mean.

## 6. Reading across

- **Best quoted, too large for stock-backed structures:** SPY, QQQ, AAPL, MSFT, NVDA, TSLA, GLD.
  The sleeve reaches them only through spreads and calendars.
- **Small enough for stock-backed structures:** F, SOFI, T, PFE. They bring single-company gaps
  and, outside F and SOFI, thin open interest.
- **Best balance of size and quote quality:** IWM, TLT and XLF, each with a $0.50 step, spreads of
  2–11% and open interest in the hundreds or more. NVDA too, if its beta of 2.2 is wanted.
- **Quoted too thinly on this day to judge:** DIA, EFA, EEM, XLK, XLV, XLU, XLI, XLY, KRE. Their
  rows sit in "investigate" until several sessions of quotes exist.
- **Comparison only:** XSP. Its settlement removes early assignment and any assignment cash, so
  its credit spread and hedge are "executable now" without the temporary-debit flag that SPY's
  carry. Its open interest away from the money is thin.
