// Contrast (UI-SPEC §10, DG §2): every text pairing clears WCAG AA (4.5:1) and every data mark
// clears 3:1 against the grounds it's drawn on. One theme, dark (PO, DEC-03). Also holds the grid
// and breakpoints in shell.css to tokens.ts (DG §6: CSS fails open).
import { describe, expect, it } from "vitest";

import THEME_PY from "../../../theme.py?raw";
import INDEX from "./index.css?raw";
import SHELL from "./shell.css?raw";
import {
  BREAK_ONE_COL,
  BREAK_TWO_COL,
  COLOR_TOKENS,
  GRID_COLUMNS,
  ROLE_TOKENS,
  TABLE_ROW_HEIGHT,
  type ColorToken,
} from "./tokens";
import TOKENS from "./tokens.css?raw";

function hex(token: ColorToken): string {
  const found = new RegExp(`--${token}:\\s*(#[0-9a-fA-F]{6})\\b`).exec(TOKENS);
  if (!found?.[1]) throw new Error(`tokens.css has no hex value for --${token}`);
  return found[1];
}

function luminance(value: string): number {
  const channels = [1, 3, 5].map((i) => parseInt(value.slice(i, i + 2), 16) / 255);
  const [r, g, b] = channels.map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 0.2126 * (r ?? 0) + 0.7152 * (g ?? 0) + 0.0722 * (b ?? 0);
}

export function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return ((hi ?? 0) + 0.05) / ((lo ?? 0) + 0.05);
}

const GROUNDS: ColorToken[] = ["bg", "surface", "surface-alt"];
const TEXT: ColorToken[] = ["text", "text-muted", "accent", "positive", "negative", "warn"];
const MARKS: ColorToken[] = ["mark", "trade", "nav-line", "margin-im", "margin-mm", "fit-line",
                             "identity-line", "positive", "negative"];

