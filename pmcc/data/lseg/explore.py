"""Raw reads for feasibility probes (FTG-01): `get_data` with times kept, news, filings.

The FTG-01 probe asks what LSEG can give a research idea before anything is built: supply-chain
relationships, point-in-time estimates, earnings dates and times, earnings releases and call
transcripts. It needs reads the backtest's provider never made:

- **`records`**: `get_data`'s table with every column as LSEG titled it and every value as text,
  a timestamp kept whole (ISO 8601 with its time; `pmcc.data.lseg.reference` keeps the date only,
  which would hide a release time).
- **`unadjusted`**: daily bars in the prices of their own day (`get_history`'s
  `adjustments="unadjusted"`; `get_data`'s `TR.PriceClose` with `Adjusted=0` answers the
  split-adjusted close, the probe found), for an option's strike;
- **`headlines`** and **`story`** (`lseg.data.news`): headlines for a query between two times, each
  row with the version time LSEG stamps; one story's text.
- **`filings`** (`lseg.data.content.filings.search`): a GraphQL query over the filings store, its
  answer as the plain JSON LSEG sent.

Same rules as the provider (CLAUDE.md › LSEG): a closed session is an outage before anything is
asked; any failure raises (`TransientError` with its class and text, for the probe to report
beside the other answers), never reads as "no data". `lseg.data` and `pandas` stay in this package.
"""

# pandas and lseg-data's news and filings modules have no type stubs here (DEC-83).
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false
# pyright: reportUnknownArgumentType=false, reportMissingTypeStubs=false

import importlib
import math
from collections.abc import Sequence
from datetime import date, datetime
from typing import Any

import pandas as pd
import polars as pl

from pmcc.data.lseg.provider import is_open
from pmcc.data.lseg.shapes import to_long
from pmcc.data.provider import (
    Interval,
    ProviderOutageError,
    TransientError,
    UnreadableAnswerError,
)

Row = dict[str, str | None]


class LsegExplore:
    """`get_data`, news and filings over lseg-data's open default session."""

    def __init__(self, ld: Any) -> None:
        self._ld = ld

    def records(
        self,
        universe: Sequence[str],
        fields: Sequence[str],
        parameters: dict[str, str] | None = None,
    ) -> tuple[list[str], list[list[str | None]]]:
        """`get_data`'s column titles and rows, every value as text (None for an empty cell)."""
        self._check_open()
        try:
            frame = self._ld.get_data(
                universe=list(universe), fields=list(fields), parameters=parameters
            )
        except Exception as exc:
            raise TransientError(f"{type(exc).__name__}: {exc}") from exc
        table = _table(frame)
        columns = [str(c) for c in table.columns]
        rows = [[text(v) for v in row] for row in table.itertuples(index=False, name=None)]
        return columns, rows

    def unadjusted(
        self, rics: Sequence[str], fields: Sequence[str], start: date, end_exclusive: date
    ) -> pl.DataFrame:
        """Daily bars with no capital-change adjustment, as the provider's long raw rows."""
        self._check_open()
        try:
            frame = self._ld.get_history(
                universe=list(rics),
                fields=list(fields),
                interval=Interval.DAILY.value,
                start=start.isoformat(),
                end=end_exclusive.isoformat(),
                adjustments="unadjusted",
            )
        except Exception as exc:
            raise TransientError(f"{type(exc).__name__}: {exc}") from exc
        return to_long(_table(frame), rics, fields, Interval.DAILY)

    def headlines(self, query: str, start: datetime, end: datetime, count: int) -> list[Row]:
        """Up to `count` headlines for `query` between `start` and `end`, newest first; each
        row's index (the version time LSEG stamps) under `versionCreated`."""
        self._check_open()
        try:
            frame = self._ld.news.get_headlines(query, count=count, start=start, end=end)
        except Exception as exc:
            raise TransientError(f"{type(exc).__name__}: {exc}") from exc
        rows: list[Row] = []
        for stamp, row in _table(frame).iterrows():
            rows.append({"versionCreated": text(stamp)} | {str(k): text(v) for k, v in row.items()})
        return rows

    def story(self, story_id: str) -> str:
        """One story's text (LSEG's HTML), as sent."""
        self._check_open()
        try:
            body = self._ld.news.get_story(story_id, format="html")
        except Exception as exc:
            raise TransientError(f"{type(exc).__name__}: {exc}") from exc
        return "" if body is None else str(body)

    def filings(self, query: str) -> object:
        """The filings store's answer to a GraphQL `query`, as the JSON LSEG sent."""
        self._check_open()
        try:
            search = importlib.import_module("lseg.data.content.filings").search
            response = search.Definition(query=query).get_data()
        except Exception as exc:
            raise TransientError(f"{type(exc).__name__}: {exc}") from exc
        return response.data.raw

    def _check_open(self) -> None:
        if not is_open(self._ld.session.get_default().open_state):
            raise ProviderOutageError("the LSEG session is not open; nothing was requested")


def _table(frame: object) -> pd.DataFrame:
    if not isinstance(frame, pd.DataFrame):
        raise UnreadableAnswerError(
            f"expected a DataFrame, got {type(frame).__name__}", "NotATable"
        )
    return frame


def text(value: object) -> str | None:
    """A cell as text: None when empty; a timestamp in ISO 8601 with its time and zone kept."""
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    if isinstance(value, pd.Timestamp):
        return None if pd.isna(value) else value.isoformat()
    shown = str(value)
    return None if shown in ("", "NaT", "<NA>", "nan") else shown


def lseg_explore() -> LsegExplore:
    """Over lseg-data's default session: open it with `platform_session` or `lseg_session` first."""
    return LsegExplore(importlib.import_module("lseg.data"))
