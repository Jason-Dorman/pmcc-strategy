// The CORP research's results page (UI-SPEC §6 › CORP) over a fixture `corp.json`: the verdict and
// readouts, the final test against B1 to B3, the acceptance criteria with their results, the
// charts, every period's runs, the robustness runs with the bootstrap, and the states without a
// file. A value the file lacks shows "—", never zero.
import { cleanup, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AppRoutes } from "../app/routes";
import { alignSeries, orderedSeries, seriesRole } from "../components/charts/corp";
import { IndexProvider } from "../data/IndexContext";
import { clearRunCache } from "../data/loader";
import { CORP } from "../test/corpFixtures";
import { fakeFetch, FILES, INDEX } from "../test/fixtures";
import { column, readout } from "../test/page";
import type { Corp } from "../types/generated/corp";
import { bootstrapLine } from "./Corp";
import { bucketLabel, coverageRows, finalRows, testName } from "./corp/tables";

function renderAt(corp: Corp | null) {
  vi.stubGlobal("fetch", vi.fn(fakeFetch({
    ...FILES,
    "data/index.json": { ...INDEX, corp: corp === null ? null : "corp.json" },
    ...(corp === null ? {} : { "data/corp.json": corp }),
  })));
  return render(
    <MemoryRouter initialEntries={["/corp"]}>
      <IndexProvider><AppRoutes /></IndexProvider>
    </MemoryRouter>,
  );
}

async function shown(corp: Corp = CORP) {
  renderAt(corp);
  await screen.findByRole("region", { name: "Final test" });
}

function table(name: string): HTMLElement {
  return screen.getByRole("table", { name });
}

afterEach(() => {
  cleanup();
  clearRunCache();
  vi.unstubAllGlobals();
});

describe("the CORP page", () => {
  it("leads with the verdict and the readouts", async () => {
    await shown();
    expect(screen.getByRole("region", { name: "Verdict" }).textContent).toContain(CORP.verdict);
    expect(readout("Primary instrument").value).toBe("SPXW");
    expect(readout("Selected strategy").value).toBe("S1");
    expect(readout("Base account").value).toBe("$500,000.00");
    expect(readout("Risk configuration").value).toBe("conservative");
    expect(readout("Generated").value).toBe("2026-12-04");
    expect(document.querySelector(".pm-crumb")?.textContent).toBe("Option pricing research›Results");
  });

  it("sets its panels in order", async () => {
    await shown();
    expect(screen.getAllByRole("region").map((r) => r.getAttribute("aria-label"))).toEqual([
      "Verdict", "Final test", "Economic edge", "Financial performance", "Equity", "Drawdown",
      "Strategy comparison by period", "Annual results", "Expected vs realized",
      "By spread type, direction and side", "Robustness", "Data coverage", "Notes"]);
  });

  it("shows the selected strategy first on the final test, against B1 to B3 and no hold",
     async () => {
    await shown();
    const final = table("Final test");
    expect(column(final, 0)).toEqual(["S1", "B1", "B2", "B3"]);
    expect(column(final, 1)).toEqual(["−$62,792.00", "+$20,886.00", "−$7,919.00", "−$13,581.00"]);
    expect(column(final, 2)[0]).toBe("−6.8%");
    expect(column(final, 4)[0]).toBe("−0.89");
  });

  it("gives each acceptance category its result, and each criterion its own", async () => {
    await shown();
    const edge = screen.getByRole("region", { name: "Economic edge" });
    expect(edge.querySelector(".pm-panel-note")?.textContent).toBe("FAIL");
    expect(column(table("Economic edge"), 3)).toEqual(["FAIL", "FAIL"]);
    const performance = screen.getByRole("region", { name: "Financial performance" });
    expect(performance.querySelector(".pm-panel-note")?.textContent).toBe("PASS");
    expect(within(table("Financial performance")).getByText("PASS").className).toBe("pm-up");
  });

  it("says so when no strategy was selected, and has no acceptance tables", async () => {
    await shown({ ...CORP, acceptance: null });
    expect(screen.getByText("No acceptance test: no strategy was selected.")).toBeDefined();
    expect(screen.queryByRole("table", { name: "Economic edge" })).toBeNull();
  });

  it("draws equity and drawdown as charts", async () => {
    await shown();
    expect(screen.getByRole("figure", { name: "Each configuration's equity, weekly" }))
      .toBeDefined();
    expect(screen.getByRole("figure", { name: /drawdown from its peak/ })).toBeDefined();
  });

  it("lists every period's runs with the holds, a hold's missing figures as —", async () => {
    await shown();
    const comparison = table("Strategy comparison by period");
    expect(column(comparison, 0)).toEqual(
      ["development", "development", "development", "final", "final", "final", "final", "final"]);
    const hold = column(comparison, 1).indexOf("3-month T-bills");
    expect(column(comparison, 5)[hold]).toBe("—"); // Sharpe
    expect(column(comparison, 8)[hold]).toBe("—"); // trades
    expect(screen.getByRole("group", { name: "Filter by Period" })).toBeDefined();
  });

  it("shows the annual results, the buckets and the groups in words", async () => {
    await shown();
    expect(column(table("Annual results"), 3)).toEqual(["−$58,827.00", "+$6,000.00"]);
    expect(column(table("Expected vs realized"), 0)).toEqual(["5% to 10%", "30%+"]);
    expect(column(table("By spread type, direction and side"), 0)).toEqual(["Spread type", "Side"]);
  });

  it("shows the stress runs, then capital sensitivity, with the bootstrap line", async () => {
    await shown();
    const robustness = table("Robustness");
    expect(column(robustness, 0)).toEqual(["doubled costs", "adverse slippage",
                                           "capital sensitivity"]);
    expect(column(robustness, 1)[2]).toBe("S1 · SPXW · $100,000 · conservative");
    const panel = screen.getByRole("region", { name: "Robustness" });
    expect(panel.textContent).toContain(
      "Monthly block bootstrap of net expectancy: −$1,744.22 a trade, 95% interval −$3,023.66 to "
      + "+$604.48 (18 months, 10,000 draws).");
  });

  it("shows the coverage by instrument and period, and the notes", async () => {
    await shown();
    const coverage = table("Data coverage");
    expect(column(coverage, 0)).toEqual(["XSP", "SPXW (primary)"]);
    expect(column(coverage, 1)).toEqual(["87.4%", "90.8%"]);
    expect(column(coverage, 2)).toEqual(["—", "—"]); // no validation rows in the fixture
    const notes = screen.getByRole("region", { name: "Notes" });
    expect(within(notes).getAllByRole("listitem")).toHaveLength(2);
  });

  it("says when the report hasn't been published", async () => {
    renderAt(null);
    expect(await screen.findByText("The CORP report has not been published yet.")).toBeDefined();
    expect(screen.queryByRole("region", { name: "Final test" })).toBeNull();
  });
});

