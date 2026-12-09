"""Phase 2's runs: fills, sizing, metrics, the bootstrap, the hedge count, A1's calendar and gate,
A1h's pick, the portfolio helpers and one strategy end to end on a synthetic book. No network,
no cache."""

import math
from datetime import date, datetime
from itertools import pairwise

import numpy as np
import polars as pl
import pytest

from research.greek_portfolio_construction.phase2 import (
    account,
    bootstrap,
    core,
    hourlysim,
    metrics,
    portfolios,
    sources,
    vbsm,
)
from research.greek_portfolio_construction.phase2.account import Sizing
from research.greek_portfolio_construction.phase2.engine import (
    Book,
    C,
    Cycle,
    Ledger,
    Level,
    Q,
    Timing,
    early_put,
    fill,
)
from research.greek_portfolio_construction.phase2.inputs import Inputs
from research.greek_portfolio_construction.phase2.sim import Sim
from research.greek_portfolio_construction.phase2.strategies import (
    PutWrite,
    spread_ok,
    week_final,
    week_opens,
)


def quote(bid: float, ask: float, delta: float | None = None) -> Q:
    return Q(bid, ask, (bid + ask) / 2, 0.3, delta, 0.0, 0.0, 0.0)


def cycle(requirement: float, stress: float, strategy: str = "C1") -> Cycle:
    d = date(2020, 1, 2)
    return Cycle(strategy, d, d, requirement, stress, None, 0.0, 0.0, 0.0, 0.0, "")


# --- fills ----------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("level", "buy", "sell"),
    [(Level.MID, 1.0, 1.0), (Level.P50, 1.05, 0.95), (Level.NATURAL, 1.1, 0.9)],
)
def test_gp19_a_fill_pays_its_share_of_the_half_spread(level: Level, buy: float, sell: float):
    q = quote(0.9, 1.1)
    assert fill(q, 1, level) == pytest.approx(buy)
    assert fill(q, -1, level) == pytest.approx(sell)


def test_gp19_no_fill_without_a_two_sided_quote() -> None:
    assert fill(Q(None, 1.0, None, None, None, None, None, None), 1, Level.MID) is None


def test_s5_4_an_itm_put_is_assigned_early_when_its_time_value_is_below_the_strike_interest():
    c = C("F", date(2020, 3, 20), "P", 10.0)
    deep = quote(4.99, 5.01)  # spot 5: time value 0, interest on the strike positive
    assert early_put(deep, c, 5.0, 0.02, date(2020, 2, 20))
    assert not early_put(quote(1.0, 1.2), c, 11.0, 0.02, date(2020, 2, 20))  # OTM


# --- sizing (§6.4; GP-24) -------------------------------------------------------------------------


def test_s6_4_one_unit_only_where_the_allocation_affords_it() -> None:
    assert account.units(Sizing.ONE, cycle(900.0, 200.0), 1_000, 1_000, 1_000) == 1
    assert account.units(Sizing.ONE, cycle(1_200.0, 200.0), 1_000, 1_000, 1_000) == 0


def test_s6_4_capacity_takes_the_most_whole_units_free_cash_allows() -> None:
    assert account.units(Sizing.CAPACITY, cycle(300.0, 100.0), 5_000, 1_000, 3_000) == 3


def test_s6_4_risk_budget_caps_the_stress_loss_at_ten_percent_of_equity() -> None:
    c = cycle(100.0, 250.0)
    assert account.units(Sizing.RISK, c, 10_000, 10_000, 3_000) == 4  # 1,000 / 250
    assert account.units(Sizing.RISK_FIXED, c, 10_000, 10_000, 3_000) == 1  # 300 / 250


def test_s6_4_a_stress_above_the_budget_fits_no_unit() -> None:
    assert account.units(Sizing.RISK, cycle(100.0, 2_000.0), 7_000, 7_000, 7_000) == 0


def test_s6_4_a0_one_unit_is_a_hundred_share_lot() -> None:
    assert account.units(Sizing.ONE, cycle(20.0, 6.0, "A0"), 3_000, 3_000, 3_000) == 100


def test_gp16_cash_earns_the_rate_and_a_debit_pays_the_margin_rate() -> None:
    assert account.interest(1_000.0, 0.05, 365) == pytest.approx(50.0)
    assert account.interest(-1_000.0, 0.05, 365) == pytest.approx(-115.0)


