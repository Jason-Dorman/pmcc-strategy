"""The daily loop on a hand-made market: fills, limits, sizing, settlement, marks and the purge."""

from datetime import date, timedelta

import numpy as np
import polars as pl
import pytest

from research.conditional_option_risk_pricing import backtest as bt
from research.conditional_option_risk_pricing import strategy as st
from research.conditional_option_risk_pricing.settings import Settings, load
from research.conditional_option_risk_pricing.spread_pricing import Quote, Right

DECISION = date(2018, 2, 5)  # a Monday
EXPIRY = date(2018, 3, 9)  # 32 days on, a Friday
SPOT = 2700.0


def _sessions(start: date, end: date) -> list[date]:
    return [start + timedelta(days=n) for n in range((end - start).days + 1)
            if (start + timedelta(days=n)).weekday() < 5]  # fmt: skip


def _market(settings: Settings, settle_at: float = SPOT) -> bt.Market:
    days = _sessions(date(2012, 1, 2), date(2018, 4, 30))
    wiggle = np.exp(np.sin(np.arange(len(days)) / 5) / 200)
    spot = SPOT * wiggle / wiggle[days.index(DECISION)]
    spot[days.index(EXPIRY)] = settle_at
    flat = np.full(len(days), 15.0)
    frame = pl.DataFrame(
        {"day": days, "SPX": spot, "XSP": spot / 10, "VIX": flat, "VIX3M": flat + 2.0}
    )
    return bt.Market.build(frame, settings.instruments["SPXW"], settings)


def _put_price(strike: float) -> float:
    return 1.0 + max(0.0, strike - 2400.0) / 100


def _chain(entry_shift: float = 0.0) -> st.Chain:
    """Puts and calls every 25 points; on the entry session puts' bids move by `entry_shift`."""
    days = _sessions(DECISION, EXPIRY)
    rics: dict[tuple[Right, float], str] = {}
    quotes: dict[tuple[Right, float], dict[date, Quote]] = {}
    for k in range(2000, 3401, 25):
        strike = float(k)
        for right in (Right.PUT, Right.CALL):
            price = _put_price(strike) if right is Right.PUT else _put_price(5400.0 - strike)
            rics[(right, strike)] = f"{right.value}{k}"
            quotes[(right, strike)] = {
                d: Quote(price + (entry_shift if (d == days[1] and right is Right.PUT) else 0.0),
                         price + 0.2)
                for d in days
            }  # fmt: skip
    return st.Chain(EXPIRY, rics, quotes)


def _spec(settings: Settings, config: st.Config, end: date = date(2018, 4, 30)) -> bt.RunSpec:
    inst = settings.instruments["SPXW"]
    risk = settings.risks["conservative"]
    return bt.RunSpec("test", config, inst, inst.base_account, risk, date(2018, 1, 2), end)


def _run(config: st.Config, chain: st.Chain, end: date = date(2018, 4, 30),
         settle_at: float = SPOT) -> bt.RunResult:  # fmt: skip
    settings = load()
    market = _market(settings, settle_at)
    cache = bt.DistributionCache(market, settings)
    return bt.run(_spec(settings, config, end), market, {DECISION: chain}, settings, cache)


def test_b1_credit_spread_expiring_worthless_earns_its_credit_less_fees() -> None:
    result = _run(st.Config.B1, _chain())
    assert len(result.trades) == 1
    trade = result.trades[0]
    credit = trade["fill_price"]
    assert credit == pytest.approx(0.5 - 0.2)  # inner bid less the wing's ask, 50 points apart
    assert trade["contracts"] == 1  # 1% of $500,000 covers one $4,972 spread
    assert trade["max_loss"] == pytest.approx(100 * (50 - credit) + 2)
    assert trade["pnl"] == pytest.approx(100 * credit - 2)
    assert result.equity["equity"][-1] == pytest.approx(500_000 + trade["pnl"])


def test_b1_settles_at_the_index_close_when_it_finishes_inside_the_spread() -> None:
    chain = _chain()
    first = _run(st.Config.B1, chain)
    inner = first.trades[0]["leg1_inner"]
    settled = _run(st.Config.B1, chain, settle_at=inner - 20.0)
    trade = settled.trades[0]
    assert trade["settlement_value"] == pytest.approx(20.0)
    assert trade["pnl"] == pytest.approx(100 * (trade["fill_price"] - 20.0) - 2)


def test_cr05_a_worse_entry_quote_leaves_the_order_unfilled() -> None:
    result = _run(st.Config.B1, _chain(entry_shift=-0.1))
    assert result.trades == []
    assert result.orders[0]["filled"] is False
    assert result.orders[0]["reason"] == "limit not met"


def test_cr05_a_better_entry_quote_fills_at_the_better_price() -> None:
    result = _run(st.Config.B1, _chain(entry_shift=0.1))
    assert result.trades[0]["fill_price"] == pytest.approx(0.4)
    assert result.trades[0]["limit"] == pytest.approx(0.3)


def test_s9_an_expiry_after_the_run_end_is_purged() -> None:
    result = _run(st.Config.B1, _chain(), end=date(2018, 3, 1))
    assert result.trades == []
    reasons = [d["reason"] for d in result.decisions if d["decision"] == DECISION]
    assert reasons == ["purged"]


def test_b3_condor_risks_the_wider_wing_less_both_credits() -> None:
    result = _run(st.Config.B3, _chain())
    trade = result.trades[0]
    assert trade["kind"] == "iron condor"
    assert trade["max_loss"] == pytest.approx(100 * (50 - trade["fill_price"]) + 4)


def test_marks_hold_the_spread_at_its_buy_back_price_between_entry_and_expiry() -> None:
    result = _run(st.Config.B1, _chain())
    trade = result.trades[0]
    held = result.equity.filter((pl.col("day") > date(2018, 2, 6)) & (pl.col("day") < EXPIRY))
    buy_back = 0.5 + 0.2  # inner at its ask less the wing at its bid
    expected = 500_000 + 100 * trade["fill_price"] - 2 - 100 * buy_back
    assert held["equity"].to_list() == pytest.approx([expected] * held.height)
    assert held["stale_marks"].sum() == 0
