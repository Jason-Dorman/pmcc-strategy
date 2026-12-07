"""Every configuration defined (SPEC §6). Each is added here, with its hypothesis, before its first
run; none is edited after its development run (a change is a new id). The ledger (`results/
ledger.json`) records each run; `discovery.md` records the hypotheses eliminated before any
configuration was spent on them."""

from research.option_return_discovery.configs import (
    Config,
    CrossSection,
    Events,
    Learned,
    Portfolio,
    TimeSeries,
)

SPX_FEATURES = [
    "iv",
    "vix",
    "vix_term",
    "vrp",
    "iv_rv",
    "term",
    "term_w2",
    "skew",
    "put_skew",
    "ma200",
    "mom21",
    "mom63",
    "dd252",
    "rv21",
    "rv5",
    "vix_chg5",
]

ETF_FEATURES = [
    "iv",
    "iv_m2",
    "term",
    "term_ratio",
    "skew",
    "put_skew",
    "call_skew",
    "straddle_pct",
    "straddle_spread",
    "rv10",
    "rv21",
    "rv63",
    "rv252",
    "iv_rv",
    "iv_rv63",
    "iv_over_rv",
    "vrp_var",
    "mom21",
    "mom252",
    "rev5",
    "dd252",
    "vix",
    "vix_term",
]
STOCK_FEATURES = [*ETF_FEATURES, "log_price", "earn_in", "days_to_earn"]

