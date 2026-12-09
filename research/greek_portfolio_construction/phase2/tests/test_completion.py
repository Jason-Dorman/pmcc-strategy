"""GP-26, Phase 2's completion: the metrics' conventions (the start as the first observation, ruin
absorbing, interest kept apart from trading), the bootstrap's absorbing paths and pre-milestone
drawdowns, the top-up's strike grid and plan, B1r's retained units, and A5 and A6. No network,
no cache."""

from datetime import date

import numpy as np
import polars as pl
import pytest

from research.greek_portfolio_construction.phase2 import account, bootstrap, metrics, sources, vbsm
from research.greek_portfolio_construction.phase2.account import Sizing
from research.greek_portfolio_construction.phase2.engine import (
    Book,
    C,
    Cycle,
    Ledger,
    Level,
    Timing,
    target_strike,
)
from research.greek_portfolio_construction.phase2.inputs import Inputs

# --- metrics (GP-26) ------------------------------------------------------------------------------


def test_gp26_ruin_absorbs_from_the_first_session_at_or_below_zero() -> None:
    eq, ruin = metrics.absorb([100.0, 40.0, -5.0, 30.0, 200.0])
    assert (eq, ruin) == ([100.0, 40.0, 0.0, 0.0, 0.0], 2)
    assert metrics.absorb([1.0, 2.0]) == ([1.0, 2.0], None)


def test_gp26_a_ruined_path_cannot_recover_through_compounding() -> None:
    days = list(sources.sessions(date(2020, 1, 2), date(2020, 1, 8)))
    out = metrics.summary(days, [50.0, -10.0, 20.0, 400.0, 900.0], [0.0] * 5, [0.0] * 5, {}, 100.0)
    assert out["ruined"] is True
    assert out["ruin_day"] == days[1].isoformat()
    assert out["final"] == 0.0
    assert out["cagr"] == -1.0
    assert out["max_drawdown"] == pytest.approx(1.0)
    assert out["min_equity"] == -10.0


def test_gp26_the_starting_capital_is_the_first_observation() -> None:
    # the first session already lost 20%: a drawdown from the start, and the first month's return
    mdd = metrics.drawdown([80.0, 90.0, 100.0], 100.0)[0]
    assert mdd == pytest.approx(0.2)
    assert metrics.drawdown([80.0, 90.0, 100.0])[0] == 0.0  # without it the loss is invisible
    days = [date(2020, 1, 2), date(2020, 1, 3), date(2020, 2, 3)]
    assert metrics.by_year(days, [80.0, 90.0, 100.0], 100.0)[2020] == pytest.approx(0.0)


def test_gp26_trading_pnl_excludes_the_cash_interest_and_cash_is_the_same_dates() -> None:
    days = [date(2020, 1, 2), date(2021, 1, 4)]
    rates = [0.05, 0.05]
    out = metrics.summary(days, [100.0, 108.0], rates, [0.0, 0.0], {}, 100.0, [0.0, 5.0])
    assert out["pnl"] == pytest.approx(8.0)
    assert out["interest_earned"] == pytest.approx(5.0)
    assert out["trading_pnl"] == pytest.approx(3.0)
    cash = 100 * (1 + 0.05 * 368 / 365)
    assert metrics.cash_growth(days, 100.0, rates) == pytest.approx(cash)
    assert out["cagr_vs_cash"] == pytest.approx(out["cagr"] - out["cash_cagr"])  # pyright: ignore[reportOperatorIssue]


def test_gp26_trades_give_counts_beside_the_rates_and_the_payoff() -> None:
    t = metrics.trades({0: 30.0, 1: -10.0, 2: 10.0, 3: 0.0, 4: -30.0})
    assert (t["positions"], t["winners"], t["losers"]) == (4, 2, 2)  # a zero-unit cycle isn't one
    assert t["win_rate"] == 0.5
    assert t["avg_winner"] == pytest.approx(20.0)
    assert t["avg_loser"] == pytest.approx(-20.0)
    assert t["payoff_ratio"] == pytest.approx(1.0)
    assert t["profit_factor"] == pytest.approx(1.0)
    assert metrics.trades({0: 5.0})["profit_factor"] is None


# --- the bootstrap (GP-26) ------------------------------------------------------------------------


def test_gp26_a_bootstrapped_ruin_stays_at_zero() -> None:
    eq = bootstrap.paths_of(np.array([0.5, -1.0]), 100.0, np.array([[0, 1, 0, 0]]))
    assert eq.tolist() == [[150.0, 0.0, 0.0, 0.0]]
    eq = bootstrap.paths_of(np.array([-1.3, 0.5]), 100.0, np.array([[1, 0, 1]]))
    assert eq.tolist() == [[150.0, 0.0, 0.0]]  # past −100% is still zero, never negative


def test_gp26_the_running_peak_starts_at_the_starting_capital() -> None:
    dd = bootstrap.drawdowns(np.array([[70.0, 80.0, 120.0, 90.0]]), 100.0)
    assert dd[0].tolist() == pytest.approx([0.3, 0.3, 0.3, 0.3])


