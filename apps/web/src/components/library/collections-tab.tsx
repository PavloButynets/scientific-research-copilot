"use client";

import { FolderOpen, Pencil, Plus, Trash2, X } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { ConfirmDialog } from "@/components/shared/confirm-dialog";
import { EmptyState, ErrorState, ListSkeleton } from "@/components/shared/states";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { errorMessage } from "@/lib/api/client";
import { useCollection, useCollections, useDeleteCollection, useRemoveFromCollection } from "@/lib/api/hooks";
import type { Collection } from "@/lib/api/types";
import { formatAuthors, formatRelative } from "@/lib/utils/format";
import { CollectionFormDialog } from "./collection-form-dialog";

function CollectionDetailSheet({ id, onClose }: { id: string | null; onClose: () => void }) {
  const q = useCollection(id);
  const remove = useRemoveFromCollection();
  return (
    <Sheet open={!!id} onOpenChange={(o) => !o && onClose()}>
      <SheetContent className="w-full overflow-y-auto sm:max-w-xl">
        <SheetHeader>
          <SheetTitle>{q.data?.name ?? "Collection"}</SheetTitle>
          <SheetDescription>{q.data?.description || "No description"}</SheetDescription>
        </SheetHeader>
        <div className="space-y-3 px-4 pb-6">
          {q.isError ? (
            <ErrorState error={q.error} onRetry={() => void q.refetch()} />
          ) : q.isPending ? (
            <div className="space-y-2">
              <Skeleton className="h-14" />
              <Skeleton className="h-14" />
            </div>
          ) : (
            <>
              <div className="flex gap-2">
                <Badge variant="secondary">{q.data.publication_count} publications</Badge>
                <Badge variant="outline">{q.data.ready_document_count} ready documents</Badge>
              </div>
              {q.data.publications.length === 0 ? (
                <EmptyState
                  icon={FolderOpen}
                  title="No publications in this collection"
                  description="Add publications from the Publications tab or save them from Discover."
                />
              ) : (
                <ul className="divide-y rounded-lg border">
                  {q.data.publications.map((p) => (
                    <li key={p.id} className="flex items-start justify-between gap-2 p-3">
                      <div className="min-w-0">
                        <p className="text-sm leading-snug font-medium">{p.title}</p>
                        <p className="text-xs text-muted-foreground">
                          {formatAuthors(p.authors, 2)}
                          {p.publication_year ? ` · ${p.publication_year}` : ""}
                          {p.ready_document_count > 0 ? " · PDF ready" : " · no processed PDF"}
                        </p>
                      </div>
                      <Button
                        size="icon-xs"
                        variant="ghost"
                        aria-label="Remove from collection"
                        disabled={remove.isPending}
                        onClick={() =>
                          remove.mutate(
                            { collectionId: q.data.id, publicationId: p.id },
                            { onError: (e) => toast.error("Remove failed", { description: errorMessage(e) }) },
                          )
                        }
                      >
                        <X />
                      </Button>
                    </li>
                  ))}
                </ul>
              )}
            </>
          )}
        </div>
      </SheetContent>
    </Sheet>
  );
}

export function CollectionsTab() {
  const { data, isPending, isError, error, refetch } = useCollections();
  const del = useDeleteCollection();
  const [formOpen, setFormOpen] = useState(false);
  const [editing, setEditing] = useState<Collection | null>(null);
  const [deleting, setDeleting] = useState<Collection | null>(null);
  const [detail, setDetail] = useState<string | null>(null);

  const openCreate = () => {
    setEditing(null);
    setFormOpen(true);
  };

  return (
    <div className="space-y-4">
      <div className="flex justify-end">
        <Button onClick={openCreate}>
          <Plus /> New collection
        </Button>
      </div>
      {isError ? (
        <ErrorState error={error} onRetry={() => void refetch()} />
      ) : isPending ? (
        <ListSkeleton rows={3} />
      ) : data.length === 0 ? (
        <EmptyState
          icon={FolderOpen}
          title="No collections"
          description="Create a collection to group publications for analysis and experiments."
          action={
            <Button size="sm" onClick={openCreate}>
              <Plus /> New collection
            </Button>
          }
        />
      ) : (
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {data.map((c) => (
            <Card key={c.id} className="transition-shadow hover:shadow-md">
              <CardHeader>
                <CardTitle>
                  <button type="button" className="text-left hover:text-primary" onClick={() => setDetail(c.id)}>
                    {c.name}
                  </button>
                </CardTitle>
                <CardDescription className="line-clamp-2">{c.description || "No description"}</CardDescription>
              </CardHeader>
              <CardContent className="flex flex-wrap gap-1">
                <Badge variant="secondary">{c.publication_count} publications</Badge>
                <Badge variant="outline">{c.ready_document_count} ready docs</Badge>
              </CardContent>
              <CardFooter className="flex items-center justify-between">
                <span className="text-xs text-muted-foreground">updated {formatRelative(c.updated_at)}</span>
                <div className="flex gap-1">
                  <Button size="sm" variant="ghost" onClick={() => setDetail(c.id)}>
                    Open
                  </Button>
                  <Button
                    size="icon-sm"
                    variant="ghost"
                    aria-label="Edit collection"
                    onClick={() => {
                      setEditing(c);
                      setFormOpen(true);
                    }}
                  >
                    <Pencil />
                  </Button>
                  <Button size="icon-sm" variant="ghost" aria-label="Delete collection" onClick={() => setDeleting(c)}>
                    <Trash2 className="text-destructive" />
                  </Button>
                </div>
              </CardFooter>
            </Card>
          ))}
        </div>
      )}
      <CollectionFormDialog open={formOpen} onOpenChange={setFormOpen} collection={editing} />
      <ConfirmDialog
        open={!!deleting}
        onOpenChange={(o) => !o && setDeleting(null)}
        title="Delete collection?"
        description={`“${deleting?.name ?? ""}” will be deleted. Publications themselves stay in your library.`}
        pending={del.isPending}
        onConfirm={() =>
          deleting &&
          del.mutate(deleting.id, {
            onSuccess: () => {
              toast.success("Collection deleted");
              setDeleting(null);
            },
            onError: (e) => toast.error("Delete failed", { description: errorMessage(e) }),
          })
        }
      />
      <CollectionDetailSheet id={detail} onClose={() => setDetail(null)} />
    </div>
  );
}
