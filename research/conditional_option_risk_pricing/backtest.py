"""SPEC §7 to §9: the daily loop over one account.

Each session `d`, in this order, at its close:

1. **Settle** every position expiring on `d` at the index's close (PM, cash; §2).
2. **Fill** the order decided at the previous session, at `d`'s closing quotes, only if its price is
   at least the decision's credit (at most its debit), with the contracts frozen at the decision
   and re-checked against the risk limits at the fill's price (CR-05). Otherwise it's recorded
   unfilled, with its reason.
3. **Mark** every open spread at its liquidation quotes (a credit spread bought back at the ask, a
   debit spread sold at the bid); a leg without a two-sided quote carries the last mark, counted
   as stale (§10).
4. **Decide**, on the week's first session: the configuration's choice (`strategy`), sized to the
   risk limits on the marked equity, as an order for the next session. A decision whose expiry
   falls after the run's end is purged (§9).

Money is integer cents in the account; estimates (EV, scores) are floats. Cash earns nothing: the
P&L is the options' alone, with T-bills reported beside it as the hurdle (CR-14).
"""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any, final

import numpy as np
import polars as pl

from research.conditional_option_risk_pricing import probability_distribution as pdist
from research.conditional_option_risk_pricing import spread_pricing as sp
from research.conditional_option_risk_pricing import strategy as st
from research.conditional_option_risk_pricing.probability_distribution import (
    Distribution,
    Model,
    State,
)
from research.conditional_option_risk_pricing.settings import Instrument, Risk, Settings
from research.conditional_option_risk_pricing.spread_pricing import Quote, Right, Vertical
from research.conditional_option_risk_pricing.volatility_forecast import (
    ewma_variance,
    horizon_sigma,
    log_returns,
)

type Floats = np.ndarray[Any, np.dtype[np.float64]]

CENTS = 100


# --- the market --------------------------------------------------------------------------------


@final
@dataclass(frozen=True, slots=True)
class Market:
    """The underlying's sessions and what the strategy may know at each close."""

    days: list[date]
    index: dict[date, int]
    spot: Floats
    variance: Floats
    states: list[State]
    week_starts: frozenset[date]

    @classmethod
    def build(cls, underlying: pl.DataFrame, inst: Instrument, settings: Settings) -> "Market":
        column = "SPX" if inst.spot_ric == ".SPX" else "XSP"
        frame = underlying.filter(pl.col(column).is_not_null())
        days: list[date] = frame["day"].to_list()
        spot = frame[column].to_numpy().astype(np.float64)
        model = settings.model
        variance = ewma_variance(log_returns(spot), model.ewma_lambda, model.ewma_init_returns)
        vix = frame["VIX"].fill_null(np.nan).to_numpy().astype(np.float64)
        vix3m = frame["VIX3M"].fill_null(np.nan).to_numpy().astype(np.float64)
        states = pdist.market_states(spot, vix, vix3m, model.moving_average_sessions)
        starts = frozenset(
            d for i, d in enumerate(days)
            if i == 0 or d.isocalendar()[:2] != days[i - 1].isocalendar()[:2]
        )  # fmt: skip
        return cls(days, {d: i for i, d in enumerate(days)}, spot, variance, states, starts)

    def sessions_to(self, i: int, expiry: date) -> int:
        """H: sessions after session `i`, through `expiry`."""
        return self.index[expiry] - i


def load_chains(directory: Path) -> dict[date, st.Chain]:
    """Every pulled year's weekly chains, keyed by decision session."""
    files = sorted(directory.glob("*.parquet"))
    if not files:
        return {}
    rows = pl.concat([pl.read_parquet(f) for f in files]).filter(
        pl.col("field").is_in(["BID", "ASK"])
    )
    quotes = rows.pivot(
        on="field", index=["decision", "expiry", "right", "strike", "ric", "day"], values="value"
    )
    for name in ("BID", "ASK"):
        if name not in quotes.columns:
            quotes = quotes.with_columns(pl.lit(None, pl.Float64).alias(name))
    chains: dict[date, st.Chain] = {}
    for part in quotes.partition_by("decision", maintain_order=False):
        chains[part["decision"][0]] = _chain(part)
    return chains


