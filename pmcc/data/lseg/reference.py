"""Research reads LSEG's history provider doesn't make: unadjusted daily bars and reference data.

The option-return discovery research (`research/option_return_discovery/`) needs two things the
backtest's provider never asked for:

- **Unadjusted daily bars.** `get_history`'s default adjusts a stock's past for splits; an option's
  strike is in the prices of its own day, so moneyness and settlement need the unadjusted close.
- **Reference data** (`get_data`): ex-dividend dates and earnings dates, for early exercise and
  event studies.

Same rules as the provider (CLAUDE.md › LSEG): a closed session is an outage before anything is
asked; any failure raises, never reads as "no data". `lseg.data` and `pandas` stay in this package.
"""

# pandas has no type stubs, so pyright strict can't see through its return types (DEC-83).
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false
# pyright: reportUnknownArgumentType=false, reportMissingTypeStubs=false

import math
from collections.abc import Sequence
from datetime import date
from typing import Any, Protocol

import pandas as pd
import polars as pl

from pmcc.data.lseg.api import LsegSessions
from pmcc.data.lseg.provider import is_open
from pmcc.data.lseg.shapes import to_long
from pmcc.data.provider import (
    Interval,
    ProviderOutageError,
    RawHistory,
    TransientError,
    UnreadableAnswerError,
)


class ReferenceApi(Protocol):
    @property
    def session(self) -> LsegSessions: ...

    def get_history(self, *args: Any, **kwargs: Any) -> object: ...

    def get_data(self, *args: Any, **kwargs: Any) -> object: ...


class LsegReference:
    """Unadjusted bars and `get_data` records over lseg-data's open default session."""

    def __init__(self, api: ReferenceApi) -> None:
        self._api = api

    def unadjusted(
        self, rics: Sequence[str], fields: Sequence[str], start: date, end_exclusive: date
    ) -> RawHistory:
        """Daily bars with no capital-change adjustment, in the provider's raw schema."""
        self._check_open()
        try:
            frame = self._api.get_history(
                universe=list(rics),
                fields=list(fields),
                interval=Interval.DAILY.value,
                start=start.isoformat(),
                end=end_exclusive.isoformat(),
                adjustments="unadjusted",
            )
        except Exception as exc:
            raise TransientError(f"{type(exc).__name__}: {exc}") from exc
        if not isinstance(frame, pd.DataFrame):
            raise UnreadableAnswerError(
                f"expected a DataFrame, got {type(frame).__name__}", "NotATable"
            )
        return RawHistory(Interval.DAILY, to_long(frame, rics, fields, Interval.DAILY))

    def records(
        self, rics: Sequence[str], fields: Sequence[str], parameters: dict[str, str] | None = None
    ) -> pl.DataFrame:
        """`get_data`'s table as strings (None for empty cells), its column titles as sent."""
        self._check_open()
        try:
            frame = self._api.get_data(
                universe=list(rics), fields=list(fields), parameters=parameters
            )
        except Exception as exc:
            raise TransientError(f"{type(exc).__name__}: {exc}") from exc
        if not isinstance(frame, pd.DataFrame):
            raise UnreadableAnswerError(
                f"expected a DataFrame, got {type(frame).__name__}", "NotATable"
            )
        columns = [str(c) for c in frame.columns]
        rows = [[_text(v) for v in row] for row in frame.itertuples(index=False, name=None)]
        return pl.DataFrame(rows, schema=dict.fromkeys(columns, pl.String()), orient="row")

    def _check_open(self) -> None:
        if not is_open(self._api.session.get_default().open_state):
            raise ProviderOutageError("the LSEG session is not open; nothing was requested")


def _text(value: object) -> str | None:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    if isinstance(value, pd.Timestamp):
        return value.date().isoformat() if not pd.isna(value) else None
    text = str(value)
    return None if text in ("", "NaT", "<NA>", "nan") else text


def lseg_reference() -> LsegReference:
    """Over lseg-data's default session: open it with `platform_session` or `lseg_session` first."""
    import lseg.data as ld

    return LsegReference(ld)
