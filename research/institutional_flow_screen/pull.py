"""IFA-01's LSEG pull (SPEC §2): daily bars, unadjusted closes, distributions and launch dates.

Everything lands under the gitignored `data_cache/ifa/`, each file written once and never
overwritten; a rerun skips what is kept, so the pull resumes.

- **bars** (`bars.parquet`): OPEN, HIGH, LOW, CLOSE and volume, split-adjusted (LSEG's default),
  for every candidate spelling of each instrument, asked in five-year windows (one request each,
  so no answer comes near LSEG's row limit).
- **unadjusted** (`unadjusted.parquet`): the ETFs' unadjusted closes, for the spelling the bars
  chose, so distributions can be scaled to the bars (SPEC §2.1).
- **dividends** (`dividends.json`), **launch** (`launch.json`): `get_data` answers, as sent.

A failure raises before anything is written (CLAUDE.md › LSEG: an outage is never "no data"),
except the launch dates, which are informational: their failure is recorded under `errors/`.
"""

from collections.abc import Sequence
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import polars as pl

from pmcc.data.fetch import BarRequest, fetch_rics
from pmcc.data.provider import HistoryProvider, Interval, TransientError
from research.conditional_option_risk_pricing.pull import write_new
from research.fundamental_transmission.lseg_pull import write_once

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / "data_cache" / "ifa"
BARS = CACHE / "bars.parquet"
UNADJUSTED = CACHE / "unadjusted.parquet"
DIVIDENDS = CACHE / "dividends.json"
LAUNCH = CACHE / "launch.json"

START = date(2006, 10, 2)  # warm-up for the 20-session and month-end features (SPEC §2)
END_EXCLUSIVE = date(2026, 12, 5)  # the last session kept is Fri 2026-12-04
WINDOWS = (
    (START, date(2012, 1, 1)),
    (date(2012, 1, 1), date(2017, 1, 1)),
    (date(2017, 1, 1), date(2022, 1, 1)),
    (date(2022, 1, 1), END_EXCLUSIVE),
)
BAR_FIELDS = ("OPEN_PRC", "HIGH_1", "LOW_1", "TRDPRC_1", "ACVOL_UNS")

# Each instrument's candidate spellings; the one with the longest history is used.
SPELLINGS: dict[str, tuple[str, ...]] = {
    "SPY": ("SPY.P", "SPY"),
    "QQQ": ("QQQ.O", "QQQ"),
    "IWM": ("IWM.P", "IWM"),
    "AGG": ("AGG.P", "AGG"),
    "TLT": ("TLT.O", "TLT.P", "TLT"),
    "IEF": ("IEF.O", "IEF.P", "IEF"),
    "VIX": (".VIX",),
    "SPX": (".SPX",),
}
FUNDS = ("SPY", "QQQ", "IWM", "AGG", "TLT", "IEF")
DIVIDEND_FIELDS = ("TR.DivExDate", "TR.DivUnadjustedGross")
DIVIDEND_DATES = {"SDate": "2006-01-01", "EDate": "2026-12-31"}
LAUNCH_FIELDS = ("TR.FundLaunchDate",)


def all_spellings() -> list[str]:
    return [r for rics in SPELLINGS.values() for r in rics]


def requests_left() -> dict[str, int]:
    """Requests each part still needs (zero once its file is kept)."""
    n = len(WINDOWS)
    return {
        "bars": 0 if BARS.exists() else n,
        "unadjusted": 0 if UNADJUSTED.exists() else n,
        "dividends": 0 if DIVIDENDS.exists() else 1,
        "launch": 0 if LAUNCH.exists() else 1,
    }


def chosen(bars: pl.DataFrame) -> dict[str, str]:
    """Each instrument's spelling with the most closes in `bars` (absent when none answered)."""
    counts = bars.filter(pl.col("field") == "TRDPRC_1").group_by("ric").len()
    by_ric = dict(zip(counts["ric"].to_list(), counts["len"].to_list(), strict=True))
    out: dict[str, str] = {}
    for name, rics in SPELLINGS.items():
        best = max(rics, key=lambda r: by_ric.get(r, 0))
        if by_ric.get(best, 0) > 0:
            out[name] = best
    return out


def pull_bars(provider: HistoryProvider) -> None:
    if BARS.exists():
        return
    rics = all_spellings()
    frames: list[pl.DataFrame] = []
    misses: dict[str, list[str]] = {}
    for start, end in WINDOWS:
        result = fetch_rics(provider, rics, BarRequest(BAR_FIELDS, start, end, Interval.DAILY))
        frames.append(result.history.rows)
        misses[start.isoformat()] = sorted(result.misses)
        print(f"  bars {start}: {len(result.answered)} of {len(rics)} spellings answered")
    rows = pl.concat(frames).unique(["bar_start", "ric", "field"]).sort("ric", "bar_start")
    write_new(rows, BARS, {"asked": rics, "fields": list(BAR_FIELDS), "misses": misses})


def pull_unadjusted(explore: Any) -> None:
    if UNADJUSTED.exists():
        return
    pick = chosen(pl.read_parquet(BARS))
    rics = [pick[f] for f in FUNDS if f in pick]
    frames = [explore.unadjusted(rics, ("TRDPRC_1",), s, e) for s, e in WINDOWS]
    rows = pl.concat(frames).unique(["bar_start", "ric", "field"]).sort("ric", "bar_start")
    write_new(rows, UNADJUSTED, {"asked": rics})
    print(f"  unadjusted: {rows.height} rows")


def pull_records(explore: Any, path: Path, fields: Sequence[str], params: dict[str, str]) -> None:
    if path.exists():
        return
    pick = chosen(pl.read_parquet(BARS))
    rics = [pick[f] for f in FUNDS if f in pick]
    columns, rows = explore.records(rics, fields, params or None)
    write_once(path, {"universe": rics, "fields": list(fields), "parameters": params,
                      "columns": columns, "rows": rows})  # fmt: skip
    print(f"  {path.stem}: {len(rows)} rows")


def pull(provider: HistoryProvider, explore: Any) -> list[str]:
    """Every part not yet kept; returns the informational parts that failed."""
    pull_bars(provider)
    pull_unadjusted(explore)
    pull_records(explore, DIVIDENDS, DIVIDEND_FIELDS, DIVIDEND_DATES)
    try:
        pull_records(explore, LAUNCH, LAUNCH_FIELDS, {})
    except TransientError as exc:
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
        write_once(CACHE / "errors" / f"launch_{stamp}.json", {"error": str(exc)[:2000]})
        return ["launch"]
    return []
