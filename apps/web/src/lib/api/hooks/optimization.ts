import { useMutation, useQuery } from "@tanstack/react-query";
import { api } from "../client";
import type { CompareRequest, CompareResponse, Strategy } from "../types";
import { qk } from "./keys";

export function useStrategies() {
  return useQuery({
    queryKey: qk.strategies,
    queryFn: ({ signal }) => api.get<Strategy[]>("/api/v1/optimization/strategies", undefined, signal),
    staleTime: 10 * 60_000,
  });
}

export function useCompare() {
  return useMutation({
    mutationFn: (body: CompareRequest) => api.post<CompareResponse>("/api/v1/optimization/compare", body),
  });
}
