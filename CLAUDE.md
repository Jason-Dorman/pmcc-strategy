# CLAUDE.md — Options Strategies (PMCC and Wheel done; Live Wheel running; Volatility Thesis in progress)

One engine on LSEG data, publishing results as a static GitHub Pages site. Two backtests are finished, and their code, results and pages stay live and unchanged: the **PMCC** (docs archived in `docs/archive/pmcc/`) and the **Wheel** on NVDA (docs archived in `docs/archive/wheel/`). The **Live Wheel** is built and keeps running: a nightly GitHub Action that runs the wheel live on NVDA and writes `open_orders.json`, which the course's order system, Sanji, fills. The current work is the **Volatility Thesis**: a thesis that options overprice the market's moves after a VIX spike while credit stays calm, with a daily tracker of it on the site, kept current by a nightly workflow. This assignment builds only the thesis, its tracker and their page, not the spec's trading test (TD-03).

**Dates:** the thesis is due Tue Nov 24 2026, 11:59 pm ET (TD-02). The live wheel was due Tue Nov 17 (LD-02).

## The user is the PO: ask, don't assume

The user is the product owner (PO).

- When a question comes up (about what to build, how a rule behaves, what gets reported, or how the site looks), ask the PO and wait for the answer. Don't fill the gap with an assumption, even a reasonable one.
- Known open questions are the `ASK` entries in `docs/DECISIONS.md` (`TD-nn` for the thesis, `LD-nn` for the live wheel), each with a recommendation. They're answered **just in time**, not up front:
  - When you pick up a backlog item, put its **Ask first** questions to the PO in one message, each with its recommendation.
  - Ask the next item's questions while finishing the current one, so the answers are ready.
  - `docs/BUILD-PLAN.md` › Questions for the PO shows when each question comes up.
- Record every answer in DECISIONS (status `SETTLED`, basis "PO" and the date), in the same commit as the work it unblocks.
- Engineering choices that don't change what gets built, run, reported or shown (module layout, integer money, test tooling) are yours to make.
  - Record them as `ENG` entries, so the PO can see them and overrule them.
  - If one turns out to change behaviour, results, scope or the UI, it becomes a question for the PO.
- Never change the spec on your own. When a PO answer changes what the spec says, update the spec in the same commit and cite the LD entry.

## Sources of truth

- **`docs/THESIS-SPEC.md` is the source of truth for the volatility thesis**, as amended by PO answers in `docs/DECISIONS.md` (`TD-nn` entries, in its own part). Its "Scope for this assignment" section says which parts are built now (TD-03); the rest waits for the backtesting assignment and isn't built ahead of it.
- **`docs/LIVE-SPEC.md` is the source of truth for the live wheel**, as amended by PO answers in `docs/DECISIONS.md` (`LD-nn` entries). The thesis's `TD` entries decide nothing for it, nor its `LD` entries anything for the thesis.
- `docs/BUILD-PLAN.md` (the thesis's backlog, then the live wheel's) and `docs/UI-SPEC.md` (the site's styling, and the live page) elaborate it. If one disagrees with the spec or a PO answer, fix it.
- `docs/ENGINEERING-PRINCIPLES.md` says how code is written.
- **`docs/archive/pmcc/` and `docs/archive/wheel/` are frozen records, not live requirements** (PO, WD-01, LD-01): don't carry a PMCC or wheel decision into the live work; if one seems to apply, ask. Their code cites them (`DEC-nn`, `ARCHITECTURE §n`, `P3-04`, `WD-nn`, `W2-03`, …); each folder's README maps each citation to a file. Edit an archive only to fix a citation its code depends on.
- **The course's side** (Spec › The course's side): the order language page, <https://jakevestal.github.io/server-logic-533/order.html>, defines `open_orders.json`. Sanji's files (`price_history.json` at the root; `positions.json` and `fills.json` under `mkt/` or at the root) are the professor's: read them, never edit them, except to add a tracked instrument to `price_history.json` in its own format, as the course provides for (LD-12). Sanji isn't resolving orders yet; its book's format is unknown until it does (L5-01).
- Reference material, not authority:
  - **`LSEG-DATA-GUIDE.md` and `lseg_client.py`:** hard-won know-how for getting data out of LSEG, so it isn't relearned. If LSEG's real behaviour contradicts the spec, take it to the PO.
  - **`DESIGN-GUIDE.md` and `theme.py`:** the baseline look (palette, type, terminal layout). The PO may change it, and changes land in `web/src/theme/`.
  - Read these files; never edit or import them (DEC-57).

