# PMCC Backtest

A symbol-agnostic backtester for the **Poor Man's Covered Call** (PMCC): a deep in-the-money, long-dated call held as a stock substitute, with weekly out-of-the-money calls sold against it. One engine runs two strategies, a fixed-rule baseline and a quant variant, on LSEG hourly data, and publishes the results as a static site on GitHub Pages.

> **Volatility thesis (in progress, 2026-11-21):** the fourth assignment, the final project's first part, is an investment thesis with a daily tracker: following equity-volatility spikes, options overprice the market's later moves when corporate credit stays stable and realized volatility starts to normalize. A nightly GitHub Action will pull the S&P 500 index's and VIX's closes from LSEG and the high-yield credit spread, compute the tracker (VIX against a 30-day volatility forecast and the realized volatility that followed, the shock episodes and their candidates, the credit condition), check the first wrong-if condition, and commit the results for a new page on the site with the thesis, its horizons, the charts, the wrong-if conditions, a rough alpha/cost note and the macro view. Only the thesis and its tracker are built now; the trading test waits for the backtesting assignment (TD-03). Built so far: the docs (T0-01) and the data probe, `thesis probe` (T1-01), the thesis's own command (TD-13), with its `thesis-probe` workflow run by hand, run by hand (done: TD-18 to TD-20); the tracker itself (T2-01): `run_tracker` in `pmcc/thesis/`, pure, computing each session's EWMA forecast, RV5 and RV20, VIX against the 30-day forecast vol, the matured realized vol, the shock episodes and their candidates, and the credit condition as known at each 20:30 decision, from `configs/thesis.yaml` and a 2014–2027 NYSE calendar (`configs/calendar_history.yaml` joined to the shipped one); its evidence, K1–K3, R5's note and statuses (T2-02); `thesis run` with its nightly `thesis` workflow, writing `live/thesis/thesis.json` for the site (T3-01, T3-02); and the page, `#/thesis`, with its home tile (T4-01), redesigned as a reading sequence (T4-02); and two exploratory rule versions, A and B, compared beside the original spike-based one (T4-04), its wording revised (T4-05). Its requirements are in [docs/THESIS-SPEC.md](docs/THESIS-SPEC.md), its decisions in the `TD-nn` part of [docs/DECISIONS.md](docs/DECISIONS.md) and its backlog in [docs/BUILD-PLAN.md](docs/BUILD-PLAN.md). Due Tue Nov 24 2026.

> **Live wheel (built, still running; 2026-11-15):** the third assignment runs the wheel live. A nightly GitHub Action reads the course order system's (Sanji's) book of our positions, pulls NVDA's option chain from LSEG headlessly, picks the week's option by the wheel's rules and writes `open_orders.json` at the repo root, which Sanji fills; a new page on the site shows the algorithm, the orders, the positions and fills, and each night's decision. Built so far: CI passes on Sanji's pushes (L1-01); the headless LSEG session and NVDA's close snapshot, `pmcc live-probe` (L1-02); the order language and its checks (L2-01); and one night's run, `pmcc live` with its rules in `configs/live.yaml`: it checks Sanji's book, sells a 0.30-delta put on a week's first session (its strike sent as its percent from the close, which Sanji applies to the open, LD-29), and writes `open_orders.json` at the root and under `mkt/`, with a row of `live/runs.jsonl` (L2-02, L2-03); and the nightly workflow, `.github/workflows/nightly.yml`, which runs it at 03:17 UTC (22:17 EST) or by hand (a run GitHub starts late, before the next open, still plans that session, LD-31), commits those files as the Actions bot and redeploys the site (L3-01); and the live page, `#/live/NVDA`, built from the `live.json` `pmcc export` writes: the algorithm and why, the open orders, Sanji's files and the run log, each pick with its quote at the close (L4-01); and a second nightly Action, `.github/workflows/vol.yml`, that pulls NVDA's volatility from LSEG (`pmcc vol`) for two charts on that page: ATM implied vol about 30 days out against 20-day realized vol, and the coming week's smile (L4-02); and the site is now "Algo Trading Strategies": `#/` is a home page with a tile per strategy, the live wheel first, over a moving background (L4-03, L4-04; LD-36, LD-37), and the bar holds a menu per strategy; the site calls the live wheel "Wheel forward test" (LD-38). Sanji isn't resolving orders yet, so the book reads as cash. Its requirements are in [docs/LIVE-SPEC.md](docs/LIVE-SPEC.md), its decisions in [docs/DECISIONS.md](docs/DECISIONS.md) and its backlog in [docs/BUILD-PLAN.md](docs/BUILD-PLAN.md). Due Tue Nov 17 2026.

