/** Fixed categorical slot per entity (never by rank), so filtering never repaints survivors. */
const STRATEGY_ORDER = ["top_k", "budgeted_top_k", "mmr", "sa_bcrag", "sa_bcrag_v2"];

export function strategyColor(name: string, all: string[] = STRATEGY_ORDER): string {
  let idx = STRATEGY_ORDER.indexOf(name);
  if (idx < 0) idx = STRATEGY_ORDER.length + Math.max(0, all.filter((n) => !STRATEGY_ORDER.includes(n)).indexOf(name));
  return `var(--series-${(idx % 8) + 1})`;
}

export const COMPONENT_COLORS: Record<string, string> = {
  relevance: "var(--series-1)",
  evidence: "var(--series-2)",
  section: "var(--series-3)",
  coverage: "var(--series-4)",
  max_similarity: "var(--series-5)",
  redundancy: "var(--series-negative)",
};

export const componentColor = (k: string) => COMPONENT_COLORS[k] ?? "var(--series-7)";

export const isExperimental = (name: string) => name.startsWith("sa_bcrag");
