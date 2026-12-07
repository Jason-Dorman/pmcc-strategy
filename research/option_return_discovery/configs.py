"""Strategy configurations (SPEC §6): complete, point-in-time rules that emit `Intent`s.

Three kinds, all driven by the unit tables' point-in-time features:

- `TimeSeries`: one name (SPX, or each ETF), trade a shape when a feature's expanding percentile
  (against its own values at earlier decisions only) passes a threshold.
- `CrossSection`: each decision, rank the names on a score and trade one shape on the top `n`
  and another on the bottom `n`.
- `Learned`: a model refit each January on trades that exited before the refit, predicting a
  shape's unit return; trade the names whose prediction passes a threshold.

A threshold that is a percentile is always against history before the decision, so no
development-period constant leaks into later periods.
"""

import hashlib
import json
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import numpy as np
import polars as pl

from research.option_return_discovery.data import load_panel
from research.option_return_discovery.discovery import rule_for, units
from research.option_return_discovery.execution import ExitKind, ExitRule
from research.option_return_discovery.portfolio import Intent
from research.option_return_discovery.structures import (
    EQUITY_SHAPES,
    EVENT_SHAPES,
    SPX_SHAPES,
    build,
)


@dataclass(frozen=True)
class Config:
    id: str
    family: str
    research_family: str  # F1..F6
    hypothesis: str
    risk: float  # per-trade maximum loss, fraction of equity
    cap: float  # aggregate open maximum loss, fraction of equity
    params: dict[str, Any] = field(default_factory=dict[str, Any])

    def intents(self) -> list[Intent]:
        raise NotImplementedError

    def digest(self) -> str:
        blob = json.dumps(
            {
                "id": self.id,
                "kind": type(self).__name__,
                "risk": self.risk,
                "cap": self.cap,
                "params": self.params,
            },
            sort_keys=True,
            default=str,
        )
        return hashlib.sha256(blob.encode()).hexdigest()[:16]


def shapes_for(family: str) -> dict[str, tuple[tuple[str, str, int], ...]]:
    return {"spx": SPX_SHAPES, "events": EVENT_SHAPES}.get(family, EQUITY_SHAPES)


def expanding_pct(values: Sequence[float]) -> list[float]:
    """Each value's percentile among the values before it (nan for the first 26)."""
    out: list[float] = []
    seen: list[float] = []
    for v in values:
        if math.isnan(v) or len(seen) < 26:
            out.append(math.nan)
        else:
            out.append(float(np.mean(np.array(seen) < v)))
        if not math.isnan(v):
            seen.append(v)
    return out


def _feature_frame(family: str) -> pl.DataFrame:
    """One row per (name, decision) with its features (the unit table's, deduplicated)."""
    u = units(family)
    feats = [c for c in u.columns if c.startswith("f_")]
    return (
        u.select("name", "decision", *feats)
        .unique(subset=["name", "decision"])
        .sort("name", "decision")
    )


@dataclass(frozen=True)
class TimeSeries(Config):
    """params: shape, feature, side ('above'|'below'), pct (threshold), names (optional),
    second (optional (feature, side, pct) that must also hold)."""

    def intents(self) -> list[Intent]:
        p = self.params
        panel = load_panel(self.family)
        frame = _feature_frame(self.family)
        if p.get("names"):
            frame = frame.filter(pl.col("name").is_in(p["names"]))
        out: list[Intent] = []
        for (name,), g in frame.group_by(["name"]):
            g = g.sort("decision")
            ok = np.ones(g.height, dtype=bool)
            for feat, side, pct in _conditions(p):
                pc = np.array(expanding_pct(g[f"f_{feat}"].fill_null(math.nan).to_list()))
                ok &= ~np.isnan(pc) & ((pc >= pct) if side == "above" else (pc <= pct))
            for d, take in zip(g["decision"].to_list(), ok, strict=True):
                if not take:
                    continue
                s = build(panel, str(name), d, shapes_for(self.family)[p["shape"]])
                if s is not None:
                    out.append(
                        Intent(d, str(name), s, _rule(self.family, p), self.risk, p["shape"])
                    )
        return sorted(out, key=lambda i: i.decision)


