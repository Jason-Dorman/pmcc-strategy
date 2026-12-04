"""SPEC §11 and §12: the stress runs on the frozen strategy, and the acceptance test (CR-09).

Every check here is fixed before the final test is run and none feeds back into the selection:
they measure robustness, they never pick a new winner (§11).

- **Doubled costs:** each leg pays two half-spreads from its mid, and twice the fee.
- **Adverse slippage:** the realized credit 5% lower, or debit 5% higher, than the quote's.
- **Shorter and longer horizons (14 to 21 and 45 to 60 DTE):** need their own chains pulled;
  reported as not run until they are.
- **The five most profitable trades removed; the monthly block bootstrap; bullish against
  bearish and credit against debit:** from the final run's trades.
- **The alternative instrument:** the other of XSP and SPXW, at its own account size.
- **Capital sensitivity (CR-04):** every account size under every risk configuration.

**Acceptance (CR-09)**, both categories on the final test, at the base account and the
conservative configuration. "Demonstrable benefit over the benchmarks" is fixed as: a higher
Sharpe *and* a higher net profit than each of B1 to B3, at the same account and risk (CR-15).
"""

from dataclasses import replace
from typing import Any

from research.conditional_option_risk_pricing.backtest import RunSpec
from research.conditional_option_risk_pricing.settings import Instrument, Settings


def stress_specs(base: RunSpec, settings: Settings, alternative: Instrument) -> dict[str, RunSpec]:
    s = settings.stress
    scale = alternative.base_account / base.instrument.base_account
    return {
        "doubled costs": replace(base, label=f"{base.label} · doubled costs",
                                 cost=s.cost_multiple),
        "adverse slippage": replace(base, label=f"{base.label} · slippage",
                                    slippage=s.adverse_premium_slippage),
        "alternative instrument": replace(
            base, label=f"{base.label} · {alternative.name}", instrument=alternative,
            account=round(base.account * scale),
        ),
    }  # fmt: skip


def capital_specs(base: RunSpec, settings: Settings) -> list[RunSpec]:
    return [
        replace(base, label=f"{base.label} · ${account:,} · {risk.name}", account=account,
                risk=risk)
        for account in base.instrument.accounts
        for risk in settings.risks.values()
    ]  # fmt: skip


def _check(name: str, value: Any, passed: bool, target: str) -> dict[str, Any]:
    return {"criterion": name, "value": value, "target": target, "passed": bool(passed)}


def _over(value: float | None, floor: float) -> bool:
    return value is not None and value > floor


def acceptance(
    final: dict[str, Any],
    doubled: dict[str, Any],
    bootstrap: dict[str, Any] | None,
    benchmarks: list[dict[str, Any]],
) -> dict[str, Any]:
    """CR-09's two categories, each criterion with its value and verdict."""
    without = final.get("without_top", {})
    beats = all(
        _over(final.get("sharpe"), b.get("sharpe") or float("-inf"))
        and final["net_profit"] > b["net_profit"]
        for b in benchmarks
    )
    edge = [
        _check("Net expectancy", final.get("expectancy"), _over(final.get("expectancy"), 0),
               "> 0"),
        _check("Net profit with doubled costs", doubled["net_profit"],
               doubled["net_profit"] > 0, "> 0"),
        _check("Profit factor", final.get("profit_factor"),
               (final.get("profit_factor") or 0) >= 1.25, ">= 1.25"),
        _check("Net profit without the top five trades", without.get("net"),
               _over(without.get("net"), 0), "> 0"),
        _check("Closed trades", final.get("trades", 0), final.get("trades", 0) >= 50, ">= 50"),
        _check("Bootstrap 95% lower bound, expectancy", bootstrap["low"] if bootstrap else None,
               bootstrap is not None and bootstrap["low"] > 0, "> 0"),
        _check("Beats B1 to B3 on Sharpe and net profit", beats, beats, "all three (CR-15)"),
    ]  # fmt: skip
    financial = [
        _check("CAGR", final["cagr"], final["cagr"] >= 0.15, ">= 15%"),
        _check("Sharpe", final.get("sharpe"), (final.get("sharpe") or 0) >= 1.0, ">= 1.0"),
        _check("Maximum drawdown", final["max_drawdown"], final["max_drawdown"] <= 0.15,
               "<= 15%"),
    ]  # fmt: skip
    return {
        "economic_edge": {"passed": all(c["passed"] for c in edge), "criteria": edge},
        "financial_performance": {
            "passed": all(c["passed"] for c in financial),
            "criteria": financial,
        },
    }
