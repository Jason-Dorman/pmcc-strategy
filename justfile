# PMCC Backtest task runner (ARCHITECTURE §14). Recipes run under bash: Git Bash
# locally, bash on the CI runners (DEC-58). Tools run from the uv env at the
# uv.lock versions (DEC-77). A recipe whose command isn't built yet fails loudly,
# naming its backlog item.

set shell := ["bash", "-cu"]

uv := "uv run --frozen"

# List the recipes
default:
    @just --list

# Install the Python and web environments and the git hooks
setup:
    uv sync --frozen
    cd web && npm ci
    {{uv}} pre-commit install

# Lint, format check, pyright and guards on all files, then pytest, then the web checks (their types come from the JSON Schema, so no results are needed)
check:
    {{uv}} pre-commit run --all-files
    {{uv}} pytest
    {{uv}} pmcc export --schema-only --out web/public/data/
    cd web && npm run lint && npm run typecheck && npm run test

# Run pytest (dev hypothesis profile unless HYPOTHESIS_PROFILE is set)
test *ARGS:
    {{uv}} pytest {{ARGS}}

# Run the LSEG spikes for a symbol (local; Workspace signed in)
probe SYM:
    {{uv}} pmcc probe --symbol {{SYM}}

# The live wheel's close snapshot over the headless LSEG session (LSEG_APP_KEY, LSEG_USERNAME,
# LSEG_PASSWORD in the environment; no Workspace). Prints counts; the report stays in data_cache/probes/
live-probe SYM:
    {{uv}} pmcc live-probe --symbol {{SYM}}

# One night of the live wheel: Sanji's book in, open_orders.json out (after the close; add --dry-run
# to write nothing). Asks LSEG only the night before a week's first session
live SYM *ARGS:
    {{uv}} pmcc live --symbol {{SYM}} {{ARGS}}

# NVDA's volatility for the live page's charts (L4-02): ATM IV ~30 days out and RV20 into
# live/vol.jsonl, the week's smile into live/smile.json. Add --since DAY to backfill, after
# --plan-only. Platform credentials in the environment, as `live`'s
vol SYM *ARGS:
    {{uv}} pmcc vol --symbol {{SYM}} {{ARGS}}

# The thesis's data probe (T1-01; TD-04, TD-05): the S&P 500's and VIX's closes, the high-yield
# OAS on LSEG and FRED, an SPXW chain. Platform credentials in the environment, as `live`'s.
# Prints counts; the report stays in data_cache/probes/
thesis-probe:
    {{uv}} thesis probe

thesis *ARGS:
    {{uv}} thesis run {{ARGS}}

# CORP's coverage probe (research, SPEC §2): daily bars for the underlyings from 2008 and sample
# XSP/SPXW/SPY/QQQ/IWM options from 2018. Platform session if the three LSEG_* variables are set
# (from the gitignored .env when present, never echoed), else Workspace. Add --plan-only first
corp-probe *ARGS:
    if [ -f .env ]; then set -a; . ./.env; set +a; fi; {{uv}} python -m research.conditional_option_risk_pricing.data_acquisition probe {{ARGS}}

# CORP's pull (research, SPEC §2): the underlyings, then XSP's and SPXW's weekly chains a year a file
# into the gitignored data_cache/corp/, never overwriting. --instrument XSP|SPXW|all, --first/--last
# YEAR; add --plan-only for the estimate first. Credentials as corp-probe's
corp-pull *ARGS:
    if [ -f .env ]; then set -a; . ./.env; set +a; fi; {{uv}} python -m research.conditional_option_risk_pricing.data_acquisition pull {{ARGS}}

# CORP's backtests (research, SPEC §9 to §13), from data_cache/corp/ only: coverage, development and
# validation, the frozen selection, the final test, robustness and capital sensitivity → research/
# conditional_option_risk_pricing/results/ (all_trades.csv stays local). --results DIR for a trial
corp-run *ARGS:
    {{uv}} python -m research.conditional_option_risk_pricing.report run {{ARGS}}