> **Wheel (done; docs archived 2026-11-13 in [docs/archive/wheel/](docs/archive/wheel/README.md)):** a second strategy was added to the same engine and site: the wheel, which sells cash-secured weekly puts on NVDA, sells covered calls if assigned, and restarts when called away. Done so far: the put fetch plan, `pmcc fetch --wheel` (W1-01); NVDA's weekly puts over the window, cached in `data_cache/NVDA/wheel/` (W1-02); the S&P 500's closes, `configs/benchmarks.yaml` (W1-03); the wheel's own book and valuation (W2-01); its config, rules and bar loop, `configs/wheel.yaml` and `pmcc/wheel/` (W2-02); `pmcc wheel`, which writes `results/{SYM}/wheel.json` with its blotter, a ledger row per bar and its gate log, checked by `pmcc verify` and hand-audited against the raw quotes (W2-03; on NVDA, $25,000 to $29,171.50 over 26 weeks); and its metrics, cycle statistics, Trade P&L, the benchmark table against the baseline PMCC and the S&P 500, and each thesis claim's verdict (W3-01: it makes money and beats the PMCC's Sharpe, but not the S&P 500's return); and the fill evidence, every traded option's prints against its mids, with the friction runs at spread capture 0.25 and 0.50, `configs/wheel_friction/` (W3-02). The three results are committed in `results/NVDA/` (W3-03). The wheel's two pages are built (W4-01): **Wheel**, `#/wheel/NVDA`, with its NAV, the portfolio at any bar (picked on the chart, the ledger or a step, and kept in the URL), cycle statistics, blotter, gate log and ledger; and **Wheel review**, `#/wheel-review/NVDA`, with the thesis and each claim's verdict, the benchmarks, the fill evidence, the friction runs and the rules (WD-22). Its spec, decisions and backlog are archived in [docs/archive/wheel/](docs/archive/wheel/README.md). The PMCC below is finished and unchanged; its docs are archived in [docs/archive/pmcc/](docs/archive/pmcc/README.md).

