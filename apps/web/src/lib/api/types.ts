import type { components } from "./schema";

type S = components["schemas"];

export type SystemInfo = S["SystemInfo"];
export type DashboardStats = S["DashboardStats"];
export type Author = S["AuthorOut"];
export type SearchResultItem = S["SearchResultItem"];
export type SearchResponse = S["SearchResponse"];
export type Publication = S["PublicationOut"];
export type PublicationPage = S["Page_PublicationOut_"];
export type SavePublicationRequest = S["SavePublicationRequest"];
export type Collection = S["CollectionOut"];
export type CollectionDetail = S["CollectionDetail"];
export type CollectionCreate = S["CollectionCreate"];
export type CollectionUpdate = S["CollectionUpdate"];
export type DocumentOut = S["DocumentOut"];
export type DocumentPage = S["Page_DocumentOut_"];
export type DocumentStatus = DocumentOut["status"];
export type Chunk = S["ChunkOut"];
export type ChunkPage = S["Page_ChunkOut_"];
export type Session = S["SessionOut"];
export type SessionDetail = S["SessionDetail"];
export type Message = S["MessageOut"];
export type Citation = S["CitationOut"];
export type AskRequest = S["AskRequest"];
export type AskResponse = S["AskResponse"];
export type AnswerMode = "generated" | "extractive" | "insufficient_evidence";
export type Strategy = S["StrategyOut"];
export type ParamSpec = S["ParamSpec"];
export type CompareRequest = S["CompareRequest"];
export type CompareResponse = S["CompareResponse"];
export type OptimizeResponse = S["OptimizeResponse"];
export type SelectedChunk = S["SelectedChunk"];
export type ContextMetrics = S["ContextMetrics"];
export type Experiment = S["ExperimentOut"];
export type ExperimentCreate = S["ExperimentCreate"];
export type Run = S["RunOut"];
export type RunDetail = S["RunDetail"];
export type RunStatus = Run["status"];
export type RunResult = S["ResultOut"];
export type Provider = SavePublicationRequest["provider"];

/** `/ready` is untyped in OpenAPI (raw JSONResponse); shape taken from backend/app/api/health.py. */
export interface ReadyStatus {
  status: "ready" | "degraded";
  database?: string;
  pgvector?: string;
  redis?: string;
}

/** Shape of `RunOut.summary` produced by backend/app/evaluation/runner.py::summarize. */
export interface MetricAggregate {
  mean: number;
  std: number;
  n: number;
}
export interface RunSummaryRow {
  strategy: string;
  budget: number;
  n: number;
  metrics: Record<string, MetricAggregate>;
}
export interface RunSummary {
  rows: RunSummaryRow[];
  unavailable_metrics: Record<string, string>;
  embedding_model?: string;
}

/** Per-result metric envelope (backend/app/evaluation/metrics.py::metric). */
export interface MetricValue {
  value: number | null;
  available: boolean;
  reason: string | null;
  kind: string;
}
