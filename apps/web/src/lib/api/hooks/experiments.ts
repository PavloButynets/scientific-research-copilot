import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../client";
import type { Experiment, ExperimentCreate, Run, RunDetail, RunStatus } from "../types";
import { qk } from "./keys";

const ACTIVE: RunStatus[] = ["queued", "running"];
export const isRunActive = (s: RunStatus | null | undefined) => !!s && ACTIVE.includes(s);

export function useExperiments() {
  return useQuery({
    queryKey: qk.experiments,
    queryFn: ({ signal }) => api.get<Experiment[]>("/api/v1/experiments", undefined, signal),
    refetchInterval: (q) => (q.state.data?.some((e) => isRunActive(e.last_run_status)) ? 3000 : false),
  });
}

export function useExperimentRuns(experimentId: string | null) {
  return useQuery({
    queryKey: qk.experimentRuns(experimentId ?? ""),
    queryFn: ({ signal }) => api.get<Run[]>(`/api/v1/experiments/${experimentId}/runs`, undefined, signal),
    enabled: !!experimentId,
    refetchInterval: (q) => (q.state.data?.some((r) => isRunActive(r.status)) ? 2000 : false),
  });
}

export function useRun(runId: string | null) {
  return useQuery({
    queryKey: qk.run(runId ?? ""),
    queryFn: ({ signal }) => api.get<RunDetail>(`/api/v1/experiments/runs/${runId}`, undefined, signal),
    enabled: !!runId,
    refetchInterval: (q) => (isRunActive(q.state.data?.status) ? 2000 : false),
  });
}

export function useCreateExperiment() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: ExperimentCreate) => api.post<Experiment>("/api/v1/experiments", body),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: qk.experiments });
      void qc.invalidateQueries({ queryKey: qk.stats });
    },
  });
}

export function useDeleteExperiment() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.delete(`/api/v1/experiments/${id}`),
    onSuccess: () => void qc.invalidateQueries({ queryKey: qk.experiments }),
  });
}

export function useStartRun() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (experimentId: string) => api.post<Run>(`/api/v1/experiments/${experimentId}/runs`),
    onSuccess: (run) => {
      void qc.invalidateQueries({ queryKey: qk.experimentRuns(run.experiment_id) });
      void qc.invalidateQueries({ queryKey: qk.experiments });
    },
  });
}
