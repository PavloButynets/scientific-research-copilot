import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";
import type { AskResponse, SessionDetail } from "../types";
import { useAsk } from "./analysis";
import { qk } from "./keys";

const msg = (id: string, role: "user" | "assistant") => ({ id, role, content: id, citations: [] }) as never;

const session = (messages: unknown[]): SessionDetail =>
  ({ id: "s1", title: "t", collection_id: null, created_at: "", updated_at: "", message_count: 0, messages }) as never;

function setup(cached: SessionDetail) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  qc.setQueryData(qk.session("s1"), cached);
  vi.spyOn(qc, "invalidateQueries").mockResolvedValue(); // keep the cache as the mutation left it
  const response: AskResponse = { session_id: "s1", question: msg("q1", "user"), answer: msg("a1", "assistant") };
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify(response), { status: 200 })));
  const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={qc}>{children}</QueryClientProvider>;
  const { result } = renderHook(() => useAsk(), { wrapper });
  return { qc, result };
}

const ask = { sessionId: "s1", question: "Why?", strategy: "sa_bcrag", budget: 500, mode: "auto" as const, params: {} };

describe("useAsk cache update", () => {
  it("appends the new question and answer to the cached session", async () => {
    const { qc, result } = setup(session([msg("old-q", "user"), msg("old-a", "assistant")]));
    await act(() => result.current.mutateAsync(ask));
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    const ids = qc.getQueryData<SessionDetail>(qk.session("s1"))!.messages.map((m) => m.id);
    expect(ids).toEqual(["old-q", "old-a", "q1", "a1"]);
  });

  it("does not duplicate messages the session already contains (new-session race)", async () => {
    const { qc, result } = setup(session([msg("q1", "user"), msg("a1", "assistant")]));
    await act(() => result.current.mutateAsync(ask));
    const ids = qc.getQueryData<SessionDetail>(qk.session("s1"))!.messages.map((m) => m.id);
    expect(ids).toEqual(["q1", "a1"]);
  });
});