> **PMCC status:** foundations (P0) are in place: toolchain, quality gates, CI, logging and import-boundary tests. The data layer (P1) is in: the domain primitives (integer money, option IDs, rule IDs, the ET session and bar model), the option RIC builder and parser, the LSEG adapter (session check and fail-soft history, tested against a fake that a contract test keeps true to lseg-data), batched requests (single-RIC verdicts, retries and the caret→live fallback), the NYSE session calendar (2025–2027, checked against each stock's trading days), chain discovery (strike increments, integer-cent strike bands, the fetch plan), `pmcc probe`, the raw cache and its loader (one parquet and sidecar per fetch unit, never overwritten), and `pmcc fetch` (an estimate before any option request, a resumable unit loop, a coverage summary) are in. The PO has reviewed the probes' reports and set the backtest window, the risk-free rate and each symbol's RICs in `configs/universe.yaml`. NVDA's full option chain over the window is cached (P1-09) and committed (DEC-05); QQQ and TSLA are set aside for now (P1-10 paused, DEC-15). Pricing (P2) is in: Black-Scholes and Greeks, a vectorized IV solver, the measures the rules read (ATM IV, expected move, RV20) and a chain pricer that prices NVDA's whole window in about 1.4 s; `pmcc fetch`'s coverage summary now counts IV failures. The strategy config is in (P3-01): `configs/_shared.yaml` and `configs/baseline_pmcc.yaml` hold every baseline rule with its thresholds and write-up, and the loader validates each rule's params and text, resolves `extends` and `overrides`, and hashes the result. The engine is in (P3-02 to P3-07): the look-ahead-proof `MarketView`, the accounting core (blotter events, book, marks, NAV, Reg T), the fill simulator, the baseline's rules and the bar loop with its gate log and runtime invariants, tested end to end on a synthetic market. `pmcc run` (P3-08) writes one run's result, `results/{SYM}/{run_id}.json`, as canonical JSON with its run manifest (the commit and whether the tree was dirty, the config, data and lockfile hashes); it takes the starting cash from `configs/universe.yaml`. `pmcc calibrate` (P3-09) sets each symbol's own value to twice its most expensive first long-leg entry, rounded up to $5,000, checks that it covers every entry, and writes it there with its basis: NVDA's is $15,000, final, from both strategies (quant's first long sets it; P5-01, DEC-30). Since 2026-10-05 every symbol has its own (PO, DEC-30, DEC-118), so a symbol brought back doesn't move NVDA's. The baseline on NVDA (P3-10) is run and committed, `results/NVDA/baseline_pmcc.json` (35 trades over 26 weeks; $10,000 to $13,672.50 then, re-run at $15,000 at P4-04), hand-audited against the raw quotes (DEC-94): milestone M1. The quant layer's rules and configs are in (P4-01 to P4-03, DEC-95): the cheapest-replacement long leg, the expected-move short strike and gates G-3 to G-5, with `configs/quant_pmcc.yaml` and the five ablations in `configs/ablations/`. They're run on NVDA and reviewed (P4-04): `results/NVDA/` holds quant and A1–A5 beside the baseline, re-run at the recalibrated $15,000 ($15,000 to $18,672.50 for the baseline, $18,303.50 for quant). `pmcc verify` and `pmcc export` are in (P4-05, DEC-96): verify re-derives the runtime invariants from each committed result's rows and runs in CI, and export writes the site's data with a JSON Schema per file. Strategies' results keep every row and ablations' a summary (DEC-54); NVDA's seven results are re-run at the new schema and pass `pmcc verify`. The site's scaffold is in `web/` (P4-06, DEC-97): Vite, React and TypeScript, the baseline terminal look with its tokens (one dark theme, DEC-03), types generated from the schema, and every page's route as a placeholder until P7. `pmcc batch` is in (P5-01 to P5-03, DEC-100): the universe is NVDA alone for now, QQQ and TSLA commented out (DEC-15); `configs/sensitivity.yaml` adds the friction, entry-timing and parameter-grid variants, 24 runs per symbol; the batch runs them one process per symbol and writes each symbol's data-coverage file. The full batch is run and committed (P5-04): `results/NVDA/` holds all 24 runs and `coverage.json`, verified (milestone M3). Their data completeness is reviewed (P5-05, DEC-08): no pick sits on the edge of the strikes fetched, so nothing was refetched. The analytics are done (P6, DEC-101): every run's summary now carries its performance metrics, cycle statistics and a seeded bootstrap CI of its mean weekly return, and the batch writes each symbol's robustness tables and the universe's headline and pooled files, as the PO defined each number (DEC-60 to DEC-65). A full run's file also keeps its attribution: the net short premium against the long leg's P&L, split into intrinsic and extrinsic, and for quant each leg's change bar by bar against its Greeks, with the residual (DEC-63, DEC-76, DEC-102). Each symbol also gets its fill-assumption check: every trade print against its bar's mid, shorts and longs apart, with the fit, and the universe a pooled fit (DEC-64, DEC-103). The universe's suitability screen reads quant's picks and G-3 at each week's first week-open bar, the spec's five measures per symbol (DEC-66, DEC-104). The batch is re-run with all of it from a clean tree and committed (P6-09, DEC-105): every run is unchanged but for its new analytics, `pmcc verify` passes all 31 files, and every table and series the site's pages need is in `results/` (milestone M4). The site's pages are being built (P7): the strategy pages are in (P7-01, DEC-106), the baseline's and quant's results shown in full, with the account chart, Reg T, cycle statistics, leg attribution, and the blotter, gate log and ledger as sortable, filterable tables (quant adds its Greek attribution). The comparison page is in (P7-02, DEC-110): quant against the baseline in readouts, the NAV of both, a headline table, the pooled universe and the ablations, with a sentence on the result's main limit, its figures read from the results: over this window the long call riding a rising stock made more than the whole P&L, and the shorts lost (DEC-109). The Trade rules page is in (P7-03, DEC-112): every rule both strategies ran, side by side with its live values and rationale, rendered from the configs the runs used, then the ablations and sensitivity runs, each with what it changed; every trade's rule link lands on its outlined row. The Methodology page is in (P7-04, DEC-115, DEC-116): the backtest's limits first, then bar timing and the look-ahead guard, the fill model, every trade print against its mid with the fits, the parameter-grid, friction and entry-timing tables (timing judged fragile or not, DEC-67) and the stated assumptions, every figure read from the results. The Universe page is in (P7-05, DEC-117): the suitability screen's measures per symbol, each with the weeks it's over, the headline for every symbol and strategy, each linked to its comparison page, and the pooled universe. Both strategy pages show the position Greeks and the Greek attribution, and Methodology leads with Discovery: the backtest's limits and whether the shorts' theta covered the long's (L-04, DEC-120). The build runs Sep 26 – Oct 9, 2026, tracked in [docs/archive/pmcc/BUILD-PLAN.md](docs/archive/pmcc/BUILD-PLAN.md).
> - The commands under Usage are the interface defined in the spec. `pmcc probe`, `pmcc fetch`, `pmcc run`, `pmcc batch`, `pmcc calibrate`, `pmcc export` and `pmcc verify` work; until its backlog item lands, each other command exits with code 1 and names that item.
> - The site: **<https://jason-dorman.github.io/pmcc-strategy/>**, deployed by CI from `main` once a Playwright smoke test has loaded every page (P4-07, P4-08). The Compare, Baseline, Quant, Methodology and Universe pages show the committed NVDA results, and Rules their rules (P7-01 to P7-05); the Data page is a placeholder until P7-06. The wheel's Wheel and Wheel review pages show its NVDA results (W4-01).

