"""`results/REPORT.md`: the financial report (SPEC §10, §12, §13), rendered from the run's output.

Every figure is read from the results; nothing here is typed by hand.
"""

from collections.abc import Sequence
from typing import Any

NO_STRATEGY = "NO VALIDATED STRATEGY"


def _money(v: Any) -> str:
    return "n/a" if v is None else f"${v:,.0f}"


def _pct(v: Any) -> str:
    return "n/a" if v is None else f"{v:.1%}"


def _num(v: Any, digits: int = 2) -> str:
    return "n/a" if v is None else f"{v:.{digits}f}"


def _table(headers: Sequence[str], rows: Sequence[Sequence[str]]) -> str:
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    lines += ["| " + " | ".join(r) + " |" for r in rows]
    return "\n".join(lines)


def _perf_rows(summaries: Sequence[dict[str, Any]]) -> list[list[str]]:
    return [
        [s["config"], _money(s["net_profit"]), _pct(s["cagr"]), _pct(s["max_drawdown"]),
         _num(s.get("sharpe")), _num(s.get("sortino")), _num(s.get("profit_factor")),
         str(s.get("trades", "-")), _money(s.get("expectancy")), _pct(s.get("win_rate")),
         _pct(s.get("return_on_risk"))]
        for s in summaries
    ]  # fmt: skip


PERF = ["Strategy", "Net profit", "CAGR", "Max DD", "Sharpe", "Sortino", "Profit factor",
        "Trades", "Expectancy", "Win rate", "Return on risk"]  # fmt: skip


def _acceptance(acc: dict[str, Any]) -> str:
    parts: list[str] = []
    for key, title in (("economic_edge", "Economic edge"),
                       ("financial_performance", "Financial performance")):  # fmt: skip
        block = acc[key]
        verdict = "PASS" if block["passed"] else "FAIL"
        rows = [[c["criterion"], fmt_value(c["value"]), c["target"],
                 "pass" if c["passed"] else "fail"] for c in block["criteria"]]  # fmt: skip
        parts.append(f"**{title}: {verdict}**\n\n" + _table(
            ["Criterion", "Value", "Target", ""], rows))  # fmt: skip
    return "\n\n".join(parts)


def fmt_value(v: Any) -> str:
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, float):
        return f"{v:,.3f}"
    return str(v)


def _evr(rows: Sequence[dict[str, Any]]) -> str:
    return _table(
        ["Score", "Trades", "Expected / trade", "Realized / trade", "Realized return on risk"],
        [[f"{r['score_from']:.0%}+" if r["score_to"] is None
          else f"{r['score_from']:.0%} to {r['score_to']:.0%}",
          str(r["trades"]), _money(r["expected_per_trade"]), _money(r["realized_per_trade"]),
          _pct(r["realized_return_on_risk"])] for r in rows],
    )  # fmt: skip


def _groups(rows: Sequence[dict[str, Any]], key: str) -> str:
    return _table(
        [key.title(), "Trades", "Net", "Expectancy", "Win rate"],
        [[str(r[key]), str(r["trades"]), _money(r["net"]), _money(r["expectancy"]),
          _pct(r["win_rate"])] for r in rows],
    )  # fmt: skip


def verdict(out: dict[str, Any]) -> str:
    selected = out["selection"]["selected"]
    if selected == NO_STRATEGY:
        return NO_STRATEGY
    acc = out["acceptance"]
    edge = "passes" if acc["economic_edge"]["passed"] else "fails"
    fin = "passes" if acc["financial_performance"]["passed"] else "fails"
    return f"{selected} selected; on the final test it {edge} the economic-edge test and {fin} the financial-performance test"  # noqa: E501


