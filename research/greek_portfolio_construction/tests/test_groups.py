"""SPEC §9's groups (GP-05): every row lands in one group, with its reason."""

from typing import Any

from research.greek_portfolio_construction.report import group
from research.greek_portfolio_construction.settings import load


def _row(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "req_a": 400.0,
        "req_b": 400.0,
        "req_c": 400.0,
        "assignment_cash": 0.0,
        "min_leg_oi": 5000.0,
        "friction_share": 0.10,
        "max_loss_unbounded": False,
    }
    return base | over


def test_s09_a_small_liquid_spread_is_executable_now() -> None:
    grp, _, fits = group(_row(), load())
    assert grp == "potentially executable now"
    assert fits == {"fits_a": True, "fits_b": True, "fits_c": True}


def test_thin_open_interest_or_heavy_friction_asks_for_more_evidence() -> None:
    grp, why, _ = group(_row(min_leg_oi=40.0), load())
    assert grp == "worth investigating with additional evidence"
    assert "open interest is 40" in why
    grp, why, _ = group(_row(friction_share=0.60), load())
    assert "60% of the payoff" in why


def test_s01_a_spy_put_fits_only_with_the_core_as_collateral() -> None:
    row = _row(req_a=69_500.0, req_b=14_000.0, req_c=14_000.0 - 4_000, assignment_cash=70_000.0)
    grp, why, fits = group(row, load())
    assert grp == "potentially suitable at higher capital"
    assert "A needs $69,500 cash-secured" in why
    assert "B needs $14,000 at Reg T" in why
    assert "assignment needs $70,000" in why
    assert fits == {"fits_a": False, "fits_b": False, "fits_c": True}


def test_s13_a_strangle_beyond_the_sleeve_is_not_called_cash_secured() -> None:
    row = _row(req_a=None, req_b=4_800.0, req_c=4_800.0, assignment_cash=32_500.0)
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
        req_a=None, req_b=900.0, req_c=900.0, assignment_cash=1_200.0, max_loss_unbounded=True
    )
    grp, why, _ = group(row, load())
    assert grp == "worth investigating with additional evidence"
    assert "undefined risk" in why