## What the results answer

- Does the quant PMCC beat the fixed-rule baseline, per symbol and pooled, after honest costs?
- Which quant layers earn their complexity? Five ablation runs each switch one layer off.
- Does the answer survive friction, entry timing and parameter changes?
- Which symbols suit a PMCC at all?

## The two strategies

| | Baseline PMCC | Quant PMCC |
| --- | --- | --- |
| Long leg | Monthly expiry nearest 180 DTE; strike with delta nearest 0.80 | Any monthly expiry 120–270 DTE; among 0.70–0.90 delta strikes, the least extrinsic value per unit of delta |
| Short leg | Weekly; OTM strike with delta nearest 0.30 | Weekly; lowest listed strike at or above spot + 1.0 × the expected move |
| Skip-week gates | Liquidity (G-1) and structural constraint (G-2) | G-1, G-2, plus event week (G-3), volatility risk premium (G-4), minimum premium (G-5) |
| Exits | Identical for both: take profit, defensive close, Friday check, expiry and missed assignment, long-leg reset and roll | |

- **Traceable rules.** Every rule has a stable ID (`E-S3`, `G-4`, `X-S5`, …), and its thresholds live in YAML. Every trade on the blotter names the rule that fired it.
- **Where to read them:** the full rules are in the [spec](docs/archive/pmcc/PMCC-Backtest-System-Spec.md) and on the site's Trade rules page. That page is generated from the same config the engine runs.

