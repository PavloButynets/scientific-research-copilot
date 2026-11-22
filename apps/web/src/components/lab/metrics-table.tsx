import { ExperimentalBadge } from "@/components/shared/status-badges";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import type { OptimizeResponse, Strategy } from "@/lib/api/types";
import { formatFloat, formatMs, formatPercent } from "@/lib/utils/format";
import { isExperimental, strategyColor } from "@/lib/utils/viz";

export function MetricsTable({ results, strategies }: { results: OptimizeResponse[]; strategies: Strategy[] }) {
  const label = (n: string) => strategies.find((s) => s.name === n)?.label.replace(" (experimental)", "") ?? n;
  return (
    <div className="overflow-x-auto rounded-xl border">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Strategy</TableHead>
            <TableHead className="text-right">Tokens / budget</TableHead>
            <TableHead className="text-right">Utilization</TableHead>
            <TableHead className="text-right">Chunks</TableHead>
            <TableHead className="text-right">Docs</TableHead>
            <TableHead className="text-right">Redundancy</TableHead>
            <TableHead className="text-right">Coverage</TableHead>
            <TableHead className="text-right">Objective</TableHead>
            <TableHead className="text-right">Runtime</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {results.map((r) => (
            <TableRow key={r.strategy}>
              <TableCell>
                <span className="flex items-center gap-2 font-medium">
                  <span className="size-2.5 shrink-0 rounded-sm" style={{ background: strategyColor(r.strategy) }} />
                  {label(r.strategy)}
                  {isExperimental(r.strategy) && <ExperimentalBadge />}
                </span>
              </TableCell>
              <TableCell className="text-right tabular-nums">
                {r.metrics.context_tokens} / {r.metrics.budget}
              </TableCell>
              <TableCell className="text-right tabular-nums">{formatPercent(r.metrics.budget_utilization, 1)}</TableCell>
              <TableCell className="text-right tabular-nums">{r.metrics.chunk_count}</TableCell>
              <TableCell className="text-right tabular-nums">{r.metrics.document_count}</TableCell>
              <TableCell className="text-right tabular-nums">{formatFloat(r.metrics.redundancy)}</TableCell>
              <TableCell className="text-right tabular-nums">{formatFloat(r.metrics.coverage)}</TableCell>
              <TableCell className="text-right tabular-nums">{r.objective_value === null ? "n/a" : formatFloat(r.objective_value)}</TableCell>
              <TableCell className="text-right tabular-nums">{formatMs(r.runtime_ms)}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}
