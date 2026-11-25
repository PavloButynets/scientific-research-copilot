import { describe, expect, it, vi } from "vitest";
import { ApiError, api, apiRequest, buildUrl, documentFileUrl, errorMessage } from "./client";

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

describe("buildUrl", () => {
  it("prefixes the API base URL and drops empty query values", () => {
    const url = new URL(buildUrl("/api/v1/publications", { q: "rag", page: 2, open_access: false, a: "", b: null }));
    expect(url.origin).toBe("http://api.test");
    expect(url.pathname).toBe("/api/v1/publications");
    expect(Object.fromEntries(url.searchParams)).toEqual({ q: "rag", page: "2", open_access: "false" });
  });

  it("builds document file URLs", () => {
    expect(documentFileUrl("d1")).toBe("http://api.test/api/v1/documents/d1/file");
    expect(documentFileUrl("d1", true)).toBe("http://api.test/api/v1/documents/d1/file?inline=true");
  });
});

describe("ApiError.fromResponse", () => {
  it("parses the backend error envelope", async () => {
    const err = await ApiError.fromResponse(
      json(429, { error: { code: "rate_limited", message: "Retry in 30s", details: { retry_after_s: 30 } } }),
    );
    expect(err).toMatchObject({ status: 429, code: "rate_limited", message: "Retry in 30s" });
    expect(err.details).toEqual({ retry_after_s: 30 });
  });

  it("falls back to FastAPI's detail and to the status text", async () => {
    expect((await ApiError.fromResponse(json(404, { detail: "Not Found" }))).message).toBe("Not Found");
    const plain = await ApiError.fromResponse(new Response("oops", { status: 500, statusText: "Server Error" }));
    expect(plain).toMatchObject({ status: 500, code: "http_500", message: "Server Error" });
    const bare = await ApiError.fromResponse(new Response(null, { status: 502 }));
    expect(bare.message).toBe("Request failed (502)");
  });
});

describe("apiRequest", () => {
  it("sends JSON bodies with a content type and parses JSON responses", async () => {
    const fetchMock = vi.fn().mockResolvedValue(json(201, { id: "c1" }));
    vi.stubGlobal("fetch", fetchMock);
    await expect(api.post("/api/v1/collections", { name: "A" })).resolves.toEqual({ id: "c1" });
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("http://api.test/api/v1/collections");
    expect(init).toMatchObject({ method: "POST", body: '{"name":"A"}', headers: { "Content-Type": "application/json" } });
  });

  it("lets the browser set multipart headers for FormData", async () => {
    const fetchMock = vi.fn().mockResolvedValue(json(202, { id: "d1" }));
    vi.stubGlobal("fetch", fetchMock);
    const form = new FormData();
    form.append("title", "x");
    await apiRequest("/api/v1/documents/upload", { method: "POST", body: form });
    const init = fetchMock.mock.calls[0][1];
    expect(init.body).toBe(form);
    expect(init.headers).toBeUndefined();
  });

  it("returns undefined for 204 and empty bodies", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(null, { status: 204 })));
    await expect(api.delete("/api/v1/collections/c1")).resolves.toBeUndefined();
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("", { status: 200 })));
    await expect(api.get("/x")).resolves.toBeUndefined();
  });

  it("throws ApiError with the envelope for non-2xx responses", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(json(422, { error: { code: "validation_error", message: "Bad budget", details: null } })),
    );
    const err = await api.get("/x").catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(errorMessage(err)).toBe("Bad budget");
  });

  it("maps network failures to a helpful message but rethrows aborts", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    const err = (await api.get("/x").catch((e: unknown) => e)) as ApiError;
    expect(err.code).toBe("network_error");
    expect(err.message).toContain("Cannot reach the API at http://api.test");

    const abort = new DOMException("aborted", "AbortError");
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(abort));
    await expect(api.get("/x")).rejects.toBe(abort);
  });
});

describe("errorMessage", () => {
  it("handles unknown error shapes", () => {
    expect(errorMessage(new Error("boom"))).toBe("boom");
    expect(errorMessage("weird")).toBe("Unexpected error");
  });
});
