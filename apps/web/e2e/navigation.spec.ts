import { expect, test } from "./fixtures";

test("dashboard reports live system status", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Dashboard", level: 1 })).toBeVisible();
  const main = page.getByRole("main");
  await expect(main.getByText("Extractive mode", { exact: true })).toBeVisible();
  await expect(main.getByText(/not AI-generated text/)).toBeVisible();
  await expect(main.getByText(/pgvector\s*ok/)).toBeVisible();
  await expect(main.getByText(/Redis\s*ok/)).toBeVisible();
});

test("sidebar navigates between all workspaces", async ({ page }) => {
  await page.goto("/");
  const nav = page.getByRole("navigation").first();
  for (const [link, heading] of [
    ["Discover", "Discover"],
    ["Library", "Library"],
    ["Analyze", "Analyze"],
    ["Optimization Lab", "Optimization Lab"],
    ["Dashboard", "Dashboard"],
  ] as const) {
    await nav.getByRole("link", { name: link }).click();
    await expect(page.getByRole("heading", { level: 1 })).toContainText(heading);
  }
});

test("dashboard quick actions lead to Discover and Analyze", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("main").getByRole("button", { name: "Ask a question" }).click();
  await expect(page).toHaveURL(/\/analyze$/);
  await page.goBack();
  await page.getByRole("main").getByRole("button", { name: "Discover", exact: true }).click();
  await expect(page).toHaveURL(/\/discover$/);
});
