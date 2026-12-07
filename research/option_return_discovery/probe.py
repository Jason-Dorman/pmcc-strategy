"""ORD's coverage probe (SPEC §4, ORD-02): what LSEG can give the research, before any pull.

Asks, on daily bars only:

1. each universe stock's and ETF's own closes from Dec 2017 under each exchange RIC (which RIC
   answers, and from when to when);
2. whether `adjustments="unadjusted"` returns the prices of the day (AAPL across its Aug 2020
   split), which an option's strike needs;
3. for a sample of stocks and monthly expiries 2018-2025, the at-the-money call and put and a ~5%
   out-of-the-money put and call, about 30 days before expiry: answered, and two-sided on the entry
   day and through expiry; strikes above $999.99 in tenths with a lower-case month letter;
4. SPXW and SPY options before 2018 (2012-2017), the same shape;
5. ex-dividend and earnings dates through `get_data`, trying the field names in `REFERENCE_TRIALS`.

Writes `data_cache/probes/ord_probe_{time}.json` (gitignored, never overwritten); the console
prints counts and dates only. An outage aborts and writes nothing (CLAUDE.md › LSEG).
"""

import json
import logging
import statistics
from collections.abc import Iterator, Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import polars as pl
import structlog
import typer

from pmcc.data.fetch import BarRequest, RicsResult, fetch_rics
from pmcc.data.provider import HistoryProvider, Interval, TransientError
from research.conditional_option_risk_pricing.data_acquisition import (
    OPTION_FIELDS,
    Caret,
    SessionKind,
    Spelling,
    _session,  # pyright: ignore[reportPrivateUsage]
    option_ric,
    two_sided,
    wide,
)
from research.conditional_option_risk_pricing.spread_pricing import Right
from research.option_return_discovery.universe import ETFS, STOCKS, Stock

ROOT = Path(__file__).resolve().parents[2]
PROBES = ROOT / "data_cache" / "probes"
UNDERLYING = ROOT / "data_cache" / "corp" / "underlying.parquet"

SAMPLE_STOCKS = (
    "AAPL",
    "MSFT",
    "JPM",
    "XOM",
    "KO",
    "AMZN",
    "GOOGL",
    "META",
    "T",
    "GE",
    "PFE",
    "BA",
)
SAMPLE_EXPIRIES = (
    date(2018, 3, 16),
    date(2019, 9, 20),
    date(2021, 3, 19),
    date(2022, 9, 16),
    date(2024, 3, 15),
    date(2025, 9, 19),
)
EARLY_EXPIRIES = (date(2012, 3, 16), date(2014, 3, 21), date(2016, 3, 18), date(2017, 9, 15))
DAYS_OUT = 30
REFERENCE_TRIALS: tuple[tuple[str, tuple[str, ...], dict[str, str]], ...] = (
    (
        "dividends",
        ("TR.DivExDate", "TR.DivUnadjustedGross"),
        {"SDate": "2018-01-01", "EDate": "2026-12-01"},
    ),
    (
        "events",
        ("TR.EventStartDate", "TR.EventType"),
        {"SDate": "2018-01-01", "EDate": "2026-12-01", "EventType": "RES"},
    ),
    (
        "eps_report_date",
        ("TR.EPSActReportDate",),
        {"SDate": "2018-01-01", "EDate": "2026-12-01", "Frq": "FQ"},
    ),
    (
        "eps_value_date",
        ("TR.EPSActValue.date", "TR.EPSActValue"),
        {"SDate": "2018-01-01", "EDate": "2026-12-01", "Frq": "FQ"},
    ),
)


def equity_spelling(root: str, strike: float) -> Spelling:
    big = strike >= 1000
    return Spelling(root, big, big, Caret.UPPER)


def nearest_session(sessions: Sequence[date], target: date) -> date | None:
    earlier = [d for d in sessions if d <= target]
    return max(earlier) if earlier else None


