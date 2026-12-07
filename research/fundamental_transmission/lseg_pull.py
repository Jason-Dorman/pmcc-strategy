"""LSEG acquisition (SPEC §3): actuals, consensus paths, analyst detail and daily prices.

Every answer is kept as LSEG sent it, one file per request, under the gitignored
`data_cache/ftg/lseg/`, and never overwritten: a rerun skips what is already there, so a pull
resumes. Normalization (`normalize.py`) reads only these files.

- **actuals** (2 requests): I/B/E/S quarterly EPS and revenue actuals with their report time
  (US Eastern wall clock, no zone; FEASIBILITY §3), fiscal period and period end.
- **consensus** (20 requests): each name's FQ1 and FQ2 consensus (mean, standard deviation,
  count) for EPS and revenue on every calculation date, a calendar year a request. Each row
  carries its absolute fiscal period, so a quarter's path is matched by period, never by row.
- **detail** (needs actuals): every broker estimate for each fiscal quarter that was FQ1 or FQ2
  during the study, with its own UTC timestamp, EPS and revenue asked separately (FEASIBILITY
  §2: fields of different families don't align by row).
- **prices**: daily OHLC, volume, split-adjusted (LSEG's default) for the ten names, SPY, SOXX
  and XLK; and unadjusted closes for the ten (to derive split factors).

A request LSEG fails is retried, then recorded under `errors/` (never as an empty answer) and the
run ends non-zero, so the next run asks it again. A closed session aborts before anything is
asked (CLAUDE.md › LSEG).
"""

import json
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, final

from pmcc.data.fetch import BarRequest, fetch_rics
from pmcc.data.lseg.explore import LsegExplore
from pmcc.data.provider import HistoryProvider, Interval, TransientError
from research.conditional_option_risk_pricing.pull import write_new
from research.fundamental_transmission import universe as u

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data_cache" / "ftg" / "lseg"
RETRY_SECONDS = (3.0, 10.0, 30.0)

EPS_ACTUALS = (
    "TR.EPSActValue",
    "TR.EPSActValue.date",
    "TR.EPSActValue.fperiod",
    "TR.EPSActValue.periodenddate",
)
REVENUE_ACTUALS = (
    "TR.RevenueActValue",
    "TR.RevenueActValue.date",
    "TR.RevenueActValue.fperiod",
    "TR.RevenueActValue.periodenddate",
)
CONSENSUS = (
    "TR.EPSMean",
    "TR.EPSMean.calcdate",
    "TR.EPSMean.fperiod",
    "TR.EPSStdDev",
    "TR.EPSNumOfEst",
    "TR.RevenueMean",
    "TR.RevenueMean.calcdate",
    "TR.RevenueMean.fperiod",
    "TR.RevenueStdDev",
    "TR.RevenueNumOfEst",
)
DETAIL: dict[str, tuple[str, ...]] = {
    "eps": (
        "TR.EPSEstValue",
        "TR.EPSEstValue.date",
        "TR.EPSEstValue.fperiod",
        "TR.EPSEstValue.brokername",
        "TR.EPSEstValue.analystname",
    ),
    "revenue": (
        "TR.RevenueEstValue",
        "TR.RevenueEstValue.date",
        "TR.RevenueEstValue.fperiod",
        "TR.RevenueEstValue.brokername",
        "TR.RevenueEstValue.analystname",
    ),
}
PRICE_FIELDS = ("TRDPRC_1", "OPEN_PRC", "HIGH_1", "LOW_1", "ACVOL_UNS")
GROUP_DAYS = 45  # names whose detail windows start within this many days share a request
DETAIL_LEAD_DAYS = 7


@final
@dataclass(frozen=True, slots=True)
class Ask:
    """One `get_data` request and the file its answer is kept in."""

    part: str
    key: str
    universe: tuple[str, ...]
    fields: tuple[str, ...]
    parameters: dict[str, str] = field(default_factory=dict[str, str])

    @property
    def path(self) -> Path:
        return RAW / self.part / f"{self.key}.json"


# ── what to ask ──────────────────────────────────────────────────────────────────────────────


def actuals_asks() -> list[Ask]:
    span = {
        "Period": "FQ0",
        "Frq": "FQ",
        "SDate": u.ESTIMATES_FROM.isoformat(),
        "EDate": u.DATA_TO.isoformat(),
    }
    return [
        Ask("actuals", "eps", u.RICS, EPS_ACTUALS, span),
        Ask("actuals", "revenue", u.RICS, REVENUE_ACTUALS, span),
    ]


def consensus_asks() -> list[Ask]:
    asks: list[Ask] = []
    for year in range(u.ESTIMATES_FROM.year, u.DATA_TO.year + 1):
        end = min(date(year, 12, 31), u.DATA_TO - timedelta(days=1))
        for rel in ("FQ1", "FQ2"):
            params = {"Period": rel, "SDate": f"{year}-01-01", "EDate": end.isoformat(), "Frq": "D"}
            asks.append(Ask("consensus", f"{rel}_{year}", u.RICS, CONSENSUS, params))
    return asks


def period_parameter(label: str) -> str:
    """An absolute quarter as `get_data`'s Period wants it: FY2019Q2 → FQ22019 (FEASIBILITY §2)."""
    if len(label) != 8 or not label.startswith("FY") or label[6] != "Q":
        raise ValueError(f"not a fiscal quarter label: {label!r}")
    return f"FQ{label[7]}{label[2:6]}"


def next_label(label: str) -> str:
    """The fiscal quarter after `label`: FY2019Q4 → FY2020Q1."""
    year, quarter = int(label[2:6]), int(label[7])
    return f"FY{year + 1}Q1" if quarter == 4 else f"FY{year}Q{quarter + 1}"


