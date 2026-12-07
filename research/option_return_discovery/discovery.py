"""SPEC §6's feature analysis: executable unit returns of standard structures, with the features
known at their decision, and which features predict them (development data only).

`units(family)` prices every standard structure at every decision once (base costs, SPEC §4) and
caches the table in the gitignored `data_cache/ord/derived/`. `report` writes
`results/discovery.md` from the development period's rows only.
"""

import math
from collections.abc import Iterable
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
from scipy import stats as sps

from research.option_return_discovery.data import (
    Market,
    Panel,
    load_market,
    load_panel,
    panel_files,
)
from research.option_return_discovery.execution import (
    BASE,
    Costs,
    ExitKind,
    ExitRule,
    simulate_unit,
)
from research.option_return_discovery.features import equity_features, spx_features
from research.option_return_discovery.pull import CACHE
from research.option_return_discovery.structures import (
    EQUITY_SHAPES,
    EVENT_SHAPES,
    SPX_SHAPES,
    Shape,
    build,
)

DERIVED = CACHE / "derived"
RESULTS = Path(__file__).resolve().parent / "results"
DEV = (date(2018, 1, 1), date(2022, 12, 31))
VAL = (date(2023, 1, 1), date(2024, 12, 31))
FINAL = (date(2025, 1, 1), date(2026, 12, 31))

SETTLE = ExitRule(ExitKind.SETTLE)
BEFORE = ExitRule(ExitKind.BEFORE_EXPIRY)


def rule_for(family: str, shape_name: str) -> ExitRule:
    if family == "spx" and not shape_name.startswith("cal"):
        return SETTLE
    return BEFORE


def _row(
    family: str, name: str, decision: date, shape: str, unit: Any, feats: dict[str, Any]
) -> dict[str, Any]:
    return {
        "family": family,
        "name": name,
        "decision": decision,
        "shape": shape,
        "status": unit.status,
        "entry": unit.entry,
        "exit": unit.exit,
        "pnl": unit.pnl if unit.status == "filled" else None,
        "max_loss": unit.max_loss if unit.status == "filled" else None,
        "ror": unit.ror if unit.status == "filled" and unit.exit is not None else None,
        "exit_reason": unit.exit_reason,
        **{f"f_{k}": v for k, v in feats.items()},
    }


def _price(
    panel: Panel,
    market: Market,
    family: str,
    name: str,
    decision: date,
    shapes: dict[str, Shape],
    feats: dict[str, Any],
    costs: Costs,
) -> Iterable[dict[str, Any]]:
    for shape_name, shape in shapes.items():
        s = build(panel, name, decision, shape)
        if s is None:
            continue
        unit = simulate_unit(s, decision, rule_for(family, shape_name), market, costs)
        yield _row(family, name, decision, shape_name, unit, feats)


def build_units(family: str, costs: Costs = BASE) -> pl.DataFrame:
    panel, market = load_panel(family), load_market()
    rows: list[dict[str, Any]] = []
    names = sorted({c.name for c in panel.contracts})
    decisions = panel.by_decision()
    for decision in sorted(decisions):
        here = {panel.contracts[i].name for i in decisions[decision]}
        for name in names:
            if name not in here:
                continue
            if family == "spx":
                feats, shapes = spx_features(panel, market, decision), SPX_SHAPES
            else:
                feats, shapes = equity_features(panel, market, name, decision), EQUITY_SHAPES
            rows.extend(_price(panel, market, family, name, decision, shapes, feats, costs))
    return pl.DataFrame(rows, infer_schema_length=None)


def build_event_units(costs: Costs = BASE) -> pl.DataFrame:
    """Two windows per report `E`: `pre` enters at E−4's close and exits at E−1's (the
    pre-announcement run-up); `across` enters at E−1's and exits at E+1's (the announcement)."""
    panel, market = load_panel("events"), load_market()
    idx = market.session_index()
    rows: list[dict[str, Any]] = []
    for decision, slots in sorted(panel.by_decision().items()):
        for name in sorted({panel.contracts[i].name for i in slots}):
            report = _report_after(market, name, decision)
            if report is None or report not in idx:
                continue
            r = idx[report]
            s = build(panel, name, decision, EVENT_SHAPES["e1_long_straddle"])
            if s is None:
                continue
            feats = _event_features(panel, market, name, decision, report)
            pre = simulate_unit(
                s, decision, ExitRule(ExitKind.ON_DAY, day=market.sessions[r - 1]), market, costs
            )
            rows.append(_row("events", name, decision, "pre_long_straddle", pre, feats))
            if market.sessions[r + 1] >= min(c.expiry for c in s.contracts()):
                continue  # the exit would be capped before an after-close announcement
            across_rule = ExitRule(ExitKind.ON_DAY, day=market.sessions[r + 1])
            for shape_name, shape in EVENT_SHAPES.items():
                es = build(panel, name, decision, shape)
                if es is None:
                    continue
                across = simulate_unit(es, market.sessions[r - 2], across_rule, market, costs)
                rows.append(
                    _row(
                        "events",
                        name,
                        decision,
                        f"across_{shape_name.removeprefix('e1_')}",
                        across,
                        feats,
                    )
                )
    return pl.DataFrame(rows, infer_schema_length=None)


