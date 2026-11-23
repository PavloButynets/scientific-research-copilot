"use client";

import { ExternalLink, FileDown, FileText, FileUp, Layers, Loader2, RotateCw, Trash2 } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { ConfirmDialog } from "@/components/shared/confirm-dialog";
import { Hint } from "@/components/shared/hint";
import { Pager } from "@/components/shared/pager";
import { SimpleSelect } from "@/components/shared/simple-select";
import { EmptyState, ErrorState, ListSkeleton } from "@/components/shared/states";
import { DocumentStatusBadge } from "@/components/shared/status-badges";
import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { documentFileUrl, errorMessage } from "@/lib/api/client";
import { isProcessing, useDeleteDocument, useDocuments, useRetryDocument } from "@/lib/api/hooks";
import type { DocumentOut, DocumentStatus } from "@/lib/api/types";
import { formatBytes, formatRelative } from "@/lib/utils/format";
import { ChunksDialog } from "./chunks-dialog";
import { UploadDialog } from "./upload-dialog";

const PER_PAGE = 20;
const STATUSES: DocumentStatus[] = ["pending", "downloading", "extracting", "embedding", "ready", "failed"];

function RowActions({ doc, onChunks, onDelete }: { doc: DocumentOut; onChunks: () => void; onDelete: () => void }) {
  const retry = useRetryDocument();
  return (
    <div className="flex justify-end gap-1">
      {doc.status === "failed" && (
        <Button
          size="sm"
          variant="outline"
          disabled={retry.isPending}
          onClick={() =>
            retry.mutate(doc.id, {
              onSuccess: () => toast.success("Retry queued"),
              onError: (e) => toast.error("Retry failed", { description: errorMessage(e) }),
            })
          }
        >
          {retry.isPending ? <Loader2 className="animate-spin" /> : <RotateCw />} Retry
        </Button>
      )}
      {doc.has_file && (
        <>
          <Button
            size="icon-sm"
            variant="ghost"
            aria-label="Open PDF in a new tab"
            nativeButton={false}
            render={<a href={documentFileUrl(doc.id, true)} target="_blank" rel="noreferrer" />}
          >
            <ExternalLink />
          </Button>
          <Button
            size="icon-sm"
            variant="ghost"
            aria-label="Download PDF"
            nativeButton={false}
            render={<a href={documentFileUrl(doc.id)} download />}
          >
            <FileDown />
          </Button>
        </>
      )}
      <Hint content={doc.chunk_count === 0 ? "No chunks extracted yet" : undefined}>
        <Button size="sm" variant="ghost" disabled={doc.chunk_count === 0} onClick={onChunks}>
          <Layers /> Chunks
        </Button>
      </Hint>
      <Button size="icon-sm" variant="ghost" aria-label="Delete document" onClick={onDelete}>
        <Trash2 className="text-destructive" />
      </Button>
    </div>
  );
}

export function DocumentsTab() {
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const [uploadOpen, setUploadOpen] = useState(false);
  const [chunksDoc, setChunksDoc] = useState<DocumentOut | null>(null);
  const [deleting, setDeleting] = useState<DocumentOut | null>(null);
  const docs = useDocuments({ status: (status || undefined) as DocumentStatus | undefined, page, per_page: PER_PAGE });
  const del = useDeleteDocument();
  const processing = docs.data?.items.filter((d) => isProcessing(d.status)).length ?? 0;

  return (
    <div className="space-y-4">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-center gap-3">
          <SimpleSelect
            className="w-48"
            aria-label="Filter by status"
            value={status}
            onChange={(v) => {
              setStatus(v === "__all" ? "" : v);
              setPage(1);
            }}
            placeholder="All statuses"
            options={[{ value: "__all", label: "All statuses" }, ...STATUSES.map((s) => ({ value: s, label: s[0].toUpperCase() + s.slice(1) }))]}
          />
          {processing > 0 && (
            <span className="flex items-center gap-1.5 text-xs text-muted-foreground">
              <Loader2 className="size-3 animate-spin" /> {processing} processing · auto-refreshing
            </span>
          )}
        </div>
        <Button onClick={() => setUploadOpen(true)}>
          <FileUp /> Upload PDF
        </Button>
      </div>

      {docs.isError ? (
        <ErrorState error={docs.error} onRetry={() => void docs.refetch()} />
      ) : docs.isPending ? (
        <ListSkeleton rows={3} />
      ) : docs.data.items.length === 0 ? (
        <EmptyState
          icon={FileText}
          title={status ? "No documents with this status" : "No documents"}
          description="Upload a PDF or import an open-access PDF from a saved publication."
          action={
            <Button size="sm" onClick={() => setUploadOpen(true)}>
              <FileUp /> Upload PDF
            </Button>
          }
        />
      ) : (
        <>
          <div className="rounded-xl border">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Document</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead className="hidden md:table-cell">Pages</TableHead>
                  <TableHead className="hidden md:table-cell">Chunks</TableHead>
                  <TableHead className="hidden lg:table-cell">Added</TableHead>
                  <TableHead className="text-right">Actions</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {docs.data.items.map((d) => (
                  <TableRow key={d.id}>
                    <TableCell className="max-w-[22rem] whitespace-normal">
                      <p className="line-clamp-2 font-medium">{d.title}</p>
                      <p className="text-xs text-muted-foreground">
                        {d.source_type}
                        {d.original_filename ? ` · ${d.original_filename}` : ""}
                        {d.size_bytes ? ` · ${formatBytes(d.size_bytes)}` : ""}
                      </p>
                      {d.status === "failed" && d.error_message && (
                        <p className="mt-1 rounded bg-destructive/10 px-2 py-1 text-xs text-destructive">
                          {d.error_message}
                          {d.attempts > 1 && ` (attempt ${d.attempts})`}
                        </p>
                      )}
                    </TableCell>
                    <TableCell>
                      <DocumentStatusBadge status={d.status} />
                    </TableCell>
                    <TableCell className="hidden md:table-cell">{d.page_count ?? "—"}</TableCell>
                    <TableCell className="hidden md:table-cell">{d.chunk_count}</TableCell>
                    <TableCell className="hidden text-xs text-muted-foreground lg:table-cell">{formatRelative(d.created_at)}</TableCell>
                    <TableCell>
                      <RowActions doc={d} onChunks={() => setChunksDoc(d)} onDelete={() => setDeleting(d)} />
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
          <Pager page={page} perPage={PER_PAGE} total={docs.data.total} count={docs.data.items.length} onPage={setPage} disabled={docs.isFetching} />
        </>
      )}
      <UploadDialog open={uploadOpen} onOpenChange={setUploadOpen} />
      <ChunksDialog doc={chunksDoc} onClose={() => setChunksDoc(null)} />
      <ConfirmDialog
        open={!!deleting}
        onOpenChange={(o) => !o && setDeleting(null)}
        title="Delete document?"
        description={`“${deleting?.title ?? ""}” and all of its chunks and embeddings will be deleted.`}
        pending={del.isPending}
        onConfirm={() =>
          deleting &&
          del.mutate(deleting.id, {
            onSuccess: () => {
              toast.success("Document deleted");
              setDeleting(null);
            },
            onError: (e) => toast.error("Delete failed", { description: errorMessage(e) }),
          })
        }
      />
    </div>
  );
}
