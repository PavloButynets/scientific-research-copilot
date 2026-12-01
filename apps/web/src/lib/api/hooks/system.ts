import { useQuery } from "@tanstack/react-query";
import { api, ApiError, buildUrl } from "../client";
import type { DashboardStats, ReadyStatus, SystemInfo } from "../types";
import { qk } from "./keys";

export function useSystemInfo() {
  return useQuery({
    queryKey: qk.systemInfo,
    queryFn: ({ signal }) => api.get<SystemInfo>("/api/v1/system/info", undefined, signal),
    staleTime: 60_000,
  });
}

export function useSystemStats() {
  return useQuery({
    queryKey: qk.stats,
    queryFn: ({ signal }) => api.get<DashboardStats>("/api/v1/system/stats", undefined, signal),
  });
}

/** `/ready` answers 503 with the same body when degraded, so read the body for both statuses. */
export function useSystemReady() {
  return useQuery({
    queryKey: qk.systemReady,
    queryFn: async ({ signal }) => {
      let res: Response;
      try {
        res = await fetch(buildUrl("/ready"), { signal, credentials: "include" });
      } catch {
        throw new ApiError(0, "network_error", "Cannot reach the API");
      }
      if (res.ok || res.status === 503) return (await res.json()) as ReadyStatus;
      throw await ApiError.fromResponse(res);
    },
    refetchInterval: 30_000,
  });
}

/** Whether an LLM is configured. `undefined` while unknown. */
export function useLlmConfigured(): boolean | undefined {
  return useSystemInfo().data?.llm_configured;
}
