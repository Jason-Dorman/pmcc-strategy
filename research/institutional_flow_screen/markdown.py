"""REPORT.md from summary.json's numbers (SPEC §7). Returns are in basis points (bp)."""

import math
from collections.abc import Callable, Iterable, Sequence
from typing import Any

from research.institutional_flow_screen import features as fx

Cell = dict[str, Any]
NONE = "n/a"
SHORT = ("dev 2007-17", "2018-22", "2023-24", "2025-26")
COSTS = ("5", "10", "25", "50")
TITLES = {
    "A": "IFA-A: 60/40 rebalancing",
    "B": "IFA-B: volatility targeting",
    "C": "IFA-C: month-end settlement deadline (short the deadline session)",
    "D": "IFA-D: flow alignment (two or more agreeing proxies)",
}


def missing(x: Any) -> bool:
    return x is None or (isinstance(x, float) and math.isnan(x))


def bp(x: Any, digits: int = 1) -> str:
    return NONE if missing(x) else f"{x * 1e4:.{digits}f}"


def num(x: Any, digits: int = 2) -> str:
    return NONE if missing(x) else f"{x:.{digits}f}"


def pct(x: Any) -> str:
    return NONE if missing(x) else f"{x * 100:.1f}%"


def pval(x: Any) -> str:
    if missing(x):
        return NONE
    return "<0.001" if x < 0.001 else f"{x:.3f}"


def table(header: Sequence[str], rows: Iterable[Sequence[str]]) -> list[str]:
    out = ["| " + " | ".join(header) + " |", "|" + "|".join(" --- " for _ in header) + "|"]
    out += ["| " + " | ".join(r) + " |" for r in rows]
    return [*out, ""]


def key(signal: str, target: str, h: int, k: int) -> str:
    return f"{signal}|{target}|h{h}|{k}"


def interval(e: Cell) -> str:
    return f"{bp(e['value'])} [{bp(e['low'])}, {bp(e['high'])}]"


# ── verdicts and data ────────────────────────────────────────────────────────────────────────


def verdicts(s: Cell) -> list[str]:
    rows: list[list[str]] = []
    for sig, verdict in s["verdicts"].items():
        b = s["primary"][key(sig, "SPY", 1, 0)]["b"]
        evals = [bp(s["primary"][key(sig, "SPY", 1, k)]["b"]["value"]) for k in (1, 2, 3)]
        dev = f"{bp(b['value'])} (p {pval(b['p'])}, Holm {pval(b.get('holm'))})"
        rows.append([TITLES[sig], dev, " / ".join(evals), verdict])
    head = ["Hypothesis", "dev b, SPY h=1 (bp)", "b: 2018-22 / 2023-24 / 2025-26", "Verdict"]
    return ["## Verdicts (SPEC §9)", "", *table(head, rows)]


COVERAGE_COLUMNS = (
    ("Instrument", "instrument"),
    ("RIC", "ric"),
    ("Inception (issuer)", "inception_documented"),
    ("First bar", "first_bar"),
    ("Last bar", "last_bar"),
    ("Bars", "bars"),
    ("SPY sessions with no bar", "spy_sessions_without_bar"),
    ("Bars off SPY's tape", "bars_on_non_spy_days"),
    ("Missing opens", "missing_open"),
    ("Open outside high-low", "open_outside_range"),
    ("Distributions applied", "distributions_applied"),
    ("Already in LSEG's bars", "distributions_in_lseg_bars"),
    ("No amount (ex-dates)", "distributions_without_amount"),
)


def coverage(s: Cell) -> list[str]:
    d = s["data"]
    rows = [[str(c[k]) if c[k] not in (None, "") else NONE for _, k in COVERAGE_COLUMNS]
            for c in d["coverage"]]  # fmt: skip
    cal, opens, unk = d["calendar"], d["opens"], d["unknown_distributions"]
    lines = ["## Data coverage (SPEC §2)", "", *table([h for h, _ in COVERAGE_COLUMNS], rows)]
    lines += [
        f"- Sessions: {d['sessions'][2]} on SPY's tape, {d['sessions'][0]} to {d['sessions'][1]}.",
        f"- NYSE tables ({cal['table_span'][0]} to {cal['table_span'][1]}): "
        f"{len(cal['tape_not_in_table'])} tape days the tables close, "
        f"{len(cal['table_not_in_tape'])} table sessions missing from the tape.",
        f"- CORP's S&P 500 tape ({cal['corp_span'][0]} to {cal['corp_span'][1]}): "
        f"{len(cal['tape_not_in_corp'])} and {len(cal['corp_not_in_tape'])} days differ.",
        f"- Distributions with no amount: {unk}.",
        f"- Opens (§2.3): {opens['flagged']} of {opens['sessions']} sessions differ from the "
        f"S&P 500 by more than 0.5% (median gap {pct(opens['median_gap'])}).",
        "",
    ]
    rows = [[y, str(v["flagged"]), pct(v["median_spy_overnight"]), pct(v["median_spx_overnight"])]
            for y, v in opens["by_year"].items()]  # fmt: skip
    head = ["Year", "Flagged", "SPY median |overnight|", "S&P 500 median |overnight|"]
    return lines + table(head, rows)