CONFIGS: list[Config] = [
    # F1, the index variance premium (SPXW, weekly, one position a week, ~4 open at once)
    TimeSeries(
        "C01",
        "spx",
        "F1",
        "SPX ~30d put spread (−3%/−7%) sold every week: the unconditional index premium (F1 "
        "benchmark)",
        risk=0.025,
        cap=0.12,
        params={"shape": "m1_short_put_spread"},
    ),
    TimeSeries(
        "C02",
        "spx",
        "F1",
        "C01 only when the variance premium (VIX − RV21) is in its top third of history",
        risk=0.025,
        cap=0.12,
        params={
            "shape": "m1_short_put_spread",
            "feature": "vrp",
            "side": "above",
            "pct": 0.6667,
            "benchmark": "C01",
        },
    ),
    Learned(
        "C03",
        "spx",
        "F1",
        "C01 when a ridge model of its unit return (16 index features, refit each January) "
        "predicts > +2%",
        risk=0.025,
        cap=0.12,
        params={
            "shape": "m1_short_put_spread",
            "model": "ridge",
            "features": SPX_FEATURES,
            "threshold": 0.02,
            "min_train": 100,
            "benchmark": "C01",
        },
    ),
    # F6, conditional directional exposure (SPXW)
    TimeSeries(
        "C04",
        "spx",
        "F6",
        "SPX ~30d call spread (ATM/+3%) bought every week: the index drift (F6 benchmark)",
        risk=0.02,
        cap=0.10,
        params={"shape": "m1_long_call_spread"},
    ),
    Learned(
        "C05",
        "spx",
        "F6",
        "C04 when a gradient-boosted model of its unit return (refit each January) predicts > +10%",
        risk=0.02,
        cap=0.10,
        params={
            "shape": "m1_long_call_spread",
            "model": "gbm",
            "features": SPX_FEATURES,
            "threshold": 0.10,
            "min_train": 100,
            "benchmark": "C04",
        },
    ),
    # F3, relative implied volatility across ETFs (weekly)
    CrossSection(
        "C06",
        "etf",
        "F3",
        "Every ETF's ~30d put spread (ATM/−5%) sold weekly: the unconditional ETF premium (F3 "
        "benchmark)",
        risk=0.01,
        cap=0.20,
        params={"score": "vrp_var", "top_shape": "m1_short_put_spread", "n": 8, "min_names": 5},
    ),
    CrossSection(
        "C07",
        "etf",
        "F3",
        "Sell the put spread on the 2 ETFs with the highest variance premium (IV² − RV21²) each "
        "week",
        risk=0.015,
        cap=0.15,
        params={
            "score": "vrp_var",
            "top_shape": "m1_short_put_spread",
            "n": 2,
            "min_names": 5,
            "benchmark": "C06",
        },
    ),
    # C01-C03 made no trade: one SPXW put spread risks ~$16,000, above 2.5% of $250,000. Kept in
    # the ledger as spent; F1 is retested at the one-contract size.
    TimeSeries(
        "C08",
        "spx",
        "F1",
        "C02 sized to trade one SPXW spread (7% risk a trade, 28% cap)",
        risk=0.07,
        cap=0.28,
        params={
            "shape": "m1_short_put_spread",
            "feature": "vrp",
            "side": "above",
            "pct": 0.6667,
            "benchmark": "C09",
        },
    ),
    TimeSeries(
        "C09",
        "spx",
        "F1",
        "C01 sized to trade one SPXW spread (7% risk a trade, 28% cap): F1 benchmark",
        risk=0.07,
        cap=0.28,
        params={"shape": "m1_short_put_spread"},
    ),
    # F5, earnings events (defined 2026-12-04 before any wing-structure result: from the long
    # straddle's loss across the announcement, ORD-06). Enter at E−1's close, exit at E+1's.
    Events(
        "C10",
        "events",
        "F5",
        "Sell the event: short ATM straddle with ±10% wings across every report (F5 benchmark)",
        risk=0.01,
        cap=0.15,
        params={"window": "across", "shape": "e1_short_fly10"},
    ),
    Events(
        "C11",
        "events",
        "F5",
        "C10 with the closer ±6% wings",
        risk=0.01,
        cap=0.15,
        params={"window": "across", "shape": "e1_short_fly6", "benchmark": "C10"},
    ),
    Events(
        "C12",
        "events",
        "F5",
        "C10 only when the implied move exceeds the name's average move over its last 8 reports",
        risk=0.01,
        cap=0.15,
        params={
            "window": "across",
            "shape": "e1_short_fly10",
            "conditions": [["implied_over_hist", ">", 1.0]],
            "benchmark": "C10",
        },
    ),
    Events(
        "C13",
        "events",
        "F5",
        "C10 only when the event straddle's quoted spread is under 8% of its mid (cheap to trade)",
        risk=0.01,
        cap=0.15,
        params={
            "window": "across",
            "shape": "e1_short_fly10",
            "conditions": [["event_spread", "<", 0.08]],
            "benchmark": "C10",
        },
    ),
    # F4, the single-stock cross-section (monthly). No single feature had a positive quintile on
    # development data (discovery.md); these test whether a learned combination finds one.
    Learned(
        "C14",
        "stocks",
        "F4",
        "Long ATM straddles on the 10 names a gradient-boosted model (refit each January) ranks "
        "best, if > +5%",
        risk=0.01,
        cap=0.15,
        params={
            "shape": "m1_long_straddle",
            "model": "gbm",
            "features": STOCK_FEATURES,
            "threshold": 0.05,
            "top": 10,
            "min_train": 1000,
        },
    ),
    Learned(
        "C15",
        "stocks",
        "F4",
        "Short put spreads (ATM/−5%) on the 10 names a gradient-boosted model ranks best, if > +5%",
        risk=0.01,
        cap=0.15,
        params={
            "shape": "m1_short_put_spread",
            "model": "gbm",
            "features": STOCK_FEATURES,
            "threshold": 0.05,
            "top": 10,
            "min_train": 1000,
        },
    ),
    Learned(
        "C16",
        "etf",
        "F3",
        "Short put spreads on the ETFs a gradient-boosted model (refit each January) predicts > "
        "+5%",
        risk=0.015,
        cap=0.15,
        params={
            "shape": "m1_short_put_spread",
            "model": "gbm",
            "features": ETF_FEATURES,
            "threshold": 0.05,
            "top": 2,
            "min_train": 400,
            "benchmark": "C06",
        },
    ),
    TimeSeries(
        "C17",
        "spx",
        "F6",
        "Buy the SPX ~30d put spread (ATM/−5%) when its IV is in the bottom third of history "
        "(cheap convexity)",
        risk=0.035,
        cap=0.14,
        params={"shape": "m1_long_put_spread", "feature": "iv", "side": "below", "pct": 0.3333},
    ),
    # Portfolio construction: the three development-positive configurations from distinct
    # sources (index premium, index drift, single-stock long volatility) in one account.
    Portfolio(
        "C18",
        "mixed",
        "P",
        "C08 + C04 + C14 in one $250,000 account, each at its own per-trade risk, 40% aggregate "
        "cap",
        risk=0.0,
        cap=0.40,
        params={"members": ["C08", "C04", "C14"]},
    ),
]

BY_ID = {c.id: c for c in CONFIGS}