def _ledger() -> Ledger:
    """Two one-day cycles of a unit: the first earns 50, the second loses 30."""
    led = Ledger()
    days = [date(2020, 1, d) for d in (2, 3, 6, 7)]
    led.days = days
    led.flow = [{0: -100.0}, {0: 150.0}, {1: -100.0}, {1: 70.0}]
    led.owner = [0, -1, 1, -1]
    led.value = [100.0, 0.0, 100.0, 0.0]
    led.committed = [100.0, 0.0, 100.0, 0.0]
    led.delta = [0.0] * 4
    led.cycles = [cycle(100.0, 10.0), cycle(100.0, 10.0)]
    return led


def test_gp24_reinvesting_sizes_each_cycle_from_the_equity_at_its_decision() -> None:
    fixed = account.run(_ledger(), 300.0, Sizing.CAPACITY_FIXED, [0.0] * 4)
    grown = account.run(_ledger(), 300.0, Sizing.CAPACITY, [0.0] * 4)
    assert fixed.cycle_units == {0: 3, 1: 3}
    assert grown.cycle_units == {0: 3, 1: 4}  # 450 of cash buys four
    assert grown.equity[-1] == pytest.approx(300 + 150 - 120)
    assert fixed.equity[-1] == pytest.approx(300 + 150 - 90)


# --- metrics --------------------------------------------------------------------------------------


def test_gp24_drawdown_recovery_and_time_under_water() -> None:
    mdd, recovery, under, longest = metrics.drawdown([100, 120, 90, 100, 125, 130])
    assert mdd == pytest.approx(0.25)
    assert recovery == 3  # from the peak (index 1) to 125 (index 4)
    assert under == pytest.approx(2 / 6)
    assert longest == 2


def test_gp24_calmar_is_empty_for_a_run_that_never_drew_down() -> None:
    days = [date(2020, 1, 2), date(2021, 1, 4)]
    out = metrics.summary(days, [100.0, 110.0], [0.0, 0.0], [0.0, 0.0], {}, 100.0)
    assert out["calmar"] is None
    assert out["cagr"] == pytest.approx(0.1, abs=0.01)


def test_gp24_milestones_are_the_first_day_each_level_is_reached() -> None:
    days = [date(2020, 1, d) for d in (2, 3, 6)]
    hit = metrics.milestones(days, [9_000.0, 10_500.0, 26_000.0], (10_000.0, 25_000.0, 50_000.0))
    assert hit == {"hit_10000": "2020-01-03", "hit_25000": "2020-01-06", "hit_50000": None}


# --- the bootstrap (GP-24) ------------------------------------------------------------------------


def test_gp24_the_stationary_bootstrap_continues_blocks() -> None:
    idx = bootstrap.indices(100, 50, 400, np.random.default_rng(1))
    assert idx.shape == (50, 400)
    steps = np.diff(idx, axis=1)
    continued = ((steps == 1) | (steps == -99)).mean()
    assert continued == pytest.approx(1 - 1 / bootstrap.MEAN_BLOCK, abs=0.02)


def test_gp24_flat_returns_never_reach_a_milestone_above_the_start() -> None:
    out = bootstrap.simulate([0.0] * 500, 5_000.0, (4_000.0, 10_000.0))
    assert out["m10000_p_not_reached"] == 1.0
    assert out["m4000_p_not_reached"] == 0.0
    assert out["dd25_from_peak"] == 0.0


def test_gp24_eligibility_needs_36_months_and_a_whole_episode() -> None:
    long = [date(2019, 1, 2), date(2022, 12, 30)]
    short = [date(2023, 1, 3), date(2024, 1, 2)]
    assert portfolios.eligible(long)
    assert not portfolios.eligible(short)


# --- the hedge count (GP-18) ----------------------------------------------------------------------


def test_gp18_the_count_nearest_the_target_that_cash_affords() -> None:
    assert core.hedge_count(10_000, 3_000, 10_000, 500) == 3
    assert core.hedge_count(10_000, 3_000, 1_000, 500) == 2  # only two affordable


def test_gp18_zero_when_one_spread_hedges_more_than_twice_the_target() -> None:
    assert core.hedge_count(1_000, 2_500, 10_000, 500) == 0


# --- A1's calendar and W-T1; A1h's pick ----------------------------------------------------


def test_a1_week_opens_and_the_weeks_last_session() -> None:
    sessions = sources.sessions(date(2026, 3, 30), date(2026, 4, 10))
    assert week_opens(sessions) == {date(2026, 3, 30), date(2026, 4, 6)}
    assert week_final(date(2026, 3, 30), sessions) == date(2026, 4, 2)  # Good Friday 2026-04-03