def strikes_near(spot: float) -> dict[str, list[float]]:
    """Candidate strikes: at the money on every plausible step, and ~5% out on a $5 grid."""
    atm = sorted({round(spot / s) * s for s in (1.0, 2.5, 5.0, 10.0)})
    return {
        "atm": atm,
        "otm_put": [round(spot * 0.95 / 5) * 5],
        "otm_call": [round(spot * 1.05 / 5) * 5],
    }


def closes_of(result: RicsResult, ric: str) -> dict[date, float]:
    return {d: f["TRDPRC_1"] for d, f in wide(result.series(ric)).items() if "TRDPRC_1" in f}


def series_row(result: RicsResult, ric: str) -> dict[str, Any]:
    days = sorted(closes_of(result, ric))
    if not days:
        return {"ric": ric, "answered": False}
    return {
        "ric": ric,
        "answered": True,
        "first": days[0].isoformat(),
        "last": days[-1].isoformat(),
        "bars": len(days),
    }


def life_summary(rows: pl.DataFrame, decision: date, expiry: date) -> dict[str, Any]:
    table = wide(rows)
    life = [d for d in sorted(table) if decision <= d <= expiry]
    sides = [two_sided(table[d]) for d in life]
    entry = table.get(decision, {})
    return {
        "bars": len(life),
        "entry_two_sided": two_sided(entry),
        "entry_iv": "IMP_VOLT" in entry,
        "entry_delta": "DELTA" in entry,
        "entry_oi": "OPINT_1" in entry,
        "life_two_sided_share": round(sum(sides) / len(sides), 3) if sides else None,
    }


def option_probe(
    provider: HistoryProvider,
    names: Sequence[Stock],
    spots: dict[str, dict[date, float]],
    expiries: Sequence[date],
) -> list[dict[str, Any]]:
    asks: list[dict[str, Any]] = []
    for stock in names:
        days = sorted(spots.get(stock.ticker, {}))
        for expiry in expiries:
            decision = nearest_session(days, expiry - timedelta(days=DAYS_OUT))
            if decision is None:
                asks.append(
                    {"name": stock.ticker, "expiry": expiry.isoformat(), "reason": "no spot"}
                )
                continue
            spot = spots[stock.ticker][decision]
            root = stock.root_on(decision)
            legs: list[tuple[str, Right, float, str]] = []
            for label, strikes in strikes_near(spot).items():
                rights = (
                    (Right.CALL, Right.PUT)
                    if label == "atm"
                    else ((Right.PUT,) if label == "otm_put" else (Right.CALL,))
                )
                for k in strikes:
                    for right in rights:
                        try:
                            ric = option_ric(equity_spelling(root, k), expiry, right, k)
                        except ValueError:
                            continue
                        legs.append((label, right, k, ric))
            asks.append(
                {
                    "name": stock.ticker,
                    "root": root,
                    "expiry": expiry,
                    "decision": decision,
                    "spot_bucket": _bucket(spot),
                    "legs": legs,
                }
            )
    rics = [leg[3] for a in asks for leg in a.get("legs", [])]
    request = BarRequest(
        OPTION_FIELDS,
        min(expiries) - timedelta(days=45),
        max(expiries) + timedelta(days=2),
        Interval.DAILY,
    )
    result = fetch_rics(provider, rics, request)
    return [_option_row(a, result) for a in asks]


def _bucket(spot: float) -> str:
    for edge in (25, 50, 100, 200, 500, 1000):
        if spot < edge:
            return f"<{edge}"
    return ">=1000"


def _option_row(ask: dict[str, Any], result: RicsResult) -> dict[str, Any]:
    if "legs" not in ask:
        return ask
    legs: list[dict[str, Any]] = []
    for label, right, strike, ric in ask["legs"]:
        row: dict[str, Any] = {"label": label, "right": right.value, "strike": strike, "ric": ric}
        if ric in result.answered:
            row |= life_summary(result.series(ric), ask["decision"], ask["expiry"])
        else:
            row["answered"] = False
        legs.append(row)
    return {
        "name": ask["name"],
        "root": ask["root"],
        "expiry": ask["expiry"].isoformat(),
        "decision": ask["decision"].isoformat(),
        "spot_bucket": ask["spot_bucket"],
        "legs": legs,
    }


