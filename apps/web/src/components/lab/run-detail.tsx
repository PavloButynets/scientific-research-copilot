"use client";

import { AlertCircle, Ban } from "lucide-react";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { ErrorState, ListSkeleton } from "@/components/shared/states";
import { RunStatusBadge } from "@/components/shared/status-badges";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useRun } from "@/lib/api/hooks";
import type { RunSummary, Strategy } from "@/lib/api/types";
import { formatCompact, formatDate, formatFloat, humanize } from "@/lib/utils/format";
import { strategyColor } from "@/lib/utils/viz";
import { axisTick, gridStroke, tooltipItemStyle, tooltipLabelStyle, tooltipStyle } from "./chart-theme";

function parseSummary(raw: unknown): RunSummary | null {
  if (!raw || typeof raw !== "object") return null;
  const s = raw as Partial<RunSummary>;
  if (!Array.isArray(s.rows)) return null;
  return { rows: s.rows, unavailable_metrics: s.unavailable_metrics ?? {}, embedding_model: s.embedding_model };
}

function fmtMetric(n: number) {
  return Math.abs(n) >= 100 ? n.toFixed(0) : Math.abs(n) > 0 && Math.abs(n) < 0.01 ? n.toExponential(2) : formatFloat(n);
}

function MetricChart({ metric, summary, labels }: { metric: string; summary: RunSummary; labels: Record<string, string> }) {
  const budgets = Array.from(new Set(summary.rows.map((r) => r.budget))).sort((a, b) => a - b);
  const order = Object.keys(labels);
  const strategies = Array.from(new Set(summary.rows.map((r) => r.strategy))).sort((a, b) => (order.indexOf(a) + 1 || 99) - (order.indexOf(b) + 1 || 99));
  const data = budgets.map((b) => {
    const point: Record<string, number | null> = { budget: b };
    for (const s of strategies) {
      const row = summary.rows.find((r) => r.strategy === s && r.budget === b);
      point[s] = row?.metrics[metric]?.mean ?? null;
    }
    return point;
  });
  return (
    <Card size="sm">
      <CardHeader>
        <CardTitle>{humanize(metric)}</CardTitle>
        <CardDescription>Mean over queries vs token budget</CardDescription>
      </CardHeader>
      <CardContent>
        <div className="h-56">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
              <CartesianGrid stroke={gridStroke} strokeDasharray="3 3" vertical={false} />
              <XAxis dataKey="budget" tick={axisTick} tickLine={false} axisLine={false} />
              <YAxis tick={axisTick} tickLine={false} axisLine={false} width={48} tickFormatter={(v: number) => formatCompact(v)} />
              <Tooltip
                contentStyle={tooltipStyle}
                labelStyle={tooltipLabelStyle}
                itemStyle={tooltipItemStyle}
                labelFormatter={(l: unknown) => `Budget ${String(l)}`}
                formatter={(v: unknown, name: unknown) => [typeof v === "number" ? fmtMetric(v) : "—", labels[String(name)] ?? String(name)]}
              />
              <Legend formatter={(v: unknown) => <span className="text-xs text-foreground">{labels[String(v)] ?? String(v)}</span>} />
              {strategies.map((s) => (
                <Line key={s} type="monotone" dataKey={s} stroke={strategyColor(s)} strokeWidth={2} dot={{ r: 4 }} activeDot={{ r: 5 }} connectNulls={false} isAnimationActive={false} />
              ))}
            </LineChart>
          </ResponsiveContainer>
        </div>
      </CardContent>
    </Card>
  );
}

export function RunDetail({ runId, strategies }: { runId: string; strategies: Strategy[] }) {
  const q = useRun(runId);
  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} title="Could not load run" />;
  if (q.isPending) return <ListSkeleton rows={2} />;
  const run = q.data;
  const summary = parseSummary(run.summary);
  const labels = Object.fromEntries(strategies.map((s) => [s.name, s.label]));
  const metrics = summary ? Array.from(new Set(summary.rows.flatMap((r) => Object.keys(r.metrics)))).sort() : [];
  const unavailable = summary ? Object.entries(summary.unavailable_metrics) : [];

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <RunStatusBadge status={run.status} />
        <span className="text-muted-foreground">
          started {formatDate(run.started_at)}
          {run.finished_at && ` · finished ${formatDate(run.finished_at)}`}
          {` · ${run.results.length} result cells`}
          {summary?.embedding_model && ` · ${summary.embedding_model}`}
        </span>
      </div>
      {run.status === "failed" && (
        <Alert variant="destructive">
          <AlertCircle />
          <AlertTitle>Run failed</AlertTitle>
          <AlertDescription>{run.error_message ?? "No error message was recorded."}</AlertDescription>
        </Alert>
      )}
      {(run.status === "queued" || run.status === "running") && (
        <p className="text-sm text-muted-foreground">The run is {run.status}. This view refreshes automatically.</p>
      )}
      {summary && (
        <>
          {metrics.length > 0 ? (
            <div className="grid gap-4 md:grid-cols-2">
              {metrics.map((m) => (
                <MetricChart key={m} metric={m} summary={summary} labels={labels} />
              ))}
            </div>
          ) : (
            <p className="text-sm text-muted-foreground">No metric values were available for this run.</p>
          )}
          {unavailable.length > 0 && (
            <Card size="sm">
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  <Ban className="size-4" /> Unavailable metrics
                </CardTitle>
                <CardDescription>These metrics need ground truth or generated answers and were not estimated.</CardDescription>
              </CardHeader>
              <CardContent>
                <ul className="divide-y">
                  {unavailable.map(([name, reason]) => (
                    <li key={name} className="flex flex-col gap-0.5 py-2 sm:flex-row sm:items-baseline sm:gap-3">
                      <span className="w-48 shrink-0 text-sm font-medium">{humanize(name)}</span>
                      <span className="rounded bg-muted px-1.5 py-0.5 text-xs font-medium text-muted-foreground">Unavailable</span>
                      <span className="text-xs text-muted-foreground">{reason}</span>
                    </li>
                  ))}
                </ul>
              </CardContent>
            </Card>
          )}
          {summary.rows.length > 0 && metrics.length > 0 && (
            <div className="overflow-x-auto rounded-xl border">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Strategy</TableHead>
                    <TableHead className="text-right">Budget</TableHead>
                    <TableHead className="text-right">n</TableHead>
                    {metrics.map((m) => (
                      <TableHead key={m} className="text-right">
                        {humanize(m)}
                      </TableHead>
                    ))}
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {summary.rows.map((r) => (
                    <TableRow key={`${r.strategy}-${r.budget}`}>
                      <TableCell className="font-medium">{labels[r.strategy] ?? r.strategy}</TableCell>
                      <TableCell className="text-right tabular-nums">{r.budget}</TableCell>
                      <TableCell className="text-right tabular-nums">{r.n}</TableCell>
                      {metrics.map((m) => {
                        const agg = r.metrics[m];
                        return (
                          <TableCell key={m} className="text-right tabular-nums">
                            {agg ? (
                              <>
                                {fmtMetric(agg.mean)} <span className="text-[10px] text-muted-foreground">±{fmtMetric(agg.std)}</span>
                              </>
                            ) : (
                              <span className="text-xs text-muted-foreground">Unavailable</span>
                            )}
                          </TableCell>
                        );
                      })}
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          )}
        </>
      )}
    </div>
  );
}
