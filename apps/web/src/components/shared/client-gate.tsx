"use client";

import { useSyncExternalStore, type ReactNode } from "react";

const subscribe = () => () => {};

/** `false` during SSR and hydration, `true` afterwards — without a setState-in-effect. */
export function useIsClient(): boolean {
  return useSyncExternalStore(
    subscribe,
    () => true,
    () => false,
  );
}

/**
 * Renders `fallback` on the server and during hydration, then `children`.
 * All route content is driven by client-side TanStack Query data; a shared query cache that fills
 * before a lazily-hydrated Suspense boundary would otherwise cause hydration mismatches.
 */
export function ClientGate({ children, fallback = null }: { children: ReactNode; fallback?: ReactNode }) {
  return useIsClient() ? children : fallback;
}
