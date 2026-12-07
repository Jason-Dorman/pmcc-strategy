"""FTG-01's CSV samples, cut from the probe's saved answers (no LSEG).

Reads the newest `data_cache/probes/ftg_{part}_*.json` of each part and writes small CSVs to
`research/ftg_data_probe/samples/`: a status line for every field trial, and a few rows of each
dataset that answered. Analyst names are left out; brokers stay, as LSEG labels them.
"""

import csv
import json
import re
import statistics
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

import typer

ROOT = Path(__file__).resolve().parents[2]
PROBES = ROOT / "data_cache" / "probes"
OUT = Path(__file__).resolve().parent / "samples"
RECORD_PARTS = ("supply_chain", "estimates", "follow_up", "follow_up_2", "events")
Report = dict[str, Any]


def latest(part: str) -> Report:
    stamp = re.compile(rf"ftg_{part}_\d{{8}}T\d{{6}}\.json")
    files = sorted(f for f in PROBES.glob(f"ftg_{part}_*.json") if stamp.fullmatch(f.name))
    if not files:
        raise typer.BadParameter(f"no probe answer for {part}: run `just ftg-probe --part {part}`")
    return json.loads(files[-1].read_text(encoding="utf-8"))


def status_of(row: Report) -> str:
    """A trial's outcome in one word, from LSEG's own wording."""
    error = str(row.get("error", ""))
    if not error:
        return "answered" if row.get("n_filled_rows") else "empty"
    for needle, word in (
        ("access to field(s) denied", "access_denied"),
        ("Insufficient scope", "no_scope"),
        ("Unable to resolve", "unknown_field"),
        ("unrecognized for parameter", "bad_parameter"),
        ("is unexpected in formula", "bad_parameter"),
        ("timed out", "timeout"),
        ("Unable to collect data", "no_data_for_combination"),
    ):
        if needle in error:
            return word
    return "error"


def write(name: str, header: Sequence[str], rows: Iterable[Sequence[Any]]) -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / name
    with path.open("w", encoding="utf-8", newline="") as handle:
        out = csv.writer(handle, lineterminator="\n")
        out.writerow(header)
        out.writerows(rows)
    return path


def field_status() -> Path:
    rows: list[list[Any]] = []
    for part in RECORD_PARTS:
        for row in latest(part)["answer"]:
            rows.append(
                [
                    part,
                    row["trial"],
                    " ".join(row["fields"]),
                    json.dumps(row["parameters"], sort_keys=True),
                    status_of(row),
                    row.get("n_rows", ""),
                    row.get("n_filled_rows", ""),
                    str(row.get("error", ""))[:160].replace("\n", " "),
                ]
            )
    docs = latest("documents")["answer"]
    for news in docs["news"]:
        rows.append(
            [
                "documents",
                news["trial"],
                news["query"],
                f"{news['start']}..{news['end']}",
                status_of(news),
                news.get("n_rows", ""),
                "",
                str(news.get("error", "")).split("\n")[0][:160],
            ]
        )
    for filing in docs["filings"]:
        rows.append(["documents", filing["trial"], "filings search", "", *filing_status(filing)])
    header = ("part", "trial", "fields", "parameters", "status", "rows", "filled", "lseg_message")
    return write("field_status.csv", header, rows)


def filing_status(filing: Report) -> list[Any]:
    if "error" in filing:
        return ["error", "", "", str(filing["error"])[:160]]
    answer: Report = filing["answer"]
    found: list[Report] = answer.get("data", {}).get("FinancialFiling", [])
    total = found[0]["_metadata"]["totalCount"] if found else 0
    warnings: list[Report] = answer.get("extensions", {}).get("warnings", [])
    note = "; ".join(f"{w.get('type')}: {w.get('field')}" for w in warnings)
    status = "metadata_only" if warnings else "answered"
    return [status, total, 0 if warnings else len(found), note]


def trial(part: str, name: str) -> Report:
    return next(r for r in latest(part)["answer"] if r["trial"] == name)


def records_csv(file: str, rows_of: Sequence[tuple[str, str]], keep: int | None = None) -> Path:
    """The rows of each (part, trial), the trial's name first, at most `keep` of each."""
    header: list[str] = []
    rows: list[list[Any]] = []
    for part, name in rows_of:
        answer = trial(part, name)
        header = ["trial", *answer["columns"]]
        rows += [[name, *r] for r in answer["rows"][:keep]]
    return write(file, header, rows)


def detail_csv() -> Path:
    answer = trial("follow_up", "fu_detail_range_2019q1")
    dated = sorted((r for r in answer["rows"] if r[2]), key=lambda r: r[2])
    picked = dated[:15] + [r for r in dated if r[2].startswith("2019-01-29T2")][:15]
    return write("estimates_detail_revisions.csv", answer["columns"], picked)


