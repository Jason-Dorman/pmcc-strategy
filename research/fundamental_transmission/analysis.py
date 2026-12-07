"""The frozen tests (SPEC §7, §8), applied mechanically to `results/local/pairs.parquet`.

Writes `results/summary.json` (every statistic) and `results/REPORT.md` (the tables). Nothing
here chooses a threshold, a horizon or a sample: those are SPEC §5 to §8's.
"""

import json
import math
from collections.abc import Callable, Sequence
from typing import Any

import numpy as np
import polars as pl

from research.fundamental_transmission import normalize as nz
from research.fundamental_transmission import universe as u
from research.fundamental_transmission.build import LOCAL, RESULTS
from research.fundamental_transmission.stats import fit, mean_ci

MIN_CLUSTERS = 20  # SPEC §8.4
PERIOD_NAMES = tuple(p.name for p in u.PERIODS)
Stat = dict[str, Any]


# ── statistics on a frame ───────────────────────────────────────────────────────────────────


def _clusters(frame: pl.DataFrame) -> list[np.ndarray]:
    return [frame["event_id"].to_numpy(), frame["entry_date"].cast(pl.String).to_numpy()]


def _base(frame: pl.DataFrame) -> Stat:
    return {
        "n": frame.height,
        "entry_dates": frame["entry_date"].n_unique() if frame.height else 0,
        "source_events": frame["event_id"].n_unique() if frame.height else 0,
    }


def slope(frame: pl.DataFrame, y: str, xs: Sequence[str], focus: str) -> Stat:
    """OLS of y on [1, xs], two-way clustered; the statistic is the coefficient on `focus`."""
    frame = frame.drop_nulls([y, *xs]).filter(
        pl.all_horizontal([pl.col(c).is_finite() for c in (y, *xs)])
    )
    out = _base(frame)
    if frame.height <= len(xs) + 1:
        return out | {"estimate": None}
    x = np.column_stack([np.ones(frame.height), *(frame[c].to_numpy() for c in xs)])
    result = fit(frame[y].to_numpy().astype(float), x, _clusters(frame))
    k = 1 + list(xs).index(focus)
    low, high = result.interval(k)
    return out | {
        "estimate": float(result.coef[k]),
        "low": low,
        "high": high,
        "p": result.p_value(k),
        "clusters": result.clusters,
    }


def mean(frame: pl.DataFrame, column: str) -> Stat:
    frame = frame.drop_nulls(column).filter(pl.col(column).is_finite())
    out = _base(frame)
    if frame.height < 2:
        return out | {"estimate": None}
    m = mean_ci(frame[column].to_numpy().astype(float), _clusters(frame))
    return out | {
        "estimate": m.estimate,
        "low": m.low,
        "high": m.high,
        "p": m.p,
        "clusters": m.clusters,
        "median": _number(frame[column].median()),
    }


def signed(frame: pl.DataFrame, signal: pl.Expr, column: str) -> pl.DataFrame:
    """Rows with a non-zero signal, `column` multiplied by its sign (as `signed`), and `hit`."""
    s = signal.sign()
    return (
        frame.with_columns(s.alias("_s"))
        .filter(pl.col("_s").is_not_null() & (pl.col("_s") != 0))
        .with_columns(
            (pl.col("_s") * pl.col(column)).alias("signed"),
        )
        .with_columns((pl.col("signed") > 0).cast(pl.Float64).alias("hit"))
    )


def signed_stats(frame: pl.DataFrame, signal: pl.Expr, column: str) -> Stat:
    rows = signed(frame, signal, column)
    out = mean(rows, "signed")
    hit = mean(rows, "hit")
    q = rows["signed"].drop_nulls()
    quantiles = (
        {f"q{int(p * 100):02d}": float(q.quantile(p) or 0.0) for p in (0.05, 0.25, 0.5, 0.75, 0.95)}
        if q.len()
        else {}
    )
    return (
        out
        | {
            "hit_rate": hit.get("estimate"),
            "hit_low": hit.get("low"),
            "hit_high": hit.get("high"),
        }
        | quantiles
    )


# ── hypotheses ──────────────────────────────────────────────────────────────────────────────


def _with_terms(pairs: pl.DataFrame) -> pl.DataFrame:
    linked = pl.col("linked").cast(pl.Float64)
    return pairs.with_columns(
        (pl.col("direction") * pl.col("z_rev")).alias("dz"),
        linked.alias("L"),
        (pl.col("z_rev") * linked).alias("zL"),
        (pl.col("z_rev") * pl.col("target_share")).alias("z_share"),
        (pl.col("correlation").sign() * pl.col("source_reaction")).alias("corr_reaction"),
    )


