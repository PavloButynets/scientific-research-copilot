"use client";

import { ChevronLeft, ChevronRight, Search } from "lucide-react";
import { useState } from "react";
import { PageHeader } from "@/components/layout/page-header";
import { SimpleSelect } from "@/components/shared/simple-select";
import { EmptyState, ErrorState, ListSkeleton } from "@/components/shared/states";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { useCollections, usePublicationSearch, type SearchParams } from "@/lib/api/hooks";
import type { SearchResultItem } from "@/lib/api/types";
import { formatNumber } from "@/lib/utils/format";
import { DetailsDialog } from "./details-dialog";
import { ResultCard } from "./result-card";
import { SearchForm, type SearchFormValues } from "./search-form";

const PER_PAGE = 10;

function toParams(v: SearchFormValues, page: number): SearchParams {
  return {
    q: v.q,
    provider: v.provider,
    page,
    per_page: PER_PAGE,
    sort: v.sort,
    open_access: v.open_access || undefined,
    year_from: v.year_from ? Number(v.year_from) : undefined,
    year_to: v.year_to ? Number(v.year_to) : undefined,
  };
}

export function DiscoverView() {
  const [criteria, setCriteria] = useState<SearchFormValues | null>(null);
  const [page, setPage] = useState(1);
  const [collectionId, setCollectionId] = useState("");
  const [saved, setSaved] = useState<Record<string, string>>({});
  const [details, setDetails] = useState<SearchResultItem | null>(null);

  const params = criteria ? toParams(criteria, page) : null;
  const search = usePublicationSearch(params);
  const collections = useCollections();

  const onSaved = (externalId: string, id: string) => setSaved((s) => ({ ...s, [externalId]: id }));
  const savedIdOf = (item: SearchResultItem) => saved[item.external_id] ?? item.saved_id ?? null;

  const data = search.data;
  const total = data?.total ?? null;
  const hasNext = data ? (total !== null ? page * PER_PAGE < total : data.items.length === PER_PAGE) : false;
  const provider = criteria?.provider ?? "openalex";

  return (
    <>
      <PageHeader title="Discover" description="Search OpenAlex and Semantic Scholar, then save papers to your library." />
      <div className="space-y-4">
        <SearchForm
          isSearching={search.isFetching}
          onSearch={(v) => {
            setCriteria(v);
            setPage(1);
          }}
        />

        {criteria && (
          <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
            <p className="text-sm text-muted-foreground">
              {data ? (
                <>
                  {total !== null ? `${formatNumber(total)} results` : "Results"} for <span className="font-medium text-foreground">“{criteria.q}”</span>
                  {data.items.length > 0 && ` · page ${page}`}
                </>
              ) : (
                "Searching…"
              )}
            </p>
            <div className="flex items-center gap-2">
              <Label htmlFor="save-into" className="shrink-0 text-xs text-muted-foreground">
                Save into
              </Label>
              <SimpleSelect
                id="save-into"
                className="w-56"
                value={collectionId}
                onChange={(v) => setCollectionId(v === "__none" ? "" : v)}
                placeholder="No collection"
                disabled={collections.isPending || collections.isError}
                options={[
                  { value: "__none", label: "No collection" },
                  ...(collections.data ?? []).map((c) => ({ value: c.id, label: c.name })),
                ]}
              />
            </div>
          </div>
        )}

        {!criteria ? (
          <EmptyState
            icon={Search}
            title="Search scientific literature"
            description="Enter a topic, title or keywords. Results come live from the selected provider — nothing is cached or invented."
          />
        ) : search.isError ? (
          <ErrorState error={search.error} onRetry={() => void search.refetch()} title="Search failed" />
        ) : search.isPending ? (
          <ListSkeleton rows={4} />
        ) : data && data.items.length === 0 ? (
          <EmptyState icon={Search} title="No results" description="Try broader keywords, another provider, or remove filters." />
        ) : (
          data && (
            <div className={search.isPlaceholderData ? "space-y-3 opacity-60 transition-opacity" : "space-y-3"}>
              {data.items.map((item) => (
                <ResultCard
                  key={item.external_id}
                  item={item}
                  provider={provider}
                  savedId={savedIdOf(item)}
                  collectionId={collectionId}
                  onSaved={onSaved}
                  onDetails={() => setDetails(item)}
                />
              ))}
              <div className="flex items-center justify-between pt-2">
                <Button variant="outline" size="sm" disabled={page <= 1 || search.isFetching} onClick={() => setPage((p) => p - 1)}>
                  <ChevronLeft /> Previous
                </Button>
                <span className="text-sm text-muted-foreground">
                  Page {page}
                  {total !== null && ` of ${formatNumber(Math.max(1, Math.ceil(total / PER_PAGE)))}`}
                </span>
                <Button variant="outline" size="sm" disabled={!hasNext || search.isFetching} onClick={() => setPage((p) => p + 1)}>
                  Next <ChevronRight />
                </Button>
              </div>
            </div>
          )
        )}
      </div>
      <DetailsDialog
        target={details}
        provider={provider}
        savedId={details ? savedIdOf(details) : null}
        collectionId={collectionId}
        onSaved={onSaved}
        onClose={() => setDetails(null)}
      />
    </>
  );
}