def thresholds(s: Cell) -> list[str]:
    rows = [[k, f"{v:.5f}"] for k, v in s["thresholds"].items()]
    title = "## Thresholds (80th percentile of |feature|, development, features only)"
    return [title, "", *table(["Feature", "τ"], rows)]


# ── grids and details ────────────────────────────────────────────────────────────────────────


def b_grid(s: Cell, family: str, signals: Sequence[str], title: str) -> list[str]:
    rows: list[list[str]] = []
    for sig in signals:
        for target in fx.TARGETS:
            for h in fx.HORIZONS:
                cells = [s[family][key(sig, target, h, k)]["b"] for k in range(4)]
                text = [f"{bp(c['value'])} (p {pval(c['p'])}, q {pval(c.get('q'))})" for c in cells]
                rows.append([sig, target, str(h), *text])
    note = "b in bp per unit of signal; Newey-West p; BH q within the family."
    return [f"## {title}", "", note, "", *table(["Signal", "Target", "h", *SHORT], rows)]


def _side(c: Cell) -> str:
    return "0" if not c.get("n") else f"{c['n']}, {bp(c['mean'])}, {pct(c['hit'])}"


def _pair(c: Cell, a: str, b: str) -> str:
    return f"{bp(c['distribution'][a])} / {bp(c['distribution'][b])}"


def _excess(c: Cell) -> str:
    return f"{bp(c['excess']['value'])} (p {pval(c['excess']['p'])})"


def _accuracy(c: Cell) -> str:
    return f"{pct(c['accuracy']['hit'])} ({pct(c['accuracy']['baseline'])})"


METRICS: tuple[tuple[str, Callable[[Cell], str]], ...] = (
    ("Observations", lambda c: str(c["n"])),
    ("Per year", lambda c: num(c["per_year"], 1)),
    ("Accuracy (baseline)", _accuracy),
    ("Accuracy vs baseline p", lambda c: pval(c["accuracy"]["p_vs_baseline"])),
    ("Mean signed (bp) [95%]", lambda c: interval(c["mean"])),
    ("Mean signed p", lambda c: pval(c["mean"]["p"])),
    ("Median signed", lambda c: bp(c["median"])),
    ("Excess over unconditional", _excess),
    ("Always long, all sessions", lambda c: bp(c["always_long_mean"])),
    ("Momentum, same sessions", lambda c: bp(c["momentum_same_days"])),
    ("Reversal, same sessions", lambda c: bp(c["reversal_same_days"])),
    ("Momentum, all sessions", lambda c: bp(c["momentum_all_days"])),
    ("Reversal, all sessions", lambda c: bp(c["reversal_all_days"])),
    ("b (beyond controls)", lambda c: f"{bp(c['b']['value'])} (p {pval(c['b']['p'])})"),
    ("Long: n, mean, accuracy", lambda c: _side(c["long"])),
    ("Short: n, mean, accuracy", lambda c: _side(c["short"])),
    ("Std dev", lambda c: bp(c["distribution"]["std"])),
    ("p01 / p05", lambda c: _pair(c, "p01", "p05")),
    ("p25 / p75", lambda c: _pair(c, "p25", "p75")),
    ("p95 / p99", lambda c: _pair(c, "p95", "p99")),
    ("Worst / best", lambda c: _pair(c, "worst", "best")),
    ("5% expected shortfall", lambda c: bp(c["distribution"]["es05"])),
    ("Net of 5 / 10 / 25 / 50 bp", lambda c: " / ".join(bp(c["net_mean"][x]) for x in COSTS)),
    ("Years with positive mean", lambda c: pct(c["years_positive"])),
)


def detail(s: Cell, family: str, sig: str, target: str, h: int) -> list[str]:
    cells: list[Cell] = [s[family][key(sig, target, h, k)] for k in range(4)]
    rows = [[name, *(fn(c) if c.get("n") else NONE for c in cells)] for name, fn in METRICS]
    return [f"### {sig}: {target}, h = {h}", "", *table(["Measure", *SHORT], rows)]


def _compact_cell(c: Cell) -> str:
    if not c.get("n"):
        return NONE
    mean, hit, net = bp(c["mean"]["value"]), pct(c["accuracy"]["hit"]), bp(c["net_mean"]["10"])
    return f"{c['n']}: {mean} ({hit}); net10 {net}"


def compact(s: Cell, family: str, sig: str) -> list[str]:
    rows = [
        [target, str(h), *(_compact_cell(s[family][key(sig, target, h, k)]) for k in range(4))]
        for target in fx.TARGETS
        for h in fx.HORIZONS
    ]
    note = "n: mean signed bp (accuracy); net of a 10 bp round trip."
    head = ["Target", "h", *SHORT]
    return [f"### {sig}: every target and horizon", "", note, "", *table(head, rows)]


