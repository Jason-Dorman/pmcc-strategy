// The CORP research's results page, `#/corp` (UI-SPEC §6 › CORP): a personal options backtest,
// "Conditional Option Risk Pricing" (research/conditional_option_risk_pricing/SPEC.md), not course
// work. The backtest's results only, in the terminal look: the verdict and readouts, the final
// test against its benchmarks with the acceptance criteria, equity and drawdown over the whole
// span, every period's runs, the annual results, expected against realized, robustness, and the
// data coverage with the report's notes. From `corp.json`, as the research's report wrote it.
import { useCallback, type ReactNode } from "react";

import { Chart } from "../components/charts/Chart";
import { corpOption, type CorpMeasure } from "../components/charts/corp";
import { Empty, Loading, Note } from "../components/Note";
import { PanelGrid, type PanelSpec } from "../components/PanelGrid";
import { Readouts, type Readout } from "../components/Readouts";
import { WarningBanner } from "../components/WarningBanner";
import type { Loaded } from "../data/state";
import { useCorp } from "../data/useRun";
import { money, moneySigned } from "../format/money";
import { count } from "../format/number";
import type { Palette } from "../theme/echarts";
import { W_FULL, W_HALF, type PanelWidth } from "../theme/tokens";
import type { Corp as CorpFile, CorpBootstrap } from "../types/generated/corp";
import {
  AnnualTable,
  BucketTable,
  ComparisonTable,
  CoverageTable,
  CriteriaTable,
  FinalTable,
  finalRows,
  GroupTable,
  periodsLine,
  RobustnessRuns,
  verdictWord,
} from "./corp/tables";

export function readouts(c: CorpFile): Readout[] {
  return [
    { label: "Primary instrument", value: c.primary,
      hint: "The instrument the runs trade, by CR-13's coverage rule" },
    { label: "Selected strategy", value: c.selected,
      hint: "Validation's pick (CR-08), frozen before the final test" },
    { label: "Base account", value: money(c.account),
      hint: "The primary instrument's starting cash" },
    { label: "Risk configuration", value: c.risk, hint: "The selection's position sizing" },
    { label: "Generated", value: c.generated, hint: "When the report was written" },
  ];
}

/** The bootstrap's line, or why there is none. */
export function bootstrapLine(b: CorpBootstrap | null): string {
  if (b === null) return "No bootstrap in this file.";
  return `Monthly block bootstrap of net expectancy: ${moneySigned(b.expectancy)} a trade, 95% `
    + `interval ${moneySigned(b.low)} to ${moneySigned(b.high)} (${count(b.months)} months, `
    + `${count(b.draws)} draws).`;
}

function SeriesChart({ corp, measure, label }: { corp: CorpFile; measure: CorpMeasure;
                                                 label: string }) {
  const build = useCallback((p: Palette) => corpOption(p, corp.equity, corp.selected, measure),
                            [corp, measure]);
  if (corp.equity.length === 0) return <Empty>No equity series in this file.</Empty>;
  return <Chart build={build} label={label} />;
}

function spec(key: string, name: string, width: PanelWidth, body: ReactNode,
              extra: Partial<PanelSpec> = {}): PanelSpec {
  return { key, name, width, numbered: true, body, ...extra };
}

function acceptancePanels(c: CorpFile): PanelSpec[] {
  const a = c.acceptance;
  if (a === null) {
    return [spec("acceptance", "Acceptance criteria", W_FULL,
                 <Empty>No acceptance test: no strategy was selected.</Empty>)];
  }
  return [
    spec("edge", "Economic edge", W_HALF,
         <CriteriaTable label="Economic edge" category={a.economic_edge} />,
         { note: verdictWord(a.economic_edge.passed) }),
    spec("performance", "Financial performance", W_HALF,
         <CriteriaTable label="Financial performance" category={a.financial_performance} />,
         { note: verdictWord(a.financial_performance.passed) }),
  ];
}

function finalPanel(c: CorpFile): PanelSpec {
  const rows = finalRows(c.comparison, c.selected);
  return spec("final", "Final test", W_FULL,
              rows.length > 0 ? <FinalTable rows={rows} />
                : <Empty>No final-test runs in this file.</Empty>,
              { note: `${c.selected} against B1 to B3`,
                caption: <>The selected strategy against its benchmarks on the final period, at
                  the same account and risk configuration. B1 to B3 trade unconditionally: a bull
                  put credit spread, a bear call credit spread and an iron condor (CR-07). Neither
                  outcome authorizes live trading (CR-09).</> });
}

function panels(c: CorpFile): PanelSpec[] {
  return [
    { key: "verdict", name: "Verdict", width: W_FULL, numbered: false,
      body: <Note><p className="pm-verdict">{c.verdict}</p><p>{periodsLine(c.periods)}</p></Note> },
    finalPanel(c),
    ...acceptancePanels(c),
    spec("equity", "Equity", W_FULL,
         <SeriesChart corp={c} measure="equity" label="Each configuration's equity, weekly" />,
         { note: "the whole span, weekly",
           caption: <>Each configuration&apos;s marked equity at each week&apos;s last session,
             from the same starting account. Hover for every series on a week.</> }),
    spec("drawdown", "Drawdown", W_FULL,
         <SeriesChart corp={c} measure="drawdown"
                      label="Each configuration's drawdown from its peak, weekly" />,
         { note: "from each one's running peak",
           caption: <>The fall in marked equity from its highest point so far, as a share of
             that peak.</> }),
    spec("comparison", "Strategy comparison by period", W_FULL,
         <ComparisonTable rows={c.comparison} />,
         { note: "every period's runs, and the holds",
           caption: <>Every configuration on each period, with the S&amp;P 500&apos;s total
             return and 3-month T-bills held from the same starting cash. Cash earns nothing in
             the runs, so T-bills are the hurdle (CR-14).</> }),
    spec("annual", "Annual results", W_FULL, <AnnualTable rows={c.annual} />),
    spec("buckets", "Expected vs realized", W_HALF, <BucketTable rows={c.expected_vs_realized} />,
         { note: "by opportunity score (CR-10)" }),
    spec("groups", "By spread type, direction and side", W_HALF,
         <GroupTable rows={c.groups} />, { note: "the final test's trades" }),
    spec("robustness", "Robustness", W_FULL, <RobustnessRuns rows={c.robustness} />,
         { note: "stress tests, then capital sensitivity", caption: bootstrapLine(c.bootstrap) }),
    spec("coverage", "Data coverage", W_HALF,
         <CoverageTable coverage={c.coverage} periods={c.periods} primary={c.primary} />,
         { note: "weeks with all four candidates executable" }),
    { key: "notes", name: "Notes", width: W_HALF, numbered: false,
      body: <Note><ul className="pm-bullets">
        {c.notes.map((n) => <li key={n}>{n}</li>)}
      </ul></Note> },
  ];
}

function NoFile({ state }: { state: Exclude<Loaded<CorpFile>, { kind: "ready" }> }) {
  if (state.kind === "loading") return <Loading />;
  if (state.kind === "mismatch") return <WarningBanner>{state.message}</WarningBanner>;
  return (
    <Empty>
      {state.kind === "missing" ? "The CORP report has not been published yet." : state.message}
    </Empty>
  );
}

export function Corp() {
  const state = useCorp();
  if (state.kind !== "ready") return <main><NoFile state={state} /></main>;
  return (
    <main>
      <Readouts items={readouts(state.value)} />
      <PanelGrid panels={panels(state.value)} />
    </main>
  );
}
