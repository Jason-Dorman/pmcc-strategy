"""SPEC §4 and §5 on synthetic quotes: fills, fees, maximum loss, settlement, assignment, sizing."""

from datetime import date, timedelta

import polars as pl
import pytest

from research.option_return_discovery.data import Market, Panel
from research.option_return_discovery.execution import (
    BASE,
    DOUBLED,
    Costs,
    ExitKind,
    ExitRule,
    Leg,
    Structure,
    leg_price,
    max_loss_per_share,
    simulate_unit,
)
from research.option_return_discovery.portfolio import Intent, run_account

D0 = date(2021, 3, 1)
DAYS = [D0 + timedelta(days=i) for i in range(0, 40) if (D0 + timedelta(days=i)).weekday() < 5]
EXPIRY = DAYS[15]


def _rows(
    family: str,
    name: str,
    label: str,
    right: str,
    strike: float,
    quotes: dict[date, tuple[float, float]],
    oi: float = 1000.0,
    expiry: date = EXPIRY,
    tenor: str = "m1",
) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for d, (bid, ask) in quotes.items():
        for field, value in (("BID", bid), ("ASK", ask), ("OPINT_1", oi)):
            rows.append(
                {
                    "family": family,
                    "name": name,
                    "decision": D0,
                    "tenor": tenor,
                    "label": label,
                    "expiry": expiry,
                    "right": right,
                    "strike": strike,
                    "ric": f"{label}{tenor}",
                    "day": d,
                    "field": field,
                    "value": value,
                }
            )
    return rows


def _market(
    spots: dict[date, float], name: str = "X", divs: list[tuple[date, float]] | None = None
) -> Market:
    return Market(
        DAYS,
        {name: spots, "SPX": spots},
        {name: dict.fromkeys(spots, 1.0)},
        {name: divs or []},
        {},
        {},
    )


def flat(bid: float, ask: float) -> dict[date, tuple[float, float]]:
    return {d: (bid, ask) for d in DAYS if d < EXPIRY}


def test_leg_price_takes_the_ask_and_the_bid_at_base_costs() -> None:
    from research.option_return_discovery.data import Quote

    q = Quote(1.00, 1.10, 1.05, 20.0, 100.0, 0.5)
    assert leg_price(q, True, 1.0) == pytest.approx(1.10)
    assert leg_price(q, False, 1.0) == pytest.approx(1.00)
    assert leg_price(q, True, 2.0) == pytest.approx(1.15)
    assert leg_price(q, False, 2.0) == pytest.approx(0.95)


def test_max_loss_of_a_put_credit_spread_is_width_less_credit() -> None:
    p = Panel(
        "etf",
        pl.DataFrame(
            _rows("etf", "X", "P+0", "P", 100, flat(2.0, 2.1))
            + _rows("etf", "X", "P-5", "P", 95, flat(0.5, 0.6))
        ),
    )
    cs = p.contracts
    short_put = next(c for c in cs if c.strike == 100)
    long_put = next(c for c in cs if c.strike == 95)
    assert max_loss_per_share([short_put, long_put], [-1, 1], net_debit=-1.4) == pytest.approx(3.6)
    assert max_loss_per_share([short_put], [-1], net_debit=-2.0) == pytest.approx(98.0)


def test_a_naked_short_call_is_unbounded_and_never_trades() -> None:
    p = Panel("etf", pl.DataFrame(_rows("etf", "X", "C+0", "C", 100, flat(2.0, 2.1))))
    m = _market(dict.fromkeys(DAYS, 100.0))
    unit = simulate_unit(Structure(p, (Leg(0, -1),)), D0, ExitRule(ExitKind.BEFORE_EXPIRY), m)
    assert unit.status == "unbounded risk"


def test_long_straddle_enters_at_the_ask_next_session_and_exits_at_the_bid() -> None:
    quotes_c = flat(2.0, 2.2)
    quotes_c[DAYS[14]] = (5.0, 5.3)  # the session before expiry
    p = Panel(
        "etf",
        pl.DataFrame(
            _rows("etf", "X", "C+0", "C", 100, quotes_c)
            + _rows("etf", "X", "P+0", "P", 100, flat(1.9, 2.0))
        ),
    )
    s = Structure(
        p, (Leg(p.index[("X", D0, "m1", "C+0")], 1), Leg(p.index[("X", D0, "m1", "P+0")], 1))
    )
    unit = simulate_unit(
        s, D0, ExitRule(ExitKind.BEFORE_EXPIRY), _market(dict.fromkeys(DAYS, 100.0))
    )
    assert unit.status == "filled"
    assert unit.entry == DAYS[1]
    assert unit.exit == DAYS[14]
    assert unit.entry_cents == -(220 + 200) * 100 - 200  # asks, two $1 fees
    assert unit.exit_cents == (500 + 190) * 100 - 200  # bids, two $1 fees
    assert unit.max_loss == pytest.approx(420 + 4)