describe("contrast", () => {
  it("defines every colour token as a hex value", () => {
    for (const token of COLOR_TOKENS) expect(hex(token)).toMatch(/^#[0-9a-fA-F]{6}$/);
  });

  it("measures a known pair", () => {
    expect(contrast("#000000", "#ffffff")).toBeCloseTo(21, 5);
  });

  const text = TEXT.flatMap((fg) => GROUNDS.map((bg) => [fg, bg] as const));
  it.each(text)("text %s on %s clears 4.5:1", (fg, bg) => {
    expect(contrast(hex(fg), hex(bg))).toBeGreaterThanOrEqual(4.5);
  });

  it("type on amber clears 4.5:1", () => {
    expect(contrast(hex("text-inverse"), hex("accent"))).toBeGreaterThanOrEqual(4.5);
  });

  const marks = MARKS.flatMap((fg) => (["surface", "surface-alt"] as const).map((bg) => [fg, bg]));
  it.each(marks)("mark %s on %s clears 3:1", (fg, bg) => {
    expect(contrast(hex(fg as ColorToken), hex(bg as ColorToken))).toBeGreaterThanOrEqual(3);
  });
});

describe("shell.css follows tokens.ts", () => {
  it("has a width class for every grid column", () => {
    for (let n = 1; n <= GRID_COLUMNS; n++) {
      expect(SHELL).toContain(`.pm-w${n} { grid-column: span ${n}; }`);
    }
    expect(SHELL).toContain(`repeat(${GRID_COLUMNS}, minmax(0, 1fr))`);
  });

  it("switches bands at the breakpoints", () => {
    expect(SHELL).toContain(
      `@media (max-width: ${BREAK_TWO_COL - 1}px) and (min-width: ${BREAK_ONE_COL + 1}px)`,
    );
    expect(SHELL).toContain(`@media (max-width: ${BREAK_ONE_COL}px)`);
  });
});

// tokens.css against theme.py, the baseline the PO kept unchanged (DEC-03): name → theme.py name.
const THEME_NAMES: Record<ColorToken, string> = {
  bg: "BG", surface: "SURFACE", "surface-alt": "SURFACE_ALT", border: "BORDER", grid: "GRID",
  text: "TEXT", "text-muted": "TEXT_MUTED", "text-inverse": "TEXT_INVERSE", accent: "ACCENT",
  "accent-dim": "ACCENT_DIM", mark: "MARK", trade: "TRADE", "trade-edge": "TRADE_EDGE",
  positive: "POSITIVE", negative: "NEGATIVE", warn: "WARN", "nav-line": "NAV_LINE",
  "margin-im": "MARGIN_IM", "margin-mm": "MARGIN_MM", "fit-line": "FIT_LINE",
  "identity-line": "TEXT_MUTED", // IDENTITY_LINE = TEXT_MUTED in theme.py
};

function themePy(name: string): string {
  const found = new RegExp(`^${name}\\s*=\\s*"(#[0-9A-Fa-f]{6})"`, "m").exec(THEME_PY);
  if (!found?.[1]) throw new Error(`theme.py has no hex value for ${name}`);
  return found[1];
}

describe("tokens.css is theme.py (DEC-03)", () => {
  it("reads theme.py", () => {
    expect(THEME_PY).toContain("ACCENT = ");
  });

  it.each(COLOR_TOKENS.map((t) => [t]))("--%s is theme.py's value", (token) => {
    expect(hex(token).toLowerCase()).toBe(themePy(THEME_NAMES[token]).toLowerCase());
  });

  it("tints the warning ground as theme.py does: NEGATIVE at 14%", () => {
    expect(TOKENS).toContain("--negative-tint: color-mix(in srgb, var(--negative) 14%, transparent)");
  });

  it("switches Tailwind's own palette and font stacks off", () => {
    expect(INDEX).toContain("--color-*: initial;");
    expect(INDEX).toContain("--font-*: initial;");
  });
});

// The chart roles (PO, DEC-04): each names a palette colour, never a hex value of its own.
const DEC_04: Record<string, ColorToken> = {
  "long-leg": "nav-line",
  "short-leg": "mark",
  "strategy-quant": "nav-line",
  "strategy-baseline": "mark",
  "available-funds": "text",
  // the wheel's NAV chart (WD-32)
  "spot-line": "text",
  "strike-line": "margin-im",
  "basis-line": "identity-line",
  // the live page's volatility (L4-02; PO, LD-33)
  "iv-line": "mark",
  "rv-line": "nav-line",
  // the thesis's tracker (T4-01; TD-28: the markers differ by shape and colour)
  "vix-line": "mark",
  "forecast-line": "text",
  "realized-line": "nav-line",
  "gap-line": "text-muted",
  "credit-line": "mark",
  "threshold-line": "margin-im",
  "eligible-mark": "positive",
  "filtered-mark": "negative",
  "unavailable-mark": "text",
  // the CORP research page's equity and drawdown
  "corp-strategy": "nav-line",
  "corp-b1": "mark",
  "corp-b2": "margin-im",
  "corp-b3": "text",
};

describe("chart roles (DEC-04)", () => {
  it("are the PO's choices, in tokens.ts", () => {
    expect(ROLE_TOKENS).toEqual(DEC_04);
  });

  it.each(Object.entries(DEC_04))("--%s is var(--%s) in tokens.css", (role, token) => {
    expect(TOKENS).toContain(`--${role}: var(--${token});`);
  });

  it.each(Object.entries(DEC_04))("--%s's colour (%s) clears 3:1 as a mark", (_role, token) => {
    for (const ground of ["surface", "surface-alt"] as const) {
      expect(contrast(hex(token), hex(ground))).toBeGreaterThanOrEqual(3);
    }
  });

  it("shades funds below zero in NEGATIVE", () => {
    expect(TOKENS).toContain("--negative-shade: color-mix(in srgb, var(--negative) 30%, transparent)");
  });

  it("shades the wheel's bars holding shares in NAV_LINE (WD-32)", () => {
    expect(TOKENS).toContain("--shares-shade: color-mix(in srgb, var(--nav-line) 14%, transparent)");
  });

  it("shades the gap between IV and RV20 in MARK (L4-02)", () => {
    expect(TOKENS).toContain("--vol-gap-shade: color-mix(in srgb, var(--mark) 14%, transparent)");
  });

  it("shades the thesis's regions: unstable credit apart from credit without data (TD-28)", () => {
    expect(TOKENS).toContain("--window-shade: color-mix(in srgb, var(--text) 7%, transparent)");
    expect(TOKENS).toContain("--no-credit-shade: color-mix(in srgb, var(--margin-im) 14%, transparent)");
    expect(TOKENS).toContain("--unstable-shade: color-mix(in srgb, var(--negative) 18%, transparent)");
  });

  it("shades the sessions whose outcome is pending faintly, in the outcome's colour (TD-32)", () => {
    expect(TOKENS).toContain("--pending-shade: color-mix(in srgb, var(--nav-line) 10%, transparent)");
  });

  it("shades the expected move in TEXT, neutral, never amber (LD-41)", () => {
    expect(TOKENS).toContain("--move-shade: color-mix(in srgb, var(--text) 9%, transparent)");
  });
});

describe("shell.css's fixed table row follows tokens.ts", () => {
  it("is TABLE_ROW_HEIGHT tall", () => {
    expect(SHELL).toContain(`.pm-table-fixed tbody td {\n  height: ${TABLE_ROW_HEIGHT}px;`);
  });
});
