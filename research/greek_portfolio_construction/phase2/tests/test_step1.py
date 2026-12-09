"""GP-23 §4, step 1: what it asks, under which root, and what it reuses. No network."""

from datetime import date

import polars as pl
import pytest

from research.greek_portfolio_construction.phase2 import step1 as s1

TODAY = date(2026, 12, 8)


def test_gp23_a_contract_open_across_the_spinoff_is_asked_under_the_adjusted_root() -> None:
    assert s1.root_for("T", date(2022, 3, 21), date(2022, 4, 14)) == "T1"
    assert s1.root_for("PFE", date(2020, 10, 19), date(2020, 12, 18)) == "PFE1"


def test_gp23_after_the_exdate_only_the_standard_root_is_asked() -> None:
    assert s1.root_for("T", date(2022, 4, 11), date(2022, 5, 20)) == "T"
    assert s1.root_for("T", date(2022, 3, 21), date(2022, 4, 8)) == "T"
    assert s1.root_for("F", date(2022, 3, 21), date(2022, 4, 14)) == "F"


def test_gp23_adjusted_and_standard_contracts_are_different_keys_and_rics() -> None:
    old = s1.Key("T", "T1", date(2022, 5, 20), "C", 25.0)
    new = s1.Key("T", "T", date(2022, 5, 20), "C", 25.0)
    assert old != new
    assert s1.ric(old, TODAY) == "T1E202202500.U^E22"
    assert s1.ric(new, TODAY) == "TE202202500.U^E22"


def test_gp23_reuse_takes_held_standard_contracts_only() -> None:
    std = s1.Key("F", "F", date(2019, 2, 15), "P", 9.0)
    adj = s1.Key("T", "T1", date(2022, 5, 20), "C", 25.0)
    needs = {
        std: s1.Need(std, date(2019, 1, 22), date(2019, 2, 15), {"M30P"}),
        adj: s1.Need(adj, date(2022, 3, 21), date(2022, 5, 20), {"M30C"}),
    }
    cached = pl.DataFrame(
        {
            "name": ["F", "T"],
            "expiry": [date(2019, 2, 15), date(2022, 5, 20)],
            "right": ["P", "C"],
            "strike": [9.0, 25.0],
            "first_day": [date(2019, 1, 2), date(2022, 3, 1)],
            "last_day": [date(2019, 2, 15), date(2022, 5, 20)],
        }
    )
    asked, reused = s1.split_reused(needs, cached, date(2026, 12, 3))
    assert reused == {std}
    assert set(asked) == {adj}


def test_gp23_one_window_per_year_root_and_expiry() -> None:
    a = s1.Key("SPY", "SPY", date(2019, 3, 15), "P", 270.0)
    b = s1.Key("SPY", "SPY", date(2019, 3, 15), "C", 280.0)
    needs = {
        a: s1.Need(a, date(2019, 2, 19), date(2019, 3, 15), {"M30P"}),
        b: s1.Need(b, date(2018, 12, 24), date(2019, 3, 15), {"Q90"}),
    }
    assert sorted(s1.windows(needs)) == [
        (2018, "SPY", date(2019, 3, 15)),
        (2019, "SPY", date(2019, 3, 15)),
    ]


def test_gp26_steps_2_and_3_reuse_phase_2s_pulls_and_never_reask_a_miss(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    e = date(2020, 1, 17)
    k = {s: s1.Key("F", "F", e, "C", s) for s in (10.0, 11.0, 12.0)}
    needs = {key: s1.Need(key, date(2019, 3, 1), e, {"L180"}) for key in k.values()}
    held = pl.DataFrame(
        {"name": ["F"], "expiry": [e], "right": ["C"], "strike": [10.0],
         "first_day": [date(2019, 2, 1)], "last_day": [e]}
    )  # fmt: skip
    empty = held.clear()

    def fake_needs(cfg: object, stages: object) -> dict[s1.Key, s1.Need]:
        return needs

    def fake_index(names: object) -> pl.DataFrame:
        return empty

    def fake_held(names: object) -> tuple[pl.DataFrame, set[s1.Key]]:
        return held, {k[11.0]}

    monkeypatch.setattr(s1, "needs", fake_needs)
    monkeypatch.setattr(s1.sources, "cached_index", fake_index)
    monkeypatch.setattr(s1, "gpc2_held", fake_held)
    cfg: dict[str, object] = {"window": {"data_end": date(2026, 12, 3)}}
    _, asked, reused = s1.to_ask("step2", cfg)
    assert reused == {k[10.0]}  # step 1 already holds it
    assert set(asked) == {k[12.0]}  # 11.0 was asked before and missed
    _, asked1, _ = s1.to_ask("step1", cfg)
    assert set(asked1) == set(k.values())  # step 1 itself reuses only ORD and CORP
