"use client";

import { ChevronDown, FileText, Gauge } from "lucide-react";
import { useState } from "react";
import { AnswerModeBadge } from "@/components/shared/status-badges";
import { Badge } from "@/components/ui/badge";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import type { Message } from "@/lib/api/types";
import { formatFloat, formatMs, formatPages, formatPercent, formatRelative, strategyName } from "@/lib/utils/format";
import { cn } from "@/lib/utils";
import { AnswerText } from "./answer-text";

function num(v: unknown): number | null {
  return typeof v === "number" && Number.isFinite(v) ? v : null;
}

function Diagnostics({ msg }: { msg: Message }) {
  const d = (msg.diagnostics ?? {}) as Record<string, unknown>;
  const ctx = (d.context ?? {}) as Record<string, unknown>;
  const rows: [string, string][] = [
    ["Strategy", msg.strategy ? strategyName(msg.strategy) : "—"],
    ["Context tokens / budget", `${msg.context_tokens ?? "—"} / ${msg.token_budget ?? "—"}`],
    ["Budget utilization", formatPercent(num(ctx.budget_utilization), 1)],
    ["Chunks selected", String(num(ctx.chunk_count) ?? "—")],
    ["Documents used", String(num(ctx.document_count) ?? "—")],
    ["Candidates retrieved", String(num(d.candidate_count) ?? "—")],
    ["Redundancy", formatFloat(num(ctx.redundancy))],
    ["Coverage", formatFloat(num(ctx.coverage))],
    ["Max semantic similarity", formatFloat(num(d.max_semantic_similarity))],
    ["Objective value", formatFloat(num(d.objective_value))],
    ["Retrieval", formatMs(num(d.retrieval_ms))],
    ["Optimizer", formatMs(num(d.optimizer_ms))],
    ["Total latency", formatMs(msg.latency_ms)],
    ["LLM model", msg.llm_model ?? "none"],
  ];
  return (
    <dl className="grid grid-cols-1 gap-x-6 gap-y-1 text-xs sm:grid-cols-2">
      {rows.map(([k, v]) => (
        <div key={k} className="flex justify-between gap-2 border-b border-dashed py-1">
          <dt className="text-muted-foreground">{k}</dt>
          <dd className="font-medium tabular-nums">{v}</dd>
        </div>
      ))}
    </dl>
  );
}

export function AnswerMessage({ msg }: { msg: Message }) {
  const [active, setActive] = useState<number | null>(null);
  const [diagOpen, setDiagOpen] = useState(false);
  const citations = [...msg.citations].sort((a, b) => a.marker - b.marker);

  const onMarker = (n: number) => {
    setActive((a) => (a === n ? null : n));
    document.getElementById(`cit-${msg.id}-${n}`)?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  };

  return (
    <div className="space-y-3 rounded-xl border bg-card p-4">
      <div className="flex flex-wrap items-center gap-2">
        <AnswerModeBadge mode={msg.answer_mode} />
        {msg.strategy && <Badge variant="outline">{strategyName(msg.strategy)}</Badge>}
        <span className="ml-auto text-xs text-muted-foreground">{formatRelative(msg.created_at)}</span>
      </div>
      <AnswerText content={msg.content} markers={citations.map((c) => c.marker)} active={active} onMarker={onMarker} />

      {citations.length > 0 && (
        <div className="space-y-2">
          <p className="flex items-center gap-1.5 text-xs font-semibold tracking-wide text-muted-foreground uppercase">
            <FileText className="size-3" /> Evidence ({citations.length})
          </p>
          <ol className="grid gap-2 lg:grid-cols-2">
            {citations.map((c) => (
              <li
                key={c.id}
                id={`cit-${msg.id}-${c.marker}`}
                className={cn(
                  "cursor-pointer rounded-lg border p-3 text-xs transition-colors",
                  active === c.marker ? "border-primary bg-primary/5 ring-2 ring-primary/30" : "hover:bg-muted/50",
                )}
                onClick={() => setActive((a) => (a === c.marker ? null : c.marker))}
              >
                <div className="mb-1 flex flex-wrap items-center gap-1.5">
                  <span className="rounded-md bg-primary/10 px-1.5 font-semibold text-primary tabular-nums">[{c.marker}]</span>
                  <span className="line-clamp-1 font-medium">{c.document_title ?? "Untitled document"}</span>
                </div>
                <div className="mb-1.5 flex flex-wrap gap-1.5 text-muted-foreground">
                  {formatPages(c.page_start, c.page_end) && <span>{formatPages(c.page_start, c.page_end)}</span>}
                  {c.score !== null && <span>score {formatFloat(c.score)}</span>}
                  {c.cited_in_answer ? (
                    <Badge variant="secondary" className="h-4 bg-emerald-500/15 px-1 text-[10px] text-emerald-700 dark:text-emerald-300">
                      cited
                    </Badge>
                  ) : (
                    <Badge variant="outline" className="h-4 px-1 text-[10px]">
                      in context, not cited
                    </Badge>
                  )}
                </div>
                <p className={cn("leading-relaxed text-foreground/80", active !== c.marker && "line-clamp-4")}>{c.excerpt}</p>
              </li>
            ))}
          </ol>
        </div>
      )}

      <Collapsible open={diagOpen} onOpenChange={setDiagOpen}>
        <CollapsibleTrigger className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground hover:text-foreground">
          <Gauge className="size-3" /> Diagnostics · {msg.context_tokens ?? "—"}/{msg.token_budget ?? "—"} tokens · {formatMs(msg.latency_ms)}
          <ChevronDown className={cn("size-3 transition-transform", diagOpen && "rotate-180")} />
        </CollapsibleTrigger>
        <CollapsibleContent className="pt-3">
          <Diagnostics msg={msg} />
        </CollapsibleContent>
      </Collapsible>
    </div>
  );
}