def test_gp26_a_history_with_its_ruin_in_it_ruins_paths_and_counts_pre_milestone_falls() -> None:
    daily = [0.01] * 200 + [-1.0]
    out = bootstrap.simulate(daily, 5_000.0, (10_000.0,))
    p_ruin = out["p_ruin"]
    assert p_ruin is not None
    assert p_ruin > 0.9  # 20 years of draws nearly always meet the −100% day
    before, full = out["m10000_dd50_before"], out["dd50_from_peak"]
    assert before is not None
    assert full is not None
    assert before <= full


# --- the top-up's strikes (GP-26) -----------------------------------------------------------------


def test_gp26_the_grid_is_the_fine_steps_strictly_past_the_edge_either_way() -> None:
    from research.greek_portfolio_construction.phase2.strategies import grid

    assert grid(50.0, 52.0, 0.5) == (50.5, 51.0, 51.5, 52.0)
    assert grid(50.0, 48.6, 0.5) == (49.0, 49.5)  # never past `end`
    assert grid(1.0, -1.0, 0.5) == (0.5,)


def _book(rows: list[tuple[date, str, float, float, float]]) -> Book:
    """F at 12 over 2026-01-05..01-09: (expiry, right, strike, delta, mid), quoted every day."""
    days = tuple(sources.sessions(date(2026, 1, 5), date(2026, 1, 9)))
    n = len(days)
    x = Inputs("F", days, (12.0,) * n, (12.0,) * n, (0.0,) * n, (0.0,) * n, {}, {})
    out = [
        {"root": "F", "expiry": e, "right": r, "strike": k, "day": d, "bid": px * 0.995,
         "ask": px * 1.005, "mid": px, "iv": 0.3, "delta": dl, "gamma": 0.0, "theta": 0.0,
         "vega": 0.0}
        for d in days
        for e, r, k, dl, px in rows
    ]  # fmt: skip
    return Book("F", pl.DataFrame(out), x, (days[0], days[-1]))


def test_gp26_the_target_estimate_is_the_first_strike_out_whose_delta_reaches_it() -> None:
    e = date(2026, 2, 20)
    book = _book([(e, "C", 12.0, 0.5, 0.6)])
    day = date(2026, 1, 5)
    k = target_strike(book, day, C("F", e, "C", 12.0), 0.30, 0.5)
    assert k > 12.0

    def delta(strike: float) -> float:
        t = (e - day).days / 365
        a = np.array
        return float(
            vbsm.greeks(a([True]), a([12.0]), a([strike]), a([t]), a([0.0]), a([0.0]), a([0.3]))[0][
                0
            ]
        )

    assert delta(k) <= 0.30 < delta(k - 0.5)


def test_gp26_the_topup_asks_only_what_no_cache_holds_from_its_first_need() -> None:
    from research.greek_portfolio_construction.phase2 import step1, topup

    e = date(2026, 2, 20)
    w = [
        topup.Wanted("F", date(2026, 1, 6), e, "C", 13.0, "A2", "cost basis"),
        topup.Wanted("F", date(2026, 1, 5), e, "C", 13.0, "A4", "beyond the band"),
        topup.Wanted("F", date(2026, 1, 5), e, "C", 13.5, "A4", "beyond the band"),
        topup.Wanted("F", date(2026, 1, 5), e, "C", 14.0, "A4", "beyond the band"),
        topup.Wanted("F", date(2026, 1, 5), e, "C", 14.5, "A4", "beyond the band"),
    ]
    k = {s: step1.Key("F", "F", e, "C", s) for s in (13.0, 13.5, 14.0, 14.5)}
    held = {k[13.5]: date(2026, 1, 5), k[14.0]: date(2026, 1, 7)}
    asked = topup.to_ask(w, held, {k[14.5]}, date(2026, 12, 9))
    assert set(asked) == {k[13.0], k[14.0]}  # 13.5 is held; 14.5 was asked and missed
    # 14.0 is held only from a later day, but a pull already asked it from the 4th: not again
    again = topup.to_ask(w, held, {k[14.5]}, date(2026, 12, 9), {k[14.0]: date(2026, 1, 4)})
    assert set(again) == {k[13.0]}
    assert asked[k[13.0]].first == date(2026, 1, 5)  # the earliest decision that wanted it
    assert asked[k[13.0]].stages == {"A2", "A4"}
    assert asked[k[13.0]].last == e


# --- B1r's retained back (GP-26) ------------------------------------------------------------------


def _cycle(requirement: float, continues: int | None = None) -> Cycle:
    d = date(2020, 1, 2)
    return Cycle("B1r", d, d, requirement, 10.0, None, 0.0, 0.0, 0.0, 0.0, "", continues=continues)