# ORD's coverage probe (research, research/option_return_discovery/SPEC.md ORD-01, ORD-02): which
# expired option RICs answer, by family. Credentials as corp-probe's
ord-probe *ARGS:
    if [ -f .env ]; then set -a; . ./.env; set +a; fi; {{uv}} python -m research.option_return_discovery.probe {{ARGS}}

# ORD's pull (ORD-01): the underlyings, dividends and earnings dates, then the option panels
# (--family spx|etf|stocks|events|eventwings|all, --first/--last YEAR) a year a file into the
# gitignored data_cache/ord/, never overwriting. Add --plan-only for the estimate first
ord-pull *ARGS:
    if [ -f .env ]; then set -a; . ./.env; set +a; fi; {{uv}} python -m research.option_return_discovery.cli pull {{ARGS}}

# FTG-01's data-availability probe (research/ftg_data_probe/, research only): supply-chain fields,
# point-in-time estimates, earnings dates and times, releases and transcripts, prices and option
# quotes for ten tech names → data_cache/probes/ftg_*.json. --part to run some; --plan-only first.
# Credentials as corp-probe's
ftg-probe *ARGS:
    if [ -f .env ]; then set -a; . ./.env; set +a; fi; {{uv}} python -m research.ftg_data_probe.probe {{ARGS}}

# FTG-01's LSEG pull (research/fundamental_transmission/, SPEC §3): actuals, consensus paths,
# analyst detail and daily prices into the gitignored data_cache/ftg/lseg/, a file per request,
# never overwritten (a rerun resumes). --part to run some; --plan-only first. Credentials as
# corp-probe's
ftg-pull *ARGS:
    if [ -f .env ]; then set -a; . ./.env; set +a; fi; {{uv}} python -m research.fundamental_transmission.cli pull {{ARGS}}

# FTG-01's EDGAR pull (SPEC §2): filing lists and XBRL facts; --documents adds the 10-K/10-Q texts,
# which need SEC_USER_AGENT (the contact the SEC sees) in the environment or .env. --plan-only first
ftg-edgar *ARGS:
    if [ -f .env ]; then set -a; . ./.env; set +a; fi; {{uv}} python -m research.fundamental_transmission.cli edgar {{ARGS}}

# FTG-01 from the caches only (no network): relationships, build, analyze, audit
ftg *ARGS:
    {{uv}} python -m research.fundamental_transmission.cli {{ARGS}}

# IFA-01's LSEG pull (research/institutional_flow_screen/, SPEC §2): daily bars of SPY, QQQ, IWM,
# AGG, TLT, IEF, VIX and the S&P 500 from Oct 2006, the funds' unadjusted closes, distributions and
# launch dates into the gitignored data_cache/ifa/, never overwritten. --plan-only first.
# Credentials as corp-probe's
ifa-pull *ARGS:
    if [ -f .env ]; then set -a; . ./.env; set +a; fi; {{uv}} python -m research.institutional_flow_screen.cli pull {{ARGS}}

# IFA-01 from the cache only (no network): `just ifa run` → research/institutional_flow_screen/results/
ifa *ARGS:
    {{uv}} python -m research.institutional_flow_screen.cli {{ARGS}}

# GPC-01's bounded LSEG snapshot (research/greek_portfolio_construction/, SPEC §4.2): bars,
# dividends, earnings dates, expiry discovery, a strike grid at 7–400 days, wings, two depth
# samples per name and the kept contracts' 15:00 ET quotes (GP-06) into the gitignored
# data_cache/gpc/, never overwritten (a rerun resumes).
# --plan-only first. Credentials as corp-probe's
gpc-pull *ARGS:
    if [ -f .env ]; then set -a; . ./.env; set +a; fi; {{uv}} python -m research.greek_portfolio_construction.cli pull {{ARGS}}

