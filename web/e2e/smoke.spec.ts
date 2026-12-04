// The smoke test (P4-08, INV-15): every route loads for one symbol, as built, with no console
// error, no request to any origin but the site's own, no footer (PO, DEC-121), and no page wider
// than the screen. Each route is screenshotted at the four widths UI-SPEC §10 reviews; CI
// uploads them (test-results/screenshots).
import { expect, test, type Page } from "@playwright/test";

import { TABLE_ROW_HEIGHT } from "../src/theme/tokens";

const SYMBOL = "NVDA";
const ROUTES = [
  "",
  "thesis",
  `compare/${SYMBOL}`,
  `baseline/${SYMBOL}`,
  `quant/${SYMBOL}`,
  `wheel/${SYMBOL}`,
  `wheel-review/${SYMBOL}`,
  `wheel-review/${SYMBOL}/W-X2`,
  `live/${SYMBOL}`,
  "rules",
  "rules/X-S3",
  `methodology/${SYMBOL}`,
  "universe",
  `data/${SYMBOL}`,
  "corp",
];
const WIDTHS = [390, 1100, 1366, 1600];
const HEIGHT = 1000;

interface Watched {
  errors: string[];
  foreign: string[];
}

/** Console errors, uncaught exceptions and requests to another origin, from here on. */
function watch(page: Page, origin: string): Watched {
  const watched: Watched = { errors: [], foreign: [] };
  page.on("console", (message) => {
    if (message.type() === "error") watched.errors.push(message.text());
  });
  page.on("pageerror", (error) => watched.errors.push(error.message));
  page.on("request", (request) => {
    const url = new URL(request.url());
    if (url.protocol !== "data:" && url.origin !== origin) watched.foreign.push(request.url());
  });
  return watched;
}

/** The page has loaded its data: its frame is up, no panel is still loading, and no page has a
 * footer (PO, DEC-121). */
async function settled(page: Page): Promise<void> {
  await expect(page.getByRole("main")).toBeVisible();
  await expect(page.getByRole("contentinfo")).toHaveCount(0);
  await expect(page.getByRole("status", { name: "Loading" })).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Algo Trading Strategies" })).toBeVisible();
}

for (const route of ROUTES) {
  test(`#/${route} loads cleanly at every width`, async ({ page, baseURL }) => {
    const origin = new URL(baseURL ?? "").origin;
    const watched = watch(page, origin);

    await page.goto(`./#/${route}`);
    await settled(page);

    for (const width of WIDTHS) {
      await page.setViewportSize({ width, height: HEIGHT });
      await settled(page);
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      );
      expect(overflow, `#/${route} scrolls sideways at ${width} px`).toBeLessThanOrEqual(0);
      const name = route === "" ? "home" : route.replaceAll("/", "_");
      await page.screenshot({ path: `test-results/screenshots/${name}-${width}.png`, fullPage: true });
    }

    expect(watched.errors, "console errors").toEqual([]);
    expect(watched.foreign, "cross-origin requests").toEqual([]);
  });
}

test("a deep link survives a reload", async ({ page }) => {
  await page.goto(`./#/quant/${SYMBOL}`);
  await settled(page);
  await page.reload();
  await settled(page);
  await expect(page.getByRole("region", { name: "Gate log" })).toBeVisible();
  await page.getByRole("button", { name: /PMCC backtest/ }).click();
  await expect(page.getByRole("link", { name: "Quant" })).toHaveAttribute("aria-current", "page");
});

test("real results show no synthetic banner", async ({ page }) => {
  await page.goto(`./#/compare/${SYMBOL}`);
  await settled(page);
  await expect(page.getByText("Synthetic data — not market results.")).toHaveCount(0);
});

