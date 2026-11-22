"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { Loader2, SendHorizonal } from "lucide-react";
import { Controller, useForm } from "react-hook-form";
import { z } from "zod";
import { Hint } from "@/components/shared/hint";
import { SimpleSelect } from "@/components/shared/simple-select";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Slider } from "@/components/ui/slider";
import { Textarea } from "@/components/ui/textarea";
import type { Strategy } from "@/lib/api/types";

const schema = z.object({
  question: z.string().trim().min(2, "Ask a question (at least 2 characters)").max(4000),
  strategy: z.string().min(1, "Choose a strategy"),
  budget: z.number().int().min(100).max(50_000),
  mode: z.enum(["auto", "generate", "extractive"]),
});
export type AskValues = z.infer<typeof schema>;

export function AskComposer({
  strategies,
  defaultStrategy,
  defaultBudget,
  llmConfigured,
  pending,
  disabledReason,
  onAsk,
}: {
  strategies: Strategy[];
  defaultStrategy: string;
  defaultBudget: number;
  llmConfigured: boolean;
  pending: boolean;
  disabledReason?: string;
  onAsk: (v: AskValues, reset: () => void) => void;
}) {
  const form = useForm<AskValues>({
    resolver: zodResolver(schema),
    defaultValues: { question: "", strategy: defaultStrategy, budget: defaultBudget, mode: "auto" },
  });
  const { errors } = form.formState;
  const submit = form.handleSubmit((v) => onAsk(v, () => form.resetField("question")));

  return (
    <form onSubmit={submit} className="space-y-3 rounded-xl border bg-card p-3 shadow-sm" noValidate>
      <Textarea
        rows={3}
        placeholder="Ask a question about the papers in this scope… (Ctrl/⌘+Enter to send)"
        className="resize-none border-0 bg-transparent shadow-none focus-visible:ring-0 dark:bg-transparent"
        aria-label="Question"
        aria-invalid={!!errors.question}
        onKeyDown={(e) => {
          if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) {
            e.preventDefault();
            void submit();
          }
        }}
        {...form.register("question")}
      />
      {errors.question && <p className="px-3 text-xs text-destructive">{errors.question.message}</p>}
      <div className="grid gap-3 border-t pt-3 sm:grid-cols-[1fr_1fr_1.4fr_auto] sm:items-end">
        <div className="space-y-1">
          <Label htmlFor="ask-strategy" className="text-xs">
            Strategy
          </Label>
          <Controller
            control={form.control}
            name="strategy"
            render={({ field }) => (
              <SimpleSelect id="ask-strategy" value={field.value} onChange={field.onChange} options={strategies.map((s) => ({ value: s.name, label: s.label }))} />
            )}
          />
        </div>
        <div className="space-y-1">
          <Label htmlFor="ask-mode" className="text-xs">
            Answer mode
          </Label>
          <Controller
            control={form.control}
            name="mode"
            render={({ field }) => (
              <Hint content={llmConfigured ? undefined : "No LLM configured — “Generate” is unavailable; Auto falls back to extractive."}>
                <SimpleSelect
                  id="ask-mode"
                  value={field.value}
                  onChange={field.onChange}
                  options={[
                    { value: "auto", label: llmConfigured ? "Auto" : "Auto (extractive)" },
                    { value: "generate", label: llmConfigured ? "Generate (LLM)" : "Generate — needs LLM", disabled: !llmConfigured },
                    { value: "extractive", label: "Extractive only" },
                  ]}
                />
              </Hint>
            )}
          />
        </div>
        <Controller
          control={form.control}
          name="budget"
          render={({ field }) => (
            <div className="space-y-2">
              <div className="flex justify-between text-xs">
                <Label>Token budget</Label>
                <span className="font-medium tabular-nums">{field.value}</span>
              </div>
              <Slider min={200} max={8000} step={100} value={[field.value]} onValueChange={(v) => field.onChange(Array.isArray(v) ? v[0] : v)} aria-label="Token budget" />
            </div>
          )}
        />
        <Hint content={disabledReason}>
          <Button type="submit" disabled={pending || !!disabledReason} className="w-full sm:w-auto">
            {pending ? <Loader2 className="animate-spin" /> : <SendHorizonal />} Ask
          </Button>
        </Hint>
      </div>
    </form>
  );
}
