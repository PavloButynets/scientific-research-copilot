"use client";

import { BookOpen, Download, FileDown, FolderPlus, Loader2, Search, Trash2 } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { toast } from "sonner";
import { ConfirmDialog } from "@/components/shared/confirm-dialog";
import { Hint } from "@/components/shared/hint";
import { Pager } from "@/components/shared/pager";
import { SimpleSelect } from "@/components/shared/simple-select";
import { EmptyState, ErrorState, ListSkeleton } from "@/components/shared/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuLabel,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Input } from "@/components/ui/input";
import { useDebounced } from "@/hooks/use-debounced";
import { documentFileUrl, errorMessage } from "@/lib/api/client";
import {
  useAddToCollection,
  useCollections,
  useDeletePublication,
  useIngestPublication,
  usePublications,
  useRemoveFromCollection,
} from "@/lib/api/hooks";
import type { Collection, Publication } from "@/lib/api/types";
import { doiUrl, formatAuthors, formatNumber } from "@/lib/utils/format";

const PER_PAGE = 15;

function CollectionMenu({ pub, collections }: { pub: Publication; collections: Collection[] }) {
  const add = useAddToCollection();
  const remove = useRemoveFromCollection();
  const busy = add.isPending || remove.isPending;
  const toggle = (c: Collection, member: boolean) => {
    const vars = { collectionId: c.id, publicationId: pub.id };
    const opts = {
      onSuccess: () => toast.success(member ? `Removed from “${c.name}”` : `Added to “${c.name}”`),
      onError: (e: unknown) => toast.error("Collection update failed", { description: errorMessage(e) }),
    };
    if (member) remove.mutate(vars, opts);
    else add.mutate(vars, opts);
  };
  if (collections.length === 0)
    return (
      <Hint content="Create a collection first (Collections tab)">
        <Button size="sm" variant="outline" disabled>
          <FolderPlus /> Collections
        </Button>
      </Hint>
    );
  return (
    <DropdownMenu>
      <DropdownMenuTrigger render={<Button size="sm" variant="outline" disabled={busy} />}>
        {busy ? <Loader2 className="animate-spin" /> : <FolderPlus />} Collections
      </DropdownMenuTrigger>
      <DropdownMenuContent className="w-60">
        <DropdownMenuGroup>
          <DropdownMenuLabel>Member of</DropdownMenuLabel>
          {collections.map((c) => {
            const member = pub.collection_ids.includes(c.id);
            return (
              <DropdownMenuCheckboxItem key={c.id} checked={member} onCheckedChange={() => toggle(c, member)}>
                {c.name}
              </DropdownMenuCheckboxItem>
            );
          })}
        </DropdownMenuGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

function PublicationRow({ pub, collections }: { pub: Publication; collections: Collection[] }) {
  const ingest = useIngestPublication();
  const del = useDeletePublication();
  const [confirm, setConfirm] = useState(false);
  const names = collections.filter((c) => pub.collection_ids.includes(c.id));
  const hasPdf = pub.ready_document_count > 0;
  // An existing document takes precedence: an uploaded PDF has no open-access URL, but nothing is missing.
  const ingestHint =
    pub.document_count > 0
      ? "A document for this publication is already being processed (see Documents tab)"
      : !pub.open_access_pdf_url
        ? "No open-access PDF URL is known for this publication — upload a PDF in the Documents tab instead"
        : undefined;

  return (
    <Card size="sm">
      <CardContent className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
        <div className="min-w-0 space-y-1">
          <p className="leading-snug font-medium">{pub.title}</p>
          <p className="text-xs text-muted-foreground">
            {formatAuthors(pub.authors, 3)}
            {pub.publication_year ? ` · ${pub.publication_year}` : ""}
            {pub.venue ? ` · ${pub.venue}` : ""}
            {pub.citation_count !== null ? ` · ${formatNumber(pub.citation_count)} citations` : ""}
          </p>
          <div className="flex flex-wrap items-center gap-1 pt-1">
            <Badge variant="outline" className="font-normal">
              {pub.source}
            </Badge>
            {pub.doi && (
              <a href={doiUrl(pub.doi)} target="_blank" rel="noreferrer" className="text-xs text-primary hover:underline">
                DOI
              </a>
            )}
            {pub.ready_document_count > 0 ? (
              <Badge variant="secondary" className="bg-emerald-500/15 text-emerald-700 dark:text-emerald-300">
                PDF ready
              </Badge>
            ) : pub.document_count > 0 ? (
              <Badge variant="secondary">PDF processing / failed</Badge>
            ) : null}
            {names.map((c) => (
              <Badge key={c.id} variant="secondary" className="font-normal">
                {c.name}
              </Badge>
            ))}
          </div>
        </div>
        <div className="flex shrink-0 flex-wrap gap-2">
          <CollectionMenu pub={pub} collections={collections} />
          {pub.pdf_document_id && (
            <Button
              size="sm"
              variant="outline"
              nativeButton={false}
              render={<a href={documentFileUrl(pub.pdf_document_id)} download />}
            >
              <FileDown /> Download PDF
            </Button>
          )}
          {!hasPdf && (
            <Hint content={ingestHint}>
              <Button
                size="sm"
                variant="outline"
                disabled={!!ingestHint || ingest.isPending}
                onClick={() =>
                  ingest.mutate(pub.id, {
                    onSuccess: () => toast.success("PDF import started", { description: "Track progress in the Documents tab." }),
                    onError: (e) => toast.error("Import failed", { description: errorMessage(e) }),
                  })
                }
              >
                {ingest.isPending ? <Loader2 className="animate-spin" /> : <Download />} Import open-access PDF
              </Button>
            </Hint>
          )}
          <Button size="icon-sm" variant="ghost" aria-label="Delete publication" onClick={() => setConfirm(true)}>
            <Trash2 className="text-destructive" />
          </Button>
        </div>
      </CardContent>
      <ConfirmDialog
        open={confirm}
        onOpenChange={setConfirm}
        title="Delete publication?"
        description={`“${pub.title}” will be removed from your library and all collections.`}
        pending={del.isPending}
        onConfirm={() =>
          del.mutate(pub.id, {
            onSuccess: () => {
              setConfirm(false);
              toast.success("Publication deleted");
            },
            onError: (e) => toast.error("Delete failed", { description: errorMessage(e) }),
          })
        }
      />
    </Card>
  );
}

export function PublicationsTab() {
  const [q, setQ] = useState("");
  const [collectionId, setCollectionId] = useState("");
  const [page, setPage] = useState(1);
  const dq = useDebounced(q.trim());
  const collections = useCollections();
  const pubs = usePublications({ q: dq || undefined, collection_id: collectionId || undefined, page, per_page: PER_PAGE });
  const filtered = !!dq || !!collectionId;

  return (
    <div className="space-y-4">
      <div className="flex flex-col gap-2 sm:flex-row">
        <div className="relative flex-1">
          <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input
            value={q}
            onChange={(e) => {
              setQ(e.target.value);
              setPage(1);
            }}
            placeholder="Search saved publications…"
            className="pl-8"
            aria-label="Search saved publications"
          />
        </div>
        <SimpleSelect
          className="sm:w-60"
          aria-label="Filter by collection"
          value={collectionId}
          onChange={(v) => {
            setCollectionId(v === "__all" ? "" : v);
            setPage(1);
          }}
          placeholder="All collections"
          options={[{ value: "__all", label: "All collections" }, ...(collections.data ?? []).map((c) => ({ value: c.id, label: c.name }))]}
        />
      </div>
      {pubs.isError ? (
        <ErrorState error={pubs.error} onRetry={() => void pubs.refetch()} />
      ) : pubs.isPending ? (
        <ListSkeleton rows={4} />
      ) : pubs.data.items.length === 0 ? (
        filtered ? (
          <EmptyState icon={Search} title="No matching publications" description="Change the search text or collection filter." />
        ) : (
          <EmptyState
            icon={BookOpen}
            title="No saved publications"
            description="Search the literature and save papers to start building your library."
            action={
              <Button size="sm" nativeButton={false} render={<Link href="/discover" />}>
                Go to Discover
              </Button>
            }
          />
        )
      ) : (
        <div className="space-y-2">
          {pubs.data.total !== null && <p className="text-xs text-muted-foreground">{formatNumber(pubs.data.total)} publications</p>}
          {pubs.data.items.map((p) => (
            <PublicationRow key={p.id} pub={p} collections={collections.data ?? []} />
          ))}
          <Pager page={page} perPage={PER_PAGE} total={pubs.data.total} count={pubs.data.items.length} onPage={setPage} disabled={pubs.isFetching} />
        </div>
      )}
    </div>
  );
}
