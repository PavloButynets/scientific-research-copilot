"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { Loader2, Search } from "lucide-react";
import { Controller, useForm } from "react-hook-form";
import { z } from "zod";
import { SimpleSelect } from "@/components/shared/simple-select";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";

const year = z
  .string()
  .trim()
  .refine((v) => v === "" || (/^\d{4}$/.test(v) && +v >= 1500 && +v <= 2100), "Year between 1500 and 2100");

export const searchSchema = z
  .object({
    q: z.string().trim().min(2, "Enter at least 2 characters").max(500),
    provider: z.enum(["openalex", "semantic_scholar"]),
    year_from: year,
    year_to: year,
    open_access: z.boolean(),
    sort: z.enum(["relevance", "cited_by_count", "publication_year"]),
  })
  .refine((v) => !v.year_from || !v.year_to || +v.year_from <= +v.year_to, {
    message: "'From' must not be after 'To'",
    path: ["year_to"],
  });

export type SearchFormValues = z.infer<typeof searchSchema>;

export const defaultSearch: SearchFormValues = {
  q: "",
  provider: "openalex",
  year_from: "",
  year_to: "",
  open_access: false,
  sort: "relevance",
};

const PROVIDERS = [
  { value: "openalex", label: "OpenAlex" },
  { value: "semantic_scholar", label: "Semantic Scholar" },
];
const SORTS = [
  { value: "relevance", label: "Relevance" },
  { value: "cited_by_count", label: "Most cited" },
  { value: "publication_year", label: "Newest" },
];

export function SearchForm({
  onSearch,
  isSearching,
}: {
  onSearch: (v: SearchFormValues) => void;
  isSearching: boolean;
}) {
  const form = useForm<SearchFormValues>({ resolver: zodResolver(searchSchema), defaultValues: defaultSearch });
  const { errors } = form.formState;

  return (
    <form onSubmit={form.handleSubmit(onSearch)} className="space-y-4 rounded-xl border bg-card p-4" noValidate>
      <div className="flex flex-col gap-2 sm:flex-row">
        <div className="flex-1 space-y-1">
          <Label htmlFor="q" className="sr-only">
            Query
          </Label>
          <div className="relative">
            <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
            <Input
              id="q"
              placeholder="Title, keywords or research topic — e.g. retrieval-augmented generation"
              className="h-9 pl-8"
              aria-invalid={!!errors.q}
              {...form.register("q")}
            />
          </div>
          {errors.q && <p className="text-xs text-destructive">{errors.q.message}</p>}
        </div>
        <Button type="submit" size="lg" disabled={isSearching} className="sm:w-32">
          {isSearching ? <Loader2 className="animate-spin" /> : <Search />} Search
        </Button>
      </div>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
        <div className="space-y-1">
          <Label htmlFor="provider" className="text-xs">
            Provider
          </Label>
          <Controller
            control={form.control}
            name="provider"
            render={({ field }) => (
              <SimpleSelect id="provider" value={field.value} onChange={field.onChange} options={PROVIDERS} />
            )}
          />
        </div>
        <div className="space-y-1">
          <Label htmlFor="sort" className="text-xs">
            Sort
          </Label>
          <Controller
            control={form.control}
            name="sort"
            render={({ field }) => <SimpleSelect id="sort" value={field.value} onChange={field.onChange} options={SORTS} />}
          />
        </div>
        <div className="space-y-1">
          <Label htmlFor="year_from" className="text-xs">
            Year from
          </Label>
          <Input id="year_from" inputMode="numeric" placeholder="e.g. 2018" aria-invalid={!!errors.year_from} {...form.register("year_from")} />
          {errors.year_from && <p className="text-xs text-destructive">{errors.year_from.message}</p>}
        </div>
        <div className="space-y-1">
          <Label htmlFor="year_to" className="text-xs">
            Year to
          </Label>
          <Input id="year_to" inputMode="numeric" placeholder="e.g. 2025" aria-invalid={!!errors.year_to} {...form.register("year_to")} />
          {errors.year_to && <p className="text-xs text-destructive">{errors.year_to.message}</p>}
        </div>
        <div className="col-span-2 flex items-end md:col-span-1">
          <Controller
            control={form.control}
            name="open_access"
            render={({ field }) => (
              <Label className="flex h-8 cursor-pointer items-center gap-2 text-sm">
                <Switch checked={field.value} onCheckedChange={field.onChange} />
                Open access only
              </Label>
            )}
          />
        </div>
      </div>
    </form>
  );
}