def _chain(part: pl.DataFrame) -> st.Chain:
    rics: dict[tuple[Right, float], str] = {}
    quotes: dict[tuple[Right, float], dict[date, Quote]] = {}
    for right, strike, ric, day, bid, ask in part.select(
        "right", "strike", "ric", "day", "BID", "ASK"
    ).iter_rows():
        key = (Right(right), float(strike))
        rics[key] = ric
        quotes.setdefault(key, {})[day] = Quote(bid, ask)
    return st.Chain(part["expiry"][0], rics, quotes)


class DistributionCache:
    """Distributions depend only on the session, the horizon and the model: shared across runs."""

    def __init__(self, market: Market, settings: Settings) -> None:
        self.market = market
        self.settings = settings
        self._cache: dict[tuple[int, int, Model], Distribution | None] = {}

    def get(self, i: int, horizon: int, model: Model) -> Distribution | None:
        key = (i, horizon, model)
        if key not in self._cache:
            self._cache[key] = self._build(i, horizon, model)
        return self._cache[key]

    def _build(self, i: int, horizon: int, model: Model) -> Distribution | None:
        m, cfg = self.market, self.settings.model
        index, z = pdist.standardized_outcomes(
            m.days, m.spot, m.variance, i, horizon, cfg.lookback_years, cfg.minimum_years
        )
        sigma = horizon_sigma(float(m.variance[i]), horizon)
        return pdist.distribution(
            model, float(m.spot[i]), sigma, index, z, m.states, m.states[i], cfg.shrinkage
        )


# --- a run -------------------------------------------------------------------------------------


@final
@dataclass(frozen=True, slots=True)
class RunSpec:
    label: str
    config: st.Config
    instrument: Instrument
    account: int
    risk: Risk
    start: date
    end: date
    cost: float = 1.0  # §11: half-spreads paid per leg and the fee multiple
    slippage: float = 0.0  # §11: the realized credit this much lower, or debit higher


@final
@dataclass(frozen=True, slots=True)
class Order:
    decision: date
    entry: date
    expiry: date
    horizon: int
    candidates: tuple[st.Candidate, ...]
    contracts: int
    limit: float  # net per share: the credit (condor: both) or the debit
    credit: bool
    scored: st.Scored | None
    distribution: dict[str, Any] | None
    equity: float  # dollars, marked at the decision


@dataclass(slots=True)
class Position:
    order: Order
    verticals: tuple[Vertical, ...]  # at the fill's quotes
    contracts: int
    price: float  # per share, as realized
    max_loss: float  # dollars, all contracts
    entry_cash: int  # cents, fees included
    fees: float
    spread_cost: float  # dollars paid against the legs' mids
    mark: float  # per share, on spread_value's sign
    stale_days: int = 0
    stale_today: bool = False

    @property
    def sign(self) -> int:
        """+1 when the account holds the spread's value (debit), −1 when it owes it (credit)."""
        return -1 if self.order.credit else 1


@final
@dataclass(slots=True)
class Account:
    cash: int  # cents
    positions: list[Position] = field(default_factory=list[Position])

    def open_risk(self) -> float:
        return sum(p.max_loss for p in self.positions)


@final
@dataclass(frozen=True, slots=True)
class RunResult:
    spec: RunSpec
    equity: pl.DataFrame
    trades: list[dict[str, Any]]
    decisions: list[dict[str, Any]]
    orders: list[dict[str, Any]]


def run(
    spec: RunSpec,
    market: Market,
    chains: Mapping[date, st.Chain],
    settings: Settings,
    cache: DistributionCache,
) -> RunResult:
    start = next(i for i, d in enumerate(market.days) if d >= spec.start)
    last = max(i for i, d in enumerate(market.days) if d <= spec.end)
    end_day = market.days[last]
    account = Account(spec.account * CENTS)
    pending: Order | None = None
    equity_rows: list[dict[str, Any]] = []
    trades: list[dict[str, Any]] = []
    decisions: list[dict[str, Any]] = []
    orders: list[dict[str, Any]] = []
    for i in range(start, last + 1):
        d = market.days[i]
        trades.extend(_settle(account, d, float(market.spot[i]), spec))
        if pending is not None and pending.entry == d:
            orders.append(_execute(account, pending, chains, d, spec, settings))
            pending = None
        equity = _mark(account, chains, d, spec.instrument.multiplier)
        equity_rows.append(_equity_row(d, account, equity))
        if d in market.week_starts and i < last:
            pending, record = _decide(
                spec, market, chains, settings, cache, i, account, equity, end_day
            )
            decisions.append(record)
    frame = pl.DataFrame(equity_rows)
    return RunResult(spec, frame, trades, decisions, orders)


