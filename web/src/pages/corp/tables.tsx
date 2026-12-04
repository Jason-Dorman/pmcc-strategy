// The CORP page's tables (UI-SPEC §6 › CORP), each over a part of `corp.json` as its report wrote
// it: the runs' metrics by period, the acceptance criteria, the annual results, expected against
// realized P&L, the final test's trades by group, the robustness runs and the data coverage.
// Dollars as money, rates as percents; a value the file lacks is "—".
import { useMemo } from "react";

import { DataTable, type TableColumn, type TableFilter } from "../../components/DataTable";
import { moneySigned } from "../../format/money";
import { count, orDash, pct, ratio } from "../../format/number";
import type {
  CorpAnnual,
  CorpBucket,
  CorpCategory,
  CorpCoverage,
  CorpCriterion,
  CorpGroup,
  CorpMetrics,
  CorpPeriod,
} from "../../types/generated/corp";

/** A number's sort value, or none (sorts last) when the file has none. */
const sortable = (v: number | null) => v ?? undefined;

const signClass = (v: number) => (v > 0 ? "pm-up" : v < 0 ? "pm-down" : undefined);

function Signed({ value }: { value: number }) {
  return <span className={signClass(value)}>{moneySigned(value)}</span>;
}

/** What a configuration is (the spec's §6 and CR-07): a hold's name is its own. */
export const CONFIG_NAMES: Readonly<Record<string, string>> = {
  B1: "Unconditional bull put credit spread",
  B2: "Unconditional bear call credit spread",
  B3: "Unconditional iron condor",
  S1: "CORP-1: empirical probability-based selection",
  S2: "CORP-2: conditional probability-based selection",
  S3: "CORP-2, credit spreads only",
};

const config: TableColumn<CorpMetrics> = {
  id: "config", header: "Strategy", sort: (r) => r.config,
  cell: (r) => <span className="pm-label" title={CONFIG_NAMES[r.config] ?? r.label}>{r.config}</span>,
};

/** The columns every run shares: P&L, returns, risk and the trades' figures. */
const METRICS: readonly TableColumn<CorpMetrics>[] = [
  { id: "net", header: "Net profit", num: true, sort: (r) => r.net_profit,
    cell: (r) => <Signed value={r.net_profit} /> },
  { id: "cagr", header: "CAGR", num: true, sort: (r) => r.cagr, cell: (r) => pct(r.cagr) },
  { id: "dd", header: "Max drawdown", num: true, sort: (r) => r.max_drawdown,
    cell: (r) => pct(r.max_drawdown) },
  { id: "sharpe", header: "Sharpe", num: true, sort: (r) => sortable(r.sharpe),
    cell: (r) => orDash(r.sharpe, ratio) },
  { id: "sortino", header: "Sortino", num: true, sort: (r) => sortable(r.sortino),
    cell: (r) => orDash(r.sortino, ratio) },
  { id: "pf", header: "Profit factor", num: true, sort: (r) => sortable(r.profit_factor),
    cell: (r) => orDash(r.profit_factor, ratio) },
  { id: "trades", header: "Trades", num: true, sort: (r) => sortable(r.trades),
    cell: (r) => orDash(r.trades, count) },
  { id: "expectancy", header: "Expectancy", num: true, sort: (r) => sortable(r.expectancy),
    cell: (r) => orDash(r.expectancy, moneySigned) },
  { id: "win", header: "Win rate", num: true, sort: (r) => sortable(r.win_rate),
    cell: (r) => orDash(r.win_rate, pct) },
  { id: "ror", header: "Return on risk", num: true, sort: (r) => sortable(r.return_on_risk),
    cell: (r) => orDash(r.return_on_risk, pct) },
];

const rowId = (r: CorpMetrics) => r.label;

/** The final test's rows: the selected strategy first, then B1 to B3 (CR-07). */
export function finalRows(rows: readonly CorpMetrics[], selected: string): CorpMetrics[] {
  const shown = rows.filter((r) => r.period === "final"
    && (r.config === selected || /^B\d$/.test(r.config)));
  return [...shown.filter((r) => r.config === selected),
          ...shown.filter((r) => r.config !== selected)];
}

export function FinalTable({ rows }: { rows: readonly CorpMetrics[] }) {
  return <DataTable label="Final test" rows={rows} columns={[config, ...METRICS]} rowId={rowId}
                    grow />;
}