def guidance_csv() -> Path:
    answer = trial("follow_up_2", "fu2_guidance:TR.GuidanceText")
    rows = [[*r[:3], (r[3] or "")[:240]] for r in answer["rows"] if r[1]][:20]
    return write("guidance_text_sample.csv", answer["columns"], rows)


def actuals_csv() -> Path:
    answer = trial("estimates", "est_actuals")
    rows = [r for r in answer["rows"] if r[2] and r[2] >= "2025-07-01"]
    return write("actuals_report_times.csv", answer["columns"], rows)


def prices_csvs() -> list[Path]:
    prices = latest("prices")["answer"]
    coverage = write(
        "prices_coverage.csv",
        ("ric", "first", "last", "bars", "days_with_close", "days_two_sided_bid_ask"),
        [
            [h["ric"], h["first"], h["last"], h["bars"], h["days_with_close"], h["days_two_sided"]]
            for h in prices["history"]
        ],
    )
    sample = write(
        "prices_daily_sample.csv",
        ("ric", "day", "close_adjusted", "bid", "ask", "volume"),
        [
            [ric, day, f.get("TRDPRC_1"), f.get("BID"), f.get("ASK"), f.get("ACVOL_UNS")]
            for ric, days in prices["history_sample"].items()
            for day, f in days
        ],
    )
    splits = write(
        "prices_split_check.csv",
        ("ric", "day", "unadjusted_over_adjusted_get_history", "get_data_adjusted_0_ratio"),
        [
            [h["ric"], day, ratio, g["ratios"].get(day)]
            for h, g in zip(
                prices["splits_get_history_unadjusted"],
                prices["splits_get_data_adjusted_0"],
                strict=True,
            )
            for day, ratio in h["ratios"].items()
        ],
    )
    return [coverage, sample, splits]


def option_rows() -> list[list[Any]]:
    out: list[list[Any]] = []
    for row in latest("options")["answer"]["rows"]:
        legs: list[Report] = row["legs"]
        answered = [g for g in legs if g.get("answered")]
        shares = [g["life_two_sided_share"] for g in answered if g["life_two_sided_share"]]
        out.append(
            [
                row["name"],
                row["expiry"],
                row["decision"],
                row["spot_unadjusted"],
                len(legs),
                len(answered),
                sum(1 for g in answered if g["entry_two_sided"]),
                sum(1 for g in answered if g["entry_quote"].get("IMP_VOLT") is not None),
                sum(1 for g in answered if g["entry_quote"].get("DELTA") is not None),
                round(statistics.median(shares), 3) if shares else "",
            ]
        )
    return out


def options_csvs() -> list[Path]:
    coverage = write(
        "options_coverage.csv",
        (
            "name",
            "expiry",
            "decision",
            "spot_unadjusted",
            "legs_asked",
            "legs_answered",
            "entry_two_sided",
            "entry_iv",
            "entry_delta",
            "median_life_two_sided_share",
        ),
        option_rows(),
    )
    quotes: list[list[Any]] = []
    for row in latest("options")["answer"]["rows"]:
        for leg in row["legs"]:
            if (
                leg.get("answered")
                and leg["label"] == "atm"
                and row["name"] in ("NVDA.O", "SWKS.O")
            ):
                quotes += [
                    [leg["ric"], leg["right"], leg["strike"], day, *(f.get(k) for k in FIELDS)]
                    for day, f in leg["sample"]
                ]
    sample = write("options_quotes_sample.csv", ("ric", "right", "strike", "day", *FIELDS), quotes)
    split = latest("option_splits")["answer"]
    split_rows = [
        [ric, day, *(f.get(k) for k in FIELDS)]
        for ric, days in split.items()
        if days
        for day, f in days
    ]
    splits = write("options_split_sample.csv", ("ric", "day", *FIELDS), split_rows)
    return [coverage, sample, splits]


FIELDS = ("BID", "ASK", "MID_PRICE", "TRDPRC_1", "IMP_VOLT", "DELTA", "OPINT_1")


def main() -> None:
    paths = [
        field_status(),
        records_csv(
            "estimates_consensus_asof.csv",
            [
                ("estimates", "est_asof_2019_fq1"),
                ("estimates", "est_asof_2022_fq1"),
                ("estimates", "est_now_fq1"),
            ],
        ),
        records_csv("estimates_fixed_quarter_daily.csv", [("follow_up", "fu_fixed_quarter_daily")]),
        detail_csv(),
        actuals_csv(),
        guidance_csv(),
        *prices_csvs(),
        *options_csvs(),
    ]
    for path in paths:
        typer.echo(path.relative_to(ROOT).as_posix())


if __name__ == "__main__":
    typer.run(main)
