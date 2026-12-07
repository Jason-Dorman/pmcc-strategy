"""SPEC §6-§8: the ledger, development and validation runs, selection, freezing and the final test.

- `develop(config)`: the development period at base risk; writes/updates the config's ledger row
  (its definition first, so the ledger has every configuration ever run).
- `validate(config)`: the validation period, **once**: refuses a config whose row already has
  validation results, or whose definition changed since its development run.
- `select()`: SPEC §7's gate and finalists, frozen to `results/selection.json`.
- `final()`: the frozen finalists on the final period, once, with §8's stresses.
"""

import json
import math
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, cast

import polars as pl

from research.option_return_discovery import stats
from research.option_return_discovery.configs import Config
from research.option_return_discovery.data import load_market
from research.option_return_discovery.discovery import DEV, FINAL, VAL
from research.option_return_discovery.execution import BASE, Costs
from research.option_return_discovery.portfolio import Account, price_intents, run_account

RESULTS = Path(__file__).resolve().parent / "results"
LEDGER = RESULTS / "ledger.json"
SELECTION = RESULTS / "selection.json"
CAPITAL = 250_000.0
BUDGET = 30
MULTIPLES = (1.0, 1.5, 2.0, 2.5, 3.0)
GATE = {"val_sharpe": 0.75, "val_pf": 1.15}


def part(row: dict[str, Any], key: str) -> dict[str, Any]:
    """A stored row's sub-record (`dev`, `val`, `benchmark`), or an empty one."""
    value = row.get(key)
    return cast(dict[str, Any], value) if isinstance(value, dict) else {}


def load_ledger() -> dict[str, dict[str, Any]]:
    if not LEDGER.exists():
        return {}
    return json.loads(LEDGER.read_text(encoding="utf-8"))


def save_ledger(ledger: dict[str, dict[str, Any]]) -> None:
    RESULTS.mkdir(parents=True, exist_ok=True)
    with LEDGER.open("w", encoding="utf-8", newline="\n") as f:
        json.dump(ledger, f, indent=2, default=_json)
        f.write("\n")


def _json(x: Any) -> Any:
    if isinstance(x, date):
        return x.isoformat()
    if isinstance(x, float) and (math.isnan(x) or math.isinf(x)):
        return None
    return str(x)


def account(
    cfg: Config,
    period: tuple[date, date],
    costs: Costs = BASE,
    capital: float = CAPITAL,
    mult: float = 1.0,
) -> Account:
    market = load_market()
    priced = price_intents(cfg.intents(), market, costs)
    return run_account(priced, market, period[0], period[1], capital, cfg.cap, mult)