const PERIOD_COLUMN: TableColumn<CorpMetrics> = {
  id: "period", header: "Period", sort: (r) => r.period,
  cell: (r) => <span className="pm-label">{r.period}</span>,
};

const PERIOD_FILTER: TableFilter<CorpMetrics> = {
  id: "period", name: "Period", offer: (r) => [r.period],
};

export function ComparisonTable({ rows }: { rows: readonly CorpMetrics[] }) {
  return <DataTable label="Strategy comparison by period" rows={rows}
                    columns={[PERIOD_COLUMN, config, ...METRICS]} filters={[PERIOD_FILTER]}
                    rowId={rowId} />;
}

/** The periods' dates, as one line: `development 2018-01-01 to 2022-12-31 · …`. */
export function periodsLine(periods: readonly CorpPeriod[]): string {
  return periods.map((p) => `${p.name} ${p.start} to ${p.end}`).join(" · ");
}

// ---- acceptance (CR-09) -----------------------------------------------------------------------

export function verdictWord(passed: boolean): string {
  return passed ? "PASS" : "FAIL";
}

const CRITERIA: readonly TableColumn<CorpCriterion>[] = [
  { id: "criterion", header: "Criterion", sort: (r) => r.criterion,
    cell: (r) => <span className="pm-label">{r.criterion}</span> },
  { id: "value", header: "Value", num: true, sort: (r) => r.value, cell: (r) => r.value },
  { id: "target", header: "Target", num: true, sort: (r) => r.target, cell: (r) => r.target },
  { id: "result", header: "Result", sort: (r) => verdictWord(r.passed),
    cell: (r) => <span className={r.passed ? "pm-up" : "pm-down"}>{verdictWord(r.passed)}</span> },
];

export function CriteriaTable({ label, category }: { label: string; category: CorpCategory }) {
  return <DataTable label={label} rows={category.criteria} columns={CRITERIA}
                    rowId={(r) => r.criterion} grow narrow />;
}

// ---- annual results -------------------------------------------------------------------------

const ANNUAL: readonly TableColumn<CorpAnnual>[] = [
  { id: "config", header: "Strategy", sort: (r) => r.config,
    cell: (r) => <span className="pm-label">{r.config}</span> },
  { id: "year", header: "Year", num: true, sort: (r) => r.year, cell: (r) => String(r.year) },
  { id: "return", header: "Return", num: true, sort: (r) => r.annual_return,
    cell: (r) => pct(r.annual_return) },
  { id: "pnl", header: "P&L", num: true, sort: (r) => r.pnl, cell: (r) => <Signed value={r.pnl} /> },
  { id: "dd", header: "Max drawdown", num: true, sort: (r) => r.max_drawdown,
    cell: (r) => pct(r.max_drawdown) },
];

const ANNUAL_FILTER: TableFilter<CorpAnnual> = {
  id: "config", name: "Strategy", offer: (r) => [r.config],
};

export function AnnualTable({ rows }: { rows: readonly CorpAnnual[] }) {
  return <DataTable label="Annual results" rows={rows} columns={ANNUAL}
                    filters={[ANNUAL_FILTER]} rowId={(r) => `${r.config}/${String(r.year)}`} />;
}

// ---- expected against realized (CR-10), and by group ----------------------------------------

/** `5% to 10%`, or `30%+` for the open top bucket. */
export function bucketLabel(b: CorpBucket): string {
  const from = pct(b.score_from, 0);
  return b.score_to === null ? `${from}+` : `${from} to ${pct(b.score_to, 0)}`;
}

const BUCKETS: readonly TableColumn<CorpBucket>[] = [
  { id: "score", header: "Opportunity score", sort: (r) => r.score_from,
    cell: (r) => <span className="pm-label">{bucketLabel(r)}</span> },
  { id: "trades", header: "Trades", num: true, sort: (r) => r.trades, cell: (r) => count(r.trades) },
  { id: "expected", header: "Expected / trade", num: true, sort: (r) => r.expected_per_trade,
    cell: (r) => moneySigned(r.expected_per_trade) },
  { id: "realized", header: "Realized / trade", num: true, sort: (r) => r.realized_per_trade,
    cell: (r) => <Signed value={r.realized_per_trade} /> },
  { id: "ror", header: "Realized return on risk", num: true,
    sort: (r) => r.realized_return_on_risk, cell: (r) => pct(r.realized_return_on_risk) },
];