**Universe:** NVDA for now. QQQ and TSLA, an index ETF and a second single name that widen the volatility range, are set aside and may join it at the end (DEC-15). Every symbol is backtested on one common window of hourly bars, Mar 30 – Sep 25 2026 (26 weeks). The risk-free rate is 3.71%, continuously compounded, from the 3-month Treasury yield at the last close before the window (3.73%).

## How the results stay honest

- **No look-ahead, by construction.** Strategies never see raw data. They get a `MarketView` that raises an error on any request for data after the decision time.
- **Real quotes only.** Fills happen at the mid of an actual bid and ask on the decision bar. No quote means no fill. Stale marks are flagged and never trade.
- **Accounting that reconciles.** Every strategy has a blotter, a per-bar ledger and NAV; the PMCC adds Reg T margin, and the wheel, a cash account, the cash reserved against its put.
  - 15 invariant tests gate CI: cash, NAV, coverage, look-ahead, margin, reproducibility and more.
  - The accounting invariants are also checked on every bar of every backtest.
- **Uncertainty is shown.** The PMCC's small-sample statistics carry bootstrap confidence intervals (the wheel's report none, PO, WD-20). Sensitivity results are published in full, never as a best-case pick.
- **Every number traces back.** Each result carries a manifest (git commit, config hash, data hash, lockfile hash) in its results file.

## Requirements

