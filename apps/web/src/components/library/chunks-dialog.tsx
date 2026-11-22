"use client";

import { useState } from "react";
import { Pager } from "@/components/shared/pager";
import { EmptyState, ErrorState, ListSkeleton } from "@/components/shared/states";
import { Badge } from "@/components/ui/badge";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { ScrollArea } from "@/components/ui/scroll-area";
import { useDocumentChunks } from "@/lib/api/hooks";
import type { DocumentOut } from "@/lib/api/types";
import { formatPages } from "@/lib/utils/format";

const PER_PAGE = 20;

function ChunkList({ doc }: { doc: DocumentOut }) {
  const [page, setPage] = useState(1);
  const q = useDocumentChunks(doc.id, page, PER_PAGE);
  if (q.isError) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  if (q.isPending) return <ListSkeleton rows={3} />;
  if (q.data.items.length === 0) return <EmptyState title="No chunks" description="This document has no extracted chunks yet." />;
  return (
    <div className="space-y-3">
      <ScrollArea className="h-[60svh] pr-3">
        <ol className="space-y-3">
          {q.data.items.map((c) => (
            <li key={c.id} className="rounded-lg border p-3">
              <div className="mb-2 flex flex-wrap items-center gap-1.5 text-xs">
                <Badge variant="outline">#{c.ordinal}</Badge>
                {c.section && <Badge variant="secondary">{c.section}</Badge>}
                {c.section_title && <span className="font-medium">{c.section_title}</span>}
                {formatPages(c.page_start, c.page_end) && <span className="text-muted-foreground">{formatPages(c.page_start, c.page_end)}</span>}
                <span className="ml-auto text-muted-foreground">{c.token_count} tokens</span>
              </div>
              <p className="text-sm leading-relaxed whitespace-pre-line text-foreground/85">{c.text}</p>
            </li>
          ))}
        </ol>
      </ScrollArea>
      <Pager page={page} perPage={PER_PAGE} total={q.data.total} count={q.data.items.length} onPage={setPage} disabled={q.isFetching} />
    </div>
  );
}

export function ChunksDialog({ doc, onClose }: { doc: DocumentOut | null; onClose: () => void }) {
  return (
    <Dialog open={!!doc} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="sm:max-w-3xl">
        {doc && (
          <>
            <DialogHeader>
              <DialogTitle className="pr-6">{doc.title}</DialogTitle>
              <DialogDescription>
                {doc.chunk_count} chunks · {doc.page_count ?? "?"} pages · {doc.embedding_model ?? "no embedding model"}
              </DialogDescription>
            </DialogHeader>
            <ChunkList key={doc.id} doc={doc} />
          </>
        )}
      </DialogContent>
    </Dialog>
  );
}
