import { expect, test, unique } from "./fixtures";

test("ask a question scoped to a collection and inspect the cited evidence", async ({ page, seed }) => {
  const name = unique("Analyze");
  const { document } = await seed.collectionWithPaper(name);

  await page.goto("/analyze");
  await page.getByRole("combobox", { name: "Collection scope" }).click();
  await page.getByRole("option", { name }).click();

  const question = "What are the limitations of the evaluation?";
  await page.getByRole("textbox", { name: "Question" }).fill(question);
  await page.getByRole("button", { name: "Ask" }).click();

  const answer = page.locator("div.rounded-xl.border.bg-card").filter({ hasText: "Evidence" }).last();
  // no LLM is configured: the answer must be explicitly labelled as not AI-generated
  await expect(answer.getByText("Extractive — not AI-generated")).toBeVisible({ timeout: 30_000 });
  await expect(answer.getByText("SA-BCRAG", { exact: true })).toBeVisible();
  await expect(answer).toContainText("Extractive mode - no AI-generated answer");

  // every citation points to the ingested paper and carries a page number
  const evidence = answer.locator("ol > li");
  const count = await evidence.count();
  expect(count).toBeGreaterThan(0);
  for (let i = 0; i < count; i++) {
    await expect(evidence.nth(i)).toContainText(document.title);
    await expect(evidence.nth(i)).toContainText(/p{1,2}\. \d/);
  }

  // clicking a citation chip highlights the matching evidence card
  await answer.getByRole("button", { name: "Show citation 1" }).click();
  await expect(evidence.first()).toHaveClass(/ring-2/);

  // diagnostics show the budget was respected
  await answer.getByText(/Diagnostics ·/).click();
  const diag = await answer.getByText(/Diagnostics · \d+\/\d+ tokens/).innerText();
  const [, used, budget] = /(\d+)\/(\d+) tokens/.exec(diag)!;
  expect(Number(used)).toBeLessThanOrEqual(Number(budget));

  // the session is listed in the history and survives a reload
  const history = page.getByRole("button", { name: new RegExp(question) }).first();
  await expect(history).toBeVisible();
  await page.reload();
  await page.getByRole("combobox", { name: "Collection scope" }).click();
  await page.getByRole("option", { name }).click();
  await page.getByRole("button", { name: new RegExp(question) }).first().click();
  await expect(page.getByText("Extractive — not AI-generated").first()).toBeVisible();
});

test("an empty collection yields an explicit insufficient-evidence answer", async ({ page, seed }) => {
  const empty = await seed.collection(unique("Empty"));
  await page.goto("/analyze");
  await page.getByRole("combobox", { name: "Collection scope" }).click();
  await page.getByRole("option", { name: empty.name }).click();
  await page.getByRole("textbox", { name: "Question" }).fill("What is retrieval-augmented generation?");
  await page.getByRole("textbox", { name: "Question" }).press("ControlOrMeta+Enter");
  await expect(page.getByText("Insufficient evidence").first()).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText(/no processed documents/)).toBeVisible();
  await expect(page.getByText(/Evidence \(/)).toHaveCount(0);
});

test("delete an analysis session", async ({ page, seed, request }) => {
  const { collection } = await seed.collectionWithPaper(unique("Sessions"));
  const api = `http://localhost:${process.env.E2E_API_PORT ?? 8100}/api/v1/analysis/sessions`;
  const session = await (await request.post(api, { data: { collection_id: collection.id } })).json();
  await request.post(`${api}/${session.id}/ask`, { data: { question: "Which method is proposed here?" } });

  await page.goto("/analyze");
  await page.getByRole("combobox", { name: "Collection scope" }).click();
  await page.getByRole("option", { name: collection.name }).click();
  const item = page.getByRole("button", { name: /Which method is proposed here\?/ }).first();
  await expect(item).toBeVisible();
  await page.getByRole("button", { name: "Delete session" }).first().click();
  await page.getByRole("alertdialog").or(page.getByRole("dialog", { name: "Delete session?" })).getByRole("button", { name: /Delete/ }).click();
  await expect(item).toBeHidden();
  await expect(page.getByText("No sessions in this scope yet")).toBeVisible();
});
