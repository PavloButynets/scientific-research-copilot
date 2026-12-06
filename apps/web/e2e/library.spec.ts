import { expect, test, unique, uniquePdf } from "./fixtures";

test("create a collection, upload a PDF into it and inspect its chunks", async ({ page }) => {
  const name = unique("E2E collection");
  await page.goto("/library");
  await page.getByRole("tab", { name: "Collections" }).click();

  // validation: a collection needs a name
  await page.getByRole("button", { name: "New collection" }).first().click();
  const dialog = page.getByRole("dialog", { name: "New collection" });
  await dialog.getByRole("button", { name: "Create" }).click();
  await expect(dialog.getByLabel("Name")).toHaveAttribute("aria-invalid", "true");

  await dialog.getByLabel("Name").fill(name);
  await dialog.getByLabel("Description (optional)").fill("Created by the E2E suite");
  await dialog.getByRole("button", { name: "Create" }).click();
  await expect(dialog).toBeHidden();
  await expect(page.getByText("Collection created")).toBeVisible();
  await expect(page.getByRole("tabpanel").getByText(name)).toBeVisible();

  // upload the synthetic paper into the new collection
  await page.getByRole("tab", { name: "Documents" }).click();
  await page.getByRole("button", { name: "Upload PDF" }).first().click();
  const upload = page.getByRole("dialog", { name: "Upload PDF" });
  await upload.getByRole("button", { name: "Upload" }).click();
  await expect(upload.getByText("Choose a PDF file")).toBeVisible();
  await upload.getByLabel("PDF file").setInputFiles({
    name: "synthetic-paper.pdf",
    mimeType: "application/pdf",
    buffer: uniquePdf(name),
  });
  await upload.getByLabel("Title (optional)").fill(`${name} paper`);
  await upload.getByLabel("Add to collection (optional)").click();
  await page.getByRole("option", { name }).click();
  await upload.getByRole("button", { name: "Upload" }).click();
  await expect(upload).toBeHidden();
  await expect(page.getByText("Upload accepted — processing started")).toBeVisible();

  // the worker processes it in the background; the table auto-refreshes until it is ready
  const row = page.getByRole("row").filter({ hasText: `${name} paper` });
  await expect(row.getByText("ready", { exact: true })).toBeVisible({ timeout: 30_000 });

  await row.getByRole("button", { name: "Chunks" }).click();
  const chunks = page.getByRole("dialog");
  await expect(chunks).toContainText(`${name} paper`);
  await expect(chunks.getByText(/methods/i).first()).toBeVisible();
  await expect(chunks.getByText(/greedy marginal utility per token/).first()).toBeVisible();
  await page.keyboard.press("Escape");

  // the collection now reports one ready document
  await page.getByRole("tab", { name: "Collections" }).click();
  const card = page.locator('[data-slot="card"]').filter({ has: page.getByRole("button", { name }) });
  await expect(card).toContainText("1 publications");
  await expect(card).toContainText("1 ready docs");
});

test("an invalid PDF is reported as failed with a reason", async ({ page }) => {
  await page.goto("/library");
  await page.getByRole("tab", { name: "Documents" }).click();
  await page.getByRole("button", { name: "Upload PDF" }).first().click();
  const upload = page.getByRole("dialog", { name: "Upload PDF" });
  await upload.getByLabel("PDF file").setInputFiles({
    name: "broken.pdf",
    mimeType: "application/pdf",
    buffer: Buffer.from("%PDF-1.4 this is not a real pdf"),
  });
  await upload.getByRole("button", { name: "Upload" }).click();
  const row = page.getByRole("row").filter({ hasText: "broken.pdf" });
  await expect(row.getByText("failed", { exact: true })).toBeVisible({ timeout: 30_000 });
  await expect(row.locator("p.text-destructive")).not.toBeEmpty(); // diagnostic message for the user
});

test("non-PDF content is rejected by the API with a clear message", async ({ page, allowHttpErrors }) => {
  allowHttpErrors(422);
  await page.goto("/library");
  await page.getByRole("tab", { name: "Documents" }).click();
  await page.getByRole("button", { name: "Upload PDF" }).first().click();
  const upload = page.getByRole("dialog", { name: "Upload PDF" });
  await upload.getByLabel("PDF file").setInputFiles({
    name: "fake.pdf",
    mimeType: "application/pdf",
    buffer: Buffer.from("<html>not a pdf</html>"),
  });
  await upload.getByRole("button", { name: "Upload" }).click();
  await expect(page.getByText("Upload failed")).toBeVisible();
  await expect(page.getByText("File content is not a valid PDF")).toBeVisible();
  await expect(upload).toBeVisible(); // the dialog stays open so the user can pick another file
});

test("delete a document after confirmation", async ({ page, seed }) => {
  const { document } = await seed.collectionWithPaper(unique("Delete me"));
  await page.goto("/library");
  await page.getByRole("tab", { name: "Documents" }).click();
  const row = page.getByRole("row").filter({ hasText: document.title });
  await row.getByRole("button", { name: "Delete document" }).click();
  const confirm = page.getByRole("alertdialog").or(page.getByRole("dialog", { name: "Delete document?" }));
  await confirm.getByRole("button", { name: /Delete/ }).click();
  await expect(page.getByText("Document deleted")).toBeVisible();
  await expect(row).toBeHidden();
});