def years(s: Cell, signals: Sequence[str]) -> list[str]:
    merged: dict[str, dict[str, str]] = {}
    for sig in signals:
        for k in range(4):
            c = s["primary"][key(sig, "SPY", 1, k)]
            for y, v in c.get("by_year", {}).items():
                merged.setdefault(y, {})[sig] = f"{v['n']}: {bp(v['mean'])} ({pct(v['hit'])})"
    rows = [[y, *(merged[y].get(sig, "0") for sig in signals)] for y in sorted(merged)]
    note = "n: mean signed bp (accuracy), by year of entry; 0: no active session that year."
    return ["## By year: SPY, h = 1", "", note, "", *table(["Year", *signals], rows)]


# ── IFA-C's calendar, IFA-D's increment, correlations ────────────────────────────────────────


def _profile(target: str, by: Cell) -> list[str]:
    offsets = [str(k) for k in range(-5, 4)]
    head = ["Regime", *(f"ME{int(o):+d}" if o != "0" else "ME" for o in offsets)]
    rows = [
        [regime, *(f"{bp(by[regime][o]['mean'])} ({by[regime][o]['n']})" if o in by[regime]
                   else NONE for o in offsets)]
        for regime in by
    ]  # fmt: skip
    note = (f"Mean open-to-close return by offset from month-end, {target} (bp, n); the deadline "
            "is ME-3 under T+3, ME-2 under T+2, ME-1 under T+1:")  # fmt: skip
    return [note, "", *table(head, rows)]


def calendar(s: Cell) -> list[str]:
    rows = [[t, interval(e), pval(e["p"]), str(e["n"])]
            for t, e in s["deadline_vs_calendar"].items()]  # fmt: skip
    lines = ["## IFA-C: deadline against calendar (SPEC §5.4)", "",
             "Deadline dummy beyond the offset dummies, sessions ME-4 … ME, open to close, "
             "2007-2026:", "",
             *table(["Target", "Deadline effect (bp) [95%]", "p", "n"], rows)]  # fmt: skip
    for target, by in s["offset_profile"].items():
        lines += _profile(target, by)
    rows = [[t, *(f"{bp(v['turn_mean'])} vs {bp(v['other_mean'])}" for v in by)]
            for t, by in s["turn_of_month"].items()]  # fmt: skip
    note = "Turn of month (ME … ME+3) against other sessions, open to close (bp):"
    return [*lines, note, "", *table(["Target", *SHORT], rows)]


def _conf(c: Cell) -> str:
    return "0" if not c["n"] else f"{c['n']}: {bp(c['mean'])} ({pct(c['hit'])})"


def confirmation(s: Cell) -> list[str]:
    rows: list[list[str]] = []
    for proxy in ("A", "B", "C"):
        for h in fx.HORIZONS:
            cells = [s["confirmation"][key(proxy, "SPY", h, k)] for k in range(4)]
            rows.append([proxy, str(h), *(f"{_conf(c['confirmed'])} / {_conf(c['alone'])}"
                                          for c in cells)])  # fmt: skip
    note = "Each cell: confirmed (D active) / alone, as n: mean signed bp (accuracy)."
    title = "## IFA-D: confirmed against unconfirmed proxy signals, SPY"
    return [title, "", note, "", *table(["Proxy", "h", *SHORT], rows)]


def correlations(s: Cell) -> list[str]:
    rows = [[c["a"], c["b"], num(c["pearson"]), num(c["spearman"])] for c in s["correlations"]]
    co = [[c["pair"], pct(c["both_active"]), pct(c["both_active_if_independent"]),
           pct(c["agree_given_both"]), pct(c["agree_given_both_if_independent"])]
          for c in s["coactivity"]]  # fmt: skip
    head = ["Pair", "Both active", "If independent", "Agree when both", "If independent"]
    return ["## Feature correlations, development (SPEC §5.5)", "",
            *table(["Feature", "Feature", "Pearson", "Spearman"], rows),
            *table(head, co)]  # fmt: skip


def render(s: Cell) -> str:
    lines = ["# IFA-01: results", "",
             "Generated by `just ifa run` from `data_cache/ifa/`; every number is in "
             "`summary.json`. Protocol: `../SPEC.md`.", ""]  # fmt: skip
    lines += verdicts(s) + coverage(s) + thresholds(s)
    lines += b_grid(s, "primary", ("A", "B", "C", "D"), "Primary family: b beyond controls")
    for sig in ("A", "B", "C", "D"):
        lines += [f"## {TITLES[sig]}", ""]
        for h in fx.HORIZONS:
            lines += detail(s, "primary", sig, "SPY", h)
        lines += compact(s, "primary", sig)
    lines += years(s, ("A", "B", "C", "D"))
    secondary = ("A-window", "A-continuous", "B-continuous", "C-relief", "A-IEF", "A-TLT")
    lines += b_grid(s, "secondary", secondary, "Secondary family: b beyond controls")
    for sig in ("A-window", "C-relief", "A-IEF", "A-TLT"):
        lines += detail(s, "secondary", sig, "SPY", 1)
    lines += calendar(s) + confirmation(s) + correlations(s)
    return "\n".join(lines).rstrip() + "\n"
