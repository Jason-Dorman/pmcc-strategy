"""`results/summary.md`: the generated tables the documents quote (SPEC §10). Never hand-edited."""

import statistics
from collections.abc import Sequence
from typing import Any

GROUP_CODES = {
    "potentially executable now": "E",
    "worth investigating with additional evidence": "I",
    "potentially suitable at higher capital": "H",
    "structurally unsuitable": "U",
}
SIDS = [f"S{i:02d}" for i in range(1, 16)]


def table(headers: Sequence[str], rows: Sequence[Sequence[Any]]) -> str:
    def cell(x: Any) -> str:
        if x is None:
            return ""
        if isinstance(x, float):
            return f"{x:,.2f}" if abs(x) < 1e5 else f"{x:,.0f}"
        return str(x)

    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    lines += ["| " + " | ".join(cell(x) for x in r) + " |" for r in rows]
    return "\n".join(lines)


def _pct(x: Any) -> str | None:
    return None if x is None else f"{x:.0%}"


def _usd(x: Any) -> str | None:
    return None if x is None else f"${x:,.0f}"


def underlying_table(rows: list[dict[str, Any]]) -> str:
    head = [
        "Name",
        "Class",
        "Price",
        "Contract notional",
        "HV60",
        "IV ~30d",
        "IV/HV60",
        "ATM spread ~30d",
        "Daily final spread",
        "0.30Δ put OI",
        "CSP collateral",
        "Step at put",
        "Deep-ITM spread",
        "Deep-ITM OI",
        "Weeklies (of 3)",
        "Beta",
        "Earnings ≤ T30",
    ]
    body: list[list[Any]] = []
    for r in rows:
        iv, hv = r.get("T30_atm_iv"), r.get("hv60")
        body.append(
            [
                r["name"],
                r["class"],
                _usd(r.get("price")),
                _usd(r.get("contract_notional")),
                _pct(hv),
                _pct(iv),
                None if not iv or not hv else round(iv / hv, 2),
                _pct(r.get("T30_atm_spread_pct")),
                _pct(r.get("T30_atm_spread_pct_daily")),
                r.get("T30_put30_oi"),
                _usd(r.get("T30_put30_csp_collateral")),
                r.get("T30_step_near_put30"),
                _pct(r.get("deep_itm_spread_pct")),
                r.get("deep_itm_oi"),
                r.get("weeklies_listed"),
                None if r.get("beta_spy_3y") is None else round(r["beta_spy_3y"], 2),
                r.get("earnings_before_t30"),
            ]
        )
    return table(head, body)


def history_table(rows: list[dict[str, Any]]) -> str:
    head = [
        "Name",
        "History in caches",
        "Dec 2024 sample",
        "Dec 2021 sample",
        "ORD ATM spread (all)",
        "ORD ATM spread (12m)",
        "IV − later RV (mean)",
        "Share IV > RV",
        "5th pct IV − RV",
    ]
    body = [
        [
            r["name"],
            r.get("history_caches"),
            r.get("depth_dec2024_answered"),
            r.get("depth_dec2021_answered"),
            _pct(r.get("ord_atm30_spread_median_all")),
            _pct(r.get("ord_atm30_spread_median_12m")),
            _pct(r.get("vrp_mean")),
            _pct(r.get("vrp_share_iv_above_rv")),
            _pct(r.get("vrp_p05")),
        ]
        for r in rows
    ]
    return table(head, body)


def group_matrix(screen: list[dict[str, Any]], names: list[str]) -> str:
    cells = {(r["name"], r["sid"]): GROUP_CODES.get(r["group"], "U") for r in screen}
    body = [[n, *(cells.get((n, s), "") for s in SIDS)] for n in names]
    return table(["Name", *SIDS], body)


def family_table(screen: list[dict[str, Any]]) -> str:
    head = [
        "ID",
        "Family",
        "E",
        "I",
        "H",
        "U",
        "Median capital",
        "Median friction",
        "Median stress loss / sleeve",
        "Median θ per $ (bp/day)",
        "Median vega per $ (bp)",
    ]
    body: list[list[Any]] = []
    for sid in SIDS:
        rows = [r for r in screen if r["sid"] == sid]
        if not rows:
            continue
        counts = [sum(GROUP_CODES.get(r["group"]) == c for r in rows) for c in "EIHU"]
        body.append(
            [
                sid,
                rows[0]["family"],
                *counts,
                _usd(_median(rows, "committed")),
                _pct(_median(rows, "friction_share")),
                _pct(_median(rows, "stress_loss_pct_sleeve")),
                _median(rows, "theta_per_committed_bp_day"),
                _median(rows, "vega_per_committed_bp"),
            ]
        )
    return table(head, body)


def collateral_table(screen: list[dict[str, Any]]) -> str:
    head = [
        "ID",
        "Family",
        "Median levered units",
        "Margin call at −30%, 1 unit",
        "Margin call at −30%, levered",
        "Sleeve exhausted at −20%, levered",
        "Median equity left at −30%, levered",
    ]
    body: list[list[Any]] = []
    for sid in SIDS:
        rows = [r for r in screen if r["sid"] == sid and r.get("c_levered_units")]
        if not rows:
            continue
        n = len(rows)
        body.append(
            [
                sid,
                rows[0]["family"],
                _median(rows, "c_levered_units"),
                f"{sum((r['c_m30_1u_call'] or 0) > 0 for r in rows)}/{n}",
                f"{sum((r['c_m30_lev_call'] or 0) > 0 for r in rows)}/{n}",
                f"{sum(bool(r['c_m20_lev_sleeve_exhausted']) for r in rows)}/{n}",
                _usd(_median(rows, "c_m30_lev_equity")),
            ]
        )
    return table(head, body)


def _median(rows: list[dict[str, Any]], key: str) -> float | None:
    xs = [float(r[key]) for r in rows if r.get(key) is not None]
    return round(statistics.median(xs), 2) if xs else None


def render(facts: list[str], under: list[dict[str, Any]], screen: list[dict[str, Any]]) -> str:
    names = [r["name"] for r in under]
    parts = [
        "# GPC-01 Phase 1: generated summary",
        "Generated by `just gpc run` from the caches; never hand-edited. Groups: E potentially "
        "executable now, I worth investigating, H suitable at higher capital, U structurally "
        "unsuitable (SPEC §9). Capital figures are illustrative (GP-03).",
        "## Snapshot\n\n" + "\n".join(f"- {f}" for f in facts),
        "## Underlyings\n\n" + underlying_table(under),
        "## History and compensation (caches)\n\n" + history_table(under),
        "## Groups by name and structure\n\n" + group_matrix(screen, names),
        "## Families\n\n" + family_table(screen),
        "## Scenario C: collateral stress\n\n" + collateral_table(screen),
    ]
    return "\n\n".join(parts) + "\n"