def _equity_row(d: date, account: Account, equity: int) -> dict[str, Any]:
    return {
        "day": d,
        "cash": account.cash / CENTS,
        "positions": (equity - account.cash) / CENTS,
        "equity": equity / CENTS,
        "open_risk": account.open_risk(),
        "open_positions": len(account.positions),
        "stale_marks": sum(1 for p in account.positions if p.stale_today),
    }


# --- 1. settle ---------------------------------------------------------------------------------


def settlement_value(verticals: Sequence[Vertical], index_close: float) -> float:
    at = np.array([index_close])
    return float(sum(sp.spread_value(v.kind, v.inner, v.outer, at)[0] for v in verticals))


def _settle(account: Account, d: date, close: float, spec: RunSpec) -> list[dict[str, Any]]:
    done: list[dict[str, Any]] = []
    for p in [p for p in account.positions if p.order.expiry == d]:
        value = settlement_value(p.verticals, close)
        flow = round(p.sign * value * spec.instrument.multiplier * p.contracts * CENTS)
        account.cash += flow
        account.positions.remove(p)
        done.append(trade_record(spec, p, close, value, (p.entry_cash + flow) / CENTS))
    return done


# --- 2. fill -----------------------------------------------------------------------------------


def _execute(
    account: Account,
    order: Order,
    chains: Mapping[date, st.Chain],
    d: date,
    spec: RunSpec,
    settings: Settings,
) -> dict[str, Any]:
    record: dict[str, Any] = {
        "decision": order.decision, "entry": d, "expiry": order.expiry,
        "kind": _kind_name(order.candidates), "contracts_ordered": order.contracts,
        "limit": order.limit,
    }  # fmt: skip
    made = _fill(account, order, chains[order.decision], d, spec, settings)
    if isinstance(made, str):
        return record | {"filled": False, "reason": made}
    account.cash += made.entry_cash
    account.positions.append(made)
    return record | {"filled": True, "reason": "", "contracts": made.contracts,
                     "price": made.price}  # fmt: skip


def _fill(
    account: Account, order: Order, chain: st.Chain, d: date, spec: RunSpec, settings: Settings
) -> Position | str:
    width, cost = spec.instrument.width, spec.cost
    verticals: list[Vertical] = []
    for c in order.candidates:
        made = st.make_vertical(chain, c.kind, c.vertical.inner, width, d)
        if isinstance(made, str) or not made.executable(cost):
            return "no executable quote at the entry"
        verticals.append(made)
    price = sum(v.price(cost) for v in verticals)
    if (price < order.limit - 1e-9) if order.credit else (price > order.limit + 1e-9):
        return "limit not met"
    realized = price * (1 - spec.slippage) if order.credit else price * (1 + spec.slippage)
    each = _max_loss_each(verticals, realized, order.credit, spec, settings)
    contracts = order.contracts
    cap = min(
        spec.risk.position * order.equity, spec.risk.aggregate * order.equity - account.open_risk()
    )
    while contracts > 0 and contracts * each > cap + 1e-9:
        contracts -= 1
    if contracts == 0:
        return "risk limits at the fill's price"
    return _position(order, tuple(verticals), contracts, realized, each, spec, settings)


def _legs(verticals: Sequence[Vertical]) -> int:
    return 2 * len(verticals)


def _max_loss_each(
    verticals: Sequence[Vertical], price: float, credit: bool, spec: RunSpec, settings: Settings
) -> float:
    """Dollars per spread (or condor) at `price`, fees included."""
    fees = sp.fees(settings.trade.fee_per_leg, _legs(verticals), spec.cost)
    mult = spec.instrument.multiplier
    if credit:
        return mult * (max(v.width for v in verticals) - price) + fees
    return mult * price + fees