def test_doubled_costs_fill_two_half_spreads_out_and_double_fees() -> None:
    p = Panel("etf", pl.DataFrame(_rows("etf", "X", "C+0", "C", 100, flat(2.0, 2.2))))
    unit = simulate_unit(
        Structure(p, (Leg(0, 1),)),
        D0,
        ExitRule(ExitKind.BEFORE_EXPIRY),
        _market(dict.fromkeys(DAYS, 100.0)),
        DOUBLED,
    )
    assert unit.entry_cents == -230 * 100 // 1 * 1 - 200
    assert unit.exit_cents == 190 * 100 - 200


def test_spx_settles_at_intrinsic_from_the_expiry_close_without_exit_fees() -> None:
    spots = dict.fromkeys(DAYS, 4000.0)
    spots[EXPIRY] = 3900.0
    p = Panel("spx", pl.DataFrame(_rows("spx", "SPX", "P+0", "P", 4000, flat(50.0, 51.0))))
    unit = simulate_unit(
        Structure(p, (Leg(0, 1),)), D0, ExitRule(ExitKind.SETTLE), _market(spots, "SPX")
    )
    assert unit.exit == EXPIRY
    assert unit.exit_cents == 100 * 100 * 100
    assert unit.entry_cents == -5100 * 100 - 170


def test_a_short_put_with_no_time_value_left_is_assigned() -> None:
    spots = dict.fromkeys(DAYS, 100.0)
    for d in DAYS[5:]:
        spots[d] = 80.0
    short = flat(2.0, 2.1)
    for d in DAYS[5:15]:
        short[d] = (19.9, 20.005)  # ask within a cent of intrinsic
    wing = flat(0.5, 0.6)
    for d in DAYS[5:15]:
        wing[d] = (14.9, 15.1)
    p = Panel(
        "stocks",
        pl.DataFrame(
            _rows("stocks", "X", "P+0", "P", 100, short)
            + _rows("stocks", "X", "P-5", "P", 95, wing)
        ),
    )
    s = Structure(
        p, (Leg(p.index[("X", D0, "m1", "P+0")], -1), Leg(p.index[("X", D0, "m1", "P-5")], 1))
    )
    unit = simulate_unit(s, D0, ExitRule(ExitKind.BEFORE_EXPIRY), _market(spots))
    assert unit.exit_reason == "assigned (put)"
    assert unit.exit == DAYS[5]
    assert unit.pnl < 0


def test_the_account_sizes_by_risk_and_never_rounds_up() -> None:
    p = Panel("etf", pl.DataFrame(_rows("etf", "X", "C+0", "C", 100, flat(2.0, 2.2), oi=1e6)))
    s = Structure(p, (Leg(0, 1),))
    m = _market(dict.fromkeys(DAYS, 100.0))
    intent = Intent(D0, "X", s, ExitRule(ExitKind.BEFORE_EXPIRY), risk=0.01)
    unit = simulate_unit(s, D0, intent.rule, m)
    acct = run_account([(intent, unit)], m, DAYS[0], DAYS[-1], 100_000.0, cap=0.10)
    # 1% of $100,000 is $1,000; each unit risks $222 (premium) + $2 (fees) → 4 units
    assert acct.positions[0].units == 4
    final = list(acct.equity.values())[-1]
    assert final == pytest.approx(100_000 + 4 * unit.pnl)


def test_the_purge_drops_trades_that_exit_after_the_period() -> None:
    p = Panel("etf", pl.DataFrame(_rows("etf", "X", "C+0", "C", 100, flat(2.0, 2.2))))
    s = Structure(p, (Leg(0, 1),))
    m = _market(dict.fromkeys(DAYS, 100.0))
    intent = Intent(D0, "X", s, ExitRule(ExitKind.BEFORE_EXPIRY), risk=0.01)
    acct = run_account(
        [(intent, simulate_unit(s, D0, intent.rule, m))], m, DAYS[0], DAYS[10], 1e5, 0.1
    )
    assert acct.positions == []


def test_a_missing_quote_at_entry_leaves_the_order_unfilled() -> None:
    quotes = flat(2.0, 2.2)
    quotes[DAYS[1]] = (0.0, 2.2)
    p = Panel("etf", pl.DataFrame(_rows("etf", "X", "C+0", "C", 100, quotes)))
    unit = simulate_unit(
        Structure(p, (Leg(0, 1),)),
        D0,
        ExitRule(ExitKind.BEFORE_EXPIRY),
        _market(dict.fromkeys(DAYS, 100.0)),
        Costs(),
    )
    assert unit.status == "no two-sided quote at entry"


def test_base_costs_are_one_session_delay() -> None:
    assert BASE.delay == 1
