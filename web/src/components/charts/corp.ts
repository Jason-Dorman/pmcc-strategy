// The CORP research page's two charts: each configuration's marked equity over the whole span, a
// point a week's last session, and its drawdown from the running peak (a fraction, zero or
// below). One series a configuration, the selected strategy first, each in its role colour; one
// y axis; an axis tooltip with every series. Ticked and labelled by month, as a chart over years
// is (UI-SPEC §4 rule 8).
import { money, moneyTick } from "../../format/money";
import { orDash, pct } from "../../format/number";
import {
  baseOption,
  lineSeries,
  LINE,
  plotGrid,
  SINGLE_GRID,
  valueAxis,
  type Palette,
} from "../../theme/echarts";
import type { RoleToken } from "../../theme/tokens";
import type { CorpSeries } from "../../types/generated/corp";
import { longDate, monthAxis, sessionAxis } from "./axis";
import { pointIndex, tipHtml } from "./tooltip";

export type CorpMeasure = "equity" | "drawdown";

const BENCHMARK_ROLES: Readonly<Record<string, RoleToken>> = {
  B1: "corp-b1", B2: "corp-b2", B3: "corp-b3",
};

/** A configuration's colour role: the selected strategy's, a benchmark's, else a neutral one. */
export function seriesRole(config: string, selected: string): RoleToken {
  if (config === selected) return "corp-strategy";
  return BENCHMARK_ROLES[config] ?? "gap-line";
}

/** The selected strategy's series first, then the others as the file has them. */
export function orderedSeries(series: readonly CorpSeries[], selected: string): CorpSeries[] {
  return [...series.filter((s) => s.config === selected),
          ...series.filter((s) => s.config !== selected)];
}

/** Every week any series has, in order, and each series' value on it (null where it has none). */
export function alignSeries(series: readonly CorpSeries[], measure: CorpMeasure):
    { days: string[]; values: (number | null)[][] } {
  const days = [...new Set(series.flatMap((s) => s.days))].sort();
  const values = series.map((s) => {
    const at = new Map(s.days.map((d, i) => [d, s[measure][i] ?? null]));
    return days.map((d) => at.get(d) ?? null);
  });
  return { days, values };
}

const FORMATS: Readonly<Record<CorpMeasure, { value: (v: number) => string;
                                              tick: (v: number) => string }>> = {
  equity: { value: money, tick: moneyTick },
  drawdown: { value: (v) => pct(v), tick: (v) => pct(v, 0) },
};

export function corpOption(p: Palette, series: readonly CorpSeries[], selected: string,
                           measure: CorpMeasure) {
  const base = baseOption(p);
  const shown = orderedSeries(series, selected);
  const { days, values } = alignSeries(shown, measure);
  const axis = sessionAxis(days);
  const format = FORMATS[measure];
  const names = shown.map((s) => s.config);
  return {
    ...base,
    grid: SINGLE_GRID.map((g) => plotGrid(p, g)),
    xAxis: monthAxis(p, axis),
    yAxis: valueAxis(p, {
      axisLabel: { ...valueAxis(p).axisLabel, formatter: format.tick },
      ...(measure === "drawdown" ? { max: 0 } : {}),
    }),
    legend: { ...base.legend, data: names },
    tooltip: {
      ...base.tooltip,
      formatter: (params: unknown) => {
        const i = pointIndex(params);
        const day = days[i];
        if (day === undefined) return "";
        return tipHtml(longDate(day), shown.map((s, k) => [
          s.config, orDash(values[k]?.[i], format.value), p[seriesRole(s.config, selected)],
        ]));
      },
    },
    series: shown.map((s, k) => lineSeries(s.config, values[k] ?? [],
                                           p[seriesRole(s.config, selected)], LINE.series)),
  };
}
