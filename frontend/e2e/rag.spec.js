import { test, expect } from "@playwright/test";
test("real retrieval citations and source link", async ({ page }) => {
  test.setTimeout(180000);
  await page.goto("/register");
  await page.getByLabel("Full name").fill("Retrieval Learner");
  await page
    .getByLabel("Email address")
    .fill("rag-" + Date.now() + "@example.com");
  await page
    .getByLabel("Password", { exact: true })
    .fill("Browser-test-password-123");
  await page.getByRole("button", { name: "Create account" }).click();
  await page.getByRole("button", { name: "Add application" }).first().click();
  await page.getByRole("button", { name: "Enter manually" }).click();
  await page.getByLabel("Company *", { exact: true }).fill("Demo Labs");
  await page
    .getByLabel("Job role", { exact: true })
    .fill("Generative AI Engineer");
  await page
    .getByLabel("Job description", { exact: true })
    .fill(
      "Develop generative AI assistants using Python and large language models.",
    );
  await page.getByRole("button", { name: "Save application" }).click();
  await expect(page.getByRole("link", { name: /Demo Labs/ })).toBeVisible({
    timeout: 90000,
  });
  await page.getByRole("link", { name: "AI Assistant", exact: true }).click();
  await page
    .getByRole("textbox", { name: "Message ApplyMind" })
    .fill("Which jobs require Generative AI?");
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(
    page.locator(".sources").getByText("Demo Labs", { exact: true }).first(),
  ).toBeVisible({ timeout: 90000 });
  await page.locator(".sources summary").first().click();
  await expect(page.locator(".sources blockquote").first()).toContainText(
    "generative AI",
  );
  await page.screenshot({
    path: "test-results/rag-desktop.png",
    fullPage: true,
  });
  await page.getByRole("link", { name: "View application" }).first().click();
  await expect(
    page.getByRole("heading", { name: "Demo Labs", exact: true }),
  ).toBeVisible();
});
