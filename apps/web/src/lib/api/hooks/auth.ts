import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../client";
import { qk } from "./keys";

export interface AuthStatus {
  auth_required: boolean;
  authenticated: boolean;
}

export function useAuthStatus() {
  return useQuery({
    queryKey: qk.authStatus,
    queryFn: ({ signal }) => api.get<AuthStatus>("/api/v1/auth/status", undefined, signal),
    staleTime: Infinity,
  });
}

export function useLogin() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (password: string) => api.post<AuthStatus>("/api/v1/auth/login", { password }),
    onSuccess: (status) => {
      qc.setQueryData(qk.authStatus, status);
      void qc.invalidateQueries({ predicate: (q) => q.queryKey[0] !== "auth" });
    },
  });
}

export function useLogout() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api.post<void>("/api/v1/auth/logout"),
    onSuccess: () => {
      qc.setQueryData(qk.authStatus, { auth_required: true, authenticated: false } satisfies AuthStatus);
      qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "auth" });
    },
  });
}