@final
@dataclass(frozen=True, slots=True)
class Window:
    ticker: str
    label: str
    start: date
    end: date


def detail_windows(reports: dict[str, list[tuple[str, date]]]) -> list[Window]:
    """For each name, each quarter that was FQ1 or FQ2 during the study: from a week before the
    report two quarters back (when it became FQ2) to two days after its own report."""
    out: list[Window] = []
    for ticker, rows in reports.items():
        labels = [label for label, _ in rows]
        days = [day for _, day in rows]
        upcoming = next_label(labels[-1])
        labels += [upcoming, next_label(upcoming)]
        days += [u.DATA_TO, u.DATA_TO]
        for i, label in enumerate(labels):
            end = min(days[i] + timedelta(days=2), u.DATA_TO)
            if end < u.EVENTS_FROM or i < 2:
                continue
            start = days[i - 2] - timedelta(days=DETAIL_LEAD_DAYS)
            if start > u.EVENTS_TO:
                continue
            out.append(Window(ticker, label, start, end))
    return out


def detail_asks(windows: Sequence[Window]) -> list[Ask]:
    """Windows grouped by label and nearby start, so names on similar fiscal calendars share a
    request; EPS and revenue asked separately."""
    asks: list[Ask] = []
    by_label: dict[str, list[Window]] = {}
    for w in windows:
        by_label.setdefault(w.label, []).append(w)
    for label, group in sorted(by_label.items()):
        for batch in _near_groups(sorted(group, key=lambda w: (w.start, w.ticker))):
            tickers = tuple(w.ticker for w in batch)
            params = {
                "Period": period_parameter(label),
                "SDate": min(w.start for w in batch).isoformat(),
                "EDate": max(w.end for w in batch).isoformat(),
            }
            rics = tuple(u.BY_TICKER[t].ric for t in tickers)
            for measure, fields in DETAIL.items():
                key = f"{measure}_{label}_{'-'.join(tickers)}"
                asks.append(Ask("detail", key, rics, fields, params))
    return asks


def _near_groups(windows: Sequence[Window]) -> list[list[Window]]:
    groups: list[list[Window]] = []
    for w in windows:
        if groups and (w.start - groups[-1][0].start).days <= GROUP_DAYS:
            groups[-1].append(w)
        else:
            groups.append([w])
    return groups


# ── asking and keeping ───────────────────────────────────────────────────────────────────────


def write_once(path: Path, payload: dict[str, Any]) -> None:
    """Write `payload` as JSON only if `path` doesn't exist; via a staged file (no torn files)."""
    if path.exists():
        raise FileExistsError(f"{path.as_posix()} exists; never overwritten")
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = path.with_name(path.name + ".partial")
    with staged.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle)
        handle.write("\n")
    staged.replace(path)


def ask_once(explore: LsegExplore, ask: Ask, sleep: Callable[[float], None] = time.sleep) -> Any:
    """`ask`'s answer, retried on a transient failure; the last failure raises."""
    for wait in (*RETRY_SECONDS, None):
        try:
            return explore.records(ask.universe, ask.fields, ask.parameters or None)
        except TransientError:
            if wait is None:
                raise
            sleep(wait)
    raise AssertionError("unreachable")


def run_asks(explore: LsegExplore, asks: Sequence[Ask], session: str) -> list[str]:
    """Ask each request not yet kept; keep each answer; return the failures' keys."""
    failed: list[str] = []
    for n, ask in enumerate(asks, 1):
        if ask.path.exists():
            continue
        try:
            columns, rows = ask_once(explore, ask)
        except TransientError as exc:
            failed.append(ask.key)
            _record_error(ask, str(exc))
            continue
        write_once(ask.path, _payload(ask, session) | {"columns": columns, "rows": rows})
        print(f"  {ask.part} {n}/{len(asks)} {ask.key}: {len(rows)} rows")
    return failed


def _payload(ask: Ask, session: str) -> dict[str, Any]:
    return {
        "part": ask.part,
        "key": ask.key,
        "universe": list(ask.universe),
        "fields": list(ask.fields),
        "parameters": ask.parameters,
        "session": session,
        "asked_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }


def _record_error(ask: Ask, text: str) -> None:
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
    path = RAW / "errors" / f"{ask.part}_{ask.key}_{stamp}.json"
    write_once(path, {"key": ask.key, "parameters": ask.parameters, "error": text[:2000]})


# ── prices ───────────────────────────────────────────────────────────────────────────────────

PRICES_ADJUSTED = RAW / "prices" / "adjusted.parquet"
PRICES_UNADJUSTED = RAW / "prices" / "unadjusted.parquet"


def pull_prices(explore: LsegExplore, provider: HistoryProvider) -> None:
    """The adjusted bars (every ETF spelling, the first that answers is used later) and the
    names' unadjusted closes; each file written once."""
    if not PRICES_ADJUSTED.exists():
        rics = [*u.RICS, *(r for spellings in u.ETF_RICS.values() for r in spellings)]
        request = BarRequest(PRICE_FIELDS, u.PRICES_FROM, u.DATA_TO, Interval.DAILY)
        result = fetch_rics(provider, rics, request)
        misses = {r: str(m) for r, m in result.misses.items()}
        write_new(result.history.rows, PRICES_ADJUSTED, {"asked": rics, "misses": misses})
        print(f"  prices adjusted: {len(result.answered)} of {len(rics)} RICs answered")
    if not PRICES_UNADJUSTED.exists():
        rows = explore.unadjusted(u.RICS, ("TRDPRC_1",), u.PRICES_FROM, u.DATA_TO)
        write_new(rows, PRICES_UNADJUSTED, {"asked": list(u.RICS)})
        print(f"  prices unadjusted: {rows.height} rows")
