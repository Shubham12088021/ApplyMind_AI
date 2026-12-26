import { test, expect } from "@playwright/test";
test("real backend workspace and responsive pages", async ({ page }) => {
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("/");
  await expect(
    page.getByRole("heading", { name: "Welcome back", exact: true }),
  ).toBeVisible();
  await page.getByRole("link", { name: "Create an account" }).click();
  await page.getByLabel("Full name").fill("E2E Learner");
  await page
    .getByLabel("Email address")
    .fill("browser-" + Date.now() + "@example.com");
  await page
    .getByLabel("Password", { exact: true })
    .fill("Browser-test-password-123");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(
    page.getByRole("heading", { name: "Welcome back, E2E" }),
  ).toBeVisible();
  await expect(
    page.getByText("Your next opportunity starts here"),
  ).toBeVisible();
  await page.reload();
  await expect(
    page.getByRole("heading", { name: "Welcome back, E2E" }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Add application" }).first().click();
  await page.getByLabel("Your application").fill("Aaj maine Google mein AI Intern ke liye apply kiya hai, Pune location, ₹35k stipend, LinkedIn se.");
  await page.getByRole("button", { name: "Save application" }).click();
  await expect(page.getByRole("link", { name: /Google/ })).toBeVisible();
  await expect(page.getByText("35,000", { exact: false })).toBeVisible();
  await page.getByRole("button", { name: "Edit Google" }).click();
  await page.getByLabel("Location", { exact: true }).fill("Bangalore");
  await page.getByRole("button", { name: "Save application" }).click();
  await expect(page.getByText("Bangalore", { exact: true })).toBeVisible();
  await page.screenshot({
    path: "test-results/applications-desktop.png",
    fullPage: true,
  });
  await page.getByRole("button", { name: "Kanban view" }).click();
  await page.getByLabel("Move Google").selectOption("Shortlisted");
  await expect(
    page
      .locator(".kanban-column")
      .filter({ has: page.getByRole("heading", { name: /Shortlisted/ }) })
      .getByRole("link", { name: /Google/ }),
  ).toBeVisible();
  await page.screenshot({
    path: "test-results/kanban-desktop.png",
    fullPage: true,
  });
  await page.getByRole("button", { name: "Table view" }).click();
  await page.getByLabel("Search companies").fill("Google");
  await expect(page.getByRole("link", { name: /Google/ })).toBeVisible();
  await page.getByRole("link", { name: "Reminders", exact: true }).click();
  await page.getByRole("button", { name: "Add reminder" }).click();
  await page
    .getByLabel("Application", { exact: true })
    .selectOption({ label: "Google · AI Intern" });
  await page.getByRole("button", { name: "Save reminder" }).click();
  await expect(
    page.locator(".reminder-row").getByText("Interview", { exact: true }),
  ).toBeVisible();
  await page.screenshot({
    path: "test-results/reminders-desktop.png",
    fullPage: true,
  });
  await page.getByRole("link", { name: "Calendar", exact: true }).click();
  await expect(page.locator(".calendar-grid")).toBeVisible();
  await page.screenshot({
    path: "test-results/calendar-desktop.png",
    fullPage: true,
  });
  await page.getByRole("link", { name: "Analytics", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Application trends" }),
  ).toBeVisible();
  await page.screenshot({
    path: "test-results/analytics-desktop.png",
    fullPage: true,
  });
  await page.getByRole("link", { name: "AI Assistant", exact: true }).click();
  await page
    .getByRole("textbox", { name: "Message ApplyMind" })
    .fill("I applied to Amazon");
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(page.locator(".assistant-result").first()).toContainText(
    "Amazon",
    { timeout: 25000 },
  );
  await page
    .getByRole("textbox", { name: "Message ApplyMind" })
    .fill("Uska status kya hai?");
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(page.locator(".assistant-result")).toHaveCount(2, {
    timeout: 25000,
  });
  await expect(page.locator(".assistant-result").last()).toContainText(
    "Applied",
    { timeout: 25000 },
  );
  await page.getByRole("textbox", { name: "Message ApplyMind" }).fill("how many companies i applied only");
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(page.locator(".assistant-result")).toHaveCount(3, { timeout: 25000 });
  await expect(page.locator(".assistant-result").last()).toHaveText("2");
  await page.getByRole("textbox", { name: "Message ApplyMind" }).fill("name them");
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(page.locator(".assistant-result")).toHaveCount(4, { timeout: 25000 });
  const namesReply = page.locator(".assistant-result").last();
  await expect(namesReply.getByRole("listitem")).toHaveText(["Amazon", "Google"]);
  await expect(namesReply.locator(".response-card")).toHaveCount(0);
  await page.getByRole("textbox", { name: "Message ApplyMind" }).fill("sabse pehle kis company me apply kiya tha");
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(page.locator(".assistant-result")).toHaveCount(5, { timeout: 25000 });
  await expect(page.locator(".assistant-result").last()).toContainText("earliest recorded application was at Google");
  await expect(page.locator(".assistant-result").last()).not.toContainText("Application save ho gayi");
  await page.screenshot({
    path: "test-results/chat-desktop.png",
    fullPage: true,
  });
  await page.getByRole("link", { name: "Dashboard", exact: true }).click();
  await expect(page.getByText("Recent applications")).toBeVisible();
  await page.screenshot({
    path: "test-results/dashboard-desktop.png",
    fullPage: true,
  });
  await page.setViewportSize({ width: 768, height: 1024 });
  await expect(page.getByRole("button", { name: "Open navigation" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy();
  await page.screenshot({path:"test-results/dashboard-tablet.png",fullPage:true});
  await page.setViewportSize({ width: 393, height: 852 });
  await expect(
    page.getByRole("button", { name: "Open navigation" }),
  ).toBeVisible();
  await page.screenshot({
    path: "test-results/dashboard-mobile.png",
    fullPage: true,
  });
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
  await page.getByRole("button", { name: "Toggle theme" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  for (const [path, heading] of [
    ["/applications", "Applications"],
    ["/analytics", "Analytics"],
    ["/calendar", "Calendar"],
    ["/reminders", "Reminders"],
  ]) {
    await page.goto(path);
    await expect(
      page.getByRole("heading", { name: heading, exact: true }),
    ).toBeVisible();
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    ).toBeTruthy();
    await page.screenshot({
      path: "test-results/" + heading.toLowerCase() + "-mobile.png",
      fullPage: true,
    });
  }
  await page.getByRole("button", { name: "Open navigation" }).click();
  await page.getByRole("link", { name: "AI Assistant", exact: true }).click();
  await expect(
    page.getByRole("textbox", { name: "Message ApplyMind" }),
  ).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= innerWidth,
    ),
  ).toBeTruthy();
  await page.screenshot({
    path: "test-results/chat-mobile.png",
    fullPage: true,
  });
  await page.getByRole("button", { name: "Profile and settings" }).click();
  await page.getByRole("button", { name: "Profile settings", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Settings", exact: true }),
  ).toBeVisible();
  await page.screenshot({
    path: "test-results/settings-mobile.png",
    fullPage: true,
  });
  await page
    .getByRole("button", { name: "Sign out", exact: true })
    .last()
    .click();
  await expect(
    page.getByRole("heading", { name: "Welcome back", exact: true }),
  ).toBeVisible();
  expect(errors).toEqual([]);
});

test("CSV, details, confirmations and session history", async ({ page }) => {
  await page.goto("/register");
  await page.getByLabel("Full name").fill("Import Learner");
  await page
    .getByLabel("Email address")
    .fill("import-" + Date.now() + "@example.com");
  await page
    .getByLabel("Password", { exact: true })
    .fill("Browser-test-password-123");
  await page.getByRole("button", { name: "Create account" }).click();
  await page.getByRole("link", { name: "Applications", exact: true }).click();
  await page
    .locator("input[type=file]")
    .setInputFiles({
      name: "applications.csv",
      mimeType: "text/csv",
      buffer: Buffer.from(
        "company_name,job_role,location\nAdobe,Developer,Delhi\n",
      ),
    });
  await expect(page.getByRole("link", { name: /Adobe/ })).toBeVisible();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Export", exact: true }).click();
  expect((await download).suggestedFilename()).toBe("applications.csv");
  await page.getByRole("link", { name: /Adobe/ }).click();
  await expect(
    page.getByRole("heading", { name: "Adobe", exact: true }),
  ).toBeVisible();
  await page.screenshot({
    path: "test-results/application-details-desktop.png",
    fullPage: true,
  });
  await page.getByRole("link", { name: "AI Assistant", exact: true }).click();
  await page
    .getByRole("textbox", { name: "Message ApplyMind" })
    .fill("Delete Adobe");
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(
    page.getByRole("button", { name: "Confirm", exact: true }),
  ).toBeVisible({ timeout: 25000 });
  await page.getByRole("button", { name: "Cancel", exact: true }).click();
  await expect(
    page.getByRole("button", { name: "Confirm", exact: true }),
  ).toHaveCount(0);
  await page.reload();
  await page
    .getByRole("button", { name: "New conversation", exact: true })
    .click();
  await expect(page.locator(".messages")).toContainText("Delete Adobe");
  await page.getByRole("link", { name: "Applications", exact: true }).click();
  await page.getByRole("button", { name: "Delete Adobe" }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page
    .getByRole("button", { name: "Delete application", exact: true })
    .click();
  await expect(page.getByText("No applications found")).toBeVisible();
});