HYPOTHESES: dict[str, tuple[str, Callable[[pl.DataFrame], Stat]]] = {
    "H1": (
        "linked targets' revenue consensus (5 sessions) moves with the source's revenue surprise",
        lambda f: slope(f.filter("linked"), "rev_rev5", ["dz"], "dz"),
    ),
    "H1b": (
        "the response scales with the documented revenue share",
        lambda f: slope(
            f.filter(pl.col("linked") & pl.col("target_share").is_not_null()),
            "rev_rev5",
            ["z_share"],
            "z_share",
        ),
    ),
    "H2": (
        "the link adds revision information beyond the surprise (z x linked)",
        lambda f: slope(f, "rev_rev5", ["z_rev", "zL", "L"], "zL"),
    ),
    "H3": (
        "linked targets drift with the surprise after entry "
        "(signed market-adjusted 3-session return)",
        lambda f: signed_stats(f.filter("linked"), pl.col("prediction"), "mkt3"),
    ),
    "H4": (
        "the link adds return information beyond the benchmarks (z x linked)",
        lambda f: slope(
            f,
            "mkt3",
            ["z_rev", "zL", "L", "source_reaction", "sector_momentum", "corr_reaction"],
            "zL",
        ),
    ),
}
# The rows whose entry dates decide "insufficient data" (SPEC §8.4): the linked ones.
ELIGIBLE: dict[str, Callable[[pl.DataFrame], pl.DataFrame]] = {
    "H1": lambda f: f.filter("linked").drop_nulls(["rev_rev5", "z_rev"]),
    "H1b": lambda f: f.filter("linked").drop_nulls(["rev_rev5", "z_rev", "target_share"]),
    "H2": lambda f: f.filter("linked").drop_nulls(["rev_rev5", "z_rev"]),
    "H3": lambda f: f.filter("linked").drop_nulls(["mkt3"]).filter(pl.col("prediction") != 0),
    "H4": lambda f: f.filter("linked").drop_nulls(["mkt3", "z_rev"]),
}


def _significant(stat: Stat, sign: int) -> bool:
    low, high = stat.get("low"), stat.get("high")
    if stat.get("estimate") is None or low is None or high is None:
        return False
    if math.isnan(low) or math.isnan(high):
        return False
    return low > 0 if sign > 0 else high < 0


def verdict(by_period: dict[str, Stat], eligible: dict[str, int]) -> str:
    """SPEC §8.4, mechanically."""
    if (
        eligible.get("development", 0) < MIN_CLUSTERS
        or eligible.get("validation", 0) < MIN_CLUSTERS
    ):
        return "insufficient data"
    dev, val = by_period["development"], by_period["validation"]
    retro = by_period.get("retrospective", {})
    if _significant(dev, +1) and _significant(val, +1) and not _significant(retro, -1):
        return "supported"
    return "unsupported"


def hypotheses(pairs: pl.DataFrame) -> dict[str, Stat]:
    out: dict[str, Stat] = {}
    for name, (text, test) in HYPOTHESES.items():
        by_period = {p: test(pairs.filter(pl.col("period") == p)) for p in PERIOD_NAMES}
        eligible = {
            p: ELIGIBLE[name](pairs.filter(pl.col("period") == p))["entry_date"].n_unique()
            for p in PERIOD_NAMES
        }
        pooled = test(pairs.filter(pl.col("period").is_in(["development", "validation"])))
        out[name] = {
            "text": text,
            "periods": by_period,
            "eligible_entry_dates": eligible,
            "development_and_validation": pooled,
            "verdict": verdict(by_period, eligible),
        }
    return out


# ── secondary tables ────────────────────────────────────────────────────────────────────────


def by_period(pairs: pl.DataFrame, test: Callable[[pl.DataFrame], Stat]) -> dict[str, Stat]:
    out = {p: test(pairs.filter(pl.col("period") == p)) for p in PERIOD_NAMES}
    out["all"] = test(pairs)
    return out