def early_index_probe(provider: HistoryProvider) -> list[dict[str, Any]]:
    """SPXW (tenths, lower-case month) and SPY (cents) before 2018, from the CORP cache's closes."""
    under = pl.read_parquet(UNDERLYING)
    out: list[dict[str, Any]] = []
    families = (
        (
            "SPXW",
            "SPX",
            25.0,
            (Spelling("SPXW", True, True, Caret.UPPER), Spelling("SPXW", True, True, Caret.LOWER)),
        ),
        ("SPY", "SPY", 1.0, (Spelling("SPY", False, False, Caret.UPPER),)),
    )
    days: list[date] = under["day"].to_list()
    asks: list[tuple[str, date, date, str, float, str]] = []
    for name, col, step, spellings in families:
        closes = dict(zip(days, under[col].to_list(), strict=True))
        for expiry in EARLY_EXPIRIES:
            decision = nearest_session(days, expiry - timedelta(days=DAYS_OUT))
            if decision is None or closes[decision] is None:
                continue
            spot = float(closes[decision])
            for k, right in (
                (round(spot / step) * step, Right.CALL),
                (round(spot / step) * step, Right.PUT),
                (round(spot * 0.95 / step) * step, Right.PUT),
            ):
                for sp in spellings:
                    asks.append(
                        (name, expiry, decision, sp.name, k, option_ric(sp, expiry, right, k))
                    )
    request = BarRequest(OPTION_FIELDS, date(2012, 1, 1), date(2017, 10, 1), Interval.DAILY)
    result = fetch_rics(provider, [a[5] for a in asks], request)
    for name, expiry, decision, spelling, strike, ric in asks:
        row: dict[str, Any] = {
            "name": name,
            "expiry": expiry.isoformat(),
            "spelling": spelling,
            "strike": strike,
            "ric": ric,
            "answered": ric in result.answered,
        }
        if row["answered"]:
            row |= life_summary(result.series(ric), decision, expiry)
        out.append(row)
    return out


def reference_probe(reference: Any) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for label, fields, params in REFERENCE_TRIALS:
        row: dict[str, Any] = {"trial": label, "fields": list(fields), "parameters": params}
        try:
            table: pl.DataFrame = reference.records(["AAPL.O", "JPM.N"], fields, params)
        except TransientError as exc:
            row["error"] = str(exc)[:300]
            out.append(row)
            continue
        row["columns"] = table.columns
        row["rows"] = table.height
        row["non_null"] = {c: table[c].drop_nulls().len() for c in table.columns}
        row["head"] = table.head(3).rows()
        row["tail"] = table.tail(2).rows()
        out.append(row)
    return out


def unadjusted_probe(reference: Any, provider: HistoryProvider) -> dict[str, Any]:
    start, end = date(2020, 8, 20), date(2020, 9, 5)
    raw = reference.unadjusted(["AAPL.O"], ["TRDPRC_1"], start, end)
    adj = fetch_rics(provider, ["AAPL.O"], BarRequest(("TRDPRC_1",), start, end, Interval.DAILY))
    un = {d: f["TRDPRC_1"] for d, f in wide(raw.rows).items() if "TRDPRC_1" in f}
    ad = closes_of(adj, "AAPL.O")
    ratios = {d.isoformat(): round(un[d] / ad[d], 3) for d in sorted(un) if d in ad}
    return {"unadjusted_over_adjusted": ratios}