def test_w_t1_passes_a_spread_within_ten_percent_of_its_mid() -> None:
    assert spread_ok(quote(0.95, 1.04))
    assert not spread_ok(quote(0.9, 1.1))
    assert not spread_ok(None)


def test_a1h_picks_delta_nearest_the_target_and_a_tie_goes_further_otm() -> None:
    e = date(2026, 3, 6)
    qs = {
        C("F", e, "P", 11.0): quote(0.2, 0.21, -0.35),
        C("F", e, "P", 10.5): quote(0.1, 0.11, -0.25),
        C("F", e, "P", 12.5): quote(1.0, 1.02, -0.30),  # ITM: above the floor
    }
    assert hourlysim.pick(qs, e, "P", 0.30, 12.0) == C("F", e, "P", 10.5)


def test_a1h_bar_quotes_solve_each_contracts_delta_from_the_bar() -> None:
    end = datetime(2026, 3, 2, 11, 0, tzinfo=hourlysim.ET)
    c = C("F", date(2026, 3, 6), "C", 12.0)
    call = np.array([True])
    price = vbsm.price(call, *(np.array([x]) for x in (12.0, 12.0, 4.2 / 365, 0.04, 0.0, 0.4)))
    mid = float(price[0])
    out = hourlysim.bar_quotes({c: (mid - 0.01, mid + 0.01)}, 12.0, end, 0.04, 0.0)
    assert out[c].delta == pytest.approx(0.5, abs=0.05)


# --- portfolio helpers ----------------------------------------------------------------------------


def test_gp25_the_yearly_change_is_from_the_previous_years_last_value() -> None:
    days = [date(2020, 12, 30), date(2020, 12, 31), date(2021, 1, 4), date(2021, 6, 1)]
    assert portfolios.yearly_change(days, [100, 110, 105, 130]) == {2020: 10, 2021: 20}


def test_s6_5_drawdown_overlap_is_the_share_of_one_components_down_days_another_shares() -> None:
    a, b = account.Path(), account.Path()
    a.equity = [10, 9, 8, 10, 11]
    b.equity = [10, 11, 10, 9, 12]
    rows = portfolios._overlap({}, [("A2", "F"), ("B1", "TLT")], [a, b])  # pyright: ignore[reportPrivateUsage]
    first = rows[0]
    assert first["drawdown_days"] == 2
    assert first["share_also_down"] == pytest.approx(0.5)


def test_gp23_gaps_are_counted_by_year_and_episode() -> None:
    events = [
        {"strategy": "C1", "name": "SPY", "level": "mid", "timing": "same-close",
         "day": date(2020, 3, 2), "kind": "data gap"},
        {"strategy": "C1", "name": "SPY", "level": "mid", "timing": "same-close",
         "day": date(2020, 3, 3), "kind": "data gap"},
        {"strategy": "C1", "name": "SPY", "level": "mid", "timing": "same-close",
         "day": date(2020, 3, 3), "kind": "stock"},
    ]  # fmt: skip
    rows = portfolios.gaps(events)
    assert rows == [
        {"strategy": "C1", "name": "SPY", "level": "mid", "timing": "same-close", "year": 2020,
         "episode": "2020_crash", "kind": "data gap", "count": 2}
    ]  # fmt: skip


# --- one strategy end to end on a synthetic book ----------------------------------------------


def _book(spot: float) -> "object":
    from research.greek_portfolio_construction.phase2.engine import Book

    days = tuple(sources.sessions(date(2019, 1, 2), date(2019, 2, 20)))
    x = Inputs("F", days, (spot,) * len(days), (spot,) * len(days), (0.0,) * len(days),
               (0.0,) * len(days), {}, {})  # fmt: skip
    e = date(2019, 2, 15)
    rows: list[dict[str, object]] = []
    for d in days:
        if d > e:
            continue
        for k, dl, px in ((9.0, -0.30, 0.10), (9.5, -0.45, 0.25), (8.5, -0.15, 0.04)):
            rows.append({"root": "F", "expiry": e, "right": "P", "strike": k, "day": d,
                         "bid": px - 0.01, "ask": px + 0.01, "mid": px, "iv": 0.3, "delta": dl,
                         "gamma": 0.0, "theta": 0.0, "vega": 0.0})  # fmt: skip
    return Book("F", pl.DataFrame(rows), x, (days[0], days[-1]))