def revisions(pairs: pl.DataFrame) -> dict[str, Any]:
    linked = pairs.filter("linked")
    unlinked = pairs.filter(~pl.col("linked"))
    out: dict[str, Any] = {}
    for h in (1, 3, 5, 10):
        out[f"linked_rev_rev{h}"] = by_period(
            linked, lambda f, h=h: slope(f, f"rev_rev{h}", ["dz"], "dz")
        )
        out[f"unlinked_rev_rev{h}"] = by_period(
            unlinked, lambda f, h=h: slope(f, f"rev_rev{h}", ["z_rev"], "z_rev")
        )
        out[f"linked_rev_eps{h}"] = by_period(
            linked, lambda f, h=h: slope(f, f"rev_eps{h}", ["dz"], "dz")
        )
        if f"nrr{h}" in pairs.columns:
            out[f"linked_nrr{h}"] = by_period(
                linked, lambda f, h=h: slope(f, f"nrr{h}", ["dz"], "dz")
            )
    out["linked_rev_rev5_on_z_eps"] = by_period(
        linked.with_columns((pl.col("direction") * pl.col("z_eps")).alias("dze")),
        lambda f: slope(f, "rev_rev5", ["dze"], "dze"),
    )
    out["linked_rev_rev5_on_z_rev_and_z_eps"] = by_period(
        linked.with_columns((pl.col("direction") * pl.col("z_eps")).alias("dze")),
        lambda f: slope(f, "rev_rev5", ["dz", "dze"], "dz"),
    )
    clean = linked.filter(
        ~pl.col("own_report_rev5").fill_null(False) & ~pl.col("eight_k_in_rev5").fill_null(False)
    )
    out["linked_rev_rev5_uncontaminated"] = by_period(
        clean, lambda f: slope(f, "rev_rev5", ["dz"], "dz")
    )
    return out


def returns(pairs: pl.DataFrame) -> dict[str, Any]:
    linked = pairs.filter("linked")
    out: dict[str, Any] = {}
    for h in (1, 3, 5, 10):
        for kind in ("ret", "mkt", "sec"):
            out[f"linked_{kind}{h}"] = by_period(
                linked, lambda f, c=f"{kind}{h}": signed_stats(f, pl.col("prediction"), c)
            )
        out[f"excursions{h}"] = by_period(
            linked.filter(pl.col("prediction") != 0),
            lambda f, h=h: {"mfe": mean(f, f"mfe{h}"), "mae": mean(f, f"mae{h}")},
        )
    clean = linked.filter(
        ~pl.col("own_report_in_ret3").fill_null(False) & ~pl.col("eight_k_in_ret3").fill_null(False)
    )
    out["linked_mkt3_uncontaminated"] = by_period(
        clean, lambda f: signed_stats(f, pl.col("prediction"), "mkt3")
    )
    out["linked_mkt3_contaminated"] = by_period(
        linked.join(clean.select("event_id", "target"), on=["event_id", "target"], how="anti"),
        lambda f: signed_stats(f, pl.col("prediction"), "mkt3"),
    )
    out["bullish"] = by_period(linked.filter(pl.col("prediction") > 0), lambda f: mean(f, "mkt3"))
    out["bearish"] = by_period(
        linked.filter(pl.col("prediction") < 0),
        lambda f: mean(f.with_columns(-pl.col("mkt3")), "mkt3"),
    )
    return out


def benchmarks(pairs: pl.DataFrame, every_session: dict[str, Stat]) -> dict[str, Any]:
    linked, unlinked = pairs.filter("linked"), pairs.filter(~pl.col("linked"))
    corr_signal = pl.col("correlation").sign() * pl.col("source_reaction").sign()
    return {
        "linked, signed by the surprise (H3)": by_period(
            linked, lambda f: signed_stats(f, pl.col("prediction"), "mkt3")
        ),
        "1a unconditional: linked targets, long": by_period(linked, lambda f: mean(f, "mkt3")),
        "1b unconditional: every name, every session, long": every_session,
        "2 all pairs, signed by the surprise": by_period(
            pairs, lambda f: signed_stats(f, pl.col("prediction"), "mkt3")
        ),
        "3 linked, signed by the source's reaction": by_period(
            linked, lambda f: signed_stats(f, pl.col("source_reaction"), "mkt3")
        ),
        "4 linked, signed by sector momentum": by_period(
            linked, lambda f: signed_stats(f, pl.col("sector_momentum"), "mkt3")
        ),
        "5 linked, signed by correlation x reaction": by_period(
            linked, lambda f: signed_stats(f, corr_signal, "mkt3")
        ),
        "6 matched unlinked, signed by the surprise": by_period(
            unlinked, lambda f: signed_stats(f, pl.col("prediction"), "mkt3")
        ),
        "linked minus unlinked (signed mkt3)": by_period(
            signed(pairs, pl.col("prediction"), "mkt3").with_columns(
                pl.col("linked").cast(pl.Float64).alias("L")
            ),
            lambda f: slope(f, "signed", ["L"], "L"),
        ),
    }


