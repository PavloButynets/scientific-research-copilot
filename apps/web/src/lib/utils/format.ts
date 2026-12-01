import type { Author } from "@/lib/api/types";

const nf = new Intl.NumberFormat("en-US");

export const formatNumber = (n: number | null | undefined) => (n === null || n === undefined ? "—" : nf.format(n));

export function formatFloat(n: number | null | undefined, digits = 3): string {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  return n.toFixed(digits);
}

export function formatPercent(n: number | null | undefined, digits = 0): string {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  return `${(n * 100).toFixed(digits)}%`;
}

export function formatMs(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return "—";
  if (ms < 10) return `${ms.toFixed(2)} ms`;
  return ms >= 1000 ? `${(ms / 1000).toFixed(2)} s` : `${ms.toFixed(0)} ms`;
}

export function formatBytes(bytes: number | null | undefined): string {
  if (!bytes) return "—";
  const units = ["B", "KB", "MB", "GB"];
  let i = 0;
  let v = bytes;
  while (v >= 1024 && i < units.length - 1) {
    v /= 1024;
    i++;
  }
  return `${v.toFixed(i === 0 ? 0 : 1)} ${units[i]}`;
}

const dtf = new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeStyle: "short" });
export const formatDate = (iso: string | null | undefined) => (iso ? dtf.format(new Date(iso)) : "—");

export function formatRelative(iso: string | null | undefined): string {
  if (!iso) return "—";
  const diff = (Date.now() - new Date(iso).getTime()) / 1000;
  if (diff < 60) return "just now";
  if (diff < 3600) return `${Math.floor(diff / 60)} min ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)} h ago`;
  if (diff < 86400 * 7) return `${Math.floor(diff / 86400)} d ago`;
  return formatDate(iso);
}

export function formatAuthors(authors: Author[], max = 4): string {
  if (!authors.length) return "Unknown authors";
  const names = authors.slice(0, max).map((a) => a.display_name);
  return authors.length > max ? `${names.join(", ")} et al. (+${authors.length - max})` : names.join(", ");
}

export function formatPages(start: number | null | undefined, end: number | null | undefined): string | null {
  if (start === null || start === undefined) return null;
  if (end === null || end === undefined || end === start) return `p. ${start}`;
  return `pp. ${start}–${end}`;
}

const sig = new Intl.NumberFormat("en-US", { maximumSignificantDigits: 3 });
/** Compact axis/metric formatting: integers stay integers, others get 3 significant digits. */
export function formatCompact(n: number | null | undefined): string {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  if (Number.isInteger(n)) return nf.format(n);
  return Math.abs(n) >= 1000 ? nf.format(Math.round(n)) : sig.format(n);
}

export const doiUrl = (doi: string) => (doi.startsWith("http") ? doi : `https://doi.org/${doi}`);

export const humanize = (s: string) => s.replace(/_+$/, "").replace(/_/g, " ");

const STRATEGY_NAMES: Record<string, string> = {
  top_k: "Top-K",
  budgeted_top_k: "Budgeted Top-K",
  mmr: "MMR",
  sa_bcrag: "SA-BCRAG",
  sa_bcrag_v2: "SA-BCRAG v2",
};
export const strategyName = (s: string) => STRATEGY_NAMES[s] ?? humanize(s);
