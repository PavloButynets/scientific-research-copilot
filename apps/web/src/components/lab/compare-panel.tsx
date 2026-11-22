"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { BarChart3, FlaskConical, Loader2, RotateCcw, SlidersHorizontal } from "lucide-react";
import { useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { z } from "zod";
import { SimpleSelect } from "@/components/shared/simple-select";
import { EmptyState, ErrorState } from "@/components/shared/states";
import { ExperimentalBadge } from "@/components/shared/status-badges";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Slider } from "@/components/ui/slider";
import { Textarea } from "@/components/ui/textarea";
import { useCollections, useCompare, useStrategies, useSystemInfo } from "@/lib/api/hooks";
import type { Strategy } from "@/lib/api/types";
import { isExperimental, strategyColor } from "@/lib/utils/viz";
import { CompareCharts } from "./compare-charts";
import { ContextInspector } from "./context-inspector";
import { MetricsTable } from "./metrics-table";
import { ParamControls, defaultParams, type ParamValue, type ParamValues } from "./param-controls";
import { StrategyPicker } from "./strategy-picker";

const schema = z.object({
  query: z.string().trim().min(2, "Enter a query (at least 2 characters)").max(2000),
  collection_id: z.string(),
  budget: z.number().int().min(0).max(100_000),
  candidates: z.number().int().min(1).max(200),
  strategies: z.array(z.string()).min(1, "Select at least one strategy"),
});
type Values = z.infer<typeof schema>;

