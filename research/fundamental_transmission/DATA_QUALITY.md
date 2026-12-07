# FTG-01: data quality, coverage and relationship density

Everything below is reproducible from the gitignored caches with `just ftg run`; the raw LSEG
and EDGAR answers are kept a file per request under `data_cache/ftg/` and never overwritten.

## 1. What was acquired (2026-12-07)

| Source | What | Requests | Result |
| --- | --- | --- | --- |
| LSEG, platform session | I/B/E/S quarterly actuals with report times, EPS and revenue asked separately | 2 | 398 name-quarters, FY2017 → latest; 0 conflicts between the two answers |
| LSEG | Daily consensus (mean, std dev, count), FQ1 and FQ2, a calendar year a request | 20 | 49,900 rows; 0 rows where EPS and revenue disagree on date or period; 0 conflicts between the FQ1 and FQ2 answers |
| LSEG | Broker estimates with UTC timestamps, EPS and revenue asked separately | 376 | see §5 |
| LSEG | Daily OHLC and volume (split-adjusted) and unadjusted closes, 2016-06 → 2026-12-04 | 2 | 13 tickers (10 names, SPY, SOXX, XLK), no missing close; `SOXX` without the `.O` suffix is unknown to LSEG, `SOXX.O` answers |
| SEC EDGAR | Submissions (filing lists), XBRL company facts | 35 | 11 CIKs (Broadcom's predecessor files to May 2018) |
| SEC EDGAR | 10-K and 10-Q primary documents, 2017-01-01 → 2026-11-30 | 397 | all 397 downloaded |
| SEC EDGAR | 20 results 8-Ks' index pages and Exhibit 99.1 (the release audit) | 40 | all answered |

**Not acquired:** LSEG supply-chain fields (denied on the platform key), the events calendar,
news and transcripts (denied), and anything from the desktop session, which could not be opened
(Workspace not running; SPEC FT-02). Company guidance was not used (its fields don't join by
row: FEASIBILITY §2).

## 2. Timestamps

- **Report times:** 355 of 358 study reports are after the close (16:00–16:50 ET); three are
  before the open (AMD 2020-10-27 06:30, AVGO 2022-05-26 07:01, SWKS 2025-10-28 07:02, each on a
  merger announcement day). None falls between 13:00 and 16:00 ET, so treating every session's
  close as 16:00 (early-close days included) never misplaces an entry.
- **EDGAR acceptance:** UTC, verified against Apple's 16:30 ET results 8-Ks (FT-03).
- **Consensus:** calculation dates only; the pre-event value is always from a date strictly
  before the event's ET date. Every one of the 358 events found its reported quarter's
  consensus within 10 days (1 calendar day for most, at most 3).
- **Splits:** the unadjusted ÷ adjusted close changes exactly at AAPL 2020-08-31 (4:1), NVDA
  2021-07-20 (4:1) and 2024-06-10 (10:1), AVGO 2024-07-15 (10:1) and LRCX 2024-10-03 (10:1).
  I/B/E/S per-share values are on today's basis (FEASIBILITY §2), as are the adjusted prices, so
  EPS revisions ÷ adjusted price are consistent across splits.

## 3. Actuals: restatement audit (`results/restatement_audit.csv`, `release_audit.csv`)

- **Against XBRL, every study quarter (358; 355 with a usable fact, AMAT, LRCX and NVDA missing
  one each; 60 fourth quarters derived as the year less nine months):** the I/B/E/S revenue
  actual equals the first value the company filed for every name but Qualcomm (largest gap
  0.08%).
- **Qualcomm:** 6 quarters differ by more than 1%, up to −49% (FY2019Q3, the quarter of Apple's
  settlement payment) and −22% (FY2020Q4, Huawei's catch-up licence). I/B/E/S carries
  Qualcomm's non-GAAP revenue, which excludes these items; the consensus is on the same basis, so
  the surprise is consistent. This is a basis difference, not a restatement.
- **Later XBRL filings reported a different value** for 8 quarters (AMAT FY2018Q2–Q4, AMD
  FY2017Q4, Qualcomm FY2018Q1–Q4, the last recast for the 2019 revenue-recognition standard).
  I/B/E/S kept the first-reported figure in each (gap 0.0%, or Qualcomm's basis gap), so no
  actual was overwritten by a restatement.
- **Against the original earnings release (20 quarters, two per name):** 19 agree within 0.6%
  (the release rounds, e.g. AMD's "$4.8 billion"); Qualcomm FY2018Q1 differs by −1.0% (the
  release headlines GAAP revenue).

## 4. Relationships: density and audit (`results/relationships.csv`)

**Mentions.** The 397 filings name another universe company in 2,678 sentences: 266 customer,
20 supplier, 354 competitor and 2,038 other (trademarks, litigation, Qualcomm's Apple
licensing dispute, biographies, competitor lists). 153 customer/supplier evidence rows (104
distinct passages) in 145 filings remain.

**The network** (supplier → customer; who disclosed it; the strongest evidence):

| Supplier → customer | Disclosed by | Filings | Evidence | Revenue share stated | Valid (first accepted → last) |
| --- | --- | --- | --- | --- | --- |
| SWKS → AAPL | SWKS 10-K | 9 | "Apple … in the aggregate accounted for 47% / 51% / … / 69% of net revenue" | 47–69% | 2018-11 → 2026-11 |
| AVGO → AAPL | AVGO 10-K, 10-Q | 29 | "aggregate sales to Apple … accounted for approximately 20% of our net revenue" | 13–30% | 2017-03 → 2024-03 (then no longer named) |
| QCOM → AAPL | QCOM 10-K, 10-Q | 38 | "revenues from Apple … comprised 10% or more"; lower modem sales to Apple | ≥10% (9 filings) | 2017-07 → 2026-11 |
| LRCX → MU | LRCX 10-K | 9 | "most significant customers … included Micron" | ≥10% (4) | 2017-08 → 2026-08, gap 2025-08 → 2026-08 |
| AMD → MSFT | AMD 10-K, 10-Q | 40 | ">10% of revenue" (2017–18); then "success … dependent on … Microsoft Xbox" | ≥10% (3) | 2017-02 → 2026-11 |
| MU → NVDA | NVDA 10-K | 17 | "We purchase memory from Micron" | unknown | 2018-02 → 2026-02 |
| SWKS → MSFT | SWKS 10-K | 8 | named in a ~30-company "key customers include" list | unknown | 2017-11 → 2025-11 |
| MU → AAPL | MU 10-Q | 2 | "net sales to Apple of 11%" | 11% | lapsed 2017-06, before any event |
| MU → QCOM | QCOM 10-K | 1 | "purchase memory components … from Micron" | unknown | from 2026-11-04, after nearly every event |

- **Density.** 7 undirected pairs carry events; 9 of the 10 names take part (AMAT never does).
  461 of 3,222 source-target pairs (14%) are linked: 271 in development, 104 in validation, 86
  in the retrospective period, from 310 of 358 source events. Each year has 41–58 linked pairs.
  Roles split evenly (230 target-supplies-source, 231 source-supplies-target).
- **It is an Apple-centred network.** Three of the seven live pairs are Apple and its RF/modem
  suppliers; the rest are one memory pair each way (LRCX–MU, MU–NVDA) and Microsoft's two.
- **Exposure is mostly unknown.** A revenue share is stated for the target's side in 115 linked
  pairs (75 / 24 / 16 by period), almost all Apple's suppliers. H1b therefore has 8 entry dates
  in validation: insufficient by the pre-registered rule.
- **Is it dense enough?** For the pooled hypotheses (H1–H4), yes by the pre-registered bar:
  151 / 64 / 48 distinct entry dates (development / validation / retrospective), well above 20.
  For exposure-weighted transmission (H1b), no. And the pooled tests mix evidence of very
  different strength: a 69% revenue dependence and a name in a list both count as one link.

**Extraction audit.** Every distinct customer/supplier passage was read against its filing
(precision), and every "other" or "competitor" sentence with a trade word was read for misses
(recall). All corrections were made on passage evidence before any outcome was computed (the
first `build` ran after the last rule change):

1. Company-suffix periods ("Apple Inc. accounted for …") ended sentences early: dropped before
   splitting.
2. Long disclosures ("Apple, through sales to multiple distributors, …, in the aggregate
   accounted for 47%") and "constituted" / "comprised" were missed: window 260 characters, verbs
   added.
3. "Revenues from … Apple", Lam's semicolon lists ("customers accounting for greater than 10% …
   included … Micron") and Nvidia's "memory from Micron" were missed: patterns added.
4. False positives removed: a director biography ("Avago … a supplier of analog interface
   components"), Microsoft's "current or potential partners and customers, include Apple".
5. A tax rate in a royalty sentence was read as Apple's revenue share: a share must now be stated
   as a share of revenue.

After these, no false link remained in the review. Known residual weaknesses: Qualcomm sentences
about Apple moving to its own modems still read as customer evidence (true historically, but a
weakening link), and list membership (SWKS–MSFT) and dependence statements (AMD–MSFT after
2018) count as links with no materiality bar. **Recall is limited by disclosure:** most large
customers are anonymous ("Customer A": Nvidia's and Microsoft's cloud purchases, for example),
and the semiconductor equipment makers name customers outside the universe (Samsung, TSMC,
Intel). Applied Materials never names a universe company.

## 5. Broker estimates

All 376 requests were kept (EPS and revenue for each target quarter, a window from two reports
before to just after the quarter's own report): 3,235,804 rows, 1,251,238 distinct, 115 brokers,
30 of them shown only as "Permission Denied nnn", and 41% of rows with the analyst's name
withheld. **They are not usable, and the study uses none of them (FT-05).**

- **The columns don't line up.** Within a single answer, 12,523 of 12,751 named analysts (98%)
  appear under more than one broker; in one SWKS answer, all 19 named analysts appear under several
  brokers. 1,247,137 of the distinct rows (99.7%) are "ambiguous": one broker, one minute, several
  values. LSEG returns the value, `.date`, `.brokername` and `.analystname` of a windowed request
  in independent orders, so joining them by row (the only join a row offers) pairs estimates with
  the wrong broker and time. This is the guidance fields' padding problem (FEASIBILITY §2) in
  another form.
- **The build refuses them.** `normalize.detail_aligned` requires at most 5% of named analysts
  under several brokers; the check's counts are in `results/detail_check.json`. The broker net
  revision ratio (SPEC §6, secondary) is therefore missing for every pair. Before the check
  existed, 17 linked pairs had an NRR from rows that happened to be unambiguous; those values
  were meaningless and are gone.
- **Nothing else depends on them.** Every revision outcome (H1, H2) uses the consensus history,
  whose rows are matched by calculation date and absolute period (§2).
- **To recover them** would take a request shape that keeps the fields together (one date or one
  broker per request): a new LSEG pull, for the PO to approve.

## 6. Coverage of outcomes

- **Source surprises:** 358 of 358 events have z_rev and z_eps. Revenue beats are the norm:
  84% (development), 88% (validation), 96% (retrospective) of reports beat the consensus mean;
  median z_rev 1.4–1.8. So the "prediction" is "up" for nearly every pair (§FINDINGS).
- **Revisions:** R_rev(5) is missing for 63 of 3,222 pairs (12 linked): the target reported the
  quarter before any new calculation date, or the target's consensus row was missing.
- **Returns:** none missing.
- **Contamination (diagnostic):** among linked pairs, the target reported its own quarter inside
  the 5-session revision window in 26% and inside the 3-session return window in 18%; it filed
  an 8-K inside them in 42% and 26%. Earnings seasons overlap, so this is structural, not rare.

## 7. Limitations

- **Universe and survivorship:** ten mega-cap technology names chosen in 2026; every one
  survived and grew. Results say nothing about smaller or failed companies, and the "matched
  unlinked" control is the same nine names, all in one industry and highly correlated.
- **Not pristine:** these 2018–2026 events were already examined by ORD (2026-12-04), and the
  author knows the period's history (SPEC §9).
- **Timing:** daily bars; the entry is the first close after the release, so a same-evening or
  next-morning reaction is outside every return measured, by design.
- **No expected report dates:** contamination flags use realised dates and can't be an
  executable filter.
- **Prices:** split- but not dividend-adjusted (a few basis points on ex-dividend days).
- **One session type:** the desktop entitlement (supply chain, events, news) was not tested.
- **No broker-level estimates:** LSEG's windowed broker answers are misaligned (§5, FT-05), so
  analyst behaviour is seen only through the consensus mean.