test("the strategy pages show the run's numbers, charts and tables", async ({ page }) => {
  for (const strategy of ["baseline", "quant"]) {
    await page.goto(`./#/${strategy}/${SYMBOL}`);
    await settled(page);
    const label = page.locator(".pm-readout-label", { hasText: /^Ending NAV$/ });
    const nav = page.locator(".pm-readout", { has: label }).locator(".pm-readout-value");
    await expect(nav).toHaveText(/^\$\d{1,3}(,\d{3})*\.\d{2}$/);
    const account = page.getByRole("figure", { name: /available funds/ });
    await expect(account.locator("svg path").first()).toBeAttached();
    // Both pages show the position Greeks (DEC-120).
    const greeks = page.getByRole("figure", { name: "Net delta, gamma, theta and vega at every bar" });
    await expect(greeks.locator("svg path").first()).toBeAttached();
    const blotter = page.getByRole("table", { name: "Blotter" });
    await expect(blotter.locator("tbody tr:not(.pm-spacer)").first()).toBeVisible();
    // The ledger is virtualized: some of its hourly bars render, never all of them.
    const ledger = page.getByRole("table", { name: "Ledger" }).locator("tbody tr:not(.pm-spacer)");
    await expect(ledger.first()).toBeVisible();
    expect(await ledger.count()).toBeLessThan(200);
  }
  await page.getByRole("table", { name: "Blotter" }).getByRole("link").first().click();
  await expect(page).toHaveURL(/#\/rules\/[A-Z]-[A-Z0-9]+$/);
});

/** The portfolio panel's row, by its label. */
function portfolioRow(page: Page, label: string) {
  return page.getByRole("table", { name: "Portfolio" }).locator("tr", { hasText: label })
    .locator("td").nth(1);
}

test("the wheel page picks a bar's portfolio from the chart, the controls and the ledger (WD-22)",
     async ({ page }) => {
  await page.goto(`./#/wheel/${SYMBOL}`);
  await settled(page);
  const label = page.locator(".pm-readout-label", { hasText: /^Ending NAV$/ });
  const nav = page.locator(".pm-readout", { has: label }).locator(".pm-readout-value");
  await expect(nav).toHaveText(/^\$\d{1,3}(,\d{3})*\.\d{2}$/);
  const last = await portfolioRow(page, "Bar").textContent();
  // A click on the chart picks the bar under it, into the URL.
  const chart = page.getByRole("figure", { name: /NAV, with the stock/ });
  const box = await chart.boundingBox();
  if (!box) throw new Error("no chart");
  await page.mouse.click(box.x + box.width * 0.3, box.y + box.height * 0.3);
  await expect(page).toHaveURL(/\?bar=/);
  await expect(portfolioRow(page, "Bar")).not.toHaveText(last ?? "");
  // The step buttons move it a bar.
  const picked = await portfolioRow(page, "Bar").textContent();
  await page.getByRole("button", { name: "Next bar" }).click();
  await expect(portfolioRow(page, "Bar")).not.toHaveText(picked ?? "");
  // A ledger time shows its bar, and a link to the URL opens the same portfolio.
  const time = page.getByRole("table", { name: "Ledger" }).locator("tbody")
    .getByRole("button").nth(3);
  const shown = await time.textContent();
  await time.click();
  await expect(portfolioRow(page, "Bar")).toHaveText(shown ?? "");
  await page.reload();
  await settled(page);
  await expect(portfolioRow(page, "Bar")).toHaveText(shown ?? "");
  // A blotter rule links to its row on the review page, outlined.
  await page.getByRole("table", { name: "Blotter" }).getByRole("link").first().click();
  await expect(page).toHaveURL(/#\/wheel-review\/NVDA\/W-[A-Z]\d$/);
  await expect(page.getByRole("table", { name: "Wheel rules" }).locator("tr.pm-target"))
    .toBeVisible();
});

test("the wheel review page shows the verdicts, benchmarks, evidence and friction runs",
     async ({ page }) => {
  await page.goto(`./#/wheel-review/${SYMBOL}`);
  await settled(page);
  const rows = (name: string) =>
    page.getByRole("table", { name, exact: true }).locator("tbody tr:not(.pm-spacer)");
  await expect(rows("Verdicts")).toHaveCount(3);
  await expect(rows("Benchmarks")).toHaveCount(3);
  await expect(rows("Friction runs")).toHaveCount(3);
  for (const name of ["Mid vs print — puts", "Mid vs print — calls"]) {
    const region = page.getByRole("region", { name });
    await expect(region.getByRole("figure").locator("svg path").first()).toBeAttached();
  }
  await expect(rows("Wheel rules")).toHaveCount(13);
});

test("the comparison page shows both runs, the pooled universe and the ablations", async ({ page }) => {
  await page.goto(`./#/compare/${SYMBOL}`);
  await settled(page);
  const label = page.locator(".pm-readout-label", { hasText: /^Quant − Baseline$/ });
  const gap = page.locator(".pm-readout", { has: label }).locator(".pm-readout-value");
  await expect(gap).toHaveText(/^[+−]?\$\d{1,3}(,\d{3})*\.\d{2}$/);
  const nav = page.getByRole("figure", { name: /NAV on every bar/ });
  await expect(nav.locator("svg path").first()).toBeAttached();
  const rows = (name: string) =>
    page.getByRole("table", { name, exact: true }).locator("tbody tr:not(.pm-spacer)");
  await expect(rows("Headline")).toHaveCount(2);
  await expect(rows("Pooled universe").first()).toBeVisible();
  expect(await rows("Ablations").count()).toBeGreaterThan(1);
  // The purpose's sentence on the result's main limit reads both runs' legs (DEC-109).
  await expect(page.getByRole("region", { name: "Purpose" })).toContainText("the long leg made");
});

test("the methodology page draws every pair, its tables and discovery", async ({ page }) => {
  await page.goto(`./#/methodology/${SYMBOL}`);
  await settled(page);
  for (const name of ["Mid vs print — weekly shorts", "Mid vs print — long-dated longs"]) {
    const region = page.getByRole("region", { name });
    await expect(region.getByRole("figure").locator("svg path").first()).toBeAttached();
    await expect(region.getByRole("table", { name: `${name} fit` }).locator("tbody tr"))
      .toHaveCount(6);
  }
  // Every pair's table is built only when its disclosure opens, then scrolls virtualized.
  const shorts = page.getByRole("region", { name: "Mid vs print — weekly shorts" });
  await shorts.getByText("Values for every pair").click();
  const pairs = shorts.getByRole("table", { name: "Mid vs print — weekly shorts pairs" });
  await expect(pairs.locator("tbody tr:not(.pm-spacer)").first()).toBeVisible();
  const rows = (name: string) =>
    page.getByRole("table", { name, exact: true }).locator("tbody tr:not(.pm-spacer)");
  for (const name of ["Parameter grid", "Entry timing"]) {
    expect(await rows(name).count(), name).toBeGreaterThan(1);
  }
  // Fragility follows DEC-67; the limits' figures are read from the runs (DEC-109).
  await expect(page.getByRole("table", { name: "Timing dispersion" }))
    .toContainText(/(Not fragile|Fragile):/);
  await expect(page.getByRole("region", { name: "Discovery" }))
    .toContainText("long leg made");
});

test("the universe page shows the screen, the headline by symbol and the pooled universe",
     async ({ page }) => {
  await page.goto("./#/universe");
  await settled(page);
  const rows = (name: string) =>
    page.getByRole("table", { name, exact: true }).locator("tbody tr:not(.pm-spacer)");
  await expect(rows("Symbol suitability").first()).toContainText(SYMBOL);
  await expect(rows("Pooled universe").first()).toBeVisible();
  // Two strategies per symbol, quant first, each row linked to its comparison page (DEC-111).
  const headline = rows("Headline by symbol");
  expect(await headline.count()).toBeGreaterThanOrEqual(2);
  await expect(headline.first()).toContainText("Quant PMCC");
  await headline.first().getByRole("link", { name: SYMBOL }).click();
  await expect(page).toHaveURL(new RegExp(`#/compare/${SYMBOL}$`));
});

test("a trade's rule link lands on that rule's row, outlined and in view", async ({ page }) => {
  await page.goto(`./#/quant/${SYMBOL}`);
  await settled(page);
  const link = page.getByRole("table", { name: "Gate log" }).getByRole("link").first();
  await link.click();
  await expect(page).toHaveURL(/#\/rules\/[A-Z]-[A-Z0-9]+$/);
  const id = page.url().split("/").at(-1) ?? "";
  const target = page.locator("tr.pm-target");
  await expect(target).toHaveCount(1);
  await expect(target.getByRole("link", { name: id, exact: true })).toBeVisible();
  await expect(target).toBeInViewport();
});

test("the rules page sets both strategies' rules side by side, from rules.json", async ({ page }) => {
  await page.goto("./#/rules");
  await settled(page);
  const rows = (name: string) =>
    page.getByRole("table", { name, exact: true }).locator("tbody tr:not(.pm-spacer)");
  await expect(rows("Entry rules")).toHaveCount(10);
  await expect(rows("Skip-week gates")).toHaveCount(5);
  await expect(rows("Exit rules")).toHaveCount(8);
  await expect(rows("Ablations").first()).toBeVisible();
  const gates = page.getByRole("table", { name: "Skip-week gates" });
  await expect(gates.locator("tr", { hasText: "G-3" })).toContainText("On · 1.20");
  await page.getByRole("button", { name: "Rationale for X-S5" }).click();
  await expect(page.getByText(/never exercised on purpose/)).toBeVisible();
});

// ---- the adversarial review's regressions (P7-01 review, DEC-106) ------------------------------

/** Each chart's week labels (`Mar 30`), left to right, with their horizontal extents. */
async function weekLabels(page: Page) {
  return page.locator('[role="figure"] svg').evaluateAll((svgs) =>
    svgs.map((svg) =>
      [...svg.querySelectorAll("text")]
        .filter((t) => /^[A-Z][a-z]{2} \d{1,2}$/.test(t.textContent ?? ""))
        .map((t) => {
          const box = t.getBoundingClientRect();
          return { text: t.textContent ?? "", left: box.left, right: box.right, top: box.top };
        })
        .sort((a, b) => a.left - b.left)));
}

test("week labels never overlap, and the first week is always labelled", async ({ page }) => {
  await page.goto(`./#/quant/${SYMBOL}`);
  await settled(page);
  // The backtest window's first day, from the index (the header no longer shows it, LD-36).
  const window = await page.evaluate(async () =>
    ((await (await fetch("data/index.json")).json()) as { window: { start: string } }).window);
  const start = /(\d{4})-(\d{2})-(\d{2})/.exec(window.start);
  const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const first = start ? `${months[Number(start[2]) - 1]} ${Number(start[3])}` : "";
  for (const width of WIDTHS) {
    await page.setViewportSize({ width, height: HEIGHT });
    await settled(page);
    const charts = await weekLabels(page);
    expect(charts.length, `charts at ${width} px`).toBeGreaterThanOrEqual(3);
    for (const labels of charts) {
      expect(labels[0]?.text, `first label at ${width} px`).toBe(first);
      for (let i = 1; i < labels.length; i++) {
        const [a, b] = [labels[i - 1], labels[i]];
        if (a && b && Math.abs(a.top - b.top) < 1) {
          expect(b.left, `${a.text} | ${b.text} at ${width} px`).toBeGreaterThanOrEqual(a.right);
        }
      }
    }
  }
});

test("the ledger scrolls through every bar, in order, none blank", async ({ page }) => {
  await page.goto(`./#/quant/${SYMBOL}`);
  await settled(page);
  const ledger = page.getByRole("table", { name: "Ledger" });
  await expect(ledger.locator("tbody tr:not(.pm-spacer)").first()).toBeVisible();
  // Every bar's time, as the page shows it, from the run's own file.
  const times = await page.evaluate(async () => {
    const index = await (await fetch("data/index.json")).json();
    const entry = index.symbols[0].runs.find((r: { run_id: string }) => r.run_id === "quant_pmcc");
    const result = await (await fetch(`data/${entry.path}`)).json();
    const et = new Intl.DateTimeFormat("en-CA", {
      timeZone: "America/New_York", year: "numeric", month: "2-digit", day: "2-digit",
      hour: "2-digit", minute: "2-digit", hourCycle: "h23",
    });
    return result.ledger.map((row: { time: string }) => {
      const p = Object.fromEntries(et.formatToParts(new Date(row.time)).map((x) => [x.type, x.value]));
      return `${p.year}-${p.month}-${p.day} ${p.hour}:${p.minute} ET`;
    }) as string[];
  });
  expect(times.length).toBeGreaterThan(100);
  const scroller = ledger.locator("xpath=..");
  for (const target of [0, Math.floor(times.length / 2), times.length - 1]) {
    await scroller.evaluate((el, top) => { el.scrollTop = top; }, target * TABLE_ROW_HEIGHT);
    await page.waitForTimeout(100);
    const shown = await ledger.locator("tbody tr:not(.pm-spacer) td:first-child").allTextContents();
    const at = shown.map((t) => times.indexOf(t));
    expect(at.every((i) => i >= 0), `rows near bar ${target}`).toBe(true);
    expect(at, `rows near bar ${target} are contiguous`).toEqual(
      at.map((_, k) => (at[0] ?? 0) + k));
    expect(at, `the bar at the top of the view, ${target}`).toContain(
      Math.min(target, times.length - 1));
  }
});

test("a sort clicked as soon as the page loads takes effect", async ({ page }) => {
  await page.goto(`./#/quant/${SYMBOL}`);
  const ledger = page.getByRole("table", { name: "Ledger" });
  const nav = ledger.getByRole("columnheader", { name: "NAV" });
  await nav.getByRole("button").click();
  await expect(nav).toHaveAttribute("aria-sort", "ascending");
  const shown = await ledger.locator("tbody tr:not(.pm-spacer) td:nth-child(12)").allTextContents();
  const values = shown.map((t) => Number(t.replace(/[^\d.]/g, "")));
  expect(values.length).toBeGreaterThan(1);
  expect(values, "NAV ascending").toEqual([...values].sort((a, b) => a - b));
});

test("the thesis page reads without opening anything, and its chart keeps its zoom with the details",
     async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: HEIGHT });
  await page.goto("./#/thesis");
  await settled(page);
  await expect(page.getByRole("heading", { level: 1 }))
    .toHaveText("Selling expensive protection, selectively");
  await expect(page.getByRole("table", { includeHidden: false }))
    .toHaveCount(await page.getByRole("table", { name: /Versions A and B/ }).count()); // raw tables
  // stay behind their disclosures; a file before TD-33 has no comparison
  // The credit chart is on the page (TD-37), and the wheel over it scrolls the page.
  const credit = page.getByRole("figure", { name: /high-yield credit spread/ });
  await credit.evaluate((el) => el.scrollIntoView({ block: "center" }));
  await expect(credit.locator("svg path").first()).toBeVisible();
  await credit.hover();
  const held = await page.evaluate(() => window.scrollY);
  await page.mouse.wheel(0, 120);
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBeGreaterThan(held);
  const chart = page.getByRole("figure", { name: /Market-priced volatility, our forecast/ });
  await chart.evaluate((el) => el.scrollIntoView({ block: "center" }));
  await expect(chart.locator("svg path").first()).toBeAttached();
  const box = await chart.boundingBox();
  if (!box) throw new Error("no chart");
  await page.mouse.move(box.x + box.width * 0.4, box.y + box.height * 0.3);
  await expect(chart.locator(".pm-tip")).toContainText("measured from this close");
  // The wheel over the chart scrolls the page.
  const before = await page.evaluate(() => window.scrollY);
  await page.mouse.wheel(0, 120);
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBeGreaterThan(before);
  // The pending note shows while pending sessions are in the range, and the preset brings it back.
  await expect(chart.getByText("still pending")).toHaveCount(1);
  // Dragging the slider's left end to the start: no preset is pressed, and the details open there.
  await chart.evaluate((el) => el.scrollIntoView({ block: "center" }));
  const now = await chart.boundingBox();
  if (!now) throw new Error("no chart");
  const rects = await chart.locator("svg path").evaluateAll((found) =>
    found.map((path) => path.getBoundingClientRect()).map((r) => ({ x: r.x, y: r.y, w: r.width,
                                                                    h: r.height })));
  const [left] = rects.filter((r) => r.y > now.y + now.height * 0.85 && r.w > 3 && r.w < 12
      && r.h > 18 && r.h < 40)
    .sort((m, n) => m.x - n.x).map((r) => ({ x: r.x + r.w / 2, y: r.y + r.h / 2 }));
  if (!left) throw new Error("no slider handle");
  await page.mouse.move(left.x, left.y);
  await page.mouse.down();
  await page.mouse.move(now.x, left.y, { steps: 20 });
  await page.mouse.up();
  const presets = page.getByRole("group", { name: "Period shown" });
  await expect(presets.getByRole("button", { pressed: true })).toHaveCount(0);
  await page.getByRole("button", { name: "Show gap and original-version details" }).click();
  await expect(chart.getByText(/No credit data before/)).toHaveCount(1);
  // A preset brings the recent sessions back, the details still open.
  await presets.getByRole("button", { name: "1 year" }).click();
  await expect(chart.getByText(/No credit data before/)).toHaveCount(0);
  await expect(page.getByRole("list", { name: "Gap and original-version legend" })).toBeVisible();
  for (const unit of ["Annualized volatility (%)", "Volatility points"]) {
    await expect(chart.getByText(unit, { exact: true })).toHaveCount(1);
  }
  // A range that ends before the pending sessions carries no note.
  await expect(chart.getByText("still pending")).toHaveCount(1);
  await chart.evaluate((el) => el.scrollIntoView({ block: "center" }));
  const detail = await chart.boundingBox();
  if (!detail) throw new Error("no chart");
  const ends = (await chart.locator("svg path").evaluateAll((found) =>
    found.map((path) => path.getBoundingClientRect()).map((r) => ({ x: r.x, y: r.y, w: r.width,
                                                                    h: r.height }))))
    .filter((r) => r.y > detail.y + detail.height * 0.85 && r.w > 3 && r.w < 12 && r.h > 18
      && r.h < 40).sort((m, n) => n.x - m.x);
  const [right, other] = ends;
  if (!right || !other) throw new Error("no slider handles");
  await page.mouse.move(right.x + right.w / 2, right.y + right.h / 2);
  await page.mouse.down();
  await page.mouse.move(other.x - 200, right.y + right.h / 2, { steps: 20 });
  await page.mouse.up();
  await expect(chart.getByText("still pending")).toHaveCount(0);
});

test("every disclosure on the thesis page opens by keyboard without widening the page",
     async ({ page }) => {
  await page.setViewportSize({ width: 390, height: HEIGHT });
  await page.goto("./#/thesis");
  await settled(page);
  const summaries = page.locator("main summary");
  const count = await summaries.count();
  expect(count).toBeGreaterThanOrEqual(12);
  for (let i = 0; i < count; i++) {
    await summaries.nth(i).focus();
    await page.keyboard.press("Enter");
  }
  await expect(page.locator("main details[open]")).toHaveCount(count);
  await settled(page);
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBeLessThanOrEqual(0);
});

test("the CORP page shows the verdict, the final test and both charts", async ({ page }) => {
  await page.goto("./#/corp");
  await settled(page);
  await expect(page.locator(".pm-verdict")).not.toBeEmpty();
  const rows = page.getByRole("table", { name: "Final test", exact: true })
    .locator("tbody tr:not(.pm-spacer)");
  expect(await rows.count()).toBeGreaterThanOrEqual(3);
  for (const name of ["Equity", "Drawdown"]) {
    const chart = page.getByRole("region", { name, exact: true }).getByRole("figure");
    await expect(chart.locator("svg path").first()).toBeAttached();
  }
});
