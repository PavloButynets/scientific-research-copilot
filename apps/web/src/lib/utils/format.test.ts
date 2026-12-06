import { describe, expect, it, vi } from "vitest";
import {
  doiUrl,
  formatAuthors,
  formatBytes,
  formatCompact,
  formatFloat,
  formatMs,
  formatNumber,
  formatPages,
  formatPercent,
  formatRelative,
  humanize,
  strategyName,
} from "./format";

describe("number formatting", () => {
  it("renders missing values as an em dash, never as 0", () => {
    for (const f of [formatNumber, formatFloat, formatPercent, formatMs, formatCompact]) {
      expect(f(null)).toBe("—");
      expect(f(undefined)).toBe("—");
    }
    expect(formatFloat(Number.NaN)).toBe("—");
    expect(formatPercent(Number.NaN)).toBe("—");
  });

  it("formats numbers, floats and percentages", () => {
    expect(formatNumber(1234567)).toBe("1,234,567");
    expect(formatNumber(0)).toBe("0");
    expect(formatFloat(0.123456)).toBe("0.123");
    expect(formatFloat(2, 1)).toBe("2.0");
    expect(formatPercent(0.875)).toBe("88%");
    expect(formatPercent(0.875, 1)).toBe("87.5%");
  });

  it("formats durations across scales", () => {
    expect(formatMs(1.234)).toBe("1.23 ms");
    expect(formatMs(250.4)).toBe("250 ms");
    expect(formatMs(1534)).toBe("1.53 s");
  });

  it("formats byte sizes", () => {
    expect(formatBytes(0)).toBe("—");
    expect(formatBytes(512)).toBe("512 B");
    expect(formatBytes(2048)).toBe("2.0 KB");
    expect(formatBytes(5 * 1024 * 1024)).toBe("5.0 MB");
  });

  it("keeps integers exact and rounds floats to 3 significant digits", () => {
    expect(formatCompact(1500)).toBe("1,500");
    expect(formatCompact(0.123456)).toBe("0.123");
    expect(formatCompact(1234.56)).toBe("1,235");
  });
});

describe("bibliographic formatting", () => {
  const a = (display_name: string) => ({ display_name, external_id: null, orcid: null });

  it("lists authors with an et al. suffix", () => {
    expect(formatAuthors([])).toBe("Unknown authors");
    expect(formatAuthors([a("Ada"), a("Alan")])).toBe("Ada, Alan");
    expect(formatAuthors([a("A"), a("B"), a("C")], 2)).toBe("A, B et al. (+1)");
  });

  it("formats page ranges", () => {
    expect(formatPages(null, null)).toBeNull();
    expect(formatPages(3, 3)).toBe("p. 3");
    expect(formatPages(3, null)).toBe("p. 3");
    expect(formatPages(3, 5)).toBe("pp. 3–5");
  });

  it("builds DOI links without double prefixes", () => {
    expect(doiUrl("10.1/abc")).toBe("https://doi.org/10.1/abc");
    expect(doiUrl("https://doi.org/10.1/abc")).toBe("https://doi.org/10.1/abc");
  });

  it("names strategies and humanizes identifiers", () => {
    expect(strategyName("sa_bcrag")).toBe("SA-BCRAG");
    expect(strategyName("budgeted_top_k")).toBe("Budgeted Top-K");
    expect(strategyName("new_strategy")).toBe("new strategy");
    expect(humanize("lambda_")).toBe("lambda");
  });
});

describe("formatRelative", () => {
  it("uses coarse relative units", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-01-10T12:00:00Z"));
    try {
      expect(formatRelative(null)).toBe("—");
      expect(formatRelative("2026-01-10T11:59:30Z")).toBe("just now");
      expect(formatRelative("2026-01-10T11:30:00Z")).toBe("30 min ago");
      expect(formatRelative("2026-01-10T09:00:00Z")).toBe("3 h ago");
      expect(formatRelative("2026-01-08T12:00:00Z")).toBe("2 d ago");
      expect(formatRelative("2025-12-01T12:00:00Z")).toMatch(/2025/);
    } finally {
      vi.useRealTimers();
    }
  });
});
