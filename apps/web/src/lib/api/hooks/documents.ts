import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { api } from "../client";
import type { ChunkPage, DocumentOut, DocumentPage, DocumentStatus } from "../types";
import { qk } from "./keys";

export const PROCESSING_STATUSES: DocumentStatus[] = ["pending", "downloading", "extracting", "embedding"];
export const isProcessing = (s: DocumentStatus) => PROCESSING_STATUSES.includes(s);

export interface DocumentListParams {
  status?: DocumentStatus;
  publication_id?: string;
  page?: number;
  per_page?: number;
}

/**
 * Polls every 3s while any listed document is still being processed. When a polled document
 * finishes (ready or failed), data derived from it - collection/publication counts, dashboard
 * stats - is invalidated so the rest of the UI does not show stale "0 ready" figures.
 */
export function useDocuments(params: DocumentListParams = {}) {
  const query = { ...params };
  const qc = useQueryClient();
  const processing = useRef<Set<string> | null>(null);
  const result = useQuery({
    queryKey: qk.documentList(query),
    queryFn: ({ signal }) => api.get<DocumentPage>("/api/v1/documents", query, signal),
    placeholderData: keepPreviousData,
    refetchInterval: (q) => (q.state.data?.items.some((d) => isProcessing(d.status)) ? 3000 : false),
  });
  const items = result.data?.items;
  useEffect(() => {
    if (!items) return;
    const now = new Set(items.filter((d) => isProcessing(d.status)).map((d) => d.id));
    const finished = processing.current !== null && [...processing.current].some((id) => !now.has(id));
    processing.current = now;
    if (finished) invalidateDerived(qc);
  }, [items, qc]);
  return result;
}

function invalidateDerived(qc: ReturnType<typeof useQueryClient>) {
  void qc.invalidateQueries({ queryKey: qk.publications });
  void qc.invalidateQueries({ queryKey: qk.collections });
  void qc.invalidateQueries({ queryKey: qk.stats });
}

export function useDocumentChunks(documentId: string | null, page: number, perPage = 20) {
  return useQuery({
    queryKey: qk.chunks(documentId ?? "", page),
    queryFn: ({ signal }) =>
      api.get<ChunkPage>(`/api/v1/documents/${documentId}/chunks`, { page, per_page: perPage }, signal),
    enabled: !!documentId,
    placeholderData: keepPreviousData,
  });
}

function useInvalidate() {
  const qc = useQueryClient();
  return () => {
    void qc.invalidateQueries({ queryKey: qk.documents });
    invalidateDerived(qc);
  };
}

export interface UploadInput {
  file: File;
  collection_id?: string;
  publication_id?: string;
  title?: string;
}

export function useUploadDocument() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: ({ file, collection_id, publication_id, title }: UploadInput) => {
      const fd = new FormData();
      fd.append("file", file);
      if (collection_id) fd.append("collection_id", collection_id);
      if (publication_id) fd.append("publication_id", publication_id);
      if (title) fd.append("title", title);
      return api.post<DocumentOut>("/api/v1/documents/upload", fd);
    },
    onSuccess: invalidate,
  });
}

export function useRetryDocument() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: (id: string) => api.post<DocumentOut>(`/api/v1/documents/${id}/retry`),
    onSuccess: invalidate,
  });
}

export function useDeleteDocument() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: (id: string) => api.delete(`/api/v1/documents/${id}`),
    onSuccess: invalidate,
  });
}
