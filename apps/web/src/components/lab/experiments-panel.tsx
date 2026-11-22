"use client";

import { FlaskConical, Loader2, Play, Trash2 } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { ConfirmDialog } from "@/components/shared/confirm-dialog";
import { EmptyState, ErrorState, ListSkeleton } from "@/components/shared/states";
import { RunStatusBadge } from "@/components/shared/status-badges";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { errorMessage } from "@/lib/api/client";
import { isRunActive, useDeleteExperiment, useExperimentRuns, useExperiments, useStartRun, useStrategies, useSystemInfo } from "@/lib/api/hooks";
import type { Experiment, Strategy } from "@/lib/api/types";
import { formatDate, formatRelative } from "@/lib/utils/format";
import { cn } from "@/lib/utils";
import { ExperimentForm } from "./experiment-form";
import { RunDetail } from "./run-detail";

function ExperimentDetail({ exp, strategies }: { exp: Experiment; strategies: Strategy[] }) {
  const runs = useExperimentRuns(exp.id);
  const start = useStartRun();
  const [picked, setPicked] = useState<string | null>(null);
  const runId = picked && runs.data?.some((r) => r.id === picked) ? picked : (runs.data?.[0]?.id ?? null);
  const active = runs.data?.some((r) => isRunActive(r.status)) ?? false;
  const label = (n: string) => strategies.find((s) => s.name === n)?.label ?? n;

  return (
    <Card>
      <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div className="space-y-1">
          <CardTitle>{exp.name}</CardTitle>
          <CardDescription>{exp.description || "No description"}</CardDescription>
          <div className="flex flex-wrap gap-1 pt-1">
            {exp.strategies.map((s) => (
              <Badge key={s} variant="secondary">
                {label(s)}
              </Badge>
            ))}
            <Badge variant="outline">budgets {exp.budgets.join(", ")}</Badge>
            <Badge variant="outline">{exp.dataset.length} queries</Badge>
            {exp.generate_answers && <Badge variant="outline">generates answers</Badge>}
          </div>
        </div>
        <Button
          disabled={start.isPending || active}
          onClick={() =>
            start.mutate(exp.id, {
              onSuccess: (r) => {
                setPicked(r.id);
                toast.success("Run started");
              },
              onError: (e) => toast.error("Could not start run", { description: errorMessage(e) }),
            })
          }
        >
          {start.isPending || active ? <Loader2 className="animate-spin" /> : <Play />} {active ? "Run in progress" : "Start run"}
        </Button>
      </CardHeader>
      <CardContent className="space-y-4">
        {runs.isError ? (
          <ErrorState error={runs.error} onRetry={() => void runs.refetch()} />
        ) : runs.isPending ? (
          <Skeleton className="h-10" />
        ) : runs.data.length === 0 ? (
          <EmptyState icon={Play} title="No runs yet" description="Start a run to evaluate every strategy and budget on this dataset." />
        ) : (
          <>
            <div className="flex flex-wrap gap-2">
              {runs.data.map((r) => (
                <button
                  key={r.id}
                  type="button"
                  onClick={() => setPicked(r.id)}
                  className={cn("flex items-center gap-2 rounded-lg border px-2.5 py-1.5 text-xs transition-colors", r.id === runId ? "border-primary bg-primary/5" : "hover:bg-muted")}
                >
                  <RunStatusBadge status={r.status} />
                  {formatDate(r.created_at)}
                </button>
              ))}
            </div>
            {runId && <RunDetail key={runId} runId={runId} strategies={strategies} />}
          </>
        )}
      </CardContent>
    </Card>
  );
}

export function ExperimentsPanel() {
  const strategies = useStrategies();
  const info = useSystemInfo();
  const experiments = useExperiments();
  const del = useDeleteExperiment();
  const [selected, setSelected] = useState<string | null>(null);
  const [deleting, setDeleting] = useState<Experiment | null>(null);

  if (strategies.isError) return <ErrorState error={strategies.error} onRetry={() => void strategies.refetch()} />;
  if (strategies.isPending) return <ListSkeleton rows={3} />;

  const list = experiments.data ?? [];
  const current = list.find((e) => e.id === selected) ?? list[0] ?? null;

  return (
    <div className="grid gap-6 xl:grid-cols-[24rem_1fr]">
      <div className="space-y-6">
        <ExperimentForm strategies={strategies.data} llmConfigured={info.data?.llm_configured ?? false} onCreated={(e) => setSelected(e.id)} />
        <Card>
          <CardHeader>
            <CardTitle>Experiments</CardTitle>
          </CardHeader>
          <CardContent>
            {experiments.isError ? (
              <ErrorState error={experiments.error} onRetry={() => void experiments.refetch()} />
            ) : experiments.isPending ? (
              <ListSkeleton rows={2} />
            ) : list.length === 0 ? (
              <p className="py-4 text-center text-xs text-muted-foreground">No experiments yet.</p>
            ) : (
              <ul className="space-y-1">
                {list.map((e) => (
                  <li key={e.id} className="group relative">
                    <button
                      type="button"
                      onClick={() => setSelected(e.id)}
                      className={cn("w-full rounded-lg px-3 py-2 pr-9 text-left transition-colors", current?.id === e.id ? "bg-primary/10" : "hover:bg-muted")}
                    >
                      <p className="line-clamp-1 text-sm font-medium">{e.name}</p>
                      <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
                        {e.run_count} runs · {formatRelative(e.created_at)}
                        {e.last_run_status && <RunStatusBadge status={e.last_run_status} />}
                      </p>
                    </button>
                    <Button
                      size="icon-xs"
                      variant="ghost"
                      aria-label="Delete experiment"
                      className="absolute top-2 right-2 opacity-0 group-hover:opacity-100 focus-visible:opacity-100"
                      onClick={() => setDeleting(e)}
                    >
                      <Trash2 className="text-destructive" />
                    </Button>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
      </div>
      <div className="min-w-0">
        {current ? (
          <ExperimentDetail key={current.id} exp={current} strategies={strategies.data} />
        ) : (
          <EmptyState icon={FlaskConical} title="No experiment selected" description="Create an experiment to benchmark strategies across budgets on a query set." />
        )}
      </div>
      <ConfirmDialog
        open={!!deleting}
        onOpenChange={(o) => !o && setDeleting(null)}
        title="Delete experiment?"
        description={`“${deleting?.name ?? ""}” and all its runs will be deleted.`}
        pending={del.isPending}
        onConfirm={() =>
          deleting &&
          del.mutate(deleting.id, {
            onSuccess: () => {
              setDeleting(null);
              toast.success("Experiment deleted");
            },
            onError: (e) => toast.error("Delete failed", { description: errorMessage(e) }),
          })
        }
      />
    </div>
  );
}
