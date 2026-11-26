import type { Page, Route } from "@playwright/test";
import { expect, test } from "./fixtures";

/**
 * Discover talks to OpenAlex through the backend. To keep the suite deterministic these tests
 * stub the backend's search/save responses in the browser (clearly synthetic records). The
 * provider integration itself is covered by backend tests; the optional @network test below
 * exercises the real OpenAlex API when E2E_NETWORK=1.
 */
const item = (id: string, extra: Record<string, unknown> = {}) => ({
  source: "openalex",
  external_id: id,
  title: `Synthetic E2E record ${id}`,
  abstract: "A stubbed search result used only by the E2E suite.",
  doi: `10.0000/e2e.${id.toLowerCase()}`,
  publication_year: 2024,
  venue: "E2E Journal",
  citation_count: 12,
  landing_page_url: null,
  open_access_pdf_url: null,
  is_open_access: false,
  authors: [{ display_name: "Test Author", external_id: "A1", orcid: null }],
  concepts: ["Retrieval"],
  saved_id: null,
  ...extra,
});

async function stubSearch(page: Page, handler: (route: Route, url: URL) => Promise<void>) {
  await page.route("**/api/v1/publications/search?*", (route) => handler(route, new URL(route.request().url())));
}

test("search results render with metadata, filters are sent, and a result can be saved", async ({ page }) => {
  const seen: URL[] = [];
  await stubSearch(page, async (route, url) => {
    seen.push(url);
    await route.fulfill({
      json: {
        items: [item("W1"), item("W2", { open_access_pdf_url: "https://example.org/w2.pdf", is_open_access: true })],
        total: 2,
        page: 1,
        per_page: 10,
        provider: "openalex",
      },
    });
  });
  await page.route("**/api/v1/publications", async (route) => {
    if (route.request().method() !== "POST") return route.fallback();
    const body = route.request().postDataJSON();
    expect(body).toMatchObject({ provider: "openalex", external_id: "W1", ingest_pdf: false });
    await route.fulfill({ status: 201, json: { ...item("W1"), id: "11111111-1111-4111-8111-111111111111" } });
  });

  await page.goto("/discover");
  await page.getByRole("textbox", { name: "Query" }).fill("budgeted context selection");
  await page.getByRole("textbox", { name: "Year from" }).fill("2020");
  await page.getByRole("switch", { name: "Open access only" }).click();
  await page.getByRole("button", { name: "Search" }).click();

  await expect(page.getByText(/2 results for/)).toBeVisible();
  const params = seen.at(-1)!.searchParams;
  expect(params.get("q")).toBe("budgeted context selection");
  expect(params.get("year_from")).toBe("2020");
  expect(params.get("open_access")).toBe("true");

  const w1 = page.locator('[data-slot="card"]').filter({ hasText: "Synthetic E2E record W1" });
  await expect(w1).toContainText("Test Author");
  await expect(w1).toContainText("2024");
  // no open-access PDF -> importing is not offered
  await expect(w1.getByRole("button", { name: "Save & import PDF" })).toBeDisabled();
  const w2 = page.locator('[data-slot="card"]').filter({ hasText: "Synthetic E2E record W2" });
  await expect(w2.getByRole("button", { name: "Save & import PDF" })).toBeEnabled();

  await w1.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByText("Saved to library")).toBeVisible();
  await expect(w1.getByRole("button", { name: "Saved" })).toBeDisabled();
});

test("provider rate limits surface the backend's message", async ({ page, allowHttpErrors }) => {
  allowHttpErrors(429);
  await stubSearch(page, (route) =>
    route.fulfill({
      status: 429,
      json: { error: { code: "rate_limited", message: "OpenAlex rate limit reached - retry in 30s.", details: null } },
    }),
  );
  await page.goto("/discover");
  await page.getByRole("textbox", { name: "Query" }).fill("rag");
  await page.getByRole("button", { name: "Search" }).click();
  await expect(page.getByText("Search failed")).toBeVisible();
  await expect(page.getByText("OpenAlex rate limit reached - retry in 30s.")).toBeVisible();
});

test("an empty result set shows guidance", async ({ page }) => {
  await stubSearch(page, (route) =>
    route.fulfill({ json: { items: [], total: 0, page: 1, per_page: 10, provider: "openalex" } }),
  );
  await page.goto("/discover");
  await page.getByRole("textbox", { name: "Query" }).fill("zzzz nothing matches");
  await page.getByRole("button", { name: "Search" }).click();
  await expect(page.getByText("No results")).toBeVisible();
});

test("@network live OpenAlex search and save into the library", async ({ page }) => {
  test.skip(!process.env.E2E_NETWORK, "set E2E_NETWORK=1 to call the real OpenAlex API");
  await page.goto("/discover");
  await page.getByRole("textbox", { name: "Query" }).fill("retrieval-augmented generation");
  await page.getByRole("button", { name: "Search" }).click();
  await expect(page.getByText(/results for/)).toBeVisible({ timeout: 30_000 });
  const first = page.locator('[data-slot="card"]').first();
  const title = (await first.getByRole("button").first().innerText()).trim(); // the title opens details
  await first.getByRole("button", { name: "Save", exact: true }).click();
  await expect(first.getByRole("button", { name: "Saved" })).toBeVisible({ timeout: 30_000 });
  await page.goto("/library");
  await expect(page.getByText(title).first()).toBeVisible();
});