def every_session_mean(h: int = 3) -> dict[str, Stat]:
    """Benchmark 1b: each name's market-adjusted h-session return from every session's close."""
    prices = nz.prices()
    spy = prices.filter(pl.col("ticker") == u.MARKET).select("day", pl.col("close").alias("spy"))
    names = prices.filter(pl.col("ticker").is_in(list(u.TICKERS))).join(spy, on="day")
    names = names.sort("ticker", "day").with_columns(
        (
            pl.col("close").shift(-h).over("ticker") / pl.col("close")
            - pl.col("spy").shift(-h).over("ticker") / pl.col("spy")
        ).alias("mkt"),
        pl.col("day").alias("entry_date"),
        pl.col("day").cast(pl.String).alias("event_id"),
    )
    out: dict[str, Stat] = {}
    for p in u.PERIODS:
        f = names.filter(pl.col("day").is_between(p.first, p.last))
        out[p.name] = mean(f, "mkt")
    return out


def breakdowns(pairs: pl.DataFrame) -> dict[str, Any]:
    linked = signed(pairs.filter("linked"), pl.col("prediction"), "mkt3")
    rev = (
        pairs.filter("linked")
        .drop_nulls(["rev_rev5", "dz"])
        .with_columns((pl.col("dz").sign() * pl.col("rev_rev5")).alias("signed_rev5"))
    )

    def table(frame: pl.DataFrame, keys: list[str], column: str) -> list[dict[str, Any]]:
        return (
            frame.group_by(keys)
            .agg(
                pl.len().alias("n"),
                pl.col(column).mean().alias("mean"),
                pl.col(column).median().alias("median"),
                (pl.col(column) > 0).mean().alias("share_positive"),
            )
            .sort(keys)
            .to_dicts()
        )

    by_year = linked.with_columns(pl.col("event_date").dt.year().alias("year"))
    rev_year = rev.with_columns(pl.col("event_date").dt.year().alias("year"))
    return {
        "returns_by_year": table(by_year, ["year"], "signed"),
        "returns_by_pair": table(linked, ["source", "target"], "signed"),
        "revisions_by_year": table(rev_year, ["year"], "signed_rev5"),
        "revisions_by_pair": table(rev, ["source", "target"], "signed_rev5"),
    }


def detail_check() -> dict[str, Any] | None:
    """The build's broker-detail alignment check (FT-05), if it ran."""
    path = RESULTS / "detail_check.json"
    if not path.exists():
        return None
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def analyze() -> dict[str, Any]:
    pairs = _with_terms(pl.read_parquet(LOCAL / "pairs.parquet"))
    events = pl.read_parquet(LOCAL / "events.parquet")
    summary = {
        "events": events.height,
        "pairs": pairs.height,
        "linked_pairs": int(pairs["linked"].sum()),
        "hypotheses": hypotheses(pairs),
        "revisions": revisions(pairs),
        "returns": returns(pairs),
        "benchmarks": benchmarks(pairs, every_session_mean()),
        "breakdowns": breakdowns(pairs),
        "broker_detail": detail_check(),
        "surprises": by_period(
            events, lambda f: {"z_rev": mean_plain(f, "z_rev"), "z_eps": mean_plain(f, "z_eps")}
        ),
    }
    RESULTS.mkdir(parents=True, exist_ok=True)
    with (RESULTS / "summary.json").open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(summary, handle, indent=1, default=_json)
        handle.write("\n")
    return summary


def _number(value: object) -> float:
    return float(value) if isinstance(value, int | float) else math.nan


def mean_plain(frame: pl.DataFrame, column: str) -> Stat:
    s = frame[column].drop_nulls()
    return {
        "n": s.len(),
        "mean": float(s.mean() or 0.0),  # type: ignore[arg-type]
        "median": float(s.median() or 0.0),  # type: ignore[arg-type]
        "share_positive": float((s > 0).mean() or 0.0),  # type: ignore[arg-type]
    }


def _json(value: object) -> object:
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, np.floating | np.integer):
        return value.item()
    return str(value)
