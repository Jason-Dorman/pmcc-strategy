# pyright: reportUnknownMemberType=false
# matplotlib's stubs leave much of Axes partly unknown; only that rule is relaxed, in this file.
"""SPEC §13's two charts: daily marked equity and its drawdown over the whole span.

One axis each, a line a configuration (at most four: the selected strategy and B1 to B3), a legend
and a direct label at each line's end, a recessive grid. Colours are matplotlib's own cycle, by
reference, so no colour or font literal lives outside the site's theme (CLAUDE.md › Style).
"""

from pathlib import Path

import matplotlib as mpl

mpl.use("Agg")

import matplotlib.pyplot as plt
import polars as pl
from matplotlib.axes import Axes
from matplotlib.figure import Figure

from research.conditional_option_risk_pricing.backtest import RunResult

LINE = 1.5
SIZE = (10.0, 5.0)
DPI = 150


def _axes(title: str, ylabel: str) -> tuple[Figure, Axes]:
    fig, ax = plt.subplots(figsize=SIZE, dpi=DPI)
    ax.set_title(title, loc="left")
    ax.set_ylabel(ylabel)
    ax.grid(visible=True, alpha=0.25, linewidth=0.5)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    return fig, ax


def _line(ax: Axes, n: int, frame: pl.DataFrame, column: str, label: str) -> None:
    days, values = frame["day"].to_list(), frame[column].to_list()
    ax.plot(days, values, color=f"C{n}", linewidth=LINE, label=label)
    ax.annotate(label, (days[-1], values[-1]), xytext=(4, 0), textcoords="offset points",
                va="center", fontsize="small")  # fmt: skip


def equity_and_drawdown(span: dict[str, RunResult], underlying: pl.DataFrame, out: Path) -> None:
    del underlying  # the holds are tabled, not drawn: their scale would flatten the spreads
    out.mkdir(parents=True, exist_ok=True)
    account = next(iter(span.values())).spec.account if span else 0
    fig, ax = _axes(f"Marked equity, ${account:,} start", "Equity ($)")
    for n, (config, result) in enumerate(span.items()):
        _line(ax, n, result.equity, "equity", config)
    ax.legend(loc="upper left", frameon=False)
    fig.tight_layout()
    fig.savefig(out / "equity_curve.png")
    plt.close(fig)
    fig, ax = _axes("Drawdown from the running peak", "Drawdown (%)")
    for n, (config, result) in enumerate(span.items()):
        eq = result.equity.with_columns(
            dd=(pl.col("equity") / pl.col("equity").cum_max() - 1) * 100
        )
        _line(ax, n, eq, "dd", config)
    ax.legend(loc="lower left", frameon=False)
    fig.tight_layout()
    fig.savefig(out / "drawdown_curve.png")
    plt.close(fig)
