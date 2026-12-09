"""SPEC §9's groups (GP-05): every row lands in one group, with its reason."""

from typing import Any

from research.greek_portfolio_construction.report import allocation_fits, fits, group
from research.greek_portfolio_construction.settings import load


def _row(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "req_a": 400.0,
        "req_b": 400.0,
        "req_c": 400.0,
        "assignment_cash": 0.0,
        "net_settlement": 0.0,
        "max_loss": 400.0,
        "maint_c_entry": 0.0,
        "min_leg_oi": 5000.0,
        "friction_share": 0.10,
        "max_loss_unbounded": False,
    }
    return base | over


def test_s09_a_small_liquid_spread_is_executable_now() -> None:
    grp, _, fit = group(_row(), load())
    assert grp == "potentially executable now"
    assert (fit["fits_a"], fit["fits_b"], fit["fits_c"]) == (True, True, True)


def test_thin_open_interest_or_heavy_friction_asks_for_more_evidence() -> None:
    grp, why, _ = group(_row(min_leg_oi=40.0), load())
    assert grp == "worth investigating with additional evidence"
    assert "open interest is 40" in why
    grp, why, _ = group(_row(friction_share=0.60), load())
    assert "60% of the payoff" in why


def test_s01_a_spy_put_fits_only_with_the_core_as_collateral() -> None:
    row = _row(
        req_a=69_500.0,
        req_b=8_000.0,
        req_c=8_000.0,
        assignment_cash=70_000.0,
        net_settlement=70_000.0,
        max_loss=69_500.0,
    )
    grp, why, fit = group(row, load())
    assert grp == "potentially suitable at higher capital"
    assert "A needs $69,500 cash-secured" in why
    assert "B needs $8,000 at Reg T" in why
    assert "settling an assignment needs $70,000" in why
    assert (fit["fits_a"], fit["fits_b"], fit["fits_c"]) == (False, False, True)


def test_s13_a_strangle_beyond_the_sleeve_is_not_called_cash_secured() -> None:
    row = _row(
        req_a=None,
        req_b=4_800.0,
        req_c=4_800.0,
        assignment_cash=32_500.0,
        net_settlement=32_500.0,
        max_loss=None,
        max_loss_unbounded=True,
    )
    grp, why, _ = group(row, load())
    assert grp == "potentially suitable at higher capital"
    assert why.startswith("not permitted in A; B needs $4,800 at Reg T")
    assert "cash-secured" not in why


def test_s04_a_debit_above_every_scenario_is_structurally_unsuitable() -> None:
    grp, why, _ = group(_row(req_a=15_000.0, req_b=15_000.0, req_c=15_000.0), load())
    assert grp == "structurally unsuitable"
    assert "$15,000" in why


def test_s13_an_undefined_risk_strangle_is_never_executable_now() -> None:
    row = _row(
        req_a=None,
        req_b=900.0,
        req_c=900.0,
        assignment_cash=1_200.0,
        net_settlement=1_200.0,
        max_loss=None,
        max_loss_unbounded=True,
    )
    grp, why, _ = group(row, load())
    assert grp == "worth investigating with additional evidence"
    assert "undefined risk" in why


def test_gp23_gross_assignment_is_an_operational_flag_not_a_fit() -> None:
    """A $400 put spread on a $60 stock: an early assignment needs $6,000 gross, but exercising
    the long put settles it, so its fit rests on the $400 maximum loss and requirement. It fits
    A and B, and both flag the temporary debit an assignment would need (PO, GP-23 §1)."""
    row = _row(assignment_cash=6_000.0, net_settlement=400.0)
    grp, why, fit = group(row, load())
    assert (fit["fits_a"], fit["fits_b"]) == (True, True)
    assert (fit["fits_a_temp_debit"], fit["fits_b_temp_debit"]) == (True, True)
    assert grp == "potentially executable now"
    assert "temporary debit" in why
    assert "$6,000" in why


def test_gp23_a_hedge_covered_at_a_higher_strike_needs_no_settlement_cash() -> None:
    row = _row(assignment_cash=62_500.0, net_settlement=0.0)
    grp, _, fit = group(row, load())
    assert grp == "potentially executable now"
    assert fit["fits_a_temp_debit"]


def test_gp23_an_unprotected_short_put_still_needs_its_strike_in_cash() -> None:
    """A naked put whose margin fits the sleeve still can't settle an assignment from it."""
    row = _row(req_a=5_900.0, req_b=900.0, assignment_cash=6_000.0, net_settlement=6_000.0)
    grp, why, fit = group(row, load())
    assert (fit["fits_a"], fit["fits_b"]) == (False, False)
    assert not fit["fits_a_temp_debit"]
    assert not fit["fits_b_temp_debit"]
    assert grp == "potentially suitable at higher capital"
    assert "settling an assignment needs $6,000" in why


def test_gp23_a_bounded_max_loss_above_the_sleeve_does_not_fit() -> None:
    row = _row(max_loss=3_500.0, family="credit spread")
    _, why, fit = group(row, load())
    assert (fit["fits_a"], fit["fits_b"]) == (False, False)
    assert "maximum loss is $3,500" in why


def test_gp23_fit_rests_on_loss_collateral_and_net_settlement_alike_in_a_and_b() -> None:
    cfg = load()
    for over in ({"max_loss": 3_001.0}, {"net_settlement": 3_001.0}, {"req_a": 3_001.0}):
        f = fits(_row(family="iron condor", **over), cfg, 11_000.0, 3_000.0)
        assert not f["fits_a"], over
    for over in ({"max_loss": 3_001.0}, {"net_settlement": 3_001.0}, {"req_b": 3_001.0}):
        f = fits(_row(family="iron condor", **over), cfg, 11_000.0, 3_000.0)
        assert not f["fits_b"], over


def test_gp23_a_cash_settled_naked_put_is_bounded_by_its_margin_not_the_index_at_zero() -> None:
    """XSP's short put: $68,000 if the index went to zero, but no delivery and a Reg T margin
    that fits a $11,000 sleeve. The maximum loss gates defined risk only."""
    row = _row(family="cash-secured put", req_a=67_900.0, req_b=9_800.0, max_loss=67_900.0)
    assert fits(row, load(), 3_000.0, 11_000.0)["fits_b"]


def test_p1_3_c_opens_on_initial_buying_power_and_holds_on_maintenance_excess() -> None:
    cfg = load()
    # $14,000 − 50% × $11,000 = $8,500 to open; $14,000 − 30% × $11,000 = $10,700 to hold
    assert fits(_row(req_c=8_500.0), cfg, 11_000.0, 3_000.0)["fits_c_open"]
    assert not fits(_row(req_c=8_600.0), cfg, 11_000.0, 3_000.0)["fits_c_open"]
    assert fits(_row(maint_c_entry=10_700.0), cfg, 11_000.0, 3_000.0)["fits_c_hold"]
    assert not fits(_row(maint_c_entry=10_800.0), cfg, 11_000.0, 3_000.0)["fits_c"]


def test_p1_3_every_allocation_is_reported() -> None:
    out = allocation_fits(_row(req_a=4_000.0, req_b=4_000.0, req_c=4_000.0), load())
    assert out["alloc_11_3_ab"] is False
    assert out["alloc_9_5_ab"] is True
    assert out["alloc_3_11_c"] is True
    assert len(out) == 10