def _conditions(p: dict[str, Any]) -> list[tuple[str, str, float]]:
    conds: list[tuple[str, str, float]] = []
    if p.get("feature"):
        conds.append((p["feature"], p["side"], p["pct"]))
    if p.get("second"):
        feature, side, pct = p["second"]
        conds.append((str(feature), str(side), float(pct)))
    return conds


def _rule(family: str, p: dict[str, Any]) -> ExitRule:
    if p.get("hold_sessions"):
        return ExitRule(
            ExitKind.AFTER_SESSIONS,
            sessions=p["hold_sessions"],
            take=p.get("take"),
            stop=p.get("stop"),
        )
    base = rule_for(family, p["shape"])
    return ExitRule(base.kind, take=p.get("take"), stop=p.get("stop"))


@dataclass(frozen=True)
class CrossSection(Config):
    """params: score (feature, or callable name in SCORES), top_shape, bottom_shape (either may
    be None), n (names per side), min_names (per decision)."""

    def intents(self) -> list[Intent]:
        p = self.params
        panel = load_panel(self.family)
        frame = _feature_frame(self.family).with_columns(score_expr(p["score"]).alias("score"))
        frame = frame.filter(pl.col("score").is_not_null() & pl.col("score").is_not_nan())
        out: list[Intent] = []
        for (d,), g in sorted(frame.group_by(["decision"]), key=lambda kv: kv[0][0]):
            if g.height < p.get("min_names", 20):
                continue
            g = g.sort("score", descending=True)
            picks: list[tuple[str, str]] = []
            if p.get("top_shape"):
                picks += [(n, p["top_shape"]) for n in g["name"].to_list()[: p["n"]]]
            if p.get("bottom_shape"):
                picks += [(n, p["bottom_shape"]) for n in g["name"].to_list()[::-1][: p["n"]]]
            for name, shape in picks:
                s = build(panel, name, d, shapes_for(self.family)[shape])
                if s is not None:
                    out.append(
                        Intent(
                            d, name, s, _rule(self.family, {**p, "shape": shape}), self.risk, shape
                        )
                    )
        return out


SCORES: dict[str, pl.Expr] = {
    "iv_rv": pl.col("f_iv_rv"),
    "iv_over_rv": pl.col("f_iv_over_rv"),
    "term": pl.col("f_term"),
    "skew": pl.col("f_skew"),
}


def score_expr(score: str) -> pl.Expr:
    return SCORES.get(score, pl.col(f"f_{score}"))


@dataclass(frozen=True)
class Learned(Config):
    """params: shape, model ('ridge'|'gbm'), features, threshold (predicted unit return),
    top (optional: at most this many names a decision, best first), min_train."""

    def intents(self) -> list[Intent]:
        p = self.params
        panel = load_panel(self.family)
        u = units(self.family).filter(pl.col("shape") == p["shape"])
        feats = [f"f_{f}" for f in p["features"]]
        out: list[Intent] = []
        for year in sorted({d.year for d in u["decision"].to_list()}):
            refit = date(year, 1, 1)
            train = u.filter((pl.col("exit") < refit) & pl.col("ror").is_not_null())
            test = u.filter(
                (pl.col("decision") >= refit) & (pl.col("decision") < date(year + 1, 1, 1))
            )
            if train.height < p.get("min_train", 200) or test.height == 0:
                continue
            model = fit(p["model"], _x(train, feats), train["ror"].to_numpy().clip(-1.0, 3.0))
            pred = model(_x(test, feats))
            test = test.with_columns(pl.Series("pred", pred))
            for (d,), g in sorted(test.group_by(["decision"]), key=lambda kv: kv[0][0]):
                g = g.filter(pl.col("pred") > p["threshold"]).sort("pred", descending=True)
                if p.get("top"):
                    g = g.head(p["top"])
                for name in g["name"].to_list():
                    s = build(panel, name, d, shapes_for(self.family)[p["shape"]])
                    if s is not None:
                        out.append(Intent(d, name, s, _rule(self.family, p), self.risk, p["shape"]))
        return sorted(out, key=lambda i: i.decision)


