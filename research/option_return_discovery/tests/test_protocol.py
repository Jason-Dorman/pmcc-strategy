"""SPEC §6-§7's protocol guards (ORD-07, ORD-08): the unit table's completeness, voiding a
validation run that saw no data, and the gate's profit factor when no trade lost."""

import json
from datetime import date
from pathlib import Path

import polars as pl
import pytest

from research.option_return_discovery import discovery, run


def _ledger(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, rows: dict[str, dict[str, object]]
) -> None:
    path = tmp_path / "ledger.json"
    path.write_text(json.dumps(rows), encoding="utf-8")
    monkeypatch.setattr(run, "LEDGER", path)


def _row(cid: str, trades: int, members: list[str] | None = None) -> dict[str, object]:
    params = {"members": members} if members else {}
    return {
        "id": cid,
        "params": params,
        "dev": {"net": 1.0},
        "val": {"net": 0.0, "trades": trades},
        "val_at": "t0",
        "gate": False,
    }


def test_ord07_void_sets_aside_a_run_without_trades(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _ledger(tmp_path, monkeypatch, {"C1": _row("C1", 0)})
    run.void_validation("C1", "fault")
    row = run.load_ledger()["C1"]
    assert row["val"] is None
    assert row["val_void"][0]["reason"] == "fault"
    assert row["val_void"][0]["val"]["trades"] == 0


def test_ord07_void_refuses_a_run_that_traded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _ledger(tmp_path, monkeypatch, {"C1": _row("C1", 5)})
    with pytest.raises(ValueError, match="stands"):
        run.void_validation("C1", "fault")


def test_ord07_void_allows_a_portfolio_whose_member_was_voided(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _ledger(
        tmp_path,
        monkeypatch,
        {"C1": _row("C1", 0), "C2": _row("C2", 5), "P": _row("P", 5, ["C1", "C2"])},
    )
    with pytest.raises(ValueError, match="stands"):
        run.void_validation("P", "fault")
    run.void_validation("C1", "fault")
    run.void_validation("P", "fault")
    assert run.load_ledger()["P"]["val"] is None


def test_ord08_gate_reads_no_losing_trade_as_infinite_profit_factor() -> None:
    row = {
        "dev": {"net": 1.0},
        "val": {"net": 1.0, "sharpe": 1.0, "profit_factor": None, "trades": 3, "win_rate": 1.0},
    }
    assert run.passes_gate(row)
    row["val"]["win_rate"] = 0.5
    assert not run.passes_gate(row)
    row["val"] |= {"trades": 0, "win_rate": None}
    assert not run.passes_gate(row)


def _cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, years: list[int]) -> Path:
    panel = tmp_path / "fam"
    panel.mkdir()
    for y in years:
        (panel / f"{y}.parquet").write_bytes(b"")

    def files(family: str) -> list[Path]:
        return sorted((tmp_path / family).glob("*.parquet"))

    monkeypatch.setattr(discovery, "panel_files", files)
    monkeypatch.setattr(discovery, "DERIVED", tmp_path / "derived")
    return tmp_path / "derived"


def test_ord07_units_refuses_a_table_missing_panel_years(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    derived = _cache(tmp_path, monkeypatch, [2018, 2019, 2020])
    derived.mkdir()
    pl.DataFrame({"decision": [date(2018, 1, 5), date(2019, 1, 4)]}).write_parquet(
        derived / "fam_units.parquet"
    )
    with pytest.raises(RuntimeError, match=r"lacks \[2020\]"):
        discovery.units("fam")


def test_ord07_units_refuses_to_build_from_a_panel_with_a_gap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _cache(tmp_path, monkeypatch, [2018, 2020])
    with pytest.raises(RuntimeError, match=r"lacks \[2019\]"):
        discovery.units("fam")
