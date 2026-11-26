import { expect, test, unique } from "./fixtures";

const STRATEGIES = ["Top-K", "Budgeted Top-K", "MMR", "SA-BCRAG"];

test("compare all strategies on one candidate pool under a budget", async ({ page, seed }) => {
  const name = unique("Lab");
  await seed.collectionWithPaper(name);

  await page.goto("/lab");
  const panel = page.getByRole("tabpanel", { name: "Interactive comparison" });
  await panel.getByRole("textbox", { name: "Query" }).fill("Which optimizer is proposed and how is it evaluated?");
  await panel.getByRole("combobox", { name: "Scope" }).click();
  await page.getByRole("option", { name: new RegExp(name) }).click();
  await panel.getByRole("button", { name: "Compare strategies" }).click();

  await expect(panel.getByRole("heading", { name: "Results" })).toBeVisible({ timeout: 30_000 });
  await expect(panel.getByText(/\d+ candidates for/)).toBeVisible();

  // the metrics table has one row per strategy and every selection fits the 2000-token budget
  const table = panel.getByRole("table").first();
  for (const s of STRATEGIES) {
    const row = table.getByRole("row").filter({ hasText: s }).first();
    await expect(row).toBeVisible();
    const [, used, budget] = /([\d,]+)\s*\/\s*([\d,]+)/.exec(await row.getByRole("cell").nth(1).innerText())!;
    expect(Number(used.replace(/,/g, "")), `${s} exceeds the budget`).toBeLessThanOrEqual(Number(budget.replace(/,/g, "")));
    expect(Number(budget.replace(/,/g, ""))).toBe(2000);
  }
  await expect(panel.getByText("Selected context inspector")).toBeVisible();
});

test("compare reports an empty scope instead of fabricating results", async ({ page, seed }) => {
  const empty = await seed.collection(unique("Empty lab"));
  await page.goto("/lab");
  const panel = page.getByRole("tabpanel", { name: "Interactive comparison" });
  await panel.getByRole("textbox", { name: "Query" }).fill("Anything at all?");
  await panel.getByRole("combobox", { name: "Scope" }).click();
  await page.getByRole("option", { name: new RegExp(empty.name) }).click();
  await panel.getByRole("button", { name: "Compare strategies" }).click();
  await expect(panel.getByText("No candidates retrieved")).toBeVisible({ timeout: 30_000 });
});

test("create and run an experiment; unavailable metrics are reported, not estimated", async ({ page, seed }) => {
  const name = unique("Experiment corpus");
  await seed.collectionWithPaper(name);
  const experiment = unique("E2E experiment");

  await page.goto("/lab");
  await page.getByRole("tab", { name: "Experiments" }).click();
  const form = page.getByRole("tabpanel", { name: "Experiments" });
  await form.getByLabel("Name").fill(experiment);
  await form.getByLabel("Collection").click();
  await page.getByRole("option", { name: new RegExp(name) }).click();
  await form.getByLabel("Token budgets").fill("300, 600");
  await form.getByLabel("Dataset — one query per line").fill("Which optimizer is proposed?\nWhat are the limitations?");
  await form.getByRole("button", { name: "Create experiment" }).click();

  await expect(form.getByText(experiment).first()).toBeVisible();
  await expect(form.getByText("budgets 300, 600")).toBeVisible();
  await expect(form.getByText("2 queries")).toBeVisible();

  await form.getByRole("button", { name: "Start run" }).click();
  await expect(page.getByText("Run started")).toBeVisible();
  await expect(form.getByText("completed", { exact: true }).first()).toBeVisible({ timeout: 60_000 });

  // ground-truth / judge metrics were not provided, so they are listed as unavailable
  await expect(form.getByText("These metrics need ground truth or generated answers and were not estimated.")).toBeVisible();
  await expect(form.getByText("Mean over queries vs token budget").first()).toBeVisible();
  const results = form.getByRole("table").last();
  for (const s of STRATEGIES) await expect(results.getByRole("row").filter({ hasText: s }).first()).toBeVisible();
});

test("experiment form validates its inputs", async ({ page }) => {
  await page.goto("/lab");
  await page.getByRole("tab", { name: "Experiments" }).click();
  const form = page.getByRole("tabpanel", { name: "Experiments" });
  await form.getByLabel("Token budgets").fill("abc");
  await form.getByRole("button", { name: "Create experiment" }).click();
  await expect(form.getByLabel("Name")).toHaveAttribute("aria-invalid", "true");
  await expect(form.getByLabel("Token budgets")).toHaveAttribute("aria-invalid", "true");
  await expect(form.getByLabel("Dataset — one query per line")).toHaveAttribute("aria-invalid", "true");
});
