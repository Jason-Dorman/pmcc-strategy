"""SPEC §5 and §6: the four verticals, their executable prices, expected value and score.

Prices are per share. At cost multiple `k` (1 normally; 2 in §11's doubled-cost stress) each leg
trades `k` half-spreads from its mid: at `k = 1`, buying at the ask and selling at the bid (§6).
Dollars are per spread at the multiplier. Fees are `k` × §6's fee per contract per leg, at entry
only (CR-11):

- credit spread: `EV = mult·(credit − E[liability]) − fees`,
  `max loss = mult·(width − credit) + fees`;
- debit spread: `EV = mult·(E[payoff] − debit) − fees`, `max loss = mult·debit + fees`;
- `score = EV / max loss`.

The four candidates are both sides of two exposures (§5): the put spread `(K_p − width, K_p)` sold
(bull put credit) or bought (bear put debit), and the call spread `(K_c, K_c + width)` sold (bear
call credit) or bought (bull call debit). The iron condor (B3) sells both; its maximum risk is the
wider wing less the total credit, plus fees (CR-07).
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import final

import numpy as np
from numpy.typing import NDArray

type Floats = NDArray[np.float64]


class Right(StrEnum):
    CALL = "C"
    PUT = "P"


class Kind(StrEnum):
    BULL_PUT_CREDIT = "bull put credit"
    BEAR_CALL_CREDIT = "bear call credit"
    BEAR_PUT_DEBIT = "bear put debit"
    BULL_CALL_DEBIT = "bull call debit"

    @property
    def credit(self) -> bool:
        return self in (Kind.BULL_PUT_CREDIT, Kind.BEAR_CALL_CREDIT)

    @property
    def put(self) -> bool:
        return self in (Kind.BULL_PUT_CREDIT, Kind.BEAR_PUT_DEBIT)

    @property
    def right(self) -> Right:
        return Right.PUT if self.put else Right.CALL

    @property
    def bullish(self) -> bool:
        return self in (Kind.BULL_PUT_CREDIT, Kind.BULL_CALL_DEBIT)


@final
@dataclass(frozen=True, slots=True)
class Quote:
    bid: float | None
    ask: float | None

    @property
    def valid(self) -> bool:
        """Two-sided: a bid above zero and an ask at or above it."""
        return self.bid is not None and self.ask is not None and 0 < self.bid <= self.ask

    @property
    def mid(self) -> float:
        if self.bid is None or self.ask is None:
            raise ValueError("a one-sided quote has no mid")
        return (self.bid + self.ask) / 2

    @property
    def half_spread(self) -> float:
        if self.bid is None or self.ask is None:
            raise ValueError("a one-sided quote has no spread")
        return (self.ask - self.bid) / 2


@final
@dataclass(frozen=True, slots=True)
class Vertical:
    """`inner` is the strike nearer the money (K_p or K_c), `outer` the wing."""

    kind: Kind
    inner: float
    outer: float
    inner_quote: Quote
    outer_quote: Quote

    @property
    def width(self) -> float:
        return abs(self.inner - self.outer)

    def price(self, cost: float = 1.0) -> float:
        """Net credit received (credit spreads) or net debit paid (debit), per share, at cost
        multiple `cost`: the inner leg sold (credit) or bought (debit), the wing the other way."""
        mids = self.inner_quote.mid - self.outer_quote.mid
        paid = cost * (self.inner_quote.half_spread + self.outer_quote.half_spread)
        return mids - paid if self.kind.credit else mids + paid

    def executable(self, cost: float = 1.0) -> bool:
        """Both legs quoted two-sided, and a price strictly inside (0, width)."""
        quoted = self.inner_quote.valid and self.outer_quote.valid
        return quoted and 0 < self.price(cost) < self.width

    def liquidation(self) -> float:
        """Per share, on `spread_value`'s sign, if closed at these quotes: what a credit spread
        costs to buy back (inner at the ask, wing at the bid), what a debit spread fetches (inner at
        the bid, wing at the ask); clamped to [0, width]."""
        inner, outer = self.inner_quote, self.outer_quote
        if inner.bid is None or inner.ask is None or outer.bid is None or outer.ask is None:
            raise ValueError("a one-sided quote can't be liquidated")
        value = inner.ask - outer.bid if self.kind.credit else inner.bid - outer.ask
        return min(max(value, 0.0), self.width)


def spread_value(kind: Kind, inner: float, outer: float, terminal: Floats) -> Floats:
    """The put or call spread's expiry value per share at each terminal price (0 to width): the
    credit spread's liability, the debit spread's payoff."""
    if kind.put:
        return np.maximum(inner - terminal, 0.0) - np.maximum(outer - terminal, 0.0)
    return np.maximum(terminal - inner, 0.0) - np.maximum(terminal - outer, 0.0)


def fees(fee_per_leg: float, legs: int, cost: float = 1.0) -> float:
    """Dollars per spread (one contract a leg)."""
    return cost * fee_per_leg * legs


def max_loss(vertical: Vertical, multiplier: float, fee_per_leg: float, cost: float = 1.0) -> float:
    """Dollars per spread, entry fees included."""
    price = vertical.price(cost)
    at_risk = vertical.width - price if vertical.kind.credit else price
    return multiplier * at_risk + fees(fee_per_leg, 2, cost)


def expected_value(
    vertical: Vertical,
    expected_spread_value: float,
    multiplier: float,
    fee_per_leg: float,
    cost: float = 1.0,
) -> float:
    """Dollars per spread, net of entry fees."""
    price = vertical.price(cost)
    edge = price - expected_spread_value if vertical.kind.credit else expected_spread_value - price
    return multiplier * edge - fees(fee_per_leg, 2, cost)


def condor_max_loss(
    put: Vertical, call: Vertical, multiplier: float, fee_per_leg: float, cost: float = 1.0
) -> float:
    credit = put.price(cost) + call.price(cost)
    return multiplier * (max(put.width, call.width) - credit) + fees(fee_per_leg, 4, cost)