def _report_after(market: Market, name: str, decision: date) -> date | None:
    later = [
        d for d in market.earnings.get(name, []) if decision < d <= decision + timedelta(days=12)
    ]
    return later[0] if later else None


def _event_features(
    panel: Panel, market: Market, name: str, decision: date, report: date
) -> dict[str, Any]:
    """The implied move against the name's own past announcement moves (only reports before the
    decision), and the event straddle's cost and spread."""
    idx = market.session_index()
    spot = market.close[name][decision]
    c = panel.slot((name, decision, "e1", "C+0"))
    p = panel.slot((name, decision, "e1", "P+0"))
    qc = panel.quote(c, decision) if c is not None else None
    qp = panel.quote(p, decision) if p is not None else None
    mid = ((qc.bid + qc.ask + qp.bid + qp.ask) / 2) if qc and qp else math.nan
    spr = ((qc.ask - qc.bid) + (qp.ask - qp.bid)) if qc and qp else math.nan
    past = [d for d in market.earnings.get(name, []) if d < decision and d in idx][-8:]
    moves: list[float] = []
    for d in past:
        i = idx[d]
        a, b = (
            market.close[name].get(market.sessions[i - 1]),
            market.close[name].get(market.sessions[i + 1]),
        )
        fa, fb = (
            market.factor[name].get(market.sessions[i - 1], 1),
            market.factor[name].get(market.sessions[i + 1], 1),
        )
        if a and b:
            moves.append(abs((b / fb) / (a / fa) - 1))
    hist = float(np.mean(moves)) if len(moves) >= 4 else math.nan
    implied = mid / spot if spot else math.nan
    iv = (qc.iv + qp.iv) / 200 if qc and qp and qc.iv > 0 and qp.iv > 0 else math.nan
    return {
        "implied_move": implied,
        "hist_move": hist,
        "implied_over_hist": implied / hist if hist and hist > 0 else math.nan,
        "event_spread": spr / mid if mid and mid > 0 else math.nan,
        "iv": iv,
        "days_to_report": (report - decision).days,
        "rv21": _rv(name, idx[decision], 21),
    }


def _rv(name: str, i: int, n: int) -> float:
    from research.option_return_discovery.features import rv

    return rv(name, i, n)


def units(family: str) -> pl.DataFrame:
    """The cached unit table, built on first use (never overwritten; move it aside to rebuild).
    It must cover every year its panel has a file for: a table built while the pull was still
    running (the SPX table, 2026-12-04, built from 2018-2022 only) is refused, not used."""
    path = DERIVED / f"{family}_units.parquet"
    years = _panel_years(family)
    if path.exists():
        frame = pl.read_parquet(path)
        have = set(frame["decision"].dt.year().unique().to_list())
        if missing := sorted(years - have):
            raise RuntimeError(
                f"{path.as_posix()} lacks {missing}, which the panel holds: move it aside and "
                "rebuild"
            )
        return frame
    if missing := sorted(set(range(min(years), max(years) + 1)) - years):
        raise RuntimeError(
            f"the {family} panel lacks {missing}: finish the pull before building units"
        )
    frame = build_event_units() if family == "events" else build_units(family)
    DERIVED.mkdir(parents=True, exist_ok=True)
    frame.write_parquet(path)
    return frame


def _panel_years(family: str) -> set[int]:
    return {int(f.stem) for f in panel_files(family)}


# --- analysis ----------------------------------------------------------------------------------


def in_period(frame: pl.DataFrame, period: tuple[date, date]) -> pl.DataFrame:
    return frame.filter(
        (pl.col("decision") >= period[0])
        & (pl.col("exit") <= period[1])
        & pl.col("ror").is_not_null()
    )


def shape_table(frame: pl.DataFrame) -> pl.DataFrame:
    """Each structure's unit return on risk: per-trade mean, and the t-statistic of the series of
    per-decision means (trades on one date aren't independent)."""
    out: list[dict[str, Any]] = []
    for (shape,), g in frame.group_by(["shape"]):
        per_date = g.group_by("decision").agg(pl.col("ror").mean())["ror"].to_numpy()
        t = _t(per_date)
        out.append(
            {
                "shape": shape,
                "trades": g.height,
                "dates": len(per_date),
                "mean_ror": g["ror"].mean(),
                "median_ror": g["ror"].median(),
                "win": (g["pnl"] > 0).mean(),
                "t_dates": t,
                "mean_pnl": g["pnl"].mean(),
            }
        )
    return pl.DataFrame(out).sort("shape")