- **[uv](https://docs.astral.sh/uv/),** which installs Python 3.12 (from `.python-version`) on the first sync.
- **[just](https://just.systems):** `uv tool install rust-just` installs it.
- **git, with Git Bash on Windows.**
- **Node.js 22 LTS with npm,** for the site (`web/`; pinned by `web/.nvmrc`).
- **LSEG Workspace,** only for fetching the backtests' data. It must be running and signed in on the same Windows machine, because the LSEG desktop session connects to it locally.
- **LSEG platform credentials,** only for the live wheel: `LSEG_APP_KEY` (an EDP API app key), `LSEG_USERNAME` and `LSEG_PASSWORD`, as GitHub secrets for the Actions and as environment variables to run it locally. This headless session needs no Workspace (LD-05).
- **A FRED API key,** only for the volatility thesis: `FRED_API_KEY` (free, from fred.stlouisfed.org), as a GitHub secret for the Actions and as an environment variable to run it locally (TD-17).

Development runs in Git Bash on Windows, and CI runs the same checks on Ubuntu. Keep the clone on a Windows path, not `\\wsl.localhost\…`. Backtests, tests and the site build never contact LSEG.

If uv fails with `invalid peer certificate: UnknownIssuer`, check for a stale `SSL_CERT_FILE` left by a conda activation (`echo $SSL_CERT_FILE`) and `unset SSL_CERT_FILE`, or start the terminal without conda activated.

## Setup

In Git Bash:

```bash
git clone git@github.com:Jason-Dorman/pmcc-strategy.git
cd pmcc-strategy
just setup        # uv sync, npm ci in web/, pre-commit hooks
just check        # lint, format check, pyright, pytest, then the site's lint, typecheck and tests
```

LSEG credentials go in `lseg-data.config.json` in the repo root. The file is gitignored; never commit or share it. Its shape:

```json
{ "sessions": { "default": "desktop.workspace",
                "desktop": { "workspace": { "app-key": "<your app key>" } } } }
```

## Usage

```bash
uv run pmcc probe  --symbol NVDA                                       # LSEG spikes → data_cache/probes/ (Workspace required)
uv run pmcc live --symbol NVDA --dry-run                               # one night of the live wheel, deciding and writing nothing (drop --dry-run to write open_orders.json and the run log); after the close, platform credentials in the environment
uv run thesis run                                                      # the thesis's nightly tracker (T3-01): the closes and the credit spread, re-derived whole → live/thesis/thesis.json (platform credentials and FRED_API_KEY in the environment; the thesis workflow runs it at 04:17 UTC)
uv run thesis probe                                                    # the thesis's data probe (T1-01): the S&P 500's and VIX's closes since 2014, the high-yield OAS on LSEG and FRED, an SPXW chain → data_cache/probes/thesis_*.json; counts and dates only on screen (platform credentials and FRED_API_KEY in the environment; also the thesis-probe workflow, run by hand in Actions)
uv run pmcc live-probe --symbol NVDA                                   # the live wheel's close snapshot over the headless session → data_cache/probes/live_NVDA_*.json; counts only on screen (platform credentials in the environment; also the live-probe workflow, run by hand in Actions)
uv run pmcc fetch  --symbol NVDA --start 2026-07-06 --end 2026-09-18   # LSEG → local cache (Workspace required)
uv run pmcc fetch  --symbol NVDA --start 2026-03-30 --end 2026-09-25 --plan-only   # the estimate: asks LSEG for the stock tape only, writes nothing (Workspace required)
uv run pmcc fetch  --symbol NVDA --start 2026-03-30 --end 2026-09-25 --wheel   # the wheel's weekly puts into data_cache/NVDA/wheel/, planned from the cached tape (WD-11; Workspace required, --plan-only too)
uv run pmcc calibrate --check   # recompute each calibrated symbol's starting cash (both strategies) and compare; writes nothing
uv run pmcc calibrate           # write it into configs/universe.yaml; refuses while a final value is there (DEC-30)
uv run pmcc run    --symbol NVDA --config configs/baseline_pmcc.yaml    # one backtest, from the cache only → results/NVDA/baseline_pmcc.json
uv run pmcc run    --symbol NVDA --config configs/ablations/a3.yaml     # a quant ablation → results/NVDA/quant_pmcc--a3.json
uv run pmcc wheel  --symbol NVDA                                        # the wheel (configs/wheel.yaml), from the cache only, against results/NVDA/baseline_pmcc.json and the S&P 500 → results/NVDA/wheel.json
uv run pmcc wheel  --symbol NVDA --config configs/wheel_friction/sc025.yaml   # a friction run → results/NVDA/wheel--sc025.json (just wheels NVDA runs the wheel and both)
uv run pmcc batch  --universe configs/universe.yaml                     # every symbol × strategy × variant
uv run pmcc verify results/                                             # re-derive the invariants from the results (the wheel's too); refuses a dirty tree's
uv run pmcc export --out web/public/data/                               # results → site data + JSON Schema (refuses results verify fails; the wheel's runs listed apart in the index, W4-01), and live.json from the repo root's live files (--live DIR, L4-01)
uv run pmcc export --schema-only --out web/public/data/                 # just the JSON Schema, which the site's types come from
just corp-probe                                                         # CORP research (personal; research/conditional_option_risk_pricing/SPEC.md): LSEG's daily coverage for its underlyings and options → data_cache/probes/corp_probe_*.json
just corp-pull --plan-only                                              # CORP's pull estimate; drop --plan-only to pull the underlyings and XSP's and SPXW's weekly chains a year a file into the gitignored data_cache/corp/ (LSEG credentials from .env, or Workspace)
just ord-pull --plan-only                                               # ORD research (personal; research/option_return_discovery/SPEC.md): the option panels' pull estimate; drop --plan-only to pull into the gitignored data_cache/ord/
just ord report                                                         # ORD's ledger, selection and final test → research/option_return_discovery/results/REPORT.md (verdict: NO VALIDATED STRATEGY FOUND)
just ftg-probe --plan-only                                              # FTG-01 data-availability probe (research only; research/ftg_data_probe/FEASIBILITY.md): drop --plan-only to ask LSEG → data_cache/probes/ftg_*.json
just ftg-pull --plan-only                                               # FTG-01 fundamental transmission (research only; research/fundamental_transmission/SPEC.md): the LSEG pull estimate; drop --plan-only to pull actuals, consensus, broker estimates and prices into the gitignored data_cache/ftg/lseg/
just ftg-edgar --documents                                              # FTG-01's EDGAR pull: filing lists, XBRL facts and the 10-K/10-Q texts (SEC_USER_AGENT from .env) → data_cache/ftg/edgar/
just ftg run                                                            # FTG-01 from the caches only: relationships, events, pairs, restatement audit, the frozen tests → research/fundamental_transmission/results/
just ifa-pull --plan-only                                               # IFA-01 institutional flow screen (research only; research/institutional_flow_screen/SPEC.md): the LSEG pull estimate; drop --plan-only to pull daily bars, distributions and unadjusted closes into the gitignored data_cache/ifa/
just ifa run                                                            # IFA-01 from the cache only: coverage, the four flow proxies, every measure → research/institutional_flow_screen/results/ (verdict: none merits further work; FINDINGS.md)
just gpc-pull --plan-only                                               # GPC-01 Greek-driven portfolio construction, Phase 1 (research only; research/greek_portfolio_construction/SPEC.md): the snapshot estimate; drop --plan-only to pull bars, dividends, earnings dates and 35 names' option chains into the gitignored data_cache/gpc/
just gpc run                                                            # GPC-01 from the caches only: underlyings, representative positions, Greeks, margin, stress and groups → research/greek_portfolio_construction/results/
just gpc2 coverage                                                      # GPC-01 Phase 2 (research only; research/greek_portfolio_construction/phase2/SPEC.md): what the existing caches cover for each structure → phase2/results/coverage_*.csv
just gpc2 plan                                                          # GPC-01 Phase 2: the acquisition estimate per pull stage (RIC requests, API calls, rows, MB, minutes) → phase2/results/acquisition_plan.csv; no LSEG
just gpc2-pull --stage step1 --plan-only                                # GPC-01 Phase 2's approved pulls (--stage stage0|hourly|basis|step1|step2|step3|topup; GP-14, GP-23, GP-25, GP-26): the estimate; drop --plan-only to pull into the gitignored data_cache/gpc2/ (all ran 2026-12-08 and 12-09; nothing is re-asked)
just gpc2 run                                                           # GPC-01 Phase 2: every strategy, account, benchmark and bootstrap from the caches → phase2/results/, read in its FINDINGS.md (no LSEG; about 40 minutes on 6 processes)
just gpc2 audit                                                         # GPC-01 Phase 2: B1r's state, sizing and accounting audit (GP-26) → phase2/results/b1r_audit.csv, then summary.md; after run (no LSEG)
just corp-run                                                           # CORP's backtests from the cache only: coverage, development and validation, the frozen selection, the final test, robustness → research/conditional_option_risk_pricing/results/
just web-dev                                                            # export, then the site on Vite's dev server
just web-build                                                          # export, then the static site in web/dist and the dist guard
just e2e                                                                # build, then the Playwright smoke test over every page
just reproduce                                                          # cached data → all runs (the PMCC's batch, the wheel and its friction runs on NVDA) → verify → export → built site
```

`just --list` shows every recipe.

## Reproducing the published results

Results are committed in `results/`, and so is the raw LSEG cache they ran on: NVDA's, in `data_cache/NVDA/` (DEC-05). Re-running them needs no LSEG access:

- `just run NVDA configs/baseline_pmcc.yaml` re-runs one result, and `just wheels NVDA` the wheel's and its friction runs (after the batch: the wheel reads the baseline PMCC's result). Re-running a configuration on the same cached data produces byte-identical results, apart from each manifest's run time and commit.
- `just verify` checks the committed results without the cache: their schema, a clean tree, and the invariants re-derived from each full result's rows.
- `just reproduce` re-runs every configuration on the cached data (the PMCC's batch, then the wheel and its friction runs on NVDA), verifies the results, exports them and builds the site. `pmcc batch` writes every symbol's 24 runs, `coverage.json`, `robustness.json` and `fill_check.json`, then `universe/headline.json`, `universe/pooled.json`, `universe/pooled_fill_check.json` and `universe/suitability.json`, and exits 1 if anything failed.

To add a symbol, or to build a cache from LSEG:

0. To bring a symbol back, uncomment it in `configs/universe.yaml` (QQQ and TSLA are there, ready); finish its fetch (P1-10: show the PO the estimate first); run `just calibrate`, which calibrates only symbols without a final value, so the others' starting cash stays as it is (DEC-30, DEC-118); then `just batch` (DEC-15).
1. Fetch it into `data_cache/` with `pmcc fetch`. This needs LSEG access. Each symbol needs its probe report first (`pmcc probe`), whose strike steps feed the estimate; `--plan-only` prints the estimate after asking LSEG for the stock tape only. The window's `--start` and `--end` must both be sessions. If a fetch stops (Workspace signs out, say), run the same command again: it picks up at the first unit not yet cached.
2. Add `!data_cache/{SYM}/` to `.gitignore` and commit the cache with the symbol's results. Until it's committed, the uncommitted cache makes every run's tree dirty.

Each result's manifest records the commit, config, data manifest and lockfile that produced it, and whether the working tree had uncommitted changes (`git_dirty`, ignoring `results/`). Commit the code before a publishable run: `pmcc verify` rejects dirty results (DEC-50).

## Repository layout

```
pmcc/        Python package: data (LSEG adapter, cache), pricing, strategy, engine, accounting, analytics, export, cli
configs/     strategy, ablation, sensitivity, universe and calendar YAML
results/     committed results JSON, per symbol and per run
web/         Vite + React + TypeScript site
tests/       pytest + hypothesis
docs/        the thesis's and the live wheel's specs and build docs; archive/pmcc/ and archive/wheel/ hold the finished ones'
```

## Documentation

| Doc | What it's for |
| --- | --- |
| [Thesis spec](docs/THESIS-SPEC.md) | The volatility thesis's source of truth, with this assignment's scope at its top: the thesis, tracker, wrong-if conditions, page |
| [Live spec](docs/LIVE-SPEC.md) | The live wheel's source of truth: the course's order system, rules, orders, nightly job, page |
| [Decisions](docs/DECISIONS.md) | Open questions, PO answers, engineering choices: the live wheel's (`LD-nn`), then the thesis's (`TD-nn`) |
| [Build plan](docs/BUILD-PLAN.md) | The thesis's backlog and status board, then the live wheel's |
| [UI spec](docs/UI-SPEC.md) | The site's visual system, and the live page |
| [Engineering principles](docs/ENGINEERING-PRINCIPLES.md) | How the code is written |
| [PMCC archive](docs/archive/pmcc/README.md) | The PMCC's frozen spec, PRD, architecture, test strategy, UI spec, plan and decisions (`DEC-nn`) |
| [Wheel archive](docs/archive/wheel/README.md) | The wheel's frozen spec, plan, decisions (`WD-nn`) and its pages' UI spec |

**Reference material:**
- `LSEG-DATA-GUIDE.md` and `lseg_client.py`: getting data out of LSEG.
- `DESIGN-GUIDE.md` and `theme.py`: the baseline look.

## Data

Market data comes from LSEG Workspace under the author's access. The repository holds code, configuration, derived results, and the raw cache of each symbol in the published results, so anyone can re-run them: NVDA's for now (DEC-05). Other symbols' caches stay on the author's machine until they're published.
