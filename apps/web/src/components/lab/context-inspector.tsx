"use client";

import { ChevronDown, Info } from "lucide-react";
import { useState } from "react";
import { EmptyState } from "@/components/shared/states";
import { ExperimentalBadge } from "@/components/shared/status-badges";
import { Badge } from "@/components/ui/badge";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import type { OptimizeResponse, SelectedChunk, Strategy } from "@/lib/api/types";
import { formatFloat, formatMs, formatPages, humanize } from "@/lib/utils/format";
import { componentColor, isExperimental, strategyColor } from "@/lib/utils/viz";
import { cn } from "@/lib/utils";

function ComponentBar({ components, scale }: { components: Record<string, number>; scale: number }) {
  const entries = Object.entries(components);
  const pos = entries.filter(([, v]) => v > 0);
  const neg = entries.filter(([, v]) => v < 0);
  return (
    <div className="space-y-1.5">
      <div className="flex h-2.5 w-full items-stretch gap-[2px] overflow-hidden rounded-full bg-muted">
        {pos.map(([k, v]) => (
          <Tooltip key={k}>
            <TooltipTrigger
              render={<span />}
              className="h-full first:rounded-l-full last:rounded-r-full"
              style={{ width: `${(v / scale) * 100}%`, background: componentColor(k) }}
              aria-label={`${humanize(k)} ${formatFloat(v)}`}
            />
            <TooltipContent>
              {humanize(k)}: {formatFloat(v, 4)}
            </TooltipContent>
          </Tooltip>
        ))}
      </div>
      <div className="flex flex-wrap gap-x-3 gap-y-0.5 text-[11px] text-muted-foreground">
        {entries.map(([k, v]) => (
          <span key={k} className="inline-flex items-center gap-1">
            <span className={cn("size-2 rounded-sm", v < 0 && "bg-[repeating-linear-gradient(45deg,var(--series-negative)_0_2px,transparent_2px_4px)]")} style={v < 0 ? undefined : { background: componentColor(k) }} />
            {humanize(k)} <span className="font-mono text-foreground tabular-nums">{formatFloat(v)}</span>
          </span>
        ))}
        {neg.length > 0 && <span className="italic">(negative = penalty)</span>}
      </div>
    </div>
  );
}

function ChunkRow({ c, scale }: { c: SelectedChunk; scale: number }) {
  const [open, setOpen] = useState(false);
  const pages = formatPages(c.page_start, c.page_end);
  return (
    <li className="rounded-lg border p-3">
      <div className="flex flex-wrap items-center gap-1.5 text-xs">
        <Badge className="tabular-nums">step {c.step}</Badge>
        <span className="line-clamp-1 max-w-[16rem] font-medium">{c.document_title}</span>
        {c.section && <Badge variant="secondary">{c.section}</Badge>}
        {pages && <span className="text-muted-foreground">{pages}</span>}
      </div>
      <dl className="my-2 grid grid-cols-2 gap-x-4 gap-y-0.5 text-xs sm:grid-cols-4">
        <div className="flex justify-between gap-1">
          <dt className="text-muted-foreground">Tokens</dt>
          <dd className="font-mono tabular-nums">{c.token_count}</dd>
        </div>
        <div className="flex justify-between gap-1">
          <dt className="text-muted-foreground">Relevance</dt>
          <dd className="font-mono tabular-nums">{formatFloat(c.relevance)}</dd>
        </div>
        <div className="flex justify-between gap-1">
          <dt className="text-muted-foreground">Marginal gain</dt>
          <dd className="font-mono tabular-nums">{formatFloat(c.marginal_gain)}</dd>
        </div>
        <div className="flex justify-between gap-1">
          <dt className="text-muted-foreground">Gain / token</dt>
          <dd className="font-mono tabular-nums">{c.gain_per_token.toExponential(2)}</dd>
        </div>
      </dl>
      {Object.keys(c.components).length > 0 && <ComponentBar components={c.components} scale={scale} />}
      <button type="button" onClick={() => setOpen((o) => !o)} className="mt-2 inline-flex items-center gap-1 text-xs font-medium text-primary" aria-expanded={open}>
        {open ? "Hide text" : "Show text"} <ChevronDown className={cn("size-3 transition-transform", open && "rotate-180")} />
      </button>
      {open && <p className="mt-1 text-xs leading-relaxed whitespace-pre-line text-foreground/80">{c.text}</p>}
    </li>
  );
}

function StrategyContext({ r }: { r: OptimizeResponse }) {
  const ordered = [...r.selected].sort((a, b) => a.step - b.step);
  const scale = Math.max(1e-9, ...ordered.map((c) => Object.values(c.components).reduce((s, v) => s + Math.max(0, v), 0)));
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-2 text-xs">
        <Badge variant="outline">objective {r.objective_value === null ? "n/a" : formatFloat(r.objective_value)}</Badge>
        <Badge variant="outline">{r.candidate_count} candidates</Badge>
        <Badge variant="outline">{r.rejected.length} rejected</Badge>
        <Badge variant="outline">optimizer {formatMs(r.runtime_ms)}</Badge>
        <Badge variant="outline">retrieval {formatMs(r.retrieval_ms)}</Badge>
        {Object.entries(r.params).map(([k, v]) => (
          <Badge key={k} variant="secondary" className="font-mono">
            {k}={typeof v === "number" ? +v.toFixed(4) : String(v)}
          </Badge>
        ))}
      </div>
      {r.notes.length > 0 && (
        <ul className="space-y-1 rounded-lg bg-muted/50 p-3 text-xs">
          {r.notes.map((n, i) => (
            <li key={i} className="flex gap-1.5">
              <Info className="mt-0.5 size-3 shrink-0 text-muted-foreground" /> {n}
            </li>
          ))}
        </ul>
      )}
      {ordered.length === 0 ? (
        <EmptyState title="No chunks selected" description="The budget may be too small for any candidate, or no candidates were retrieved." />
      ) : (
        <ol className="space-y-2">
          {ordered.map((c) => (
            <ChunkRow key={c.chunk_id} c={c} scale={scale} />
          ))}
        </ol>
      )}
    </div>
  );
}

export function ContextInspector({ results, strategies }: { results: OptimizeResponse[]; strategies: Strategy[] }) {
  const [tab, setTab] = useState<string>(results[0]?.strategy ?? "");
  const current = results.some((r) => r.strategy === tab) ? tab : (results[0]?.strategy ?? "");
  const label = (n: string) => strategies.find((s) => s.name === n)?.label.replace(" (experimental)", "") ?? n;
  return (
    <Tabs value={current} onValueChange={(v) => setTab(String(v))}>
      <TabsList className="flex-wrap">
        {results.map((r) => (
          <TabsTrigger key={r.strategy} value={r.strategy} className="gap-1.5">
            <span className="size-2 rounded-sm" style={{ background: strategyColor(r.strategy) }} />
            {label(r.strategy)} ({r.selected.length})
            {isExperimental(r.strategy) && <ExperimentalBadge className="ml-1 h-4 px-1 text-[10px]" />}
          </TabsTrigger>
        ))}
      </TabsList>
      {results.map((r) => (
        <TabsContent key={r.strategy} value={r.strategy} className="pt-3">
          <StrategyContext r={r} />
        </TabsContent>
      ))}
    </Tabs>
  );
}