def _t(x: np.ndarray) -> float:
    x = x[~np.isnan(x)]
    if len(x) < 3 or np.std(x, ddof=1) == 0:
        return math.nan
    return float(np.mean(x) / (np.std(x, ddof=1) / math.sqrt(len(x))))


def feature_ics(frame: pl.DataFrame, cross_section: bool) -> pl.DataFrame:
    """Spearman correlation of each feature with the unit return: pooled, and (cross-section)
    the mean of per-date correlations with its t-statistic across dates."""
    feats = [c for c in frame.columns if c.startswith("f_")]
    out: list[dict[str, Any]] = []
    for (shape,), g in frame.group_by(["shape"]):
        for f in feats:
            sub = g.select("decision", f, "ror").drop_nulls().filter(pl.col(f).is_not_nan())
            if sub.height < 30:
                continue
            pooled = sps.spearmanr(sub[f].to_numpy(), sub["ror"].to_numpy()).statistic
            row: dict[str, Any] = {"shape": shape, "feature": f[2:], "n": sub.height, "ic": pooled}
            if cross_section:
                ics: list[float] = []
                for (_,), d in sub.group_by(["decision"]):
                    if d.height >= 8 and d[f].n_unique() > 2:
                        ics.append(sps.spearmanr(d[f].to_numpy(), d["ror"].to_numpy()).statistic)
                arr = np.array(ics, dtype=float)
                row |= {"cs_ic": float(np.nanmean(arr)) if len(arr) else math.nan, "cs_t": _t(arr)}
            else:
                q = sub.with_columns(
                    pl.col(f).qcut(3, labels=["lo", "mid", "hi"], allow_duplicates=True).alias("b")
                )
                m = dict(q.group_by("b").agg(pl.col("ror").mean()).iter_rows())
                row |= {"lo": m.get("lo"), "hi": m.get("hi")}
            out.append(row)
    return pl.DataFrame(out)


def sorts(frame: pl.DataFrame, feature: str, shape: str, buckets: int = 5) -> pl.DataFrame:
    """Cross-sectional sort each date into `buckets` on `feature`; mean unit return per bucket and
    the t-statistic of the top-minus-bottom series across dates."""
    g = (
        frame.filter(pl.col("shape") == shape)
        .select("decision", f"f_{feature}", "ror")
        .drop_nulls()
    )
    g = g.filter(pl.col(f"f_{feature}").is_not_nan())
    g = g.with_columns(
        (
            pl.col(f"f_{feature}").rank("ordinal").over("decision")
            * buckets
            / (pl.len().over("decision") + 1)
        )
        .floor()
        .cast(pl.Int64)
        .alias("b")
    )
    per = (
        g.group_by("decision", "b")
        .agg(pl.col("ror").mean())
        .pivot(on="b", index="decision", values="ror")
    )
    cols = sorted(c for c in per.columns if c != "decision")
    means = {f"q{int(c) + 1}": per[c].mean() for c in cols}
    spread = (per[cols[-1]] - per[cols[0]]).drop_nulls().to_numpy()
    return pl.DataFrame([{**means, "hi_lo": float(np.mean(spread)), "t": _t(spread)}])


SORT_FEATURES = (
    "iv",
    "iv_rv",
    "iv_over_rv",
    "vrp",
    "vrp_var",
    "term",
    "skew",
    "put_skew",
    "straddle_spread",
    "mom21",
    "dd252",
    "ma200",
    "vix_term",
    "earn_in",
    "implied_over_hist",
    "event_spread",
)


def _md(frame: pl.DataFrame, digits: int = 3) -> list[str]:
    cols = frame.columns
    out = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for row in frame.iter_rows():
        out.append(
            "| "
            + " | ".join(f"{v:.{digits}f}" if isinstance(v, float) else str(v) for v in row)
            + " |"
        )
    return out


