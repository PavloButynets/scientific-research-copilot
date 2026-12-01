"use client";

import { FlaskConical, LockKeyhole } from "lucide-react";
import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ErrorState, ListSkeleton } from "@/components/shared/states";
import { errorMessage, UNAUTHORIZED_EVENT } from "@/lib/api/client";
import { qk, useAuthStatus, useLogin } from "@/lib/api/hooks";

function LoginForm() {
  const [password, setPassword] = useState("");
  const login = useLogin();
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (password) login.mutate(password);
  };
  return (
    <div className="flex min-h-svh items-center justify-center bg-background px-4">
      <form onSubmit={submit} className="w-full max-w-sm space-y-5 rounded-xl border bg-card p-6 shadow-sm">
        <div className="flex items-center gap-2">
          <div className="flex size-8 items-center justify-center rounded-lg bg-primary text-primary-foreground">
            <FlaskConical className="size-4" />
          </div>
          <div className="leading-tight">
            <p className="text-sm font-semibold">Research Copilot</p>
            <p className="text-[11px] text-muted-foreground">Enter the access password</p>
          </div>
        </div>
        <div className="space-y-2">
          <Label htmlFor="password">Password</Label>
          <Input
            id="password"
            type="password"
            autoComplete="current-password"
            autoFocus
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            aria-invalid={login.isError || undefined}
          />
          {login.isError && <p className="text-xs text-destructive">{errorMessage(login.error)}</p>}
        </div>
        <Button type="submit" className="w-full" disabled={!password || login.isPending}>
          <LockKeyhole />
          {login.isPending ? "Signing in…" : "Sign in"}
        </Button>
      </form>
    </div>
  );
}

/** Shows a password form when the API has `APP_PASSWORD` set and there is no valid session cookie. */
export function AuthGate({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  const status = useAuthStatus();

  useEffect(() => {
    const onUnauthorized = () => void qc.invalidateQueries({ queryKey: qk.authStatus });
    window.addEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
    return () => window.removeEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
  }, [qc]);

  if (status.isPending) {
    return (
      <div className="mx-auto max-w-3xl p-8">
        <ListSkeleton rows={4} />
      </div>
    );
  }
  if (status.isError) {
    return (
      <div className="mx-auto max-w-xl p-8">
        <ErrorState error={status.error} onRetry={() => void status.refetch()} title="API unreachable" />
      </div>
    );
  }
  if (status.data.auth_required && !status.data.authenticated) return <LoginForm />;
  return children;
}