export function BucketTable({ rows }: { rows: readonly CorpBucket[] }) {
  return <DataTable label="Expected vs realized" rows={rows} columns={BUCKETS}
                    rowId={(r) => String(r.score_from)} grow narrow />;
}

/** The report's dimensions, named for a reader. */
export const DIMENSIONS: Readonly<Record<string, string>> = {
  kind: "Spread type", direction: "Direction", credit: "Side",
};

const GROUPS: readonly TableColumn<CorpGroup>[] = [
  { id: "dimension", header: "By", sort: (r) => r.dimension,
    cell: (r) => <span className="pm-label">{DIMENSIONS[r.dimension] ?? r.dimension}</span> },
  { id: "group", header: "Group", sort: (r) => r.group,
    cell: (r) => <span className="pm-label">{r.group}</span> },
  { id: "trades", header: "Trades", num: true, sort: (r) => r.trades, cell: (r) => count(r.trades) },
  { id: "net", header: "Net", num: true, sort: (r) => r.net, cell: (r) => <Signed value={r.net} /> },
  { id: "expectancy", header: "Expectancy", num: true, sort: (r) => r.expectancy,
    cell: (r) => moneySigned(r.expectancy) },
  { id: "win", header: "Win rate", num: true, sort: (r) => r.win_rate, cell: (r) => pct(r.win_rate) },
];

export function GroupTable({ rows }: { rows: readonly CorpGroup[] }) {
  return <DataTable label="By spread type, direction and side" rows={rows} columns={GROUPS}
                    rowId={(r) => `${r.dimension}/${r.group}`} grow narrow />;
}

// ---- robustness -----------------------------------------------------------------------------

/** `stress · doubled costs` → `doubled costs`; `capital` → `capital sensitivity`. */
export function testName(period: string): string {
  if (period === "capital") return "capital sensitivity";
  return period.replace(/^stress · /, "");
}

const ROBUSTNESS: readonly TableColumn<CorpMetrics>[] = [
  { id: "test", header: "Test", sort: (r) => testName(r.period),
    cell: (r) => <span className="pm-label">{testName(r.period)}</span> },
  { id: "run", header: "Run", sort: (r) => r.label,
    cell: (r) => <span className="pm-label">{r.label.replace(/^final · /, "")}</span> },
  ...METRICS.filter((c) => ["net", "cagr", "dd", "sharpe", "trades", "expectancy"].includes(c.id)),
  { id: "skipped", header: "Skipped: capital", num: true,
    sort: (r) => sortable(r.skipped_capital), cell: (r) => orDash(r.skipped_capital, count) },
];

const TEST_FILTER: TableFilter<CorpMetrics> = {
  id: "test", name: "Test", offer: (r) => [testName(r.period)],
};

export function RobustnessRuns({ rows }: { rows: readonly CorpMetrics[] }) {
  return <DataTable label="Robustness" rows={rows} columns={ROBUSTNESS} filters={[TEST_FILTER]}
                    rowId={rowId} />;
}

// ---- data coverage (CR-13) --------------------------------------------------------------------

interface CoverageRow {
  instrument: string;
  shares: Readonly<Record<string, number>>;
}

export function coverageRows(coverage: readonly CorpCoverage[]): CoverageRow[] {
  const rows = new Map<string, Record<string, number>>();
  for (const c of coverage) rows.set(c.instrument, { ...rows.get(c.instrument), [c.period]: c.share });
  return [...rows].map(([instrument, shares]) => ({ instrument, shares }));
}

export function CoverageTable({ coverage, periods, primary }: {
  coverage: readonly CorpCoverage[];
  periods: readonly CorpPeriod[];
  primary: string;
}) {
  const columns = useMemo((): TableColumn<CoverageRow>[] => [
    { id: "instrument", header: "Instrument", sort: (r) => r.instrument,
      cell: (r) => <span className="pm-label">
        {r.instrument === primary ? `${r.instrument} (primary)` : r.instrument}</span> },
    ...periods.map((p): TableColumn<CoverageRow> => ({
      id: p.name, header: p.name, num: true, sort: (r) => r.shares[p.name],
      cell: (r) => orDash(r.shares[p.name], pct),
    })),
  ], [periods, primary]);
  return <DataTable label="Data coverage" rows={coverageRows(coverage)} columns={columns}
                    rowId={(r) => r.instrument} grow narrow />;
}