def discovery_report(families: tuple[str, ...] = ("spx", "etf", "stocks", "events")) -> Path:
    """`results/discovery.md`: development rows only (decisions and exits in 2018-2022)."""
    lines = [
        "# Discovery: executable unit returns on development data (2018-2022)",
        "",
        "Every standard structure priced at every decision with SPEC §4's execution (next "
        "session's",
        "close, buy at the ask, sell at the bid, fees, liquidation marks). `mean_ror` is net P&L "
        "per",
        "dollar of maximum loss; `t_dates` is the t-statistic across decision dates (trades on one "
        "date",
        "are not independent; weekly 30-day trades also overlap, so SPX and ETF t-statistics "
        "overstate",
        "by about 2×). Sorts: quintiles within each date (cross-section) or terciles of the "
        "feature's",
        "pooled values (one-name panels), with the top-minus-bottom t-statistic.",
        "",
    ]
    for fam in families:
        u = in_period(units(fam), DEV)
        lines += [f"## {fam}", "", *_md(shape_table(u)), ""]
        cross = fam in ("stocks", "etf")
        rows: list[dict[str, Any]] = []
        for shape in sorted(u["shape"].unique().to_list()):
            for f in SORT_FEATURES:
                if f"f_{f}" not in u.columns:
                    continue
                if cross:
                    r = sorts(u, f, shape, 5 if fam == "stocks" else 3).row(0, named=True)
                    lo, hi = r.get("q1"), r.get(f"q{5 if fam == 'stocks' else 3}")
                else:
                    g = u.filter(pl.col("shape") == shape).select(f"f_{f}", "ror").drop_nulls()
                    g = g.filter(pl.col(f"f_{f}").is_not_nan())
                    if g.height < 30 or g[f"f_{f}"].n_unique() < 3:
                        continue
                    q = g.with_columns(
                        pl.col(f"f_{f}")
                        .qcut(3, labels=["lo", "mid", "hi"], allow_duplicates=True)
                        .alias("b")
                    )
                    m = dict(q.group_by("b").agg(pl.col("ror").mean()).iter_rows())
                    lo, hi, r = m.get("lo"), m.get("hi"), {"t": math.nan}
                rows.append(
                    {
                        "shape": shape,
                        "feature": f,
                        "bottom": lo,
                        "top": hi,
                        "t_top_minus_bottom": r.get("t"),
                    }
                )
        if rows:
            best = (
                pl.DataFrame(rows, infer_schema_length=None)
                .with_columns(
                    pl.max_horizontal(
                        pl.col("bottom").fill_null(-9), pl.col("top").fill_null(-9)
                    ).alias("best_bucket")
                )
                .sort("best_bucket", descending=True)
                .head(12)
            )
            lines += [
                f"Best single-feature buckets ({fam}, top 12 by the better end):",
                "",
                *_md(best),
                "",
            ]
    out = RESULTS / "discovery.md"
    RESULTS.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines).rstrip("\n") + "\n", encoding="utf-8", newline="\n")
    return out


MID = Costs(k=0.0, fee_equity=0.0, fee_index=0.0)


def friction_report(families: tuple[str, ...] = ("spx", "etf", "stocks", "events")) -> Path:
    """`results/friction.md`: each structure's development return on risk under SPEC §4's fills
    (ask and bid, fees) and again at the mid without fees. A diagnostic, not a configuration: it
    says how much of a loss is the cost of trading and how much is the premium itself."""
    lines = [
        "# Friction: development unit returns at the quotes and at the mid (2018-2022)",
        "",
        "`ror_quotes` is SPEC §4's net return on maximum loss (buy at the ask, sell at the bid, "
        "fees);",
        "`ror_mid` re-prices the same units at the mid without fees; `friction` is the difference.",
        "Each is the return on that pricing's own maximum loss; the two are compared unit by unit,",
        "over the units where both are defined. `undefined_at_mid` counts the units left out: at",
        "the mid, without fees, their maximum loss is nil or less (a credit as wide as the spread,",
        "a calendar with no net debit), so no return on risk exists.",
        "",
    ]
    key = ["name", "decision", "shape"]
    for fam in families:
        quotes = in_period(units(fam), DEV).select(*key, pl.col("ror").alias("ror_quotes"))
        mid = in_period(build_event_units(MID) if fam == "events" else build_units(fam, MID), DEV)
        both = quotes.join(mid.select(*key, pl.col("ror").alias("ror_mid")), on=key, how="left")
        defined = pl.col("ror_mid").is_not_null() & pl.col("ror_mid").is_finite()
        table = (
            both.group_by("shape")
            .agg(
                defined.sum().alias("trades"),
                (~defined).sum().alias("undefined_at_mid"),
                pl.col("ror_quotes").filter(defined).mean(),
                pl.col("ror_mid").filter(defined).mean(),
            )
            .with_columns(friction=pl.col("ror_mid") - pl.col("ror_quotes"))
            .sort("shape")
        )
        lines += [f"## {fam}", "", *_md(table), ""]
    out = RESULTS / "friction.md"
    RESULTS.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines).rstrip("\n") + "\n", encoding="utf-8", newline="\n")
    return out