# GPC-01 from the caches only (no network): `just gpc run` → research/greek_portfolio_construction/results/
gpc *ARGS:
    {{uv}} python -m research.greek_portfolio_construction.cli {{ARGS}}

# GPC-01 Phase 2 from the caches only (no network): `just gpc2 coverage`, `just gpc2 plan`,
# `just gpc2 run [--only NAMES]`, `just gpc2 audit` (B1r's, GP-26)
# → research/greek_portfolio_construction/phase2/results/
gpc2 *ARGS:
    {{uv}} python -m research.greek_portfolio_construction.phase2.cli {{ARGS}}

# GPC-01 Phase 2's approved LSEG pulls, `--stage stage0|hourly|basis|step1|step2|step3|topup`
# (PO, GP-14, GP-23, GP-25, GP-26): stage 0's probes, Group A's hourly window and its cost-basis
# calls (stage T), step 1's M30P, M30C, Q90 and H90, step 2's L180 and LEAP, step 3's W7, and the
# top-up rounds of the contracts the runs found missing, into data_cache/gpc2/
# (stage 0's Phase 1 data into data_cache/gpc/), never overwritten; a rerun resumes. --plan-only
# first. Credentials as corp-probe's
gpc2-pull *ARGS:
    if [ -f .env ]; then set -a; . ./.env; set +a; fi; {{uv}} python -m research.greek_portfolio_construction.phase2.cli pull {{ARGS}}

# ORD's research from the cache only (no LSEG): discovery, friction, dev IDS, validate IDS, ledger,
# select, final, report → research/option_return_discovery/results/
ord *ARGS:
    {{uv}} python -m research.option_return_discovery.cli {{ARGS}}

# Pull a symbol from LSEG into the cache (local; Workspace signed in). Add --plan-only for the estimate
fetch SYM START END *ARGS:
    {{uv}} pmcc fetch --symbol {{SYM}} --start {{START}} --end {{END}} {{ARGS}}

# Backtest one strategy config on one symbol, from the cache only
run SYM CONFIG:
    {{uv}} pmcc run --symbol {{SYM}} --config {{CONFIG}}

# Backtest the wheel on one symbol (W2-03), from the cache only. Add --config for another wheel config
wheel SYM *ARGS:
    {{uv}} pmcc wheel --symbol {{SYM}} {{ARGS}}

# The wheel and its friction runs on one symbol (W3-02): configs/wheel.yaml, then each configs/wheel_friction/*.yaml
wheels SYM:
    {{uv}} pmcc wheel --symbol {{SYM}}
    for config in configs/wheel_friction/*.yaml; do {{uv}} pmcc wheel --symbol {{SYM}} --config "$config" || exit 1; done

# Run every symbol, strategy and variant in the universe
batch:
    {{uv}} pmcc batch --universe configs/universe.yaml

# Calibrate each symbol's starting cash into configs/universe.yaml (default: every symbol without a final value). Add --symbol/--config to narrow it, --check to compare
calibrate *ARGS:
    {{uv}} pmcc calibrate {{ARGS}}

# Write site data and JSON Schema from committed results
export:
    {{uv}} pmcc export --out web/public/data/

# Re-derive the invariants from committed results
verify:
    {{uv}} pmcc verify results/

# Start the Vite dev server over the exported results
web-dev: export
    cd web && npm run dev

# Build the static site into web/dist from the exported results, then run the dist guard
web-build: export
    cd web && npm run build && npm run guard

# Build the site, then smoke-test every route in Chromium (Playwright; INV-15)
e2e: web-build
    cd web && npm run e2e

# Serve the built site and the local data endpoints on 127.0.0.1
serve:
    {{uv}} pmcc serve

# Cached data -> all runs (the PMCC's batch, then the wheel and its friction runs on NVDA) -> verify -> export -> built site (Spec › CLI)
reproduce: batch (wheels "NVDA") verify export web-build