def render(out: dict[str, Any]) -> str:
    sel = out["selection"]["selected"]
    sections = [
        "# CORP backtest report",
        f"**Verdict:** {verdict(out)}.",
        "Generated from `report.py`; every figure is read from the run. Hypothetical results "
        "from historical data, not a forecast; neither outcome authorizes live trading (CR-09).",
        f"## Data coverage\n\nPrimary instrument: **{out['primary']}** (CR-13's rule). "
        "Share of weeks with all four candidates executable at the decision:\n\n"
        + _table(["Instrument", *out["coverage_shares"]["XSP"].keys()],
                 [[n, *(_pct(v) for v in s.values())]
                  for n, s in out["coverage_shares"].items()]),
        "## Development (2018 to 2022)\n\n" + _table(PERF, _perf_rows(out["development"])),
        "## Validation (2023 to 2024)\n\n" + _table(PERF, _perf_rows(out["validation"])),
        f"## Selection\n\n**{sel}** (CR-08: highest validation Sharpe among S1 to S3 with positive "
        "net profit), frozen before the final test.",
        "## Final test (2025 to 2026)\n\n" + _table(PERF, _perf_rows(out["final"])),
        "## Buy-and-hold and T-bills, same starting cash\n\n" + _table(
            ["Period · series", "Net", "CAGR", "Max DD", "Sharpe"],
            [[h["label"], _money(h["net_profit"]), _pct(h["cagr"]), _pct(h["max_drawdown"]),
              _num(h.get("sharpe"))] for h in out["holds"]]),
    ]  # fmt: skip
    if sel != NO_STRATEGY:
        sections += _selected_sections(out)
    sections.append("## Whole span (2018 to the last session)\n\n"
                    + _table(PERF, _perf_rows(out["span"]))
                    + "\n\n![Equity](equity_curve.png)"
                    + "\n\n![Drawdown](drawdown_curve.png)")  # fmt: skip
    return "\n\n".join(sections) + "\n"


def _selected_sections(out: dict[str, Any]) -> list[str]:
    final = out["final"][0]
    stress = out["stress"]
    boot = out.get("bootstrap")
    boot_line = "n/a"
    if boot is not None:
        boot_line = (f"{_money(boot['expectancy'])} a trade, 95% interval "
                     f"{_money(boot['low'])} to {_money(boot['high'])} "
                     f"({boot['months']} months, {boot['draws']:,} draws)")  # fmt: skip
    act = final["activity"]
    return [
        "## Acceptance (CR-09)\n\n" + _acceptance(out["acceptance"]),
        "## Robustness (§11)\n\n" + _table(PERF, _perf_rows(
            [{**v, "config": k} for k, v in stress.items()]))
        + f"\n\nMonthly block bootstrap of net expectancy: {boot_line}."
        + f"\n\nWithout the five best trades: {_money(final['without_top']['net'])}."
        + "\n\n14 to 21 and 45 to 60 DTE: not run; their chains aren't pulled yet.",
        "## Expected against realized, by opportunity score (CR-10)\n\n"
        + _evr(final["expected_vs_realized"]),
        "## By spread type, direction and side\n\n" + _groups(final["by_kind"], "kind")
        + "\n\n" + _groups(final["by_direction"], "direction")
        + "\n\n" + _groups(final["by_credit"], "credit"),
        "## Activity (CR-10)\n\n" + _table(
            ["Evaluations", "Opportunities", "Orders", "Filled", "Skipped: capital",
             "Skipped: edge", "Unfilled"],
            [[str(act["evaluations"]), str(act["opportunities"]), str(act["orders"]),
              str(act["filled"]), str(act["skipped_capital"]), str(act["skipped_edge"]),
              str(sum(act["unfilled"].values()))]]),
        "## Capital sensitivity (CR-04)\n\n" + _table(
            ["Run", "Net", "CAGR", "Max DD", "Sharpe", "Trades", "Skipped: capital"],
            [[c["label"].split(" · ", 1)[1], _money(c["net_profit"]), _pct(c["cagr"]),
              _pct(c["max_drawdown"]), _num(c.get("sharpe")), str(c.get("trades", 0)),
              str(c["activity"]["skipped_capital"])] for c in out["capital"]]),
    ]  # fmt: skip
