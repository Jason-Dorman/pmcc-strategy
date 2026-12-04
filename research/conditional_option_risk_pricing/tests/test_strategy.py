"""SPEC §5 as amended by CR-17: the nearest executable pair."""

from datetime import date

from research.conditional_option_risk_pricing import strategy as st
from research.conditional_option_risk_pricing.spread_pricing import Kind, Quote, Right

DAY = date(2022, 1, 10)


def _chain(puts: dict[float, Quote], calls: dict[float, Quote]) -> st.Chain:
    rics: dict[tuple[Right, float], str] = {}
    quotes: dict[tuple[Right, float], dict[date, Quote]] = {}
    for right, strikes in ((Right.PUT, puts), (Right.CALL, calls)):
        for k, q in strikes.items():
            rics[(right, k)] = f"{right.value}{k:g}"
            quotes[(right, k)] = {DAY: q}
    return st.Chain(date(2022, 2, 7), rics, quotes)


GOOD = Quote(1.0, 1.1)


def test_cr17_skips_a_nearer_strike_whose_wing_isnt_listed() -> None:
    # The call target is 4812: 4810 is nearest, but 4860 isn't listed; 4800's wing 4850 is.
    chain = _chain({}, {4800.0: Quote(3.0, 3.2), 4810.0: GOOD, 4850.0: GOOD})
    assert st.nearest_pair(chain, Right.CALL, 4812.0, 50.0, DAY) == 4800.0


def test_cr17_skips_a_pair_whose_wing_has_no_bid() -> None:
    chain = _chain({270.0: Quote(2.0, 2.1), 265.0: Quote(0.0, 0.2), 269.0: Quote(1.8, 1.9),
                    264.0: Quote(0.9, 1.0)}, {})  # fmt: skip
    assert st.nearest_pair(chain, Right.PUT, 270.2, 5.0, DAY) == 269.0


def test_cr17_a_tie_goes_farther_out_of_the_money() -> None:
    puts = {k: GOOD for k in (395.0, 400.0, 405.0, 410.0)}
    assert st.nearest_pair(_chain(puts, {}), Right.PUT, 402.5, 5.0, DAY) == 400.0
    calls = {k: GOOD for k in (395.0, 400.0, 405.0, 410.0)}
    assert st.nearest_pair(_chain({}, calls), Right.CALL, 402.5, 5.0, DAY) == 405.0


def test_cr17_no_pair_leaves_both_of_that_sides_candidates_out() -> None:
    chain = _chain({400.0: GOOD}, {})
    week = st.build_week(chain, 410.0, 10.0, 0.75, 5.0, DAY, 1.0)
    assert week.missing[Kind.BULL_PUT_CREDIT.value] == "no executable pair"
    assert week.missing[Kind.BEAR_PUT_DEBIT.value] == "no executable pair"
    assert week.candidates == ()
