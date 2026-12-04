"""`corp.json`: the CORP research's results page (a personal backtest, not course work;
`research/conditional_option_risk_pricing/SPEC.md`). Its `report.py` writes it to
`research/conditional_option_risk_pricing/results/corp.json`; `pmcc export` checks it against this
model and publishes it.

Aggregate and derived figures only, never a contract or a quote (the research's CR-11: LSEG's
data stays local). Dollars are plain numbers; rates and returns are decimals (0.15 is 15%); dates
are `YYYY-MM-DD`. A value that can't be computed (a Sharpe with no variance) is an explicit null.
"""

from pydantic import ConfigDict

from pmcc.export.base import SCHEMA_VERSION, Model, SchemaVersion


class _Strict(Model):
    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        strict=True,
        json_schema_serialization_defaults_required=True,
        allow_inf_nan=False,
    )


class CorpPeriod(_Strict):
    name: str  # development, validation, final
    start: str
    end: str


class CorpCoverage(_Strict):
    """The share of an instrument's weeks with all four candidates executable (CR-13)."""

    instrument: str
    period: str
    share: float


class CorpMetrics(_Strict):
    """One run, or a buy-and-hold, over one period."""

    label: str
    period: str
    config: str  # B1 to B3, S1 to S3, or a hold's name
    instrument: str | None
    account: float
    net_profit: float
    total_return: float
    cagr: float
    max_drawdown: float
    sharpe: float | None
    sortino: float | None
    profit_factor: float | None
    trades: int | None
    expectancy: float | None
    win_rate: float | None
    return_on_risk: float | None
    skipped_capital: int | None
    stale_mark_share: float | None


class CorpCriterion(_Strict):
    criterion: str
    value: str
    target: str
    passed: bool


class CorpCategory(_Strict):
    passed: bool
    criteria: tuple[CorpCriterion, ...]


class CorpAcceptance(_Strict):
    """CR-09's two categories, reported independently."""

    economic_edge: CorpCategory
    financial_performance: CorpCategory


class CorpBootstrap(_Strict):
    expectancy: float
    low: float
    high: float
    months: int
    draws: int


class CorpBucket(_Strict):
    """Expected against realized P&L for one opportunity-score bucket (CR-10)."""

    score_from: float
    score_to: float | None
    trades: int
    expected_per_trade: float
    realized_per_trade: float
    realized_return_on_risk: float


class CorpGroup(_Strict):
    """The final test's trades of one spread type, direction or side."""

    dimension: str  # kind, direction, credit
    group: str
    trades: int
    net: float
    expectancy: float
    win_rate: float


class CorpAnnual(_Strict):
    config: str
    year: int
    annual_return: float
    pnl: float
    max_drawdown: float


class CorpSeries(_Strict):
    """A configuration's marked equity over the whole span, a point a week's last session."""

    config: str
    days: tuple[str, ...]
    equity: tuple[float, ...]
    drawdown: tuple[float, ...]


class CorpActivity(_Strict):
    evaluations: int
    opportunities: int
    orders: int
    filled: int
    completed_trades: int
    skipped_capital: int
    skipped_edge: int
    unfilled: int


class Corp(_Strict):
    """`corp.json`: the CORP backtest's results."""

    schema_version: SchemaVersion = SCHEMA_VERSION
    generated: str
    verdict: str
    primary: str  # XSP or SPXW (CR-13)
    selected: str  # S1 to S3, or NO VALIDATED STRATEGY
    account: float  # the primary instrument's base account
    risk: str  # the selection's risk configuration
    periods: tuple[CorpPeriod, ...]
    coverage: tuple[CorpCoverage, ...]
    comparison: tuple[CorpMetrics, ...]  # every period's runs and holds
    acceptance: CorpAcceptance | None
    robustness: tuple[CorpMetrics, ...]  # the stress runs, then capital sensitivity
    bootstrap: CorpBootstrap | None
    expected_vs_realized: tuple[CorpBucket, ...]
    groups: tuple[CorpGroup, ...]
    activity: CorpActivity | None
    annual: tuple[CorpAnnual, ...]
    equity: tuple[CorpSeries, ...]
    notes: tuple[str, ...]