describe("the CORP page's helpers", () => {
  it("keeps only the selected strategy and B1 to B3 on the final test", () => {
    expect(finalRows(CORP.comparison, "S1").map((r) => r.config)).toEqual(["S1", "B1", "B2", "B3"]);
    expect(finalRows(CORP.comparison, "NO VALIDATED STRATEGY").map((r) => r.config))
      .toEqual(["B1", "B2", "B3"]);
  });

  it("names buckets, tests and coverage rows", () => {
    expect(CORP.expected_vs_realized.map(bucketLabel)).toEqual(["5% to 10%", "30%+"]);
    expect(testName("stress · alternative instrument")).toBe("alternative instrument");
    expect(testName("capital")).toBe("capital sensitivity");
    expect(coverageRows(CORP.coverage)[0]).toEqual(
      { instrument: "XSP", shares: { development: 0.874, final: 0.71 } });
  });

  it("says when there's no bootstrap", () => {
    expect(bootstrapLine(null)).toBe("No bootstrap in this file.");
  });

  it("draws the selected strategy first, in its own role, and aligns the weeks", () => {
    expect(orderedSeries(CORP.equity, "S1").map((s) => s.config)).toEqual(["S1", "B1"]);
    expect(seriesRole("S1", "S1")).toBe("corp-strategy");
    expect(seriesRole("B2", "S1")).toBe("corp-b2");
    expect(seriesRole("S2", "S1")).toBe("gap-line");
    const { days, values } = alignSeries([
      { config: "S1", days: ["2018-01-12"], equity: [1], drawdown: [0] },
      { config: "B1", days: ["2018-01-05", "2018-01-12"], equity: [2, 3], drawdown: [0, 0] },
    ], "equity");
    expect(days).toEqual(["2018-01-05", "2018-01-12"]);
    expect(values).toEqual([[null, 1], [2, 3]]);
  });
});
