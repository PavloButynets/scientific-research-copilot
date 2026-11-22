"use client";

import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import type { OptimizeResponse, Strategy } from "@/lib/api/types";
import { formatFloat, formatPercent } from "@/lib/utils/format";
import { strategyColor } from "@/lib/utils/viz";
import { axisTick, gridStroke, tooltipItemStyle, tooltipLabelStyle, tooltipStyle } from "./chart-theme";

type MetricKey = "context_tokens" | "budget_utilization" | "redundancy" | "coverage" | "chunk_count";

const METRICS: { key: MetricKey; title: string; hint: string; fmt: (n: number) => string }[] = [
  { key: "context_tokens", title: "Context tokens", hint: "Tokens of selected context", fmt: (n) => String(Math.round(n)) },
  { key: "budget_utilization", title: "Budget utilization", hint: "Share of the token budget used", fmt: (n) => formatPercent(n, 1) },
  { key: "redundancy", title: "Redundancy", hint: "Mean pairwise similarity — lower is better", fmt: (n) => formatFloat(n) },
  { key: "coverage", title: "Coverage", hint: "Relevance-weighted pool coverage — higher is better", fmt: (n) => formatFloat(n) },
  { key: "chunk_count", title: "Chunks selected", hint: "Number of chunks in context", fmt: (n) => String(n) },
];

export function CompareCharts({ results, strategies }: { results: OptimizeResponse[]; strategies: Strategy[] }) {
  const label = (name: string) => strategies.find((s) => s.name === name)?.label.replace(" (experimental)", "*") ?? name;
  return (
    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
      {METRICS.map((m) => {
        const data = results.map((r) => ({ strategy: r.strategy, name: label(r.strategy), value: r.metrics[m.key] }));
        return (
          <Card key={m.key} size="sm">
            <CardHeader>
              <CardTitle>{m.title}</CardTitle>
              <CardDescription>{m.hint}</CardDescription>
            </CardHeader>
            <CardContent>
              <div className="h-48">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={data} margin={{ top: 8, right: 4, bottom: 0, left: 0 }} barCategoryGap="25%">
                    <CartesianGrid vertical={false} stroke={gridStroke} strokeDasharray="3 3" />
                    <XAxis dataKey="name" tick={axisTick} tickLine={false} axisLine={false} interval={0} />
                    <YAxis tick={axisTick} tickLine={false} axisLine={false} tickFormatter={(v: number) => m.fmt(v)} width={52} />
                    <Tooltip
                      cursor={{ fill: "var(--muted)", opacity: 0.5 }}
                      contentStyle={tooltipStyle}
                      labelStyle={tooltipLabelStyle}
                      itemStyle={tooltipItemStyle}
                      formatter={(v: unknown) => [typeof v === "number" ? m.fmt(v) : String(v), m.title]}
                    />
                    <Bar dataKey="value" radius={[4, 4, 0, 0]} maxBarSize={48}>
                      {data.map((d) => (
                        <Cell key={d.strategy} fill={strategyColor(d.strategy)} />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </CardContent>
          </Card>
        );
      })}
    </div>
  );
}