def test_a3_a_put_expiring_otm_keeps_its_premium_less_commission() -> None:
    book = _book(10.0)
    led = PutWrite(book, Level.MID, Timing.SAME).run()  # pyright: ignore[reportArgumentType]
    gap = led.events[0]
    assert (gap["day"], gap["kind"]) == (date(2019, 1, 2), "data gap")  # Jan 18 isn't listed
    first = led.cycles[0]
    assert first.decided == date(2019, 1, 22)  # the session after January's expiry
    assert "P9@2019-02-15" in first.legs
    pnl = sum(f.get(0, 0.0) for f in led.flow)
    assert pnl == pytest.approx(0.10 * 100 - 0.65)
    assert first.requirement == pytest.approx(900.0)
    assert math.isfinite(first.stress)
    assert first.stress > 0


def test_gp25_stage_t_asks_calls_from_the_floor_to_three_steps_past_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from research.greek_portfolio_construction.phase2 import hourly, plan

    e = date(2026, 6, 26)
    monkeypatch.setattr(hourly, "held", lambda: {plan.Contract("F", e, "C", 15.5)})
    gaps = [("F", date(2026, 6, 22), e, 15.85), ("F", date(2026, 6, 23), e, 15.85)]
    wanted = hourly.basis_needs(gaps, sources.config(), date(2026, 12, 7))
    assert [n.contract.strike for n in wanted] == [16.0, 16.5, 17.0, 17.5]
    assert {(n.first, n.last, n.stage) for n in wanted} == {(date(2026, 6, 22), e, "T")}


def _calls_book(spot: float, chains: dict[date, list[tuple[float, float, float]]]) -> "object":
    """F over 2026-01-05..01-09 with calls of the given expiries: (strike, delta, mid)."""
    from research.greek_portfolio_construction.phase2.engine import Book

    days = tuple(sources.sessions(date(2026, 1, 5), date(2026, 1, 9)))
    n = len(days)
    x = Inputs("F", days, (spot,) * n, (spot,) * n, (0.0,) * n, (0.0,) * n, {}, {})
    rows: list[dict[str, object]] = []
    for d in days:
        for e, strikes in chains.items():
            for k, dl, px in strikes:
                rows.append({"root": "F", "expiry": e, "right": "C", "strike": k, "day": d,
                             "bid": px * 0.995, "ask": px * 1.005, "mid": px, "iv": 0.3,
                             "delta": dl, "gamma": 0.0, "theta": 0.0, "vega": 0.0})  # fmt: skip
    return Book("F", pl.DataFrame(rows), x, (days[0], days[-1]))


def test_e_l2_takes_the_quoted_monthly_nearest_180_days() -> None:
    from research.greek_portfolio_construction.phase2.strategies import BaselinePMCC

    june, sept = date(2026, 6, 18), date(2026, 9, 18)  # July isn't listed yet
    book = _calls_book(12.0, {june: [(10.0, 0.8, 2.5)], sept: [(10.0, 0.8, 2.9)]})
    sim = BaselinePMCC(book, Level.MID, Timing.SAME)  # pyright: ignore[reportArgumentType]
    assert sim.long_expiry(date(2026, 1, 5)) == june


def test_a4_buys_the_long_then_sells_the_weekly_short_when_e_s5_holds() -> None:
    from research.greek_portfolio_construction.phase2.strategies import BaselinePMCC

    june, week = date(2026, 6, 18), date(2026, 1, 9)
    book = _calls_book(
        12.0, {june: [(10.0, 0.8, 2.5)], week: [(12.5, 0.30, 0.10), (13.0, 0.15, 0.04)]}
    )
    led = BaselinePMCC(book, Level.MID, Timing.SAME).run()  # pyright: ignore[reportArgumentType]
    assert led.cycles[0].legs.startswith("+1C10@2026-06-18")
    # E-S5: 12.5 − 10 > 2.5 − 0.10 holds, so the week's Δ≈0.30 call is sold the same close:
    # the long's debit and commission, less the short's credit and commission
    assert led.flow[0][0] == pytest.approx(-250 - 0.65 + 10 - 0.65)


