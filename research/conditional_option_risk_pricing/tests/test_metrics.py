"""SPEC §10 to §12's measures against numbers worked by hand."""

from datetime import date, timedelta
from typing import Any

import polars as pl
import pytest

from research.conditional_option_risk_pricing import metrics as mx
from research.conditional_option_risk_pricing import report as rp
from research.conditional_option_risk_pricing import robustness_tests as rt


def _equity(values: list[float], start: date = date(2020, 1, 1)) -> pl.DataFrame:
    days = [start + timedelta(days=i) for i in range(len(values))]
    return pl.DataFrame({"day": days, "equity": values, "open_risk": [100.0] * len(values),
                         "cash": values, "open_positions": [1] * len(values),
                         "stale_marks": [0] * len(values)})  # fmt: skip


def test_s10_drawdown_is_from_the_running_peak_including_the_start() -> None:
    m = mx.equity_metrics(_equity([110.0, 99.0, 120.0]), 100.0)
    assert m["max_drawdown"] == pytest.approx(0.1)  # 110 to 99
    assert m["net_profit"] == pytest.approx(20.0)
    assert m["total_return"] == pytest.approx(0.2)


def test_s10_cagr_compounds_over_calendar_years() -> None:
    days = 366  # 2020 is a leap year: Jan 1 2020 to Jan 1 2021
    values = [100.0] * days + [121.0]
    m = mx.equity_metrics(_equity(values), 100.0)
    assert m["cagr"] == pytest.approx(1.21 ** (365.25 / 366) - 1)


def _trade(pnl: float, month: int = 1, score: float | None = None) -> dict[str, Any]:
    return {"pnl": pnl, "max_loss": 100.0, "fees": 2.0, "spread_cost": 1.0,
            "entry": date(2020, month, 3), "score": score,
            "expected_value": None if score is None else score * 100}  # fmt: skip


def test_s10_trade_measures() -> None:
    trades = [_trade(p) for p in (30.0, -10.0, 20.0, -40.0)]
    m = mx.trade_metrics(trades, years=1.0)
    assert m["expectancy"] == pytest.approx(0.0)
    assert m["win_rate"] == pytest.approx(0.5)
    assert m["profit_factor"] == pytest.approx(50 / 50)
    assert m["average_win"] == pytest.approx(25.0)
    assert m["average_loss"] == pytest.approx(-25.0)
    assert m["return_on_risk"] == pytest.approx(0.0)
    assert m["worst_trade"] == pytest.approx(-40.0)


def test_s11_removing_the_top_five_trades() -> None:
    trades = [_trade(float(p)) for p in (50, 40, 30, 20, 10, 5, -3)]
    without = mx.trade_metrics(trades, 1.0)["without_top"]
    assert without["removed"] == 5
    assert without["net"] == pytest.approx(2.0)


def test_s11_bootstrap_is_deterministic_and_brackets_the_mean() -> None:
    trades = [_trade(float(p), month=m) for m, p in enumerate((5, -3, 8, 2, -1, 6), start=1)]
    a = mx.block_bootstrap(trades, 2000, 535, 0.95)
    b = mx.block_bootstrap(trades, 2000, 535, 0.95)
    assert a == b
    assert a is not None
    assert a["low"] <= a["expectancy"] <= a["high"]
    assert a["expectancy"] == pytest.approx(17 / 6)
    assert mx.block_bootstrap(trades[:1], 100, 1, 0.95) is None


def test_cr10_expected_against_realized_by_bucket() -> None:
    trades = [_trade(10.0, score=0.07), _trade(-5.0, score=0.08), _trade(40.0, score=0.5)]
    rows = mx.expected_vs_realized(trades, [0.05, 0.10, 0.20])
    assert [r["trades"] for r in rows] == [2, 1]
    assert rows[0]["realized_per_trade"] == pytest.approx(2.5)
    assert rows[1]["score_to"] is None  # the open top bucket


def test_cr08_selection_takes_the_best_sharpe_among_the_profitable() -> None:
    validation = [
        {"config": "S1", "net_profit": 500.0, "sharpe": 0.4},
        {"config": "S2", "net_profit": 100.0, "sharpe": 0.9},
        {"config": "S3", "net_profit": -50.0, "sharpe": 2.0},
    ]
    assert rp.select(validation) == "S2"
    assert rp.select([{"config": "S1", "net_profit": -1.0, "sharpe": 1.0}]) is None


def test_s9_the_frozen_selection_is_never_changed(tmp_path: Any) -> None:
    path = tmp_path / "selection.json"
    rp.freeze("S2", "SPXW", path)
    assert rp.freeze("S2", "SPXW", path)["selected"] == "S2"
    with pytest.raises(SystemExit, match="never changed"):
        rp.freeze("S1", "SPXW", path)


def _summary(net: float, sharpe: float | None, **extra: Any) -> dict[str, Any]:
    return {"net_profit": net, "sharpe": sharpe, "cagr": 0.2, "max_drawdown": 0.1, **extra}


def test_cr09_acceptance_reports_both_categories_independently() -> None:
    final = _summary(1000.0, 1.5, expectancy=10.0, profit_factor=1.4, trades=60,
                     without_top={"net": 200.0})  # fmt: skip
    benchmarks = [_summary(500.0, 1.0), _summary(800.0, 1.2)]
    acc = rt.acceptance(final, _summary(100.0, 0.5), {"low": 1.0}, benchmarks)
    assert acc["economic_edge"]["passed"] is True
    assert acc["financial_performance"]["passed"] is True
    weaker = _summary(1000.0, 0.8, expectancy=10.0, profit_factor=1.4, trades=60,
                      without_top={"net": 200.0})  # fmt: skip
    acc = rt.acceptance(weaker, _summary(100.0, 0.5), {"low": 1.0}, benchmarks)
    assert acc["economic_edge"]["passed"] is False  # Sharpe below a benchmark's (CR-15)
    assert acc["financial_performance"]["passed"] is False  # Sharpe below 1.0
