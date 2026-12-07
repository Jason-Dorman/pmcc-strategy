"""IFA-01's results (SPEC §7, §9): summary.json, REPORT.md, coverage.csv, correlations.csv.

`write()` computes everything from the cache and returns each hypothesis's verdict. Every number
in REPORT.md comes from summary.json; nothing is edited by hand.
"""

import json
import math
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any, cast

import polars as pl

from research.institutional_flow_screen import data as dt
from research.institutional_flow_screen import evaluate as ev
from research.institutional_flow_screen import features as fx
from research.institutional_flow_screen import stats as st

RESULTS = Path(__file__).resolve().parent / "results"
PRIMARY = ("A", "B", "C", "D")
SECONDARY_CELLS = ("A-window", "C-relief", "A-IEF", "A-TLT")
CONTINUOUS = ("A-continuous", "B-continuous")
PERIOD_NAMES = [name for name, _, _ in fx.PERIODS]
HOLM_LEVEL = 0.10
BH_LEVEL = 0.10
MERIT_COST_BP = "10"


def key(signal: str, target: str, h: int, k: int) -> str:
    return f"{signal}|{target}|h{h}|{k}"


def grid() -> Iterable[tuple[str, int, int]]:
    for target in fx.TARGETS:
        for h in fx.HORIZONS:
            for k in range(len(fx.PERIODS)):
                yield target, h, k


# ── computing ────────────────────────────────────────────────────────────────────────────────


def compute() -> dict[str, Any]:
    panel = dt.load_panel()
    f = fx.build(panel)
    out = ev.Outcomes.of(panel)
    cov = dt.coverage(panel)
    RESULTS.mkdir(exist_ok=True)
    cov.write_csv(RESULTS / "coverage.csv")
    corr = ev.correlations(f)
    pl.DataFrame(corr).write_csv(RESULTS / "correlations.csv", float_precision=4)
    summary: dict[str, Any] = {
        "data": {
            "coverage": cov.to_dicts(),
            "sessions": [panel.days[0].isoformat(), panel.days[-1].isoformat(), len(panel.days)],
            "calendar": dt.calendar_check(panel),
            "opens": dt.open_check(panel),
            "unknown_distributions": fx.affected_by_unknown(panel, panel.days),
        },
        "thresholds": f.taus,
        "periods": PERIOD_NAMES,
        "primary": _cells(f, out, PRIMARY),
        "secondary": _cells(f, out, SECONDARY_CELLS) | _continuous(f, out),
        "deadline_vs_calendar": {t: ev.est(ev.deadline_vs_calendar(f, out, t)) for t in fx.TARGETS},
        "offset_profile": {t: ev.offset_profile(f, out, t) for t in fx.TARGETS},
        "turn_of_month": {
            t: [ev.turn_of_month(f, out, t, k) for k in range(len(fx.PERIODS))] for t in fx.TARGETS
        },
        "confirmation": _confirmation(f, out),
        "correlations": corr,
        "coactivity": ev.coactivity(f),
    }
    _adjust(summary)
    summary["verdicts"] = verdicts(summary)
    return summary


def _cells(f: fx.Features, out: ev.Outcomes, names: Iterable[str]) -> dict[str, Any]:
    return {
        key(s, target, h, k): ev.cell(f, out, f.signals[s], target, h, k)
        for s in names
        for target, h, k in grid()
    }


def _continuous(f: fx.Features, out: ev.Outcomes) -> dict[str, Any]:
    return {
        key(s, target, h, k): {"b": ev.est(ev.continuous_b(f, out, f.continuous[s], target, h, k))}
        for s in CONTINUOUS
        for target, h, k in grid()
    }


def _confirmation(f: fx.Features, out: ev.Outcomes) -> dict[str, Any]:
    return {
        key(proxy, "SPY", h, k): ev.confirmation(f, out, proxy, "SPY", h, k)
        for proxy in ("A", "B", "C")
        for h in fx.HORIZONS
        for k in range(len(fx.PERIODS))
    }


def _adjust(summary: dict[str, Any]) -> None:
    """BH q within each family; Holm across the four primary tests (SPEC §5.3)."""
    for family in ("primary", "secondary"):
        cells = summary[family]
        keys = list(cells)
        q = st.benjamini_hochberg([cells[k]["b"]["p"] for k in keys])
        for k, value in zip(keys, q, strict=True):
            cells[k]["b"]["q"] = value
    primary_keys = [key(s, "SPY", 1, 0) for s in PRIMARY]
    adjusted = st.holm([summary["primary"][k]["b"]["p"] for k in primary_keys])
    for k, value in zip(primary_keys, adjusted, strict=True):
        summary["primary"][k]["b"]["holm"] = value


# ── the verdict rule (SPEC §9) ───────────────────────────────────────────────────────────────


def verdicts(summary: dict[str, Any]) -> dict[str, str]:
    return {s: _verdict(summary["primary"], s) for s in PRIMARY}


def _positive_evaluations(cells: dict[str, Any], s: str, target: str, h: int) -> int:
    return sum(cells[key(s, target, h, k)]["b"]["value"] > 0 for k in (1, 2, 3))


def _verdict(cells: dict[str, Any], s: str) -> str:
    dev = cells[key(s, "SPY", 1, 0)]
    b = dev["b"]
    net = dev.get("net_mean", {}).get(MERIT_COST_BP, math.nan)
    if (
        b["value"] > 0
        and b.get("holm", math.nan) < HOLM_LEVEL
        and _positive_evaluations(cells, s, "SPY", 1) >= 2
        and net > 0
    ):
        return "merits a more rigorous investigation"
    leads = [
        f"{target} h={h}"
        for target in fx.TARGETS
        for h in fx.HORIZONS
        if cells[key(s, target, h, 0)]["b"]["value"] > 0
        and cells[key(s, target, h, 0)]["b"]["q"] < BH_LEVEL
        and _positive_evaluations(cells, s, target, h) >= 2
    ]
    if leads:
        return "weak lead (" + ", ".join(leads) + "); does not merit"
    return "does not merit further work"


# ── writing ──────────────────────────────────────────────────────────────────────────────────


def _clean(value: Any) -> Any:
    if isinstance(value, float):
        return None if math.isnan(value) or math.isinf(value) else round(value, 10)
    if isinstance(value, dict):
        items = cast(dict[Any, Any], value).items()
        return {str(k): _clean(v) for k, v in items}
    if isinstance(value, list | tuple):
        return [_clean(v) for v in cast(Sequence[Any], value)]
    return value


def write() -> dict[str, str]:
    from research.institutional_flow_screen import markdown

    summary = compute()
    with (RESULTS / "summary.json").open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(_clean(summary), handle, indent=1)
        handle.write("\n")
    text = markdown.render(summary)
    (RESULTS / "REPORT.md").write_text(text, encoding="utf-8", newline="\n")
    return summary["verdicts"]
