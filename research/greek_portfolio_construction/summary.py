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
SIDS = ["S01", "S02", "S03", "S03w", "S04", "S04w", *(f"S{i:02d}" for i in range(5, 16))]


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


def reconciliation_table(positions: list[dict[str, Any]]) -> str:
    """P1-1: rows where maximum loss, stress loss and collateral don't tie, by structure."""
    head = ["ID", "Rows", "Req ≠ max loss (defined risk)", "Stress > max loss", "CSP req off"]
    body: list[list[Any]] = []
    for sid in SIDS:
        rows = [r for r in positions if r["sid"] == sid and "recon_breaks" in r]
        if not rows:
            continue
        body.append(
            [
                sid,
                len(rows),
                sum(r["recon_defined_req_eq_max_loss"] is False for r in rows),
                sum(r["recon_stress_within_max_loss"] is False for r in rows),
                sum(r["recon_csp_req_eq_strike_less_premium"] is False for r in rows),
            ]
        )
    return table(head, body)


def breaks_list(positions: list[dict[str, Any]]) -> str:
    rows = [r for r in positions if r.get("recon_breaks")]
    body = [
        [
            r["name"],
            r["sid"],
            r["recon_breaks"],
            r["max_loss_theoretical"],
            r["stress_loss"],
            r.get("model_uncertainty_excess"),
            r["requirement_b"],
        ]
        for r in rows
    ]
    head = ["Name", "ID", "Breaks", "Max loss", "Stress loss", "Model excess", "Requirement (B)"]
    return table(head, body) if body else "No row breaks a check."


def settlement_table(screen: list[dict[str, Any]], sleeve: float) -> str:
    """GP-23 §1: gross assignment cash against the net settlement cash, by structure, and the rows
    that fit A or B but carry the temporary-debit flag."""
    head = [
        "ID",
        "Rows",
        f"Gross assignment > ${sleeve:,.0f}",
        f"Net settlement > ${sleeve:,.0f}",
        "Fit A or B",
        "Fit with temporary-debit flag",
    ]
    body: list[list[Any]] = []
    for sid in SIDS:
        rows = [r for r in screen if r["sid"] == sid and "net_settlement" in r]
        if not rows:
            continue
        body.append(
            [
                sid,
                len(rows),
                sum(r["assignment_cash"] > sleeve for r in rows),
                sum(r["net_settlement"] > sleeve for r in rows),
                sum(bool(r["fits_a"] or r["fits_b"]) for r in rows),
                sum(bool(r["fits_a_temp_debit"] or r["fits_b_temp_debit"]) for r in rows),
            ]
        )
    return table(head, body)


def allocation_table(
    screen: list[dict[str, Any]], allocations: Sequence[tuple[float, float]]
) -> str:
    """P1-3: names where one unit fits, per structure, at each (core, sleeve) split."""
    tags = [f"alloc_{c / 1000:g}_{s / 1000:g}" for c, s in allocations]
    head = [
        "ID",
        *(f"{c / 1000:g}k/{s / 1000:g}k {k}" for c, s in allocations for k in ("A/B", "C")),
    ]
    body: list[list[Any]] = []
    for sid in SIDS:
        rows = [r for r in screen if r["sid"] == sid and f"{tags[0]}_ab" in r]
        if not rows:
            continue
        cells = [sum(bool(r[f"{t}_{k}"]) for r in rows) for t in tags for k in ("ab", "c")]
        body.append([sid, *cells])
    return table(head, body)


def timestamp_table(stamps: list[dict[str, Any]]) -> str:
    head = [
        "Name",
        "Daily close",
        "15:00 bar last trade",
        "Diff %",
        "Median |ΔIV| pts",
        "Max |ΔIV| pts",
        "Median |ΔΔ|",
        "Max |ΔΔ|",
    ]
    body = [
        [
            r["name"],
            r["daily_close"],
            r["hour_last_trade"],
            r["diff_pct"],
            r["iv_change_median_pts"],
            r["iv_change_max_pts"],
            r["delta_change_median"],
            r["delta_change_max"],
        ]
        for r in stamps
    ]
    return table(head, body)


