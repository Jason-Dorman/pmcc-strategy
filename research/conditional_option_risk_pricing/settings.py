"""`config.yaml`, read into typed settings. Every threshold the research uses comes from here."""

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, final

import yaml

CONFIG = Path(__file__).with_name("config.yaml")


@final
@dataclass(frozen=True, slots=True)
class ModelSettings:
    ewma_lambda: float
    ewma_init_returns: int
    lookback_years: int
    minimum_years: int
    moving_average_sessions: int
    shrinkage: int


@final
@dataclass(frozen=True, slots=True)
class TradeSettings:
    dte_min: int
    dte_max: int
    dte_target: int
    strike_move_multiple: float
    min_return_on_risk: float
    min_expected_profit: float
    fee_per_leg: float
    max_new_per_evaluation: int
    max_concurrent: int


@final
@dataclass(frozen=True, slots=True)
class PullSettings:
    """How the pull spells and bands an instrument's strikes (CR-13)."""

    root: str
    tenths: bool
    lower_month: bool
    strike_step: float
    band_pad: float
    atm_round: float


@final
@dataclass(frozen=True, slots=True)
class Instrument:
    name: str
    spot_ric: str
    multiplier: float
    width: float
    base_account: int
    sensitivity_accounts: tuple[int, ...]
    pull: PullSettings

    @property
    def accounts(self) -> tuple[int, ...]:
        return (self.base_account, *self.sensitivity_accounts)


@final
@dataclass(frozen=True, slots=True)
class Risk:
    name: str
    position: float
    aggregate: float


@final
@dataclass(frozen=True, slots=True)
class Period:
    name: str
    start: date
    end: date


@final
@dataclass(frozen=True, slots=True)
class StressSettings:
    cost_multiple: float
    adverse_premium_slippage: float
    outliers_removed: int


@final
@dataclass(frozen=True, slots=True)
class BootstrapSettings:
    draws: int
    seed: int
    confidence: float


@final
@dataclass(frozen=True, slots=True)
class Settings:
    model: ModelSettings
    trade: TradeSettings
    instruments: dict[str, Instrument]
    risks: dict[str, Risk]
    selection_risk: str
    periods: tuple[Period, ...]
    stress: StressSettings
    bootstrap: BootstrapSettings
    score_buckets: tuple[float, ...]

    def period(self, name: str) -> Period:
        return next(p for p in self.periods if p.name == name)


def load(path: Path = CONFIG) -> Settings:
    raw: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    instruments = {
        name: Instrument(
            name,
            str(v["spot_ric"]),
            float(v["multiplier"]),
            float(v["width"]),
            int(v["base_account"]),
            tuple(int(a) for a in v["sensitivity_accounts"]),
            PullSettings(**v["pull"]),
        )
        for name, v in raw["instruments"].items()
    }
    risks = {
        name: Risk(name, float(v["position"]), float(v["aggregate"]))
        for name, v in raw["risk"].items()
    }
    periods = tuple(
        Period(name, date.fromisoformat(a), date.fromisoformat(b))
        for name, (a, b) in raw["periods"].items()
    )
    if raw["selection_risk"] not in risks:
        raise ValueError(f"selection_risk {raw['selection_risk']!r} isn't a risk configuration")
    return Settings(
        ModelSettings(**raw["model"]),
        TradeSettings(**raw["trade"]),
        instruments,
        risks,
        str(raw["selection_risk"]),
        periods,
        StressSettings(**raw["stress"]),
        BootstrapSettings(**raw["bootstrap"]),
        tuple(float(b) for b in raw["score_buckets"]),
    )
