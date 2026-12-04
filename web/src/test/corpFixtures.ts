// A small `corp.json`, shaped as the CORP research's report writes it and typed against the
// generated schema: fixtures, never the research's results. The selected strategy loses on the
// final test while B1 makes money; a hold has no Sharpe and no trades.
import type { Corp, CorpMetrics } from "../types/generated/corp";
import { SCHEMA_VERSION } from "../types/generated/version";

function metrics(period: string, config: string, over: Partial<CorpMetrics> = {}): CorpMetrics {
  return {
    label: `${period} · ${config} · SPXW`,
    period,
    config,
    instrument: "SPXW",
    account: 500000,
    net_profit: 1000,
    total_return: 0.002,
    cagr: 0.001,
    max_drawdown: 0.05,
    sharpe: 0.5,
    sortino: 0.7,
    profit_factor: 1.2,
    trades: 40,
    expectancy: 25,
    win_rate: 0.6,
    return_on_risk: 0.04,
    skipped_capital: 0,
    stale_mark_share: 0.02,
    ...over,
  };
}

const HOLD: Partial<CorpMetrics> = {
  instrument: null, sharpe: null, sortino: null, profit_factor: null, trades: null,
  expectancy: null, win_rate: null, return_on_risk: null, skipped_capital: null,
  stale_mark_share: null,
};

export const CORP: Corp = {
  schema_version: SCHEMA_VERSION,
  generated: "2026-12-04",
  verdict: "S1 selected; on the final test it fails the economic-edge test and passes the "
    + "financial-performance test",
  primary: "SPXW",
  selected: "S1",
  account: 500000,
  risk: "conservative",
  periods: [
    { name: "development", start: "2018-01-01", end: "2022-12-31" },
    { name: "validation", start: "2023-01-01", end: "2024-12-31" },
    { name: "final", start: "2025-01-01", end: "2026-12-31" },
  ],
  coverage: [
    { instrument: "XSP", period: "development", share: 0.874 },
    { instrument: "XSP", period: "final", share: 0.71 },
    { instrument: "SPXW", period: "development", share: 0.908 },
    { instrument: "SPXW", period: "final", share: 0.9 },
  ],
  comparison: [
    metrics("development", "B1"),
    metrics("development", "S1", { net_profit: 119680 }),
    metrics("development", "S&P 500 total return", { ...HOLD, net_profit: 277928 }),
    metrics("final", "B1", { net_profit: 20886, sharpe: 0.86 }),
    metrics("final", "B2", { net_profit: -7919 }),
    metrics("final", "B3", { net_profit: -13581 }),
    metrics("final", "S1", { net_profit: -62792, cagr: -0.068, sharpe: -0.889, expectancy: -1744.22 }),
    metrics("final", "3-month T-bills", { ...HOLD, net_profit: 39825 }),
  ],
  acceptance: {
    economic_edge: {
      passed: false,
      criteria: [
        { criterion: "Net expectancy", value: "-1,744.222", target: "> 0", passed: false },
        { criterion: "Closed trades", value: "36", target: ">= 50", passed: false },
      ],
    },
    financial_performance: {
      passed: true,
      criteria: [
        { criterion: "Maximum drawdown", value: "0.134", target: "<= 15%", passed: true },
      ],
    },
  },
  robustness: [
    metrics("stress · doubled costs", "S1", { label: "final · S1 · SPXW · doubled costs",
                                              net_profit: -73015.5 }),
    metrics("stress · adverse slippage", "S1", { label: "final · S1 · SPXW · slippage",
                                                 net_profit: -68236 }),
    metrics("capital", "S1", { label: "final · S1 · SPXW · $100,000 · conservative",
                               net_profit: -212, skipped_capital: 52 }),
  ],
  bootstrap: { expectancy: -1744.22, low: -3023.66, high: 604.48, months: 18, draws: 10000 },
  expected_vs_realized: [
    { score_from: 0.05, score_to: 0.1, trades: 9, expected_per_trade: 300.67,
      realized_per_trade: -2316.44, realized_return_on_risk: -0.676 },
    { score_from: 0.3, score_to: null, trades: 15, expected_per_trade: 4460.75,
      realized_per_trade: -867.07, realized_return_on_risk: -0.271 },
  ],
  groups: [
    { dimension: "kind", group: "bull call debit", trades: 30, net: -57580, expectancy: -1919.33,
      win_rate: 0.1 },
    { dimension: "credit", group: "credit", trades: 6, net: -5212, expectancy: -868.67,
      win_rate: 0.5 },
  ],
  activity: { evaluations: 100, opportunities: 71, orders: 70, filled: 36, completed_trades: 36,
              skipped_capital: 1, skipped_edge: 22, unfilled: 34 },
  annual: [
    { config: "S1", year: 2018, annual_return: -0.1177, pnl: -58827, max_drawdown: 0.1316 },
    { config: "B1", year: 2018, annual_return: 0.012, pnl: 6000, max_drawdown: 0.02 },
  ],
  equity: [
    { config: "B1", days: ["2018-01-05", "2018-01-12", "2018-01-19"],
      equity: [500000, 501000, 500500], drawdown: [0, 0, -0.0005] },
    { config: "S1", days: ["2018-01-05", "2018-01-12", "2018-01-19"],
      equity: [500000, 490000, 495000], drawdown: [0, -0.02, -0.01] },
  ],
  notes: [
    "Hypothetical results from historical daily closing quotes, not a forecast and not advice.",
    "Cash earns nothing in the runs; T-bills are the hurdle.",
  ],
};