## Docs move in lockstep with the code

Docs are part of every change. A commit that changes behaviour, structure, config, commands, status or a decision updates every affected doc **in the same commit**.

A doc that disagrees with the code is a bug. Fix it when you find it; don't defer it.

| When the change touches… | Update |
| --- | --- |
| what the thesis's tracker computes, its scope, data, criteria or workflow (a PO-approved change) | `docs/THESIS-SPEC.md`, plus its TD entry |
| what the live wheel does, its scope, data, orders or nightly job (a PO-approved change) | `docs/LIVE-SPEC.md`, plus its LD entry |
| a decision, a PO answer, an engineering choice, or a probe result | `docs/DECISIONS.md` |
| pages, panels, tokens, charts, tables | `docs/UI-SPEC.md` |
| progress | `docs/BUILD-PLAN.md`: tick the item, update the status board |
| setup, commands, status, reproduction steps | `README.md` and the command table below |
| agent rules or conventions | this file |

## Working the backlog

- `docs/BUILD-PLAN.md` is the backlog. Take the first unchecked item whose **Needs** are all checked, unless the PO says otherwise.
- Ask its **Ask first** questions before building on them.
- Write tests first. An item is done when its **Done when** line holds and `just check` is green.
- One commit per backlog item, prefixed with its ID (`T2-01: the tracker`, `L2-01: orders in the order language`). It includes the item's doc updates and its tick (`- [x] … — done YYYY-MM-DD`). **The PO makes the commit** (DEC-59): leave the work in the tree and hand over the file list and a proposed message.

## Environment

- The project runs from **Git Bash on Windows**, on the same machine as LSEG Workspace (DEC-02). CI runs on Ubuntu, and both must behave the same (DEC-58):
  - LF line endings everywhere (`.gitattributes`); code that writes files passes `newline="\n"`.
  - `pathlib` for paths; the `tzdata` package for time zones; just recipes under bash.
- Keep the project on a Windows path, never `\\wsl.localhost\…`.

## Hard rules

These are working rules, kept for the wheel (WD-01), the live wheel (LD-01) and the thesis (TD-01); a `DEC-nn` beside one is its origin in the archived PMCC log.

- **Git and GitHub (DEC-59):** the PO does all of it: repo setup, init, staging, commits, pushes, branches, tags, GitHub settings, secrets. You may run read-only git (`status`, `diff`, `log`, `show`, `ls-files`, `check-ignore`); never a git or gh command that changes the repo or GitHub.
  - Automated writers exist, by design: Sanji (the professor's server, with the PO's token) pushes its files; the nightly workflow's Actions bot commits only `open_orders.json` and the run log (LD-06); the `vol` workflow's only `live/vol.jsonl` and `live/smile.json` (LD-34); and the `thesis` workflow's only `live/thesis/*.json` (TD-09).
