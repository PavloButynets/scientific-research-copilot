import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../client";
import type {
  DocumentOut,
  Provider,
  Publication,
  PublicationPage,
  SavePublicationRequest,
  SearchResponse,
  SearchResultItem,
} from "../types";
import { qk } from "./keys";

export interface SearchParams {
  q: string;
  provider: Provider;
  page: number;
  per_page?: number;
  year_from?: number;
  year_to?: number;
  open_access?: boolean;
  sort?: "relevance" | "cited_by_count" | "publication_year";
}

export function usePublicationSearch(params: SearchParams | null) {
  const query = params ? { ...params } : {};
  return useQuery({
    queryKey: qk.search(query),
    queryFn: ({ signal }) => api.get<SearchResponse>("/api/v1/publications/search", query, signal),
    enabled: params !== null && params.q.trim().length >= 2,
    placeholderData: keepPreviousData,
    staleTime: 5 * 60_000,
    retry: false,
  });
}

export function useExternalPublication(provider: string | null, externalId: string | null) {
  return useQuery({
    queryKey: qk.external(provider ?? "", externalId ?? ""),
    queryFn: ({ signal }) =>
      api.get<SearchResultItem>(
        `/api/v1/publications/external/${encodeURIComponent(provider ?? "")}/${encodeURIComponent(externalId ?? "")}`,
        undefined,
        signal,
      ),
    enabled: !!provider && !!externalId,
    staleTime: 5 * 60_000,
  });
}

export interface PublicationListParams {
  q?: string;
  collection_id?: string;
  page?: number;
  per_page?: number;
}

export function usePublications(params: PublicationListParams = {}) {
  const query = { ...params };
  return useQuery({
    queryKey: qk.publicationList(query),
    queryFn: ({ signal }) => api.get<PublicationPage>("/api/v1/publications", query, signal),
    placeholderData: keepPreviousData,
  });
}

function useInvalidateLibrary() {
  const qc = useQueryClient();
  return () => {
    void qc.invalidateQueries({ queryKey: qk.publications });
    void qc.invalidateQueries({ queryKey: qk.collections });
    void qc.invalidateQueries({ queryKey: qk.documents });
    void qc.invalidateQueries({ queryKey: qk.stats });
  };
}

export function useSavePublication() {
  const invalidate = useInvalidateLibrary();
  return useMutation({
    mutationFn: (body: SavePublicationRequest) => api.post<Publication>("/api/v1/publications", body),
    onSuccess: invalidate,
  });
}

export function useDeletePublication() {
  const invalidate = useInvalidateLibrary();
  return useMutation({
    mutationFn: (id: string) => api.delete(`/api/v1/publications/${id}`),
    onSuccess: invalidate,
  });
}

export function useIngestPublication() {
  const invalidate = useInvalidateLibrary();
  return useMutation({
    mutationFn: (id: string) => api.post<DocumentOut>(`/api/v1/publications/${id}/ingest`),
    onSuccess: invalidate,
  });
}
