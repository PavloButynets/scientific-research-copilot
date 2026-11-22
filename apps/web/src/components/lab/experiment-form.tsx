"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { Loader2, Plus } from "lucide-react";
import { Controller, useForm } from "react-hook-form";
import { toast } from "sonner";
import { z } from "zod";
import { Hint } from "@/components/shared/hint";
import { SimpleSelect } from "@/components/shared/simple-select";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { errorMessage } from "@/lib/api/client";
import { useCollections, useCreateExperiment } from "@/lib/api/hooks";
import type { Experiment, Strategy } from "@/lib/api/types";
import { StrategyPicker } from "./strategy-picker";

const lines = (s: string) => s.split("\n").map((l) => l.trim());

const schema = z
  .object({
    name: z.string().trim().min(1, "Name is required").max(200),
    description: z.string().trim(),
    collection_id: z.string(),
    strategies: z.array(z.string()).min(1, "Select at least one strategy"),
    budgets: z
      .string()
      .trim()
      .min(1, "Enter at least one budget")
      .refine((s) => s.split(",").every((b) => /^\d+$/.test(b.trim()) && +b.trim() >= 0 && +b.trim() <= 100_000), "Comma-separated integers, e.g. 500, 1000, 2000"),
    dataset: z
      .string()
      .refine((s) => lines(s).filter(Boolean).length >= 1, "Enter at least one query (one per line)")
      .refine((s) => lines(s).filter(Boolean).length <= 500, "At most 500 queries")
      .refine((s) => lines(s).filter(Boolean).every((q) => q.length >= 2 && q.length <= 2000), "Each query must be 2–2000 characters"),
    references: z.string(),
    generate_answers: z.boolean(),
  })
  .refine((v) => !v.references.trim() || lines(v.references).length <= lines(v.dataset).filter(Boolean).length, {
    path: ["references"],
    message: "More reference lines than queries",
  });
type Values = z.infer<typeof schema>;

export function ExperimentForm({
  strategies,
  llmConfigured,
  onCreated,
}: {
  strategies: Strategy[];
  llmConfigured: boolean;
  onCreated: (e: Experiment) => void;
}) {
  const collections = useCollections();
  const create = useCreateExperiment();
  const form = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: {
      name: "",
      description: "",
      collection_id: "",
      strategies: strategies.map((s) => s.name),
      budgets: "500, 1000, 2000, 4000",
      dataset: "",
      references: "",
      generate_answers: false,
    },
  });
  const { errors } = form.formState;

  const onSubmit = (v: Values) => {
    const queries = lines(v.dataset).filter(Boolean);
    const refs = v.references.trim() ? v.references.split("\n").map((l) => l.trim()) : [];
    create.mutate(
      {
        name: v.name,
        description: v.description || null,
        collection_id: v.collection_id || null,
        strategies: v.strategies,
        budgets: Array.from(new Set(v.budgets.split(",").map((b) => Number(b.trim())))).sort((a, b) => a - b),
        dataset: queries.map((query, i) => ({ query, reference_answer: refs[i] ? refs[i] : null })),
        generate_answers: llmConfigured && v.generate_answers,
        strategy_params: {},
        seed: 42,
      },
      {
        onSuccess: (e) => {
          toast.success("Experiment created", { description: e.name });
          form.reset();
          onCreated(e);
        },
        onError: (e) => toast.error("Could not create experiment", { description: errorMessage(e) }),
      },
    );
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle>New experiment</CardTitle>
        <CardDescription>Runs every query × strategy × budget cell over the chosen collection with default strategy parameters.</CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={form.handleSubmit(onSubmit)} className="space-y-4" noValidate>
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="ex-name">Name</Label>
              <Input id="ex-name" aria-invalid={!!errors.name} {...form.register("name")} />
              {errors.name && <p className="text-xs text-destructive">{errors.name.message}</p>}
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="ex-coll">Collection</Label>
              <Controller
                control={form.control}
                name="collection_id"
                render={({ field }) => (
                  <SimpleSelect
                    id="ex-coll"
                    value={field.value}
                    onChange={(v) => field.onChange(v === "__all" ? "" : v)}
                    placeholder="All documents"
                    options={[{ value: "__all", label: "All documents" }, ...(collections.data ?? []).map((c) => ({ value: c.id, label: `${c.name} (${c.ready_document_count} docs)` }))]}
                  />
                )}
              />
            </div>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="ex-desc">Description (optional)</Label>
            <Input id="ex-desc" {...form.register("description")} />
          </div>
          <div className="space-y-1.5">
            <Label>Strategies</Label>
            <Controller control={form.control} name="strategies" render={({ field }) => <StrategyPicker idPrefix="ex" columns={1} strategies={strategies} value={field.value} onChange={field.onChange} />} />
            {errors.strategies && <p className="text-xs text-destructive">{errors.strategies.message}</p>}
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="ex-budgets">Token budgets</Label>
            <Input id="ex-budgets" placeholder="500, 1000, 2000" aria-invalid={!!errors.budgets} {...form.register("budgets")} />
            {errors.budgets && <p className="text-xs text-destructive">{errors.budgets.message}</p>}
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="ex-dataset">Dataset — one query per line</Label>
            <Textarea id="ex-dataset" rows={5} className="font-mono text-xs" placeholder={"What datasets are used for evaluation?\nWhich baselines are compared?"} aria-invalid={!!errors.dataset} {...form.register("dataset")} />
            {errors.dataset && <p className="text-xs text-destructive">{errors.dataset.message}</p>}
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="ex-refs">Reference answers (optional)</Label>
            <Textarea id="ex-refs" rows={3} className="font-mono text-xs" placeholder="Line N is the reference answer for query N; leave a line blank to skip." aria-invalid={!!errors.references} {...form.register("references")} />
            <p className="text-[11px] text-muted-foreground">Not required. Without references (or generated answers), answer-quality metrics are reported as unavailable.</p>
            {errors.references && <p className="text-xs text-destructive">{errors.references.message}</p>}
          </div>
          <Controller
            control={form.control}
            name="generate_answers"
            render={({ field }) => (
              <Hint content={llmConfigured ? undefined : "No LLM provider configured — answers cannot be generated"}>
                <Label className="flex items-center gap-2 text-sm">
                  <Switch checked={llmConfigured && field.value} onCheckedChange={field.onChange} disabled={!llmConfigured} />
                  Generate answers with the LLM
                </Label>
              </Hint>
            )}
          />
          <Button type="submit" disabled={create.isPending} className="w-full">
            {create.isPending ? <Loader2 className="animate-spin" /> : <Plus />} Create experiment
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}