def _position(
    order: Order, verticals: tuple[Vertical, ...], contracts: int, price: float, each: float,
    spec: RunSpec, settings: Settings,
) -> Position:  # fmt: skip
    mult = spec.instrument.multiplier
    fees = sp.fees(settings.trade.fee_per_leg, _legs(verticals), spec.cost) * contracts
    mids = sum(v.inner_quote.mid - v.outer_quote.mid for v in verticals)
    spread_cost = abs(mids - price) * mult * contracts
    flow = price * mult * contracts * (1 if order.credit else -1)
    entry_cash = round(flow * CENTS) - round(fees * CENTS)
    mark = sum(v.liquidation() for v in verticals)
    return Position(order, verticals, contracts, price, each * contracts, entry_cash, fees,
                    spread_cost, mark)  # fmt: skip


# --- 3. mark -----------------------------------------------------------------------------------


def _mark(account: Account, chains: Mapping[date, st.Chain], d: date, multiplier: float) -> int:
    """The account's equity in cents at `d`'s close."""
    total = account.cash
    for p in account.positions:
        chain = chains[p.order.decision]
        today: list[Vertical] = []
        for v in p.verticals:
            made = st.make_vertical(chain, v.kind, v.inner, v.width, d)
            if isinstance(made, str) or not (made.inner_quote.valid and made.outer_quote.valid):
                break
            today.append(made)
        p.stale_today = len(today) < len(p.verticals)
        if p.stale_today:
            p.stale_days += 1
        else:
            p.mark = sum(v.liquidation() for v in today)
        total += round(p.sign * p.mark * multiplier * p.contracts * CENTS)
    return total


# --- 4. decide ---------------------------------------------------------------------------------


def _decide(
    spec: RunSpec, market: Market, chains: Mapping[date, st.Chain], settings: Settings,
    cache: DistributionCache, i: int, account: Account, equity_cents: int, end_day: date,
) -> tuple[Order | None, dict[str, Any]]:  # fmt: skip
    d = market.days[i]
    record: dict[str, Any] = {"decision": d, "config": spec.config.value}
    chain = chains.get(d)
    if chain is None:
        return None, record | {"action": "skip", "reason": "no chain"}
    if chain.expiry > min(spec.end, end_day):
        return None, record | {"action": "skip", "reason": "purged"}
    horizon = market.sessions_to(i, chain.expiry)
    sigma = horizon_sigma(float(market.variance[i]), horizon)
    spot = float(market.spot[i])
    trade = settings.trade
    week = st.build_week(
        chain, spot, spot * sigma, trade.strike_move_multiple, spec.instrument.width, d, spec.cost
    )
    record |= {"expiry": chain.expiry, "horizon": horizon, "sigma": sigma, "spot": spot,
               "state": market.states[i].value, "candidates": len(week.candidates)}  # fmt: skip
    picked = _pick(spec, week, cache, i, horizon, settings)
    if isinstance(picked, str):
        return None, record | {"action": "skip", "reason": picked}
    candidates, scored, dist = picked
    return _size(spec, settings, account, equity_cents, market.days[i + 1], chain.expiry, horizon,
                 candidates, scored, dist, d, record)  # fmt: skip


def _pick(
    spec: RunSpec, week: st.Week, cache: DistributionCache, i: int, horizon: int,
    settings: Settings,
) -> tuple[tuple[st.Candidate, ...], st.Scored | None, Distribution | None] | str:  # fmt: skip
    if spec.config.benchmark:
        candidates, why = st.choose_benchmark(spec.config, week)
        return why if why else (candidates, None, None)
    model = spec.config.model
    assert model is not None
    dist = cache.get(i, horizon, model)
    if dist is None:
        return "no distribution"
    trade, mult = settings.trade, spec.instrument.multiplier
    scored = [st.score(c, dist, mult, trade.fee_per_leg, spec.cost) for c in week.candidates]
    best, why = st.choose_model(
        spec.config, scored, trade.min_return_on_risk, trade.min_expected_profit
    )
    if best is None:
        return why
    return (best.candidate,), best, dist


