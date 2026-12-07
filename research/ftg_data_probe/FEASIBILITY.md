# FTG-01: data availability feasibility

Research only. Nothing here is a strategy, a parameter or a backtest.

- **Universe:** AAPL.O, MSFT.O, NVDA.O, AMD.O, AVGO.O, SWKS.O, QCOM.O, MU.O, AMAT.O, LRCX.O.
- **When:** probed 2026-12-07 through the repo's LSEG connection (`lseg-data` 2.1.1), in about 140 small, bounded requests.
- **Session:** the **platform session**, the headless app key the nightly jobs use. Workspace (desktop) was not running, so its entitlements, which can differ, are **untested** (see [Next steps](#next-steps)).
- **Evidence:** every raw answer is in `data_cache/probes/ftg_*.json` (gitignored). The CSVs in [`samples/`](samples/) are cut from them, and `samples/field_status.csv` gives one line per request with LSEG's own wording.

## Summary

| # | Dataset | Access (platform key) | Point-in-time? | Verdict |
|---|---|---|---|---|
| 1 | Supply-chain relationships (`TR.SCRelationship*`) | **Denied.** All six fields resolve but are not entitled | Can't be tested | **Blocked**: entitlement needed |
| 2a | Consensus (mean, high, low, std dev, count) | Yes | **Yes**, by calculation date; per-share values are split-restated | **Feasible** |
| 2b | Analyst-level estimates (value, broker, timestamp) | Yes; some brokers anonymised | **Yes**: each estimate has its own UTC timestamp | **Feasible**, needs de-duplication |
| 2c | Actuals (EPS, revenue) | Yes | Report-time stamped; split-restated | **Feasible** |
| 2d | Company guidance | Yes, with timestamps and text | Activation-time stamped | **Partly usable**: multi-field rows misalign |
| 2e | Ready-made revision counts | No field found (7 names tried) | n/a | Derive from 2b |
| 3 | Earnings dates **and times** | Yes, via I/B/E/S report date. `TR.Event*` is **denied** | Realised dates only; no history of *expected* dates | **Feasible** |
| 4 | Releases and call transcripts | News: **no scope**. Filings: **counts only**, no document fields | n/a | **Blocked** on this key (guidance text is a partial stand-in) |
| 5a | Daily equity prices | Yes, 2018-01-02 → 2026-12-04, all 10 | Adjusted by default; unadjusted available | **Feasible** |
| 5b | Option bid/ask (expired contracts) | Yes, 2018 → 2026, all 10 | Daily end-of-day quotes as they were | **Feasible**, with split handling |

## 1. Supply-chain relationships

- **Access:** every request was refused with `LDError: The access to field(s) denied`:
  - the six fields together, each field alone, as of 2018-06-29, 2021-06-30 and 2024-06-28, and over the 2018–2026 range (`samples/field_status.csv`, part `supply_chain`).
  - The refusal is *access denied*, not *unable to resolve*, so LSEG knows the fields; this key isn't entitled to them.
- **Historical as-of snapshots vs present-day only:** **not determinable on this entitlement.** The probe was built to answer it:
  - It asks the same two names (AAPL, NVDA) as of three past dates and today, and scores each answer's overlap with today's (Jaccard 1.0 means "today's list, re-served").
  - It will answer the question on the first run with an entitled session.
  - Until then, treat point-in-time supply-chain history as **unproven**. A vendor's "as of" parameter often re-serves today's relationships, so a test with an entitled session must settle it before any backtest relies on it.
- **Volume:** n/a until entitled.

## 2. Estimates, actuals, guidance, revisions

**Working fields and parameters**

| Need | Fields | Parameters |
|---|---|---|
| Consensus now | `TR.EPSMean`, `TR.RevenueMean`, `TR.EPSHigh`, `TR.EPSLow`, `TR.EPSStdDev`, `TR.EPSNumOfEst`, `TR.EPSNumIncEstimates` | `Period=FQ1` (FQ2…, FY1…) |
| Consensus as of a past date | the same, plus `.fperiod`, `.calcdate`, `.periodenddate` | `Period=FQ1, SDate=2019-03-15` |
| Consensus path, daily or weekly | the same | `SDate, EDate, Frq=D` or `Frq=W` |
| A fixed fiscal period | the same | `Period=FY2021`; a quarter is `FQ32020` (Q3 of FY2020). `FQ2020Q3`, `FQ3 2020`, `FQ3FY2020`, `2020Q3` and `FQ3-2020` are rejected |
| Analyst detail | `TR.EPSEstValue` + `.date`, `.fperiod`, `.brokername` (also `.analystname`); `TR.RevenueEstValue` | `Period=FQ32019, SDate, EDate` (a range; one as-of date returns empty) |
| Actuals | `TR.EPSActValue` + `.date`, `.fperiod`, `.periodenddate`; `TR.RevenueActValue` | `Period=FQ0, Frq=FQ, SDate, EDate`. **Without `Period=FQ0`, `Frq=FQ` returns annual rows only** |
| Guidance | `TR.GuidanceDate`, `TR.GuidanceMeasure`, `TR.GuidanceLowValue`, `TR.GuidanceHighValue`, `TR.GuidanceCurrency`, `TR.GuidanceText`, `TR.GuidanceMeasure.fperiod` | `SDate, EDate` |

**Not found** (LSEG: "unable to resolve"):
- `TR.EPSNumDecEstimates`, `TR.EPSNumUpRevisions` and six other revision-count spellings;
- `TR.EPSSurprise`, `TR.EPSSurprisePct`, `TR.RevenueSurprise`;
- `TR.GuidanceLow`, `TR.GuidanceHigh` and `TR.GuidanceMean` (the `…Value` forms work).

Surprise can be computed from actuals minus the last consensus before the report.

**Sample records**

Consensus as of 2019-03-15 for the quarter that was FQ1 then (`samples/estimates_consensus_asof.csv`):

| Instrument | EPS mean | Period | Calc date | Period end | Revenue mean |
|---|---|---|---|---|---|
| AAPL.O | 0.59193 | FY2019Q2 | 2019-03-15 | 2019-03-31 | 57,429,342,680 |
| NVDA.O | 0.02032 | FY2020Q1 | 2019-03-15 | 2019-04-30 | 2,197,249,700 |
| MU.O | 1.70258 | FY2019Q2 | 2019-03-15 | 2019-02-28 | 5,867,622,960 |

Analyst detail for AAPL FY2019Q3, from the 2019-01-01 to 2019-03-31 window (`samples/estimates_detail_revisions.csv`):

| EPS estimate | Entered (UTC) | Period | Broker |
|---|---|---|---|
| 0.6325 | 2018-11-28 06:24 | FY2019Q3 | WEDBUSH SECURITIES INC. |
| 0.5 | 2018-12-06 08:12 | FY2019Q3 | ROSENBLATT SECURITIES, INC. |

**Coverage**
- Actuals with report times: 10 of 10 names, FY2018Q1 to the latest quarter, 35–36 quarters each (358 rows in one request).
- Consensus history: back to 2018 at least on every trial; 2019 and 2022 as-of answers came back for all names asked.
- Analyst detail for one name-quarter: 2,135 rows, 1,241 distinct, 35 brokers (16 shown as `Permission Denied nnnn`, but their values and times still come through) and 219 rows with no value.
- Guidance: about 8,500 rows for NVDA over one year.

**Timestamp semantics**
- `.calcdate` is a date (midnight): the day the consensus was calculated.
- `TR.EPSEstValue.date` is **UTC**, to the minute. AAPL's next-quarter estimates start at 21:3x UTC on 2019-01-29, minutes after its 16:30 ET release (21:30 UTC in winter).
- `TR.EPSActValue.date` and `TR.EPSActReportDate` are **US Eastern wall-clock with no zone attached** (see §3).
- `TR.GuidanceDate` (labelled "Activation Date") also reads as ET. NVDA's 2024-05-22 guidance activates at 16:20:07 (the release) and 17:00 (the call).

**Point-in-time or reconstructed?**
- **Consensus composition is genuinely point-in-time.** An as-of date returns the quarter that was FQ1 on that date (`fperiod` rolls), the count of estimates then, and a value that moves day by day before the report. AAPL FY2020Q3 is 0.496 on 2020-05-01 and 0.51089 by August (`samples/estimates_fixed_quarter_daily.csv`).
- **Per-share values are restated for later splits.**
  - NVDA's 2019 FQ1 consensus reads 0.02032, which is the then-reported ≈ $0.81 divided by 40 for the 2021 and 2024 splits.
  - AAPL's 2018 actuals read at a quarter of the reported value.
  - `Adjusted=0` is accepted and ignored.
  - So historical per-share numbers carry today's share basis. Ratios and surprises are unaffected; levels compared with prices need unadjusted prices divided by the same factors. §5 gives both.
- **Actuals** are I/B/E/S "street" actuals, split-restated. Whether a later restatement overwrote the first print can't be told from these answers.
- **Analyst detail** is reconstructable point-in-time from each estimate's own timestamp. The window answer repeats each live estimate per day, so it needs de-duplication, and the empty-value rows (likely stopped or excluded estimates) need a rule before use.
- **Guidance** comes back as separately padded lists per field. In one-field-plus-key requests, values sit beside unrelated measures (e.g. a "Tot. Prod. Per Day (BOE)" measure for NVDA), so rows **can't be trusted across fields** without a reliable join key. The text is release and call excerpts.

**Estimated acquisition volume** (at the observed 1–4 s per request)

| Pull | Requests | Rows |
|---|---|---|
| Actuals and report times, all 10 names | 1 | ~360 |
| Fixed-quarter consensus paths, 10 names × 36 quarters | ~360 (or ~90 as rolling FQ1/FQ2 a year at a time) | ~27k |
| Analyst detail, 10 × 36 name-quarters | ~360 | ~0.5–0.8M raw, ~0.3–0.5M distinct |

Analyst detail is the largest pull at roughly 10–25 minutes; the platform key timed out on 3 of ~140 requests, so plan retries.

## 3. Earnings announcement dates and release times

- **Access:**
  - `TR.EventStartDate`, `TR.EventStartTime`, `TR.EventLastUpdate`, `TR.EventTitle` and `TR.EventType` (the corporate-events calendar) are all **denied**.
  - `TR.ExpectedReportDate` answers the next date only (midnight, no history).
  - Other time-field spellings don't resolve.
- **What works:** I/B/E/S report date and time.
  - `TR.EPSActReportDate` (or `TR.EPSActValue.date`) with `Period=FQ0, Frq=FQ, SDate=2018-01-01, EDate=2026-12-01`.
  - Revenue has its own `TR.RevenueActReportDate`, which matches.
- **Sample** (`samples/actuals_report_times.csv`): AAPL `2018-02-01T16:30:00` FY2018Q1; NVDA `2024-05-22T16:22:00` FY2025Q1; LRCX `2026-10-21T16:13:00` FY2027Q1.
- **Coverage:** every quarter 2018–2026 for all 10 names (35–36 each).
- **Timestamp semantics:** US Eastern local wall-clock, minute precision, no zone. The evidence:
  - Each company's modal time is its known after-close release slot: AAPL 16:30 (28 of 36), NVDA 16:20, MSFT about 16:05, QCOM, MU and AMAT about 16:00–16:01.
  - The same times hold in EST and EDT months.
  - UTC analyst revisions start minutes later.
  - 355 of 358 quarters report after the close (16:00–16:50). The three morning stamps are real before-the-open reports, each on the day of a merger announcement: AMD `2020-10-27T06:30` (Xilinx), AVGO `2022-05-26T07:01` (VMware) and SWKS `2025-10-28T07:02` (Qorvo). So the time does tell before-open from after-close.
  - An earlier probe in this repo (ORD) concluded "no time of day". Its adapter cut timestamps to dates; the time is there.
- **Point-in-time:** these are realised report times. The *expected* date before the event (what the market knew in advance) has no history here, since the events calendar is denied.
- **Volume:** one request for all names.

## 4. Earnings releases and call transcripts

- **News** (`lseg.data.news`, headlines and stories) is **refused** before any search: `ScopeError: Insufficient scope … Required scopes: {'trapi.data.news.read'}`. The key lacks the news scope, so press releases (Business Wire, GlobeNewswire), news-feed transcripts and publication timestamps can't be reached. All 10 news trials were refused, covering recent and 2019–2025 windows.
- **Filings** (`content.filings.search`, GraphQL) answers **counts only**:
  - AAPL has 3,408 documents and NVDA 3,697; for 8-Ks, AAPL has 3 in Jan–Feb 2019 and NVDA 16 in Oct 2025–Nov 2026.
  - Every document field (title, form type, filing date, file names) comes back null with `NO_ENTITLEMENTS_FOR_FIELD` (DW003).
  - Full-text search was refused (400).
- **Transcripts:** none reachable on this key. The closest stand-in is `TR.GuidanceText`: timestamped sentence-level excerpts from releases and calls, which is partial and doesn't align reliably across fields (§2).
- **Outside LSEG** (not probed): earnings releases are SEC 8-K Exhibit 99.1 filings on EDGAR, which carry a filing acceptance timestamp.

## 5. Daily equity prices and option bid/ask

**Equity** (`get_history`, daily, `TRDPRC_1, BID, ASK, ACVOL_UNS`)
- All 10 names, 2018-01-02 → 2026-12-04, 2,244 bars each, with a close every day and a two-sided bid/ask on 2,240–2,244 of them (`samples/prices_coverage.csv`). One request.
- **Adjusted by default.** NVDA's 2018-01-02 close reads $4.98.
- **Unadjusted:** `get_history(..., adjustments="unadjusted")` gives the prices of the day (`samples/prices_split_check.csv`):
  - NVDA reads 40× the adjusted price before 2021-07-20, then 10× until 2024-06-10.
  - AVGO reads 10× before 2024-07-15, and LRCX 10× before 2024-10-03.
- **Trap:** `get_data`'s `TR.PriceClose` with `Adjusted=0` silently returns **adjusted** closes (ratio 1.0 on every split day).

**Options**
- **What was asked:** expired monthlies, RIC form `ROOT{M}{DD}{YY}{strike}.U^{M}{YY}`, strikes of $1,000+ in tenths with a lower-case month. For each name, about 30 days before 5 expiries (Jun 2018, Jun 2020, Jun 2022, Jun 2024, Mar 2026), the probe asked ATM calls and puts on each plausible strike step plus ~5% OTM wings: 380 contracts (`samples/options_coverage.csv`).
- **Coverage:**
  - 314 of 380 contracts answered. Every name-expiry has at-the-money contracts except NVDA Jun 2024 (below). The misses are strike steps that weren't listed.
  - 273 had a two-sided quote on the entry day, and the median contract was two-sided on 98% of its days to expiry (minimum 44%).
- **Fields:** `BID`, `ASK`, `MID_PRICE`, `TRDPRC_1`, `IMP_VOLT`, `OPINT_1` from 2018. `DELTA` only from the 2022 sample on; it's empty in 2018 and 2020.
- **Splits:** contracts live across a split are listed under the **post-split strike**, with quotes in **mixed units**. NVDA's Jun 2024 95 call (`NVDAF212409500.U^F24`) bids 60.20 on 2024-05-20, the old 950 strike in pre-split dollars, and 29.35 on 2024-06-12 (`samples/options_split_sample.csv`). A pull must re-strike and re-scale around each split (NVDA 2021 and 2024, AVGO 2024, LRCX 2024, AAPL 2020).
- **Timestamp semantics:** one end-of-day row per session, keyed by trade date.
- **Point-in-time:** quotes are as they were. Underlying prices are adjusted unless asked unadjusted.
- **Volume:** ATM ± 10 strikes, calls and puts, every monthly, 10 names, 2018–2026 is about 21,000 contracts, or about 840 requests at 25 RICs a request (15–55 minutes). The repo's ORD cache (`data_cache/ord/`) already holds monthly panels for AAPL, MSFT and QCOM.

## Limitations of this probe

- **One session type:** platform only. Workspace (desktop) entitlements for supply chain, events, news and filings are untested.
- **Small samples:** 2–10 names per trial and 5 option expiries. Coverage claims beyond what was asked are inferences.
- **Unpublished field names:** names LSEG doesn't document were tried and recorded as "unknown field". A field may exist under a spelling not tried.
- **Timeouts:** three requests timed out once and answered on retry; a timeout was never recorded as "no data".

## Next steps

1. **With Workspace signed in**, rerun the blocked parts on the desktop session:

   ```bash
   just ftg-probe --part supply_chain --part events --part documents --session desktop
   ```

   This settles supply-chain point-in-time snapshots (the as-of overlap scores), the events calendar, and news and filings, if the desktop entitlements include them.
2. If they don't, supply-chain history, news and transcripts need an entitlement change: news scope `trapi.data.news.read`, supply chain, and filings document fields. Or they need a source outside LSEG.

**Outcome (2026-12-07):** the desktop rerun aborted before any request: Workspace was not running (`OpenState.Closed`), so step 1 is still open. The study itself, `research/fundamental_transmission/`, took relationships from SEC EDGAR's 10-K and 10-Q text instead (its SPEC §3, FT-02).
