"""Standard structures built from a decision's pulled slots (labels as `pull.py` names them).

A structure is a tuple of `(tenor, label, qty)`; it exists for a decision only if every slot was
pulled and the legs' strikes make the intended shape (an at-the-money call and put on one strike,
a calendar's two legs on one strike, wings strictly outside the body).
"""

from datetime import date

from research.option_return_discovery.data import Panel
from research.option_return_discovery.execution import Leg, Structure

type Shape = tuple[tuple[str, str, int], ...]

SPX_SHAPES: dict[str, Shape] = {
    "m1_short_put_spread": (("m1", "P-3", -1), ("m1", "P-7", 1)),
    "m1_short_condor": (("m1", "P-3", -1), ("m1", "P-7", 1), ("m1", "C+2", -1), ("m1", "C+5", 1)),
    "m1_short_fly": (("m1", "P+0", -1), ("m1", "C+0", -1), ("m1", "P-5", 1), ("m1", "C+5", 1)),
    "m1_long_straddle": (("m1", "P+0", 1), ("m1", "C+0", 1)),
    "m1_long_put_spread": (("m1", "P+0", 1), ("m1", "P-5", -1)),
    "m1_long_call_spread": (("m1", "C+0", 1), ("m1", "C+3", -1)),
    "w2_short_put_spread": (("w2", "P-2", -1), ("w2", "P-5", 1)),
    "w2_short_condor": (("w2", "P-2", -1), ("w2", "P-5", 1), ("w2", "C+1", -1), ("w2", "C+3", 1)),
    "w2_short_fly": (("w2", "P+0", -1), ("w2", "C+0", -1), ("w2", "P-3", 1), ("w2", "C+3", 1)),
    "w2_long_straddle": (("w2", "P+0", 1), ("w2", "C+0", 1)),
    "cal_w2_m1": (("w2", "C+0", -1), ("m1", "C+0", 1)),
    "cal_m1_m2": (("m1", "C+0", -1), ("m2", "C+0", 1)),
    "cal_put_m1_m2": (("m1", "P+0", -1), ("m2", "P+0", 1)),
}

EQUITY_SHAPES: dict[str, Shape] = {
    "m1_long_straddle": (("m1", "P+0", 1), ("m1", "C+0", 1)),
    "m1_short_fly": (("m1", "P+0", -1), ("m1", "C+0", -1), ("m1", "P-5", 1), ("m1", "C+5", 1)),
    "m1_short_put_spread": (("m1", "P+0", -1), ("m1", "P-5", 1)),
    "m1_short_call_spread": (("m1", "C+0", -1), ("m1", "C+5", 1)),
    "m1_long_call": (("m1", "C+0", 1),),
    "m1_long_put": (("m1", "P+0", 1),),
    "cal_m1_m2": (("m1", "C+0", -1), ("m2", "C+0", 1)),
    "cal_straddle_m1_m2": (
        ("m1", "C+0", -1),
        ("m1", "P+0", -1),
        ("m2", "C+0", 1),
        ("m2", "P+0", 1),
    ),
}

EVENT_SHAPES: dict[str, Shape] = {
    "e1_long_straddle": (("e1", "P+0", 1), ("e1", "C+0", 1)),
    # with the wings pulled for ORD-06
    "e1_short_fly10": (("e1", "P+0", -1), ("e1", "C+0", -1), ("e1", "P-10", 1), ("e1", "C+10", 1)),
    "e1_short_fly6": (("e1", "P+0", -1), ("e1", "C+0", -1), ("e1", "P-6", 1), ("e1", "C+6", 1)),
    "e1_short_condor": (("e1", "P-6", -1), ("e1", "P-10", 1), ("e1", "C+6", -1), ("e1", "C+10", 1)),
}


def build(panel: Panel, name: str, decision: date, shape: Shape) -> Structure | None:
    legs: list[Leg] = []
    for tenor, label, qty in shape:
        slot = panel.slot((name, decision, tenor, label))
        if slot is None:
            return None
        legs.append(Leg(slot, qty))
    s = Structure(panel, tuple(legs))
    return s if _well_formed(s) else None


def _well_formed(s: Structure) -> bool:
    cs = s.contracts()
    by = {(c.tenor, c.label): c for c in cs}
    for tenor in {c.tenor for c in cs}:
        p0, c0 = by.get((tenor, "P+0")), by.get((tenor, "C+0"))
        if p0 is not None and c0 is not None and p0.strike != c0.strike:
            return False
    atm = [c for c in cs if c.label.endswith("+0")]
    if (
        len({c.strike for c in atm if c.right == "C"}) > 1
        or len({c.strike for c in atm if c.right == "P"}) > 1
    ):
        return False
    puts = sorted(c.strike for c in cs if c.right == "P")
    calls = sorted(c.strike for c in cs if c.right == "C")
    if len(set(puts)) != len(puts) and len({c.tenor for c in cs}) == 1:
        return False
    return len(set(calls)) == len(calls) or len({c.tenor for c in cs}) > 1