def test_gp26_a_retained_back_never_holds_more_units_than_were_held() -> None:
    led = Ledger()
    led.days = [date(2020, 1, d) for d in (2, 3, 6, 7)]
    # one unit costs 100; the retained back is worth 20 a unit, so cash alone would fund many
    led.flow = [{0: -100.0}, {0: 20.0, 1: -20.0}, {}, {1: 25.0}]
    led.owner = [0, 1, 1, -1]
    led.value = [100.0, 20.0, 22.0, 0.0]
    led.committed = [100.0, 20.0, 20.0, 0.0]
    led.delta = [0.0] * 4
    led.cycles = [_cycle(100.0), _cycle(20.0, continues=0)]
    path = account.run(led, 300.0, Sizing.CAPACITY, [0.0] * 4)
    assert path.cycle_units == {0: 3, 1: 3}
    assert path.equity[-1] == pytest.approx(300 - 300 + 60 - 60 + 75)


# --- A5 and A6 (GP-26) ----------------------------------------------------------------------------


def _pmcc_book() -> Book:
    leap, feb = date(2027, 1, 15), date(2026, 2, 20)
    jan = date(2026, 1, 16)
    return _book(
        [
            (leap, "C", 10.0, 0.80, 2.5),
            (date(2028, 1, 21), "C", 10.0, 0.85, 3.0),
            (date(2026, 12, 18), "C", 10.0, 0.80, 2.4),  # nearer 400 days, but not a January
            (jan, "C", 12.5, 0.30, 0.10),
            (jan, "C", 13.0, 0.15, 0.04),
            (feb, "C", 12.5, 0.30, 0.10),
            (feb, "C", 13.0, 0.15, 0.04),
        ]
    )


def test_a5_the_leap_is_the_january_monthly_nearest_400_days() -> None:
    from research.greek_portfolio_construction.phase2.strategies import MonthlyPMCC

    sim = MonthlyPMCC(_pmcc_book(), Level.MID, Timing.SAME)
    assert sim.long_expiry(date(2026, 1, 5)) == date(2027, 1, 15)


def test_a5_sells_a_short_and_a6_holds_the_leap_alone() -> None:
    from research.greek_portfolio_construction.phase2.strategies import LongCall, MonthlyPMCC

    a5 = MonthlyPMCC(_pmcc_book(), Level.MID, Timing.SAME).run()
    a6 = LongCall(_pmcc_book(), Level.MID, Timing.SAME).run()
    assert a5.cycles[0].legs == a6.cycles[0].legs == "+1C10@2027-01-15"
    # A5 sells January's Δ≈0.30 call the same close (E-S5: 12.5 − 10 > 2.5 − 0.10); A6 never sells
    assert a5.flow[0][0] == pytest.approx(-250 - 0.65 + 10 - 0.65)
    assert a6.flow[0][0] == pytest.approx(-250 - 0.65)


def test_gp26_b1rs_front_alone_is_priced_with_its_back_so_a_bad_quote_cannot_fill() -> None:
    from research.greek_portfolio_construction.phase2.engine import Leg, Q
    from research.greek_portfolio_construction.phase2.strategies import Recycled

    front, back = date(2026, 1, 16), date(2026, 3, 20)
    book = _book([(front, "C", 12.0, 0.5, 0.40), (back, "C", 12.0, 0.5, 1.00)])
    day = date(2026, 1, 7)
    sim = Recycled(book, Level.MID, Timing.SAME)
    f, b = C("F", front, "C", 12.0), C("F", back, "C", 12.0)
    sim.legs = [Leg(f, -1, day, 0.40, 0.40), Leg(b, 1, day, 1.00, 1.00)]
    # the front quoted 0.05/4.25: alone, buying it back at its 2.15 mid looks like any short
    # call's close; with the back's 1.00 mid the calendar would be worth −1.15, which a
    # same-strike calendar can't be, and at natural −3.26
    bad = Q(0.05, 4.25, 2.15, 0.3, 0.5, 0.0, 0.0, 0.0)
    assert sim.close_level([(f, 1)], [bad]) is Level.MID
    assert sim._close_quoted(day, [(f, 1)], [bad], {}, day) is False  # pyright: ignore[reportPrivateUsage]
    assert len(sim.legs) == 2
    assert [e["kind"] for e in sim.ledger.events] == ["exit not executable"]


def test_gp26_a_contract_takes_the_highest_priority_scope_that_wants_it() -> None:
    from research.greek_portfolio_construction.phase2 import step1, topup

    e, d = date(2020, 3, 20), date(2020, 2, 24)
    w = [
        topup.Wanted("SPY", d, e, "P", 298.0, "A4", "short"),
        topup.Wanted("SPY", d, e, "P", 298.0, "C1", "P wing"),
        topup.Wanted("SPY", d, e, "C", 340.0, "A1", "cost basis"),
        topup.Wanted("SPY", d, e, "C", 341.0, "A2", "cost basis"),
    ]
    asked = topup.to_ask(w, {}, set(), date(2026, 12, 9))
    k = {s: step1.Key("SPY", "SPY", e, r, s) for s, r in ((298.0, "P"), (340.0, "C"), (341.0, "C"))}
    assert set(topup.within(asked, w, 3)) == {k[298.0], k[341.0]}  # A1's full window needs the PO
    assert set(topup.within(asked, w, 1)) == {k[298.0]}
    assert set(topup.within(asked, w, 4)) == set(k.values())