def test_a1h_sells_on_the_first_hourly_bar_that_passes_w_t1(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from research.greek_portfolio_construction.phase2.engine import Book

    days = tuple(sources.sessions(date(2026, 3, 2), date(2026, 3, 6)))
    n = len(days)
    x = Inputs("F", days, (12.0,) * n, (12.0,) * n, (0.04,) * n, (0.0,) * n, {}, {})
    e = date(2026, 3, 6)
    put = C("F", e, "P", 11.5)
    daily = pl.DataFrame(
        [
            {
                "root": "F",
                "expiry": e,
                "right": "P",
                "strike": 11.5,
                "day": d,
                "bid": 0.04,
                "ask": 0.06,
                "mid": 0.05,
                "iv": 0.4,
                "delta": -0.2,
                "gamma": 0.0,
                "theta": 0.0,
                "vega": 0.0,
            }
            for d in days
        ]
    )
    book = Book("F", daily, x, (days[0], days[-1]))
    ten = datetime(2026, 3, 2, 10, 0, tzinfo=hourlysim.ET)
    eleven = datetime(2026, 3, 2, 11, 0, tzinfo=hourlysim.ET)
    fake = hourlysim.Bars()
    fake.quotes = {days[0]: {ten: {put: (0.08, 0.12)}, eleven: {put: (0.095, 0.104)}}}
    fake.spot = {ten: 12.0, eleven: 12.0}

    def fake_bars(name: str) -> hourlysim.Bars:
        return fake

    monkeypatch.setattr(hourlysim, "bars", fake_bars)
    sim = hourlysim.HourlyWeeklyWheel(book, Level.MID, Timing.SAME)  # pyright: ignore[reportArgumentType]
    led = sim.run()
    fills = [ev for ev in led.events if ev["kind"] == "hourly fill"]
    assert len(fills) == 1
    assert "11:00" in str(fills[0]["detail"])  # the 10:00 bar's 40% spread fails W-T1
    assert led.flow[0][0] == pytest.approx(0.0995 * 100 - 0.65)


def test_gp20_b1r_accepts_the_recycles_credit_and_b1_still_needs_a_debit() -> None:
    from research.greek_portfolio_construction.phase2.strategies import Calendar, Recycled

    book = _calls_book(12.0, {date(2026, 6, 18): [(12.0, 0.5, 1.0)]})
    b1r = Recycled(book, Level.MID, Timing.SAME)  # pyright: ignore[reportArgumentType]
    b1 = Calendar(book, Level.MID, Timing.SAME)  # pyright: ignore[reportArgumentType]
    assert b1r.valid(0.45, {"recycle": True}) == (True, None)
    assert b1r.valid(0.45, {})[0] is False
    assert b1.valid(-1.20, {})[0] is True


def test_gp23_a_miss_is_parsed_back_to_its_contract_so_it_is_never_asked_again() -> None:
    from research.greek_portfolio_construction.phase2 import hourly, plan

    assert hourly.contract_of("SOFIE292602650.U^E26") == plan.Contract(
        "SOFI", date(2026, 5, 29), "C", 26.5
    )
    assert hourly.contract_of("TLTX182608850.U") == plan.Contract(
        "TLT", date(2026, 12, 18), "P", 88.5
    )
    assert hourly.contract_of("SPY.P") is None


# --- §5.3: exits fill contract by contract --------------------------------------------------------


def _pair_book(call_bid: dict[int, float | None]) -> Book:
    """F at 10 over 2019-01-02..01-11: a put P9 and a call C13 always quoted, and a call C12 whose
    bid on session i is `call_bid[i]` (None: one-sided, no mid). All expire 2019-01-11."""
    days = tuple(sources.sessions(date(2019, 1, 2), date(2019, 1, 11)))
    n = len(days)
    x = Inputs("F", days, (10.0,) * n, (10.0,) * n, (0.0,) * n, (0.0,) * n, {}, {})
    e = days[-1]
    rows: list[dict[str, object]] = []
    for i, d in enumerate(days):
        cb = call_bid.get(i, 0.04)
        pair: list[dict[str, object]] = [
            {"root": "F", "expiry": e, "right": "P", "strike": 9.0, "day": d, "bid": 0.09,
             "ask": 0.11, "mid": 0.10, "iv": 0.3, "delta": -0.2, "gamma": 0.0, "theta": 0.0,
             "vega": 0.0},
            {"root": "F", "expiry": e, "right": "C", "strike": 12.0, "day": d, "bid": cb,
             "ask": 0.06, "mid": None if cb is None else (cb + 0.06) / 2, "iv": 0.3,
             "delta": 0.1, "gamma": 0.0, "theta": 0.0, "vega": 0.0},
            {"root": "F", "expiry": e, "right": "C", "strike": 13.0, "day": d, "bid": 0.01,
             "ask": 0.03, "mid": 0.02, "iv": 0.3, "delta": 0.05, "gamma": 0.0, "theta": 0.0,
             "vega": 0.0},
        ]  # fmt: skip
        rows += pair
    return Book("F", pl.DataFrame(rows), x, (days[0], days[-1]))


def _pair_sim(book: Book, timing: Timing, close_on: int | None = 1) -> Sim:
    """Sells P9 and the C12/C13 call spread on the first session; closes all on session
    `close_on` (None: holds to expiry)."""

    class Pair(Sim):
        sid = "T"

        def rules(self, day: date) -> None:
            days = self.book.sessions
            if day == days[0]:
                e = days[-1]
                put, call, wing = C("F", e, "P", 9.0), C("F", e, "C", 12.0), C("F", e, "C", 13.0)
                self.act(day, "open", [(put, -1), (call, -1), (wing, 1)], {})
            elif close_on is not None and day == days[close_on] and self.legs:
                self.close_all(day, {"why": "test"})

        def on_fill(
            self,
            day: date,
            kind: str,
            legs: list[tuple[C, int]],
            meta: dict[str, object],
            decided: date,
        ) -> None:
            if kind == "open":
                self.begin(decided, day, 0.0, meta)
            elif not self.legs:
                self.end(day)

    return Pair(book, Level.MID, timing)


@pytest.mark.parametrize("timing", list(Timing))
def test_s5_3_an_exit_fills_each_quoted_side_and_retries_the_other(timing: Timing) -> None:
    # the exit fills on session 1 (same-close) or 2 (next-session; the entry filled on 1), and
    # C12 has no bid, so no mid, from then to session 3: only the put side can close; the C13
    # wing, though quoted, waits with its side
    put_closed = 1 if timing is Timing.SAME else 2
    sim = _pair_sim(_pair_book(dict.fromkeys(range(put_closed, 4))), timing)
    led = sim.run()
    days = led.days
    assert led.flow[put_closed][0] == pytest.approx(-(0.10 * 100) - 0.65)
    assert led.flow[4][0] == pytest.approx(-(0.05 * 100) + 0.02 * 100 - 2 * 0.65)
    assert led.cycles[0].end == days[4]


def test_s5_3_a_retried_exit_whose_leg_expires_worthless_still_ends_the_cycle() -> None:
    days = tuple(sources.sessions(date(2019, 1, 2), date(2019, 1, 11)))
    sim = _pair_sim(_pair_book(dict.fromkeys(range(2, len(days)))), Timing.NEXT)
    led = sim.run()
    assert led.cycles[0].end == days[-1]  # the calls expire OTM with their exit still pending


def test_x_c3_a_spread_whose_short_put_is_assigned_early_exits_what_remains() -> None:
    from research.greek_portfolio_construction.phase2.engine import Leg
    from research.greek_portfolio_construction.phase2.strategies import Condor, Hedge

    book = _pair_book({})
    day = date(2019, 1, 7)
    e = date(2019, 1, 11)
    short, long = C("F", e, "P", 10.0), C("F", e, "P", 9.0)
    for cls in (Condor, Hedge):
        sim = cls(book, Level.MID, Timing.SAME)  # pyright: ignore[reportArgumentType]
        sim.legs = [Leg(long, 1, day, 0.05, 0.05)]
        sim.on_assigned(day, Leg(short, -1, day, 0.10, 0.10))
        sim.rules(day)
        assert not sim.legs, cls.__name__  # the long is sold at this close


def test_gp23_an_exit_never_prices_outside_the_held_payoff() -> None:
    from research.greek_portfolio_construction.phase2.strategies import PutSpread, payoff_range

    e = date(2021, 2, 19)
    short, long = C("XSP", e, "P", 357.0), C("XSP", e, "P", 355.0)
    assert payoff_range([(short, -1), (long, 1)]) == (-2.0, 0.0)
    assert payoff_range([(short, -1), (C("XSP", e, "C", 360.0), -1)]) == (-math.inf, 0.0)
    # a same-strike calendar can't be worth less than nothing; there's no cap on what it's worth
    front, back = C("XLF", date(2024, 3, 15), "C", 40.0), C("XLF", date(2024, 5, 17), "C", 40.0)
    assert payoff_range([(front, -1), (back, 1)]) == (0.0, math.inf)
    sim = PutSpread(_pair_book({}), Level.MID, Timing.SAME)  # pyright: ignore[reportArgumentType]
    closing = [(short, 1), (long, -1)]
    # 2021-01-27's quotes: the long's 5.13/11.50 puts its mid above the short's, a closing credit
    # of +1.26 at mid; at natural the close costs 2.17, more than the 2.00 width can owe
    quotes = [quote(6.81, 7.30), quote(5.13, 11.50)]
    assert sim.close_level(closing, quotes) is None
    assert sim.close_level(closing, [quote(6.81, 7.30), quote(5.13, 5.40)]) is Level.MID
    wide = [quote(6.81, 7.30), quote(4.80, 6.40)]  # closing at mid costs 1.46 of the 2.00
    assert sim.close_level(closing, wide) is Level.MID


def test_s5_2_marks_outside_the_positions_possible_values_are_stale() -> None:
    from research.greek_portfolio_construction.phase2.engine import payoff_range

    book = _pair_book({})
    days = book.sessions
    # session 3: C12 quoted 0.05/4.25, a mid of 2.15, so the $1-wide call spread would owe $2.13
    book.quotes[C("F", days[-1], "C", 12.0)][days[3]] = quote(0.05, 4.25)
    led = _pair_sim(book, Timing.SAME, close_on=None).run()
    assert led.value[3] == pytest.approx(led.value[2])  # the last valid marks carry
    assert led.stale[3] == 2  # the call side; the put side marks at its own valid mid
    assert led.value[4] == pytest.approx(-(0.10 + 0.05 - 0.02) * 100)
    assert payoff_range([(C("F", days[-1], "C", 12.0), -1), (C("F", days[-1], "C", 13.0), 1)]) == (
        -1.0,
        0.0,
    )


def test_s6_5_two_idle_sleeves_earning_cash_have_no_correlation() -> None:
    days = list(sources.sessions(date(2020, 1, 2), date(2020, 1, 31)))
    idle_a, idle_b, active = account.Path(), account.Path(), account.Path()
    for p, scale in ((idle_a, 1.0), (idle_b, 2.0)):
        p.days = days
        p.interest = [0.0] + [0.05 * scale * (b - a).days for a, b in pairwise(days)]
        p.equity = list(np.cumsum(p.interest) + 1000 * scale)
    active.days = days
    active.interest = [0.0] * len(days)
    active.equity = [1000 + 10 * math.sin(k) for k in range(len(days))]
    lo, hi = days[0], days[-1]
    assert portfolios._corr(idle_a, idle_b, lo, hi)["daily"] is None  # pyright: ignore[reportPrivateUsage]
    assert portfolios._corr(idle_a, active, lo, hi)["daily"] is None  # pyright: ignore[reportPrivateUsage]


# --- GP-23 §6: the band's edge ------------------------------------------------------------------

DAY, FEB = date(2019, 1, 22), date(2019, 2, 15)


def _put_book(puts: "Puts") -> Book:
    """Spot 100 over 2019-01-22..25, February's puts: strike → (delta, IV, bid; None: no bid on
    2019-01-22, so cached but unquoted that day)."""
    days = tuple(sources.sessions(DAY, date(2019, 1, 25)))
    n = len(days)
    x = Inputs("SPY", days, (100.0,) * n, (100.0,) * n, (0.0,) * n, (0.0,) * n, {}, {})
    rows: list[dict[str, object]] = []
    for d in days:
        for k, (dl, iv, bid) in puts.items():
            b = bid if d == DAY else 0.40
            rows.append({"root": "SPY", "expiry": FEB, "right": "P", "strike": k, "day": d,
                         "bid": b, "ask": 0.60, "mid": None if b is None else (b + 0.60) / 2,
                         "iv": None if b is None else iv, "delta": None if b is None else dl,
                         "gamma": 0.0, "theta": 0.0, "vega": 0.0})  # fmt: skip
    return Book("SPY", pl.DataFrame(rows), x, (days[0], days[-1]))


Puts = dict[float, tuple[float, float, float | None]]


def _spread_side(book: Book) -> tuple[tuple[C, C, float] | None, list[tuple[str, str]]]:
    from research.greek_portfolio_construction.phase2.strategies import PutSpread

    sim = PutSpread(book, Level.MID, Timing.SAME)  # pyright: ignore[reportArgumentType]
    got = sim.side(DAY, FEB, "P")
    return got, [(str(e["kind"]), str(e["detail"])) for e in sim.ledger.events]


CHAIN: Puts = {99.0: (-0.35, 0.2, 0.40), 98.0: (-0.28, 0.2, 0.40), 97.0: (-0.20, 0.2, 0.40),
         96.0: (-0.15, 0.2, 0.40), 95.0: (-0.10, 0.2, 0.40)}  # fmt: skip


def test_s3_4_the_wing_is_one_width_past_the_short() -> None:
    got, events = _spread_side(_put_book(CHAIN))
    assert got is not None
    short, wing, width = got
    assert (short.strike, wing.strike, width) == (97.0, 95.0, 2.0)  # 1.5% of 100, two $1 steps
    assert events == []


def test_gp23_a_wing_past_what_was_asked_is_a_gap_not_a_narrower_spread() -> None:
    got, events = _spread_side(_put_book({k: v for k, v in CHAIN.items() if k != 95.0}))
    assert got is None
    assert events == [("beyond the band", "P wing 95 past what was asked")]


def test_gp23_a_wing_asked_but_unquoted_that_day_is_a_gap() -> None:
    got, events = _spread_side(_put_book({**CHAIN, 95.0: (-0.10, 0.2, None)}))
    assert got is None
    assert events == [("data gap", "no selectable P wing 95 for 2019-02-15")]


def test_gp23_a_delta_pick_at_the_bands_edge_is_a_gap_when_the_next_strike_is_nearer() -> None:
    from research.greek_portfolio_construction.phase2.engine import by_delta, past_edge

    # 97 is the band's lowest strike at Δ −0.26; 96, never asked, prices near −0.21 at 97's IV
    edge: Puts = {99.0: (-0.40, 0.2, 0.40), 98.0: (-0.32, 0.2, 0.40), 97.0: (-0.26, 0.2, 0.40)}
    book = _put_book(edge)
    c = by_delta(book, DAY, FEB, "P", 0.20)
    assert c == C("SPY", FEB, "P", 97.0)
    assert c is not None
    assert past_edge(book, DAY, c, 0.20)
    # asked (cached) but unquoted that day, 96 isn't selectable: 97 is the rule's contract
    book = _put_book({**edge, 96.0: (-0.21, 0.2, None)})
    assert not past_edge(book, DAY, C("SPY", FEB, "P", 97.0), 0.20)
    # nearer on the estimate is required: at Δ −0.205, the edge itself is the nearest
    book = _put_book({**edge, 97.0: (-0.205, 0.2, 0.40)})
    assert not past_edge(book, DAY, C("SPY", FEB, "P", 97.0), 0.20)


def test_s6_5_idle_sleeves_clipped_to_common_sessions_have_no_correlation() -> None:
    # K1's thirds idle in cash, clipped to the sessions every component shares: a session another
    # component lacks still earned its interest, which carries into the next kept session
    days = list(sources.sessions(date(2020, 1, 2), date(2020, 3, 31)))
    sleeves = [account.Path(), account.Path()]
    for p in sleeves:
        p.days = days
        p.interest = [0.0] + [2333.33 * 0.0153 * (b - a).days / 365 for a, b in pairwise(days)]
        p.equity = list(np.cumsum(p.interest) + 2333.33)
        p.committed = p.units = p.delta_shares = [0.0] * len(days)  # pyright: ignore[reportAttributeAccessIssue]
    common = [d for k, d in enumerate(days) if k % 7 != 3]
    a, b = (portfolios._clip(p, common) for p in sleeves)  # pyright: ignore[reportPrivateUsage]
    got = portfolios._corr(a, b, common[0], common[-1])  # pyright: ignore[reportPrivateUsage]
    assert (got["daily"], got["weekly"]) == (None, None)
    assert sum(a.interest) == pytest.approx(sum(sleeves[0].interest))


def test_s6_5_returns_that_are_only_rounding_noise_have_no_correlation() -> None:
    # K1's idle thirds: equity built by repeated addition leaves ±2.2e-16 returns, the same in both
    noise = np.array([2.220446049250313e-16, -2.220446049250313e-16, 0.0, 0.0, 1.1e-16])
    assert portfolios._pearson(noise, noise.copy()) is None  # pyright: ignore[reportPrivateUsage]
    real = np.array([0.01, -0.02, 0.005, 0.0, 0.012])
    assert portfolios._pearson(real, real * 2) == pytest.approx(1.0)  # pyright: ignore[reportPrivateUsage]
