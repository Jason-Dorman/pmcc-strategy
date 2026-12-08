"""`config.yaml`, typed (SPEC §4 to §9): every assumption read from one place."""

from dataclasses import dataclass
from datetime import date
from functools import cache
from pathlib import Path
from typing import Any, final

import yaml

HERE = Path(__file__).resolve().parent
CONFIG = HERE / "config.yaml"


@final
@dataclass(frozen=True, slots=True)
class Margin:
    stock_initial: float
    stock_maintenance: float
    naked_equity: float
    naked_index: float
    naked_minimum: float
    leaps_months: int
    leaps_requirement: float
    account_minimum: float
    interest_apr: float


@final
@dataclass(frozen=True, slots=True)
class Accounts:
    sleeve: float
    core: float
    core_beta: float
    equity_combined: float
    allocations: tuple[tuple[float, float], ...] = ()  # (core, sleeve): Phase 2's amendment

    def excess_equity(self, maintenance: float, core: float | None = None) -> float:
        """Holding capacity in C: combined equity less the core's maintenance (SPEC §8)."""
        return self.equity_combined - maintenance * (self.core if core is None else core)

    def initial_capacity(self, initial: float, core: float | None = None) -> float:
        """Opening capacity in C: combined equity less the core's Reg T initial requirement
        (Phase 2 SPEC §2, P1-3)."""
        return self.equity_combined - initial * (self.core if core is None else core)


@final
@dataclass(frozen=True, slots=True)
class Targets:
    short_delta: float
    condor_delta: float
    wing_delta: float
    leap_delta: float
    diagonal_long_delta: float
    debit_long_delta: float
    hedge_long_delta: float
    hedge_short_delta: float
    hedge_names: tuple[str, ...]


@final
@dataclass(frozen=True, slots=True)
class Config:
    raw: dict[str, Any]
    margin: Margin
    accounts: Accounts
    targets: Targets
    per_contract: float
    tenors: dict[str, int]
    leap_min_days: int
    shocks: tuple[tuple[float, float], ...]
    term_shocks: tuple[tuple[str, float, float, float], ...]
    stress_vol_floor: float
    market_moves: tuple[float, ...]
    min_open_interest: float
    max_friction_share: float
    risk_budgets: tuple[float, ...]

    def section(self, key: str) -> dict[str, Any]:
        return self.raw[key]


def _dates(values: list[Any]) -> tuple[date, ...]:
    return tuple(v if isinstance(v, date) else date.fromisoformat(str(v)) for v in values)


def expiries(raw: dict[str, Any], kind: str) -> tuple[date, ...]:
    return _dates(raw["expiries"][kind])


@cache
def load(path: Path = CONFIG) -> Config:
    raw: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    s = raw["structures"]
    return Config(
        raw=raw,
        margin=Margin(**raw["margin"]),
        accounts=Accounts(
            **{k: v for k, v in raw["accounts"].items() if k != "allocations"},
            allocations=tuple(
                (float(c), float(s)) for c, s in raw["accounts"].get("allocations", [])
            ),
        ),
        targets=Targets(
            **{k: float(v) for k, v in s.items() if k != "hedge_names"},
            hedge_names=tuple(str(n) for n in s["hedge_names"]),
        ),
        per_contract=float(raw["costs"]["per_contract"]),
        tenors={k: int(v) for k, v in raw["tenors"].items()},
        leap_min_days=int(raw["leap_min_days"]),
        shocks=tuple((float(m), float(v)) for m, v in raw["stress"]["shocks"]),
        term_shocks=tuple(
            (str(lab), float(m), float(f), float(b))
            for lab, m, f, b in raw["stress"]["term_shocks"]
        ),
        stress_vol_floor=float(raw["stress"]["vol_floor"]),
        market_moves=tuple(float(m) for m in raw["stress"]["market_moves"]),
        min_open_interest=float(raw["groups"]["min_open_interest"]),
        max_friction_share=float(raw["groups"]["max_friction_share"]),
        risk_budgets=tuple(float(b) for b in raw["groups"]["risk_budgets"]),
    )