def _clean(summary: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in summary.items():
        if isinstance(v, float):
            out[k] = None if math.isnan(v) or math.isinf(v) else round(v, 6)
        elif isinstance(v, dict):
            out[k] = {str(a): round(b, 6) for a, b in cast(dict[Any, float], v).items()}
        else:
            out[k] = v
    return out


def develop(cfg: Config) -> dict[str, Any]:
    ledger = load_ledger()
    row = ledger.get(cfg.id)
    if row is not None and row.get("digest") != cfg.digest():
        raise ValueError(
            f"{cfg.id} is already in the ledger with another definition; give it a new id"
        )
    if row is None and len(ledger) >= BUDGET:
        raise ValueError(f"the budget of {BUDGET} configurations is spent (SPEC §6)")
    s = _clean(stats.summary(account(cfg, DEV)))
    row = (row or {}) | {
        "id": cfg.id,
        "family": cfg.family,
        "research_family": cfg.research_family,
        "kind": type(cfg).__name__,
        "hypothesis": cfg.hypothesis,
        "risk": cfg.risk,
        "cap": cfg.cap,
        "params": cfg.params,
        "digest": cfg.digest(),
        "dev_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "dev": s,
    }
    ledger[cfg.id] = row
    save_ledger(ledger)
    return s


def validate(cfg: Config) -> dict[str, Any]:
    ledger = load_ledger()
    row = ledger.get(cfg.id)
    if row is None or row.get("digest") != cfg.digest():
        raise ValueError(f"{cfg.id}: run its development period first, under this definition")
    if row.get("val") is not None:
        raise ValueError(f"{cfg.id} was already validated on {row['val_at']}; validation runs once")
    s = _clean(stats.summary(account(cfg, VAL)))
    row["val"] = s
    row["val_at"] = datetime.now(UTC).isoformat(timespec="seconds")
    row["gate"] = passes_gate(row)
    save_ledger(ledger)
    return s


def void_validation(cid: str, reason: str) -> None:
    """Set aside a validation run that saw no data because of a fault, keeping it in the ledger
    under `val_void` with its reason. Only a run that made no trade can be voided: one that traded
    carried information about the configuration, and it stands."""
    ledger = load_ledger()
    row = ledger[cid]
    v = row.get("val")
    if v is None:
        raise ValueError(f"{cid} has no validation run to void")
    members = row.get("params", {}).get("members", [])
    member_void = any(ledger[m].get("val_void") and ledger[m].get("val") is None for m in members)
    if v.get("trades") and not member_void:
        raise ValueError(
            f"{cid}'s validation made {v['trades']} trades; it stands and cannot be voided"
        )
    voided = {
        "val": v,
        "val_at": row.get("val_at"),
        "reason": reason,
        "voided_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    row.setdefault("val_void", []).append(voided)
    row["val"], row["val_at"], row["gate"] = None, None, None
    save_ledger(ledger)


def passes_gate(row: dict[str, Any]) -> bool:
    d, v = part(row, "dev"), part(row, "val")
    return bool(
        (d.get("net") or 0) > 0
        and (v.get("net") or 0) > 0
        and _pf(v) >= GATE["val_pf"]
        and (v.get("sharpe") or -9) >= GATE["val_sharpe"]
    )


def _pf(s: dict[str, Any]) -> float:
    """The stored profit factor; `_clean` stores an infinite one (trades, none losing) as None."""
    pf = s.get("profit_factor")
    if pf is not None:
        return float(pf)
    return math.inf if s.get("trades") and s.get("win_rate") == 1.0 else 0.0


def regate() -> dict[str, bool]:
    """Recompute every validated row's gate from its stored figures (no run)."""
    ledger = load_ledger()
    for row in ledger.values():
        if row.get("val") is not None:
            row["gate"] = passes_gate(row)
    save_ledger(ledger)
    return {k: r["gate"] for k, r in ledger.items() if r.get("val") is not None}


def ledger_table() -> pl.DataFrame:
    rows: list[dict[str, Any]] = []
    for r in load_ledger().values():
        d, v = part(r, "dev"), part(r, "val")
        rows.append(
            {
                "id": r["id"],
                "fam": r["research_family"],
                "family": r["family"],
                "kind": r["kind"],
                "dev_net": d.get("net"),
                "dev_sharpe": d.get("sharpe"),
                "dev_pf": d.get("profit_factor"),
                "dev_trades": d.get("trades"),
                "dev_dd": d.get("max_dd"),
                "val_net": v.get("net"),
                "val_sharpe": v.get("sharpe"),
                "val_pf": v.get("profit_factor"),
                "val_trades": v.get("trades"),
                "val_dd": v.get("max_dd"),
                "gate": r.get("gate"),
            }
        )
    return pl.DataFrame(rows, infer_schema_length=None)


def scaled_multiple(cfg: Config) -> float:
    """SPEC §5: the largest multiple whose validation drawdown stays at or below 10%."""
    best = 1.0
    for m in MULTIPLES:
        if stats.max_drawdown(account(cfg, VAL, mult=m)) <= 0.10:
            best = m
    return best


def select(configs: dict[str, Config]) -> dict[str, Any]:
    if SELECTION.exists():
        raise ValueError("the selection is already frozen; it is never redone (SPEC §7)")
    ledger = load_ledger()
    gated = sorted((r for r in ledger.values() if r.get("gate")), key=lambda r: -r["val"]["sharpe"])
    finalists: list[dict[str, Any]] = []
    for r in gated:
        if len(finalists) == 3 or any(
            f["research_family"] == r["research_family"] for f in finalists
        ):
            continue
        cfg = configs[r["id"]]
        if cfg.digest() != r["digest"]:
            raise ValueError(f"{r['id']}'s definition changed after validation")
        finalists.append(
            {
                "id": r["id"],
                "research_family": r["research_family"],
                "digest": r["digest"],
                "multiple": scaled_multiple(cfg),
            }
        )
    trials = [
        r["val"]["sharpe"]
        for r in ledger.values()
        if r.get("val") and r["val"].get("sharpe") is not None
    ]
    frozen = {
        "frozen_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "configs_in_ledger": len(ledger),
        "validated": len(trials),
        "val_sharpes": trials,
        "finalists": finalists,
    }
    RESULTS.mkdir(parents=True, exist_ok=True)
    with SELECTION.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(frozen, f, indent=2)
        f.write("\n")
    return frozen


FINAL_RESULTS = RESULTS / "final.json"
LOCAL = RESULTS / "local"
STRESSES = {
    "doubled costs": "DOUBLED",
    "optimistic fills": "OPTIMISTIC",
    "two-session delay": "DELAYED",
}
CAPITALS = (50_000.0, 100_000.0, 1_000_000.0)


def final(configs: dict[str, Config]) -> dict[str, Any]:
    """SPEC §7-§8 on the frozen finalists, once. Benchmarks: each finalist's `benchmark` config
    (its family's unconditional structure), run on the same period and multiple."""
    from research.option_return_discovery import execution as ex

    if not SELECTION.exists():
        raise ValueError("nothing is frozen; run the selection first")
    if FINAL_RESULTS.exists():
        raise ValueError("the final test has run; it is never rerun (SPEC §7)")
    sel = json.loads(SELECTION.read_text(encoding="utf-8"))
    k = max(len(sel["finalists"]), 1)
    out: dict[str, Any] = {
        "run_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "finalists": [],
    }
    for f in sel["finalists"]:
        cfg = configs[f["id"]]
        if cfg.digest() != f["digest"]:
            raise ValueError(f"{f['id']} changed after it was frozen")
        m = f["multiple"]
        base = account(cfg, FINAL, mult=1.0)
        scaled = account(cfg, FINAL, mult=m)
        row: dict[str, Any] = {
            "id": f["id"],
            "multiple": m,
            "base": _clean(stats.summary(base)),
            "scaled": _clean(stats.summary(scaled)),
        }
        row["stress"] = {
            name: _clean(stats.summary(account(cfg, FINAL, getattr(ex, attr), mult=m)))
            for name, attr in STRESSES.items()
        }
        row["capital"] = {
            f"{c:,.0f}": _clean(stats.summary(account(cfg, FINAL, capital=c, mult=m)))
            for c in CAPITALS
        }
        bench_id = cfg.params.get("benchmark")
        if bench_id:
            row["benchmark"] = {
                "id": bench_id,
                **_clean(stats.summary(account(configs[bench_id], FINAL, mult=m))),
            }
        row["expectancy_ci"] = stats.month_block_expectancy(scaled)
        row["acceptance"] = acceptance(row, k)
        row["validated"] = all(v["pass"] for v in row["acceptance"].values())
        _write_trades(f["id"], scaled)
        _write_equity(f["id"], scaled)
        out["finalists"].append(row)
    out["verdict"] = (
        "CANDIDATE STRATEGY VALIDATED HISTORICALLY"
        if any(r["validated"] for r in out["finalists"])
        else "NO VALIDATED STRATEGY FOUND"
    )
    with FINAL_RESULTS.open("x", encoding="utf-8", newline="\n") as fh:
        json.dump(out, fh, indent=2, default=_json)
        fh.write("\n")
    return out


def acceptance(row: dict[str, Any], finalists: int) -> dict[str, dict[str, Any]]:
    s, b = row["scaled"], part(row, "benchmark")
    doubled = row["stress"]["doubled costs"]

    def check(value: Any, ok: bool, target: str) -> dict[str, Any]:
        return {"value": value, "target": target, "pass": bool(ok)}

    def num(x: Any) -> float:
        return float(x) if x is not None else float("nan")

    return {
        "closed trades": check(s["trades"], s["trades"] >= 50, ">= 50"),
        "net expectancy": check(s["expectancy"], num(s["expectancy"]) > 0, "> 0"),
        "profit factor": check(s["profit_factor"], num(s["profit_factor"]) >= 1.25, ">= 1.25"),
        "net at doubled costs": check(doubled["net"], num(doubled["net"]) > 0, "> 0"),
        "net without best trades": check(s["without_best"], num(s["without_best"]) > 0, "> 0"),
        "bootstrap p (mean daily return)": check(
            s["boot_p"], num(s["boot_p"]) <= 0.05 / finalists, f"<= {0.05 / finalists:.4f}"
        ),
        "Sharpe": check(s["sharpe"], num(s["sharpe"]) >= 1.0, ">= 1.0"),
        "max drawdown": check(s["max_dd"], num(s["max_dd"]) <= 0.15, "<= 15%"),
        "CAGR": check(s["cagr"], num(s["cagr"]) >= 0.15, ">= 15%"),
        "beats unconditional structure": check(
            {"sharpe": b.get("sharpe"), "net": b.get("net")},
            bool(b)
            and num(s["sharpe"]) > num(b.get("sharpe"))
            and num(s["net"]) > num(b.get("net")),
            "Sharpe and net above",
        ),
    }


def _write_trades(cid: str, acct: Account) -> None:
    """The trade ledger: contracts and quotes, so local only (CORP CR-11's licensing rule)."""
    LOCAL.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, Any]] = []
    for p in acct.positions:
        cs = p.intent.structure.contracts()
        rows.append(
            {
                "config": cid,
                "name": p.intent.name,
                "kind": p.intent.kind,
                "decision": p.intent.decision,
                "entry": p.unit.entry,
                "exit": p.unit.exit,
                "exit_reason": p.unit.exit_reason,
                "units": p.units,
                "legs": "; ".join(
                    f"{g.qty:+d} {c.ric}" for g, c in zip(p.intent.structure.legs, cs, strict=True)
                ),
                "entry_cash_per_unit": p.unit.entry_cents / 100,
                "exit_cash_per_unit": p.unit.exit_cents / 100,
                "max_loss_per_unit": p.unit.max_loss,
                "pnl": p.pnl,
                "return_on_risk": p.unit.ror,
                "stale_marks": p.unit.stale_marks,
            }
        )
    pl.DataFrame(rows, infer_schema_length=None).write_csv(LOCAL / f"trades_{cid}_final.csv")


def _write_equity(cid: str, acct: Account) -> None:
    RESULTS.mkdir(parents=True, exist_ok=True)
    eq = pl.DataFrame({"day": list(acct.equity), "equity": list(acct.equity.values())})
    eq.with_columns(drawdown=pl.col("equity") / pl.col("equity").cum_max() - 1).write_csv(
        RESULTS / f"equity_{cid}_final.csv"
    )