function CompareForm({ strategies, defaultBudget }: { strategies: Strategy[]; defaultBudget: number }) {
  const collections = useCollections();
  const compare = useCompare();
  const [overrides, setOverrides] = useState<Record<string, ParamValues>>({});
  const form = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { query: "", collection_id: "", budget: defaultBudget, candidates: 40, strategies: strategies.map((s) => s.name) },
  });
  const { errors } = form.formState;
  // eslint-disable-next-line react-hooks/incompatible-library -- RHF watch() is intentionally used for live param panels
  const selected = form.watch("strategies");
  const collectionId = form.watch("collection_id");

  const paramsFor = (s: Strategy): ParamValues => ({ ...defaultParams(s.params), ...overrides[s.name] });
  const setParam = (strategy: string, name: string, value: ParamValue) =>
    setOverrides((o) => ({ ...o, [strategy]: { ...o[strategy], [name]: value } }));

  const onSubmit = (v: Values) => {
    const params: Record<string, ParamValues> = {};
    for (const s of strategies) if (v.strategies.includes(s.name)) params[s.name] = paramsFor(s);
    compare.mutate({
      query: v.query,
      collection_id: v.collection_id || null,
      budget: v.budget,
      candidates: v.candidates,
      strategies: v.strategies,
      params,
    });
  };

  const selectedCollection = collections.data?.find((c) => c.id === collectionId);
  const results = compare.data?.results ?? [];

  return (
    <div className="space-y-6">
      <form onSubmit={form.handleSubmit(onSubmit)} className="grid gap-4 xl:grid-cols-[1fr_1.1fr]" noValidate>
        <Card>
          <CardHeader>
            <CardTitle>Query & budget</CardTitle>
            <CardDescription>Retrieval runs once; each strategy then selects context from the same candidate pool.</CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="space-y-1.5">
              <Label htmlFor="cmp-query">Query</Label>
              <Textarea id="cmp-query" rows={3} placeholder="e.g. What evaluation metrics are used for retrieval-augmented generation?" aria-invalid={!!errors.query} {...form.register("query")} />
              {errors.query && <p className="text-xs text-destructive">{errors.query.message}</p>}
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="cmp-coll">Scope</Label>
              <Controller
                control={form.control}
                name="collection_id"
                render={({ field }) => (
                  <SimpleSelect
                    id="cmp-coll"
                    value={field.value}
                    onChange={(v) => field.onChange(v === "__all" ? "" : v)}
                    placeholder="All documents"
                    options={[{ value: "__all", label: "All documents" }, ...(collections.data ?? []).map((c) => ({ value: c.id, label: `${c.name} (${c.ready_document_count} docs)` }))]}
                  />
                )}
              />
              {selectedCollection && selectedCollection.ready_document_count === 0 && (
                <p className="text-xs text-destructive">This collection has no processed documents — the comparison will return no candidates.</p>
              )}
            </div>
            <Controller
              control={form.control}
              name="budget"
              render={({ field }) => (
                <div className="space-y-2">
                  <div className="flex justify-between text-sm">
                    <Label>Token budget</Label>
                    <span className="font-mono tabular-nums">{field.value}</span>
                  </div>
                  <Slider min={100} max={8000} step={50} value={[field.value]} onValueChange={(v) => field.onChange(Array.isArray(v) ? v[0] : v)} aria-label="Token budget" />
                </div>
              )}
            />
            <Controller
              control={form.control}
              name="candidates"
              render={({ field }) => (
                <div className="space-y-2">
                  <div className="flex justify-between text-sm">
                    <Label>Candidate pool size</Label>
                    <span className="font-mono tabular-nums">{field.value}</span>
                  </div>
                  <Slider min={5} max={200} step={5} value={[field.value]} onValueChange={(v) => field.onChange(Array.isArray(v) ? v[0] : v)} aria-label="Candidate pool size" />
                </div>
              )}
            />
          </CardContent>
        </Card>
        <Card>
          <CardHeader className="flex flex-row items-start justify-between gap-2">
            <div className="space-y-1">
              <CardTitle className="flex items-center gap-2">
                <SlidersHorizontal className="size-4" /> Strategies & parameters
              </CardTitle>
              <CardDescription>Controls are generated from each strategy’s parameter specs.</CardDescription>
            </div>
            <Button type="button" variant="ghost" size="sm" onClick={() => setOverrides({})} disabled={Object.keys(overrides).length === 0}>
              <RotateCcw /> Defaults
            </Button>
          </CardHeader>
          <CardContent className="space-y-4">
            <Controller
              control={form.control}
              name="strategies"
              render={({ field }) => <StrategyPicker idPrefix="cmp" strategies={strategies} value={field.value} onChange={field.onChange} />}
            />
            {errors.strategies && <p className="text-xs text-destructive">{errors.strategies.message}</p>}
            <div className="space-y-3">
              {strategies
                .filter((s) => selected.includes(s.name))
                .map((s) => (
                  <div key={s.name} className="rounded-lg border p-3">
                    <p className="mb-2 flex items-center gap-1.5 text-xs font-semibold">
                      <span className="size-2 rounded-sm" style={{ background: strategyColor(s.name) }} />
                      {s.label.replace(" (experimental)", "")}
                      {isExperimental(s.name) && <ExperimentalBadge className="h-4 px-1 text-[10px]" />}
                    </p>
                    <ParamControls idPrefix={`cmp-${s.name}`} specs={s.params} values={paramsFor(s)} onChange={(n, v) => setParam(s.name, n, v)} />
                  </div>
                ))}
            </div>
            <Button type="submit" className="w-full" disabled={compare.isPending}>
              {compare.isPending ? <Loader2 className="animate-spin" /> : <BarChart3 />} Compare strategies
            </Button>
          </CardContent>
        </Card>
      </form>

      {compare.isError ? (
        <ErrorState error={compare.error} onRetry={() => void form.handleSubmit(onSubmit)()} title="Comparison failed" />
      ) : compare.isPending ? (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {Array.from({ length: 3 }, (_, i) => (
            <Skeleton key={i} className="h-64 rounded-xl" />
          ))}
        </div>
      ) : !compare.data ? (
        <EmptyState icon={FlaskConical} title="No comparison yet" description="Enter a query and run the comparison to see metrics, charts and the selected context for each strategy." />
      ) : compare.data.candidate_count === 0 ? (
        <EmptyState
          icon={FlaskConical}
          title="No candidates retrieved"
          description="No processed chunks matched this scope. Ingest PDFs (Library → Documents) or widen the scope."
        />
      ) : (
        <div className="space-y-6">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <h2 className="text-lg font-semibold">Results</h2>
            <p className="text-xs text-muted-foreground">
              {compare.data.candidate_count} candidates for “{compare.data.query}”
            </p>
          </div>
          <CompareCharts results={results} strategies={strategies} />
          <MetricsTable results={results} strategies={strategies} />
          <Card>
            <CardHeader>
              <CardTitle>Selected context inspector</CardTitle>
              <CardDescription>Chunks in selection order with their marginal utility and per-component breakdown.</CardDescription>
            </CardHeader>
            <CardContent>
              <ContextInspector results={results} strategies={strategies} />
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  );
}

export function ComparePanel() {
  const strategies = useStrategies();
  const info = useSystemInfo();
  if (strategies.isError) return <ErrorState error={strategies.error} onRetry={() => void strategies.refetch()} title="Could not load strategies" />;
  if (strategies.isPending || info.isPending)
    return (
      <div className="grid gap-4 xl:grid-cols-2">
        <Skeleton className="h-96 rounded-xl" />
        <Skeleton className="h-96 rounded-xl" />
      </div>
    );
  return <CompareForm strategies={strategies.data} defaultBudget={info.data?.default_budget ?? 2000} />;
}