def adjacent_sides(
    positions: list[dict[str, Any]], first: dict[tuple[str, str, float], float]
) -> tuple[int, int, int]:
    """S12's sides whose wing is the probe's first listed strike beyond the short (P1-7): (adjacent,
    not adjacent, short not probed). `first` maps (name, right, short) to that strike."""
    counts = [0, 0, 0]
    for r in positions:
        if r["sid"] != "S12" or not r.get("legs"):
            continue
        legs = [leg.split() for leg in r["legs"].split("; ")]
        for right in ("P", "C"):
            short = next(float(x[3]) for x in legs if x[1] == right and x[0].startswith("-"))
            wing = next(float(x[3]) for x in legs if x[1] == right and x[0].startswith("+"))
            f = first.get((r["name"], right, short))
            counts[2 if f is None else 0 if f == wing else 1] += 1
    return counts[0], counts[1], counts[2]


def condor_wings(
    positions: list[dict[str, Any]], first: dict[tuple[str, str, float], float] | None = None
) -> str:
    """P1-7: S11 against S12 per name, and whether S12's wings are the adjacent listed strikes."""
    legs = {(r["name"], r["sid"]): r.get("legs") for r in positions}
    names = sorted({n for n, s in legs if s == "S11"})
    same = [
        n for n in names if legs.get((n, "S11")) and legs.get((n, "S11")) == legs.get((n, "S12"))
    ]
    text = (
        f"S11 and S12 both built for {sum(bool(legs.get((n, 'S12'))) for n in names)} names; "
        f"identical legs in {len(same)}" + (f" ({', '.join(same)})" if same else "") + "."
    )
    if first:
        adj, off, unprobed = adjacent_sides(positions, first)
        text += (
            f" S12's wing is the adjacent listed strike on {adj} sides, not on {off}; {unprobed} "
            "sides have a short the probe didn't ask about. Where the legs are identical, S11's "
            "next z-level strike already is the adjacent listed strike."
        )
    return text


def render(
    facts: list[str],
    under: list[dict[str, Any]],
    screen: list[dict[str, Any]],
    positions: list[dict[str, Any]] | None = None,
    stamps: list[dict[str, Any]] | None = None,
    cfg: Any = None,
    first: dict[tuple[str, str, float], float] | None = None,
) -> str:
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
    if positions is not None:
        parts += [
            "## Reconciliation: maximum loss, stress loss and collateral (P1-1)\n\n"
            "Stress revalues American legs with a binomial tree, XSP's with BSM (GP-23). Model "
            "excess: the stress loss beyond the payoff bound, reported as model uncertainty and "
            "never clipped.\n\n"
            + reconciliation_table(positions)
            + "\n\n"
            + breaks_list(positions),
            "## Adjacent condor wings (P1-7)\n\n" + condor_wings(positions, first),
        ]
    if cfg is not None:
        parts += [
            "## Assignment cash: gross and net of protection (GP-23)\n\n"
            "Gross: strike × 100 for every short put (none for XSP). Net: what settling the "
            "assignments needs once the protective long puts are exercised: nothing for a short "
            "put covered at the same or a higher strike, the maximum loss for a credit spread or "
            "condor, the strike × 100 for an uncovered put. Fit rests on the net figure; a fitting "
            "row whose gross figure exceeds the sleeve carries the temporary-debit flag.\n\n"
            + settlement_table(screen, cfg.accounts.sleeve),
            "## One unit's fit at each core/sleeve split (P1-3, GP-23)\n\n"
            "Names where one unit fits. A/B: the sleeve covers the requirement, the net "
            "settlement cash and, for defined risk, the maximum loss. C: initial buying power "
            "covers opening it and maintenance excess covers holding it.\n\n"
            + allocation_table(screen, cfg.accounts.allocations),
        ]
    if stamps is not None:
        parts.append(
            "## Option quotes against the underlying's same-hour trade (P1-4)\n\n"
            + timestamp_table(stamps)
        )
    return "\n\n".join(parts) + "\n"