def _size(
    spec: RunSpec, settings: Settings, account: Account, equity_cents: int, entry: date,
    expiry: date, horizon: int, candidates: tuple[st.Candidate, ...], scored: st.Scored | None,
    dist: Distribution | None, d: date, record: dict[str, Any],
) -> tuple[Order | None, dict[str, Any]]:  # fmt: skip
    credit = all(c.kind.credit for c in candidates)
    verticals = [c.vertical for c in candidates]
    limit = sum(v.price(spec.cost) for v in verticals)
    each = _max_loss_each(verticals, limit, credit, spec, settings)
    equity = equity_cents / CENTS
    record |= {"kind": _kind_name(candidates), "limit": limit, "max_loss_each": each,
               "expected_value": scored.expected_value if scored else None,
               "score": scored.score if scored else None}  # fmt: skip
    if len(account.positions) >= settings.trade.max_concurrent:
        return None, record | {"action": "skip", "reason": "position limit"}
    cap = min(spec.risk.position * equity, spec.risk.aggregate * equity - account.open_risk())
    contracts = math.floor(cap / each + 1e-9) if cap > 0 else 0
    if contracts < 1:
        return None, record | {"action": "skip", "reason": "capital"}
    summary = dist.summary() if dist else None
    order = Order(d, entry, expiry, horizon, candidates, contracts, limit, credit, scored,
                  summary, equity)  # fmt: skip
    return order, record | {"action": "order", "reason": "", "contracts": contracts}


def _direction(kinds: Sequence[sp.Kind]) -> str:
    if len(kinds) == 2:
        return "neutral"
    return "bullish" if kinds[0].bullish else "bearish"


def _kind_name(candidates: Sequence[st.Candidate]) -> str:
    return "iron condor" if len(candidates) == 2 else candidates[0].kind.value


# --- records -----------------------------------------------------------------------------------


def trade_record(
    spec: RunSpec, p: Position, close: float, value: float, pnl: float
) -> dict[str, Any]:
    o = p.order
    kinds = [c.kind for c in o.candidates]
    record: dict[str, Any] = {
        "run": spec.label, "config": spec.config.value, "instrument": spec.instrument.name,
        "kind": _kind_name(o.candidates),
        "credit": o.credit,
        "direction": _direction(kinds),
        "decision": o.decision, "entry": o.entry, "expiry": o.expiry, "horizon": o.horizon,
        "contracts": p.contracts, "limit": o.limit, "fill_price": p.price,
        "fill_assumption": f"next-session close; legs {spec.cost:g} half-spread(s) from mid; "
                           f"slippage {spec.slippage:.0%}",
        "max_loss": p.max_loss, "fees": p.fees, "spread_cost": p.spread_cost,
        "expected_value": o.scored.expected_value * p.contracts if o.scored else None,
        "score": o.scored.score if o.scored else None,
        "settlement_close": close, "settlement_value": value,
        "pnl": pnl, "stale_mark_days": p.stale_days,
    }  # fmt: skip
    for n, (c, v) in enumerate(zip(o.candidates, p.verticals, strict=True), start=1):
        record |= {
            f"leg{n}_inner_ric": c.inner_ric, f"leg{n}_outer_ric": c.outer_ric,
            f"leg{n}_inner": v.inner, f"leg{n}_outer": v.outer,
            f"leg{n}_decision_inner_bid": c.vertical.inner_quote.bid,
            f"leg{n}_decision_inner_ask": c.vertical.inner_quote.ask,
            f"leg{n}_decision_outer_bid": c.vertical.outer_quote.bid,
            f"leg{n}_decision_outer_ask": c.vertical.outer_quote.ask,
            f"leg{n}_entry_inner_bid": v.inner_quote.bid,
            f"leg{n}_entry_inner_ask": v.inner_quote.ask,
            f"leg{n}_entry_outer_bid": v.outer_quote.bid,
            f"leg{n}_entry_outer_ask": v.outer_quote.ask,
        }  # fmt: skip
    if o.distribution:
        record |= {f"dist_{k}": v for k, v in o.distribution.items()}
    return record
