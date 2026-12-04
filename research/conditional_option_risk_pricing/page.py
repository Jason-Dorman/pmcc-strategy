"""`results/corp.json`, the site's page (one simple results page; CR-11: aggregate data only).

Built from the run's output and checked against `pmcc.export.corp_models.Corp` before it's written,
so the export never meets a file the page can't read.
"""

import math
from datetime import date
from typing import Any

import polars as pl

from pmcc.export.corp_models import Corp
from research.conditional_option_risk_pricing import report_markdown
from research.conditional_option_risk_pricing.backtest import RunResult
from research.conditional_option_risk_pricing.settings import Settings

NOTES = (
    "Hypothetical results from historical daily closing quotes (LSEG), not a forecast and not "
    "advice. Neither result authorizes live trading (CR-09).",
    "Each order fills at the next session's closing quote only if its price is at least as good "
    "as the decision's (CR-05); many don't, and they're counted as unfilled.",
    "Cash earns nothing in the runs; Sharpe and Sortino are on the options' returns alone, so "
    "T-bills are the hurdle (CR-14).",
    "The 14 to 21 and 45 to 60 DTE stress tests and SPY, QQQ and IWM aren't run yet.",
)


def _f(value: Any) -> float | None:
    if value is None:
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _metrics(s: dict[str, Any], period: str) -> dict[str, Any]:
    act: dict[str, Any] = s.get("activity") or {}
    account: Any = s["account"] if "account" in s else s["initial"]
    return {
        "label": s["label"], "period": period, "config": s["config"],
        "instrument": s.get("instrument"), "account": float(account),
        "net_profit": float(s["net_profit"]), "total_return": float(s["total_return"]),
        "cagr": float(s["cagr"]), "max_drawdown": float(s["max_drawdown"]),
        "sharpe": _f(s.get("sharpe")), "sortino": _f(s.get("sortino")),
        "profit_factor": _f(s.get("profit_factor")),
        "trades": s.get("trades"), "expectancy": _f(s.get("expectancy")),
        "win_rate": _f(s.get("win_rate")), "return_on_risk": _f(s.get("return_on_risk")),
        "skipped_capital": act.get("skipped_capital"),
        "stale_mark_share": _f(s.get("stale_mark_share")),
    }  # fmt: skip


def _acceptance(acc: dict[str, Any] | None) -> dict[str, Any] | None:
    if acc is None:
        return None
    return {
        key: {"passed": acc[key]["passed"],
              "criteria": [{"criterion": c["criterion"],
                            "value": report_markdown.fmt_value(c["value"]),
                            "target": c["target"], "passed": c["passed"]}
                           for c in acc[key]["criteria"]]}
        for key in ("economic_edge", "financial_performance")
    }  # fmt: skip


def _groups(final: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for dimension, key in (("kind", "by_kind"), ("direction", "by_direction"),
                           ("credit", "by_credit")):  # fmt: skip
        for r in final[key]:
            group = str(r[dimension])
            if dimension == "credit":
                group = "credit" if group == "True" else "debit"
            rows.append({"dimension": dimension, "group": group, "trades": r["trades"],
                         "net": r["net"], "expectancy": r["expectancy"],
                         "win_rate": r["win_rate"]})  # fmt: skip
    return rows


def _series(config: str, result: RunResult) -> dict[str, Any]:
    weekly = (
        result.equity.with_columns(
            drawdown=pl.col("equity") / pl.col("equity").cum_max() - 1,
            week=pl.col("day").dt.strftime("%G-%V"),
        )
        .group_by("week", maintain_order=True)
        .last()
    )
    days: list[date] = weekly["day"].to_list()
    return {"config": config, "days": [d.isoformat() for d in days],
            "equity": [round(v, 2) for v in weekly["equity"].to_list()],
            "drawdown": [round(v, 6) for v in weekly["drawdown"].to_list()]}  # fmt: skip


def _activity(final: dict[str, Any] | None) -> dict[str, Any] | None:
    if final is None:
        return None
    a = final["activity"]
    return {k: a[k] for k in ("evaluations", "opportunities", "orders", "filled",
                              "completed_trades", "skipped_capital", "skipped_edge")} | {
        "unfilled": sum(a["unfilled"].values())}  # fmt: skip


def build(out: dict[str, Any], span: dict[str, RunResult], annual: list[dict[str, Any]],
          settings: Settings) -> dict[str, Any]:  # fmt: skip
    selected = out["selection"]["selected"]
    has_model = selected != report_markdown.NO_STRATEGY
    final = out["final"][0] if has_model else None
    comparison = (
        [_metrics(s, name) for name in ("development", "validation", "final") for s in out[name]]
        + [_metrics(s, "full span") for s in out["span"]]
        + [_metrics(h, h["period"]) for h in out["holds"]]
    )
    stress: dict[str, dict[str, Any]] = out.get("stress") or {}
    capital: list[dict[str, Any]] = out["capital"]
    robustness = [_metrics(s, f"stress · {k}") for k, s in stress.items()] + [
        _metrics(c, "capital") for c in capital
    ]
    evr: list[dict[str, Any]] = final["expected_vs_realized"] if final else []
    inst = settings.instruments[out["primary"]]
    page: dict[str, Any] = {
        "generated": date.today().isoformat(),
        "verdict": report_markdown.verdict(out),
        "primary": out["primary"],
        "selected": selected,
        "account": float(inst.base_account),
        "risk": settings.selection_risk,
        "periods": [{"name": p.name, "start": p.start.isoformat(), "end": p.end.isoformat()}
                    for p in settings.periods],
        "coverage": [{"instrument": n, "period": p, "share": v}
                     for n, shares in out["coverage_shares"].items() for p, v in shares.items()],
        "comparison": comparison,
        "acceptance": _acceptance(out.get("acceptance")),
        "robustness": robustness,
        "bootstrap": out.get("bootstrap"),
        "expected_vs_realized": [
            {k: r[k] for k in ("score_from", "score_to", "trades", "expected_per_trade",
                               "realized_per_trade", "realized_return_on_risk")}
            for r in evr
        ],
        "groups": _groups(final) if final else [],
        "activity": _activity(final),
        "annual": [{"config": r["config"], "year": r["year"], "annual_return": r["return"],
                    "pnl": r["pnl"], "max_drawdown": r["max_drawdown"]} for r in annual],
        "equity": [_series(c, r) for c, r in span.items()],
        "notes": list(NOTES),
    }  # fmt: skip
    return Corp.model_validate(page, strict=False).model_dump(mode="json")