def run(provider: HistoryProvider, reference: Any) -> dict[str, Any]:
    today = datetime.now(UTC).date()
    names = [*STOCKS, *ETFS]
    rics = [r for s in names for r in s.rics]
    bars = fetch_rics(
        provider,
        rics,
        BarRequest(("TRDPRC_1",), date(2017, 12, 1), today + timedelta(days=1), Interval.DAILY),
    )
    sample = [s for s in STOCKS if s.ticker in SAMPLE_STOCKS]
    raw = reference.unadjusted(
        [s.rics[0] for s in sample], ["TRDPRC_1"], date(2018, 1, 1), date(2025, 9, 1)
    )
    spots = {
        s.ticker: {
            d: f["TRDPRC_1"]
            for d, f in wide(raw.rows.filter(pl.col("ric") == s.rics[0])).items()
            if "TRDPRC_1" in f
        }
        for s in sample
    }
    return {
        "probed_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "stocks": [series_row(bars, r) for r in rics],
        "unadjusted": unadjusted_probe(reference, provider),
        "options": option_probe(provider, sample, spots, SAMPLE_EXPIRIES),
        "early_index": early_index_probe(provider),
        "reference": reference_probe(reference),
    }


def console_lines(report: dict[str, Any]) -> Iterator[str]:
    missing = [r["ric"] for r in report["stocks"] if not r["answered"]]
    late = [
        f"{r['ric']} from {r['first']}"
        for r in report["stocks"]
        if r["answered"] and r["first"] > "2018-01-05"
    ]
    short = [
        f"{r['ric']} to {r['last']}"
        for r in report["stocks"]
        if r["answered"] and r["last"] < "2026-11-01"
    ]
    yield f"stock RICs: {len(report['stocks'])} asked, unanswered {missing}"
    yield f"  starting late: {late}"
    yield f"  ending early: {short}"
    yield f"unadjusted/adjusted AAPL: {report['unadjusted']['unadjusted_over_adjusted']}"
    for row in report["options"]:
        if "legs" not in row:
            yield f"{row['name']} {row['expiry']}: {row.get('reason')}"
            continue
        legs = row["legs"]
        ans = [g for g in legs if g.get("bars")]
        entry = sum(1 for g in ans if g["entry_two_sided"])
        shares = [g["life_two_sided_share"] for g in ans if g["life_two_sided_share"] is not None]
        med = f"{statistics.median(shares):.0%}" if shares else "n/a"
        ks = sorted({g["strike"] for g in ans if g["label"] == "atm"})
        yield (
            f"{row['name']:<6}{row['expiry']} {row['spot_bucket']:>6}  answered "
            f"{len(ans)}/{len(legs)}"
            f"  entry 2-sided {entry}  life 2-sided median {med}  atm strikes {ks}"
        )
    for row in report["early_index"]:
        tail = (
            (
                f"bars {row['bars']} entry 2-sided {row['entry_two_sided']} life "
                f"{row['life_two_sided_share']}"
            )
            if row["answered"]
            else "unanswered"
        )
        yield f"early {row['name']:<5}{row['expiry']} {row['spelling'][:40]:<40} {tail}"
    for row in report["reference"]:
        if "error" in row:
            yield f"reference {row['trial']}: error {row['error'][:160]}"
        else:
            yield f"reference {row['trial']}: rows {row['rows']} non-null {row['non_null']}"


def write_report(report: dict[str, Any]) -> Path:
    PROBES.mkdir(parents=True, exist_ok=True)
    path = PROBES / f"ord_probe_{datetime.now(UTC):%Y%m%dT%H%M%S}.json"
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(report, handle, indent=2, default=str)
        handle.write("\n")
    return path


app = typer.Typer(add_completion=False, help="ORD coverage probe.")


@app.command()
def main(session: SessionKind = SessionKind.AUTO) -> None:
    structlog.configure(wrapper_class=structlog.make_filtering_bound_logger(logging.ERROR))
    from pmcc.data.lseg.reference import lseg_reference

    with _session(session) as provider:
        report = run(provider, lseg_reference())
    path = write_report(report)
    for line in console_lines(report):
        typer.echo(line.encode("ascii", "replace").decode("ascii"))
    typer.echo(f"report: {path.relative_to(ROOT).as_posix()}")


if __name__ == "__main__":
    app()