def _x(frame: pl.DataFrame, feats: list[str]) -> np.ndarray:
    x = frame.select(feats).fill_null(math.nan).to_numpy().astype(float)
    return x


def fit(kind: str, x: np.ndarray, y: np.ndarray) -> Callable[[np.ndarray], np.ndarray]:
    """A model fit on `x` (nan imputed with training medians, standardized) → predictions."""
    med = np.nanmedian(x, axis=0)
    med = np.where(np.isnan(med), 0.0, med)
    xi = np.where(np.isnan(x), med, x)
    mu, sd = xi.mean(axis=0), xi.std(axis=0)
    sd = np.where(sd > 0, sd, 1.0)
    z = (xi - mu) / sd
    if kind == "ridge":
        from sklearn.linear_model import Ridge  # pyright: ignore[reportMissingTypeStubs]

        m: Any = Ridge(alpha=10.0)  # scikit-learn has no type stubs
    else:
        from sklearn.ensemble import (  # pyright: ignore[reportMissingTypeStubs]
            HistGradientBoostingRegressor,
        )

        m = HistGradientBoostingRegressor(
            max_depth=3,
            learning_rate=0.05,
            max_iter=200,
            min_samples_leaf=40,
            l2_regularization=1.0,
            random_state=535,
        )
    m.fit(z, y)

    def predict(xn: np.ndarray) -> np.ndarray:
        xt = np.where(np.isnan(xn), med, xn)
        return np.asarray(m.predict((xt - mu) / sd), dtype=float)

    return predict


@dataclass(frozen=True)
class Events(Config):
    """params: window ('pre': enter E−4, exit E−1; 'across': enter E−1, exit E+1), and optional
    conditions [(feature, op, value)] on the event's features, with fixed thresholds stated a
    priori (`implied_over_hist` is a ratio, 1.0 its neutral value)."""

    def intents(self) -> list[Intent]:
        from research.option_return_discovery.data import load_market

        p = self.params
        panel, market = load_panel("events"), load_market()
        idx = market.session_index()
        frame = _feature_frame("events")
        out: list[Intent] = []
        for row in frame.iter_rows(named=True):
            if not all(_holds(row.get(f"f_{f}"), op, v) for f, op, v in p.get("conditions", [])):
                continue
            name, d = row["name"], row["decision"]
            report = next((e for e in market.earnings.get(name, []) if d < e), None)
            if report is None or report not in idx:
                continue
            r = idx[report]
            shape = p.get("shape", "e1_long_straddle")
            s = build(panel, name, d, EVENT_SHAPES[shape])
            if s is None:
                continue
            if p["window"] == "pre":
                decision, rule = d, ExitRule(ExitKind.ON_DAY, day=market.sessions[r - 1])
            else:
                # the session after the report must be before the expiry, or the exit (capped at
                # the session before expiry) would come before an after-close announcement
                if market.sessions[r + 1] >= min(ct.expiry for ct in s.contracts()):
                    continue
                decision, rule = (
                    market.sessions[r - 2],
                    ExitRule(ExitKind.ON_DAY, day=market.sessions[r + 1]),
                )
            out.append(Intent(decision, name, s, rule, self.risk, f"{p['window']}_{shape}"))
        return sorted(out, key=lambda i: i.decision)


def _holds(value: Any, op: str, threshold: float) -> bool:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return False
    return value < threshold if op == "<" else value > threshold


@dataclass(frozen=True)
class Portfolio(Config):
    """params: members (config ids, each keeping its own per-trade risk), sharing one account
    under this config's aggregate cap. Members are resolved from the registry when the intents
    are made."""

    def intents(self) -> list[Intent]:
        from research.option_return_discovery.registry import BY_ID

        out = [i for cid in self.params["members"] for i in BY_ID[cid].intents()]
        return sorted(out, key=lambda i: i.decision)

    def digest(self) -> str:
        from research.option_return_discovery.registry import BY_ID

        parts = [Config.digest(self), *(BY_ID[c].digest() for c in self.params["members"])]
        return hashlib.sha256("".join(parts).encode()).hexdigest()[:16]
