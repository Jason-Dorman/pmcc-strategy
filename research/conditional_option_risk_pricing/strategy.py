"""SPEC §5 to §8: a week's candidates, their scores, and each configuration's choice.

At a decision session the strategy sees the underlying's history up to that close, the chosen
expiry's listed strikes and their closing quotes that session, and nothing after. The four
candidates (§5):

- the put spread: the inner strike nearest `S − 0.75·M`, the wing exactly `width` below;
- the call spread: the inner strike nearest `S + 0.75·M`, the wing exactly `width` above;

each sold (credit) and bought (debit). The inner strike is the nearest among those whose wing is
also listed and whose two legs both have a two-sided quote at the decision's close: the nearest
executable pair (PO, CR-17). A tie goes to the one farther out of the money. A side with no such
pair, or a spread whose price isn't inside (0, width), leaves that candidate out with its reason.

Configurations (§8): B1 always the bull put credit, B2 always the bear call credit, B3 both as an
iron condor, without the EV filter (CR-07); S1 (CORP-1) and S2 (CORP-2) the highest score among
the candidates passing §7's minimums; S3 the same as S2 over the credit spreads only (CR-06).
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum
from typing import final

from research.conditional_option_risk_pricing import spread_pricing as sp
from research.conditional_option_risk_pricing.probability_distribution import Distribution, Model
from research.conditional_option_risk_pricing.spread_pricing import Kind, Quote, Right, Vertical


class Config(StrEnum):
    B1 = "B1"
    B2 = "B2"
    B3 = "B3"
    S1 = "S1"
    S2 = "S2"
    S3 = "S3"

    @property
    def model(self) -> Model | None:
        return {Config.S1: Model.CORP_1, Config.S2: Model.CORP_2, Config.S3: Model.CORP_2}.get(self)

    @property
    def benchmark(self) -> bool:
        return self in (Config.B1, Config.B2, Config.B3)


@final
@dataclass(frozen=True, slots=True)
class Chain:
    """One expiry's contracts: each listed (right, strike)'s RIC and closing quote per session."""

    expiry: date
    rics: Mapping[tuple[Right, float], str]
    quotes: Mapping[tuple[Right, float], Mapping[date, Quote]]

    def listed(self, right: Right, day: date) -> list[float]:
        """Strikes with a bar on `day`, ascending."""
        return sorted(k for (r, k), q in self.quotes.items() if r is right and day in q)

    def quote(self, right: Right, strike: float, day: date) -> Quote | None:
        return self.quotes.get((right, strike), {}).get(day)


def by_distance(strikes: Sequence[float], target: float, right: Right) -> list[float]:
    """`strikes` nearest `target` first; a tie goes farther out of the money."""
    outward = 1.0 if right is Right.PUT else -1.0  # lower puts, higher calls are farther out
    return sorted(strikes, key=lambda k: (abs(k - target), outward * k))


def nearest_pair(
    chain: Chain, right: Right, target: float, width: float, day: date
) -> float | None:
    """CR-17: the inner strike nearest `target` whose wing, exactly `width` farther out, is listed
    too, both legs quoted two-sided on `day`; None when no strike has one."""
    step = -width if right is Right.PUT else width
    for k in by_distance(chain.listed(right, day), target, right):
        inner, outer = chain.quote(right, k, day), chain.quote(right, k + step, day)
        if inner is not None and outer is not None and inner.valid and outer.valid:
            return k
    return None


@final
@dataclass(frozen=True, slots=True)
class Candidate:
    kind: Kind
    vertical: Vertical
    inner_ric: str
    outer_ric: str


@final
@dataclass(frozen=True, slots=True)
class Scored:
    candidate: Candidate
    expected_spread_value: float  # per share: liability (credit) or payoff (debit)
    expected_value: float  # dollars per spread, net of fees
    max_loss: float  # dollars per spread, fees included

    @property
    def score(self) -> float:
        return self.expected_value / self.max_loss


@final
@dataclass(frozen=True, slots=True)
class Week:
    """What the strategy built at a decision: the candidates and why any were left out."""

    targets: tuple[float, float]  # S − 0.75M, S + 0.75M
    candidates: tuple[Candidate, ...]
    missing: Mapping[str, str] = field(default_factory=dict[str, str])  # kind → reason


def make_vertical(
    chain: Chain, kind: Kind, inner: float, width: float, day: date
) -> Vertical | str:
    """`kind`'s spread at `inner` with `day`'s quotes, or why there is none."""
    outer = inner - width if kind.put else inner + width
    inner_quote = chain.quote(kind.right, inner, day)
    outer_quote = chain.quote(kind.right, outer, day)
    if outer_quote is None:
        return f"wing {outer:g} not listed"
    if inner_quote is None:
        return f"strike {inner:g} has no bar"
    return Vertical(kind, inner, outer, inner_quote, outer_quote)


def build_week(
    chain: Chain, spot: float, move: float, multiple: float, width: float, day: date, cost: float
) -> Week:
    """§5's four candidates at `day`'s close."""
    targets = (spot - multiple * move, spot + multiple * move)
    inner = {
        Right.PUT: nearest_pair(chain, Right.PUT, targets[0], width, day),
        Right.CALL: nearest_pair(chain, Right.CALL, targets[1], width, day),
    }
    candidates: list[Candidate] = []
    missing: dict[str, str] = {}
    for kind in Kind:
        strike = inner[kind.right]
        made = (
            "no executable pair"
            if strike is None
            else make_vertical(chain, kind, strike, width, day)
        )
        if isinstance(made, str):
            missing[kind.value] = made
        elif not made.executable(cost):
            missing[kind.value] = "not executable at the decision's quotes"
        else:
            rics = chain.rics[(kind.right, made.inner)], chain.rics[(kind.right, made.outer)]
            candidates.append(Candidate(kind, made, *rics))
    return Week(targets, tuple(candidates), missing)


def score(
    candidate: Candidate, dist: Distribution, multiplier: float, fee: float, cost: float
) -> Scored:
    v = candidate.vertical
    expected = dist.expect(sp.spread_value(v.kind, v.inner, v.outer, dist.terminal))
    return Scored(
        candidate,
        expected,
        sp.expected_value(v, expected, multiplier, fee, cost),
        sp.max_loss(v, multiplier, fee, cost),
    )


def passes(scored: Scored, min_return: float, min_profit: float) -> bool:
    return scored.score >= min_return and scored.expected_value >= min_profit


def choose_model(
    config: Config, scored: Sequence[Scored], min_return: float, min_profit: float
) -> tuple[Scored | None, str]:
    """S1 to S3: the highest score among those passing §7's minimums (CR-06)."""
    pool = [s for s in scored if s.candidate.kind.credit or config is not Config.S3]
    if not pool:
        return None, "no candidate"
    eligible = [s for s in pool if passes(s, min_return, min_profit)]
    if not eligible:
        return None, "edge"
    return max(eligible, key=lambda s: s.score), ""


BENCHMARK_KINDS = {
    Config.B1: (Kind.BULL_PUT_CREDIT,),
    Config.B2: (Kind.BEAR_CALL_CREDIT,),
    Config.B3: (Kind.BULL_PUT_CREDIT, Kind.BEAR_CALL_CREDIT),
}


def choose_benchmark(config: Config, week: Week) -> tuple[tuple[Candidate, ...], str]:
    """B1 to B3: the fixed structure, whatever its EV (CR-07)."""
    by_kind = {c.kind: c for c in week.candidates}
    wanted = BENCHMARK_KINDS[config]
    if any(k not in by_kind for k in wanted):
        return (), "no candidate"
    return tuple(by_kind[k] for k in wanted), ""
