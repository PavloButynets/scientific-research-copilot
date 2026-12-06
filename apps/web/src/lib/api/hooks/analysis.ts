import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../client";
import type { AskRequest, AskResponse, Session, SessionDetail } from "../types";
import { qk } from "./keys";

export function useSessions(collectionId?: string | null) {
  return useQuery({
    queryKey: qk.sessionList(collectionId),
    queryFn: ({ signal }) =>
      api.get<Session[]>("/api/v1/analysis/sessions", { collection_id: collectionId ?? undefined }, signal),
  });
}

export function useSession(id: string | null) {
  return useQuery({
    queryKey: qk.session(id ?? ""),
    queryFn: ({ signal }) => api.get<SessionDetail>(`/api/v1/analysis/sessions/${id}`, undefined, signal),
    enabled: !!id,
  });
}

export function useCreateSession() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { title?: string; collection_id?: string | null }) =>
      api.post<Session>("/api/v1/analysis/sessions", body),
    onSuccess: () => void qc.invalidateQueries({ queryKey: qk.sessions }),
  });
}

export function useDeleteSession() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.delete(`/api/v1/analysis/sessions/${id}`),
    onSuccess: () => void qc.invalidateQueries({ queryKey: qk.sessions }),
  });
}

export function useAsk() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ sessionId, ...body }: AskRequest & { sessionId: string }) =>
      api.post<AskResponse>(`/api/v1/analysis/sessions/${sessionId}/ask`, body),
    onSuccess: (data) => {
      // The session detail may already contain this exchange: for a brand-new session the
      // detail query can resolve after the backend committed the answer. Append only what is
      // missing, otherwise messages are rendered twice (duplicate React keys).
      qc.setQueryData<SessionDetail>(qk.session(data.session_id), (old) => {
        if (!old) return old;
        const known = new Set(old.messages.map((m) => m.id));
        const added = [data.question, data.answer].filter((m) => !known.has(m.id));
        return added.length ? { ...old, messages: [...old.messages, ...added] } : old;
      });
      void qc.invalidateQueries({ queryKey: qk.sessions });
      void qc.invalidateQueries({ queryKey: qk.session(data.session_id) });
      void qc.invalidateQueries({ queryKey: qk.stats });
    },
  });
}