- **Credentials:** never print, read out, copy or commit `lseg-data.config.json` (it's gitignored), the platform credentials (`LSEG_APP_KEY`, `LSEG_USERNAME`, `LSEG_PASSWORD`: GitHub secrets, or environment variables locally; LD-05) or FRED's key (`FRED_API_KEY`, the same way; TD-17). Only `pmcc/data/lseg/` reads LSEG's, and only `pmcc/thesis/fred.py` FRED's.
  - Locally they may sit in a gitignored `.env` at the root. A recipe sources it into the command's environment (`set -a; . ./.env; set +a`); never `cat`, `grep`, Read or echo it.
- **LSEG access:**
  - Only `pmcc fetch`, `pmcc probe`, `pmcc live-probe`, the live wheel's run (`pmcc live`) and its volatility pull (`pmcc vol`, LD-34), the thesis's probe and run (`thesis probe`, `thesis run`: the thesis's own command, TD-04, TD-13), the CORP research's `data_acquisition.py` (`just corp-probe`, its pull; PO, 2026-12-04, CORP SPEC CR-03), and the ORD research's probe and pull (`just ord-probe`, `just ord-pull`; PO, 2026-12-04, ORD SPEC ORD-01), the FTG-01 probe and pull (`just ftg-probe`, `just ftg-pull`; PO, 2026-12-07, FTG SPEC FT-01), the IFA-01 pull (`just ifa-pull`: daily bars only, no options; PO, 2026-12-07, IFA SPEC IF-01), the GPC-01 snapshot (`just gpc-pull`: one current chain snapshot and two expired depth samples per name, no historical options download; PO, 2026-12-08, GPC SPEC GP-01), and GPC-01 Phase 2's approved pulls (`just gpc2-pull --stage S`: `stage0`, bounded probes and Phase 1's correction data, about 1,150 RICs, GP-14; `hourly`, Group A's hourly window, and `basis`, the cost-basis calls its original wheel needs, GP-23 §3, GP-25; `step1`, M30P, M30C, Q90 and H90, about 45,000–50,000 RICs, GP-23 §4; PO, 2026-12-08; and `step2`, L180 and LEAP, `step3`, W7, and `topup`, the bounded rounds of contracts the runs found missing, GP-26; PO, 2026-12-09, GPC Phase 2 SPEC), from the workflows or the PO's machine (LD-05), contact LSEG. Tests, the CI checks, builds and the site never do.
  - `lseg.data` and `pandas` are imported only under `pmcc/data/lseg/`.
  - Before any pull longer than about 2 minutes, show the PO the `--plan-only` estimate. A Workspace (desktop) session needs Workspace signed in throughout; the live wheel's platform session doesn't.
  - Never overwrite cached data. Never record a failed request as "no data": an outage aborts and writes nothing.
- **SEC EDGAR (FTG SPEC FT-01):** only `research/fundamental_transmission/edgar.py` (`just ftg-edgar`, with `--documents` and `--releases`) contacts it, with the standard library; `data.sec.gov` with a generic client name, the filing documents with `SEC_USER_AGENT` (the PO's declared contact, in `.env`; never printed). Never from tests, CI checks, builds or the site; a failed request writes nothing.
- **FRED (TD-05, TD-17):** only the thesis's probe and run contact it, for the high-yield spread if LSEG lacks its history, through its official API with the `FRED_API_KEY` key and the standard library, sending nothing else about the user or the project. Same rules as LSEG: never from tests, CI checks, builds or the site; an outage writes nothing.
- **Strategies:**
  - Strategies see market data only through `MarketView`. No rule touches a dataframe. The live wheel's picks read the close snapshot instead, which holds only the past (PO, LD-26).
  - Every threshold lives in YAML under a rule ID, and every blotter and gate-log row carries one.
  - A strategy variant is rule composition (`extends` and `overrides`), never a boolean flag passed into rule logic.
- **Money and results:**
  - Money is an integer count of $0.0001 units in accounting and fills (DEC-44). Cash is never a float.
  - Results are generated, never hand-edited. Regenerate them from a clean tree and commit them with the code that produced them.
- **Style:** no hex colour, font name or px literal outside `web/src/theme/`.
- **Dependencies:**
  - Never install the Python `playwright` package in the uv env; it breaks `lseg-data`. End-to-end tests use Node Playwright in `web/`.
  - Add no dependency outside the spec's stack without asking the PO.
  - Never add a backtesting framework, QuantLib, Docker, a database server, an orchestration tool, or ML.
- **Complexity:** ruff `C901` ≤ 10 per function; aim for 5 (EP › Cyclomatic Complexity).

## Commands

These exist once P0 is done.

| Command | Does |
| --- | --- |
| `just setup` | install the Python and web environments and the git hooks |
| `just check` | lint, format check, pyright, pytest, and web lint/typecheck/tests |
| `just test [ARGS]` | pytest only |
| `just probe SYM` / `just fetch SYM START END [--plan-only] [--wheel]` | LSEG spikes / pull (local, Workspace signed in); `--wheel` pulls the wheel's weekly puts into `data_cache/SYM/wheel/` (WD-11) |
| `just live-probe SYM` | the live wheel's close snapshot over the headless platform session (credentials in the environment) → `data_cache/probes/live_SYM_*.json`, counts only on screen (L1-02); the `live-probe` workflow runs it in Actions by hand |
| `just run SYM CONFIG` / `just batch` / `just calibrate [ARGS]` | backtests; `calibrate` sets each symbol's own starting cash, skipping final ones; `calibrate --check` recomputes it without writing |
| `just wheel SYM [--config PATH]` | the wheel on one symbol, from the cache only → `results/SYM/wheel.json` (W2-03), with its metrics, benchmarks and verdicts (W3-01); reads the symbol's `baseline_pmcc.json`, so run `just batch` first; `pmcc verify` checks it, `pmcc export` publishes it for the wheel's pages (W4-01) |
| `just wheels SYM` | the wheel and each friction run in `configs/wheel_friction/` (W3-02) |
| `just export` / `just verify` | site data / results validation |
| `just web-dev` / `just web-build` / `just e2e` / `just serve` | frontend (`web-dev` and `web-build` export first) |
| `just reproduce` | cached data → all runs (the PMCC's batch, the wheel and its friction runs on NVDA) → verify → export → built site |
| `just live SYM [--dry-run] [--root DIR]` | one night of the live wheel, after the close or before the next open (LD-31): check Sanji's book (L-B1, L-B2), decide, and write `open_orders.json` at the root and under `mkt/` and a row of `live/runs.jsonl`; asks LSEG (platform credentials in the environment) only on nights that plan a week's first session (Friday to Sunday for a Monday, LD-25); `--dry-run` writes nothing (L2-03); the `nightly` workflow runs it at 03:17 UTC and commits its files (L3-01) |
| `just thesis-probe` | the thesis's data probe (`thesis probe`, T1-01; TD-04, TD-05): the S&P 500's and VIX's daily closes since 2014, the high-yield OAS on LSEG (search, then each RIC found) and FRED, and an SPXW chain ~30 days out with a rough 0.20-delta condor (hourly, else daily bars; and a search for SPXW's RICs, TD-18) → `data_cache/probes/thesis_*.json`, counts and dates only on screen; platform credentials and `FRED_API_KEY` in the environment (TD-17); the `thesis-probe` workflow runs it by hand in Actions |
| `just thesis [--plan-only] [--root DIR]` | the thesis's nightly tracker (`thesis run`, T3-01; TD-27): the S&P 500's and VIX's closes since 2014 from LSEG and the high-yield spread from FRED, re-derived whole, the tracker, versions A and B (TD-33), K1–K3, R5's note and the statuses → `live/thesis/thesis.json`; platform credentials and `FRED_API_KEY` in the environment; an outage writes nothing; the `thesis` workflow runs it at 04:17 UTC and commits the file (TD-09) |
| `just corp-probe [--plan-only] [--session auto\|platform\|desktop]` | CORP research (`research/conditional_option_risk_pricing/`, a personal backtest, not course work): LSEG's daily coverage for the S&P 500, SPY, QQQ, IWM, VIX, VIX3M and T-bill series from 2008, and sample XSP, SPXW, SPY, QQQ and IWM options from 2018 in each candidate RIC spelling → `data_cache/probes/corp_probe_*.json`, counts and dates only on screen; the platform session if the three `LSEG_*` variables are set (sourced from `.env` when present), else Workspace |
| `just corp-pull [--plan-only] [--instrument XSP\|SPXW\|all] [--first Y] [--last Y]` | CORP research: the underlyings since Dec 2007 and XSP's and SPXW's weekly 28–35 DTE chains, a band of strikes around SPEC §5's targets, a year a file into the gitignored `data_cache/corp/`, never overwritten; credentials as `corp-probe`'s; show the PO `--plan-only` first |
| `just corp-run [--results DIR]` | CORP's backtests from the cache only (no LSEG): coverage and the primary instrument (CR-13), development and validation, the selection frozen to `results/selection.json`, the final test, robustness, capital sensitivity → `research/conditional_option_risk_pricing/results/`; `--results` a scratch folder for a trial |
| `just ord-probe [--session auto\|platform\|desktop]` | ORD research (`research/option_return_discovery/`, a personal study, not course work): which expired option RICs answer, for SPXW, the ETFs, the stocks and their events → `data_cache/probes/ord_probe_*.json`; credentials as `corp-probe`'s |
| `just ord-pull [--plan-only] [--family spx\|etf\|stocks\|events\|eventwings\|all] [--first Y] [--last Y]` | ORD research: the underlyings, dividends and quarterly earnings dates, then the option panels' daily bid/ask a year a file into the gitignored `data_cache/ord/`, never overwritten; credentials as `corp-probe`'s; show the PO `--plan-only` first |
| `just ord CMD` | ORD's research from the cache only (no LSEG): `discovery`, `friction`, `dev IDS`, `validate IDS`, `void-val IDS --reason`, `ledger`, `select`, `final` (once), `report` → `research/option_return_discovery/results/` (the final test's trade ledgers in its gitignored `local/`) |
| `just ftg-pull [--plan-only] [--part actuals\|consensus\|detail\|prices]` / `just ftg-edgar [--documents] [--releases] [--plan-only]` / `just ftg CMD` | FTG-01 research (`research/fundamental_transmission/`, a personal study, not course work): LSEG's actuals, consensus paths, broker estimates and prices, and EDGAR's filings, into the gitignored `data_cache/ftg/`, a file per answer, never overwritten; `just ftg run` (or `relationships`, `build`, `audit`, `analyze`) from the caches only → `research/fundamental_transmission/results/` |
| `just ifa-pull [--plan-only]` / `just ifa run` | IFA-01 research (`research/institutional_flow_screen/`, a personal screen, not course work): LSEG's daily bars for SPY, QQQ, IWM, AGG, TLT, IEF, VIX and the S&P 500 from Oct 2006, the funds' unadjusted closes, distributions and launch dates, into the gitignored `data_cache/ifa/`, never overwritten (credentials as `corp-probe`'s); `just ifa run` from the cache only → `research/institutional_flow_screen/results/`, findings in its `FINDINGS.md` |
| `just gpc-pull [--plan-only]` / `just gpc run` | GPC-01 Phase 1 research (`research/greek_portfolio_construction/`, a personal feasibility screen, not course work): LSEG's bars since Dec 2020, dividends and earnings dates, and one snapshot of 35 names' chains (expiry discovery, a strike grid at ~7–400 days, wings, two expired depth samples, the kept contracts' 15:00 ET quotes) into the gitignored `data_cache/gpc/`, never overwritten (credentials as `corp-probe`'s); `just gpc run` from the caches only → `research/greek_portfolio_construction/results/`, read in its `UNDERLYING_SUITABILITY.md`, `STRATEGY_SUITABILITY.md`, `CAPITAL_AND_MARGIN.md` and `DATA_COVERAGE.md` |
| `just gpc2 coverage` / `just gpc2 plan` / `just gpc2 run [--only NAMES] [--workers N]` / `just gpc2 audit` | GPC-01 Phase 2 research (`research/greek_portfolio_construction/phase2/`, a personal strategy comparison, not course work), from the caches only, no LSEG: what ORD's, CORP's and Phase 1's caches cover; the estimated acquisition for each pull stage; `run`, every strategy, account (P14, P11, D0/D1, K1), benchmark and GP-24 bootstrap → `phase2/results/` (SPEC GP-25 and GP-26 list the files); and `audit` (after `run`), B1r's state, sizing and accounting checks → `phase2/results/b1r_audit.csv`, then `summary.md` rewritten to read it (GP-26); the protocol is its `SPEC.md`, the plan its `DATA_PLAN.md`, the data's limits its `DATA_QUALITY.md`, the results its `FINDINGS.md`, `STRATEGY_COMPARISON.md` and `GREEK_ATTRIBUTION.md` |
| `just gpc2-pull --stage stage0\|hourly\|basis\|step1\|step2\|step3\|topup [--plan-only] [--session auto\|platform\|desktop]` | GPC-01 Phase 2's approved pulls into the gitignored `data_cache/gpc2/` (and `data_cache/gpc/` for stage 0), never overwritten; a rerun asks nothing whose file exists (credentials as `corp-probe`'s): `stage0` (GP-14), `hourly` (Group A's hourly window, GP-23 §3), `basis` (stage T: the cost-basis calls A1 needs in that window, GP-25), `step1` (M30P, M30C, Q90, H90, GP-23 §4), all of which ran 2026-12-08; `step2` (L180, LEAP), `step3` (W7) and `topup [--scope N]` (rounds of the contracts the runs found missing: scopes 1 to 3, the band gaps, A2's cost-basis calls, B1r's kept strikes and A5's and A6's longs, into `data_cache/gpc2/topup/r{n}/`), GP-26, which ran 2026-12-09; scope 4 (A1's and A4's full-window calls) awaits the PO, and nothing further is authorised |
| `just vol SYM [--since DAY] [--plan-only]` | NVDA's volatility for the live page's charts (L4-02): ATM IV ~30 days out and RV20, a point a session, into `live/vol.jsonl`, and the coming week's smile into `live/smile.json`; platform credentials in the environment; asks LSEG nothing when both are current; `--since` backfills, after `--plan-only`; the `vol` workflow runs it at 03:47 UTC and commits the two files (LD-34) |

## Conventions

- **Time:**
  - Timestamps are tz-aware America/New_York. Bars are keyed by their end time (`bar_end`), and every decision happens at a bar's end (DEC-06).
  - In the PMCC's rules, "Monday" means the week-open session (DEC-20); the wheel's and the live wheel's specs say "the week's first session".
  - The live wheel decides once a night, from the last close, for the next NYSE session; an order's `for` is that session's date.
- **Logging:** log through `structlog.get_logger()` with dotted event names (ARCHITECTURE §15). Only `pmcc.cli` imports `pmcc.log` to configure it (DEC-80).
- **IDs:**
  - The thesis keeps the spec's IDs exactly: `R1`–`R7`, `K1`–`K3`, its config keys (§13); decisions `TD-nn`, backlog `T0-01`… (TD-11).
  - Live wheel rule IDs match `docs/LIVE-SPEC.md` exactly (`L-B1`, `L-P3`, `L-O1`, …); its invariants are `LINV-01`…`LINV-09` in the spec's order (LD-18). The wheel keeps its own (`W-T1`, `WINV-01`…, archived spec) and the PMCC its own (`E-T1`, `G-3`, `INV-01`…).
- **Test names:** `test_<rule-or-inv>_<behaviour>`, e.g. `test_l_c3_never_sells_below_cost_basis`.
