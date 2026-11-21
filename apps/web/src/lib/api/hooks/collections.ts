import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../client";
import type { Collection, CollectionCreate, CollectionDetail, CollectionUpdate } from "../types";
import { qk } from "./keys";

export function useCollections() {
  return useQuery({
    queryKey: qk.collections,
    queryFn: ({ signal }) => api.get<Collection[]>("/api/v1/collections", undefined, signal),
  });
}

export function useCollection(id: string | null) {
  return useQuery({
    queryKey: qk.collection(id ?? ""),
    queryFn: ({ signal }) => api.get<CollectionDetail>(`/api/v1/collections/${id}`, undefined, signal),
    enabled: !!id,
  });
}

function useInvalidate() {
  const qc = useQueryClient();
  return () => {
    void qc.invalidateQueries({ queryKey: qk.collections });
    void qc.invalidateQueries({ queryKey: qk.publications });
    void qc.invalidateQueries({ queryKey: qk.stats });
  };
}

export function useCreateCollection() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: (body: CollectionCreate) => api.post<Collection>("/api/v1/collections", body),
    onSuccess: invalidate,
  });
}

export function useUpdateCollection() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: ({ id, ...body }: CollectionUpdate & { id: string }) =>
      api.patch<Collection>(`/api/v1/collections/${id}`, body),
    onSuccess: invalidate,
  });
}

export function useDeleteCollection() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: (id: string) => api.delete(`/api/v1/collections/${id}`),
    onSuccess: invalidate,
  });
}

export function useAddToCollection() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: ({ collectionId, publicationId }: { collectionId: string; publicationId: string }) =>
      api.post<Collection>(`/api/v1/collections/${collectionId}/publications`, { publication_id: publicationId }),
    onSuccess: invalidate,
  });
}

export function useRemoveFromCollection() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: ({ collectionId, publicationId }: { collectionId: string; publicationId: string }) =>
      api.delete(`/api/v1/collections/${collectionId}/publications/${publicationId}`),
    onSuccess: invalidate,
  });
}
