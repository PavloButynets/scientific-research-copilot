import type { QueryParams } from "../client";

export const qk = {
  authStatus: ["auth", "status"] as const,
  systemInfo: ["system", "info"] as const,
  systemReady: ["system", "ready"] as const,
  stats: ["system", "stats"] as const,
  search: (params: QueryParams) => ["publications", "search", params] as const,
  external: (provider: string, id: string) => ["publications", "external", provider, id] as const,
  publications: ["publications", "list"] as const,
  publicationList: (params: QueryParams) => ["publications", "list", params] as const,
  collections: ["collections"] as const,
  collection: (id: string) => ["collections", id] as const,
  documents: ["documents"] as const,
  documentList: (params: QueryParams) => ["documents", params] as const,
  chunks: (id: string, page: number) => ["documents", id, "chunks", page] as const,
  sessions: ["sessions"] as const,
  sessionList: (collectionId?: string | null) => ["sessions", "list", collectionId ?? "all"] as const,
  session: (id: string) => ["sessions", "detail", id] as const,
  strategies: ["optimization", "strategies"] as const,
  experiments: ["experiments"] as const,
  experimentRuns: (id: string) => ["experiments", id, "runs"] as const,
  run: (id: string) => ["runs", id] as const,
};
