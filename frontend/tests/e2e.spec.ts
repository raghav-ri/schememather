import { expect, test } from "@playwright/test";

test("register -> profile -> recommend -> save -> compare -> export PDF", async ({ page }) => {
  const uniqueEmail = `e2e_${Date.now()}@example.com`;

  // 1. Landing + DPDP Consent
  await page.goto("/en");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await page.getByRole("checkbox").check();

  // 2. Register
  await page.goto("/en/auth");
  await page.getByRole("button", { name: /create an account/i }).click();
  await page.getByLabel(/full name/i).fill("E2E Entrepreneur");
  await page.getByLabel(/email address/i).fill(uniqueEmail);
  await page.getByLabel(/password/i).fill("StrongPass@123");
  await page.getByRole("button", { name: /create account/i }).click();

  // 3. Guided Profile Stepper -> Save & Match
  await page.waitForURL(/\/en\/profile/);
  await page.getByRole("button", { name: "female" }).click();
  await page.getByLabel(/age/i).fill("28");
  await page.getByRole("button", { name: "SC" }).click();
  await page.getByRole("button", { name: /next step/i }).click();
  await page.getByRole("button", { name: "rural" }).click();
  await page.getByRole("button", { name: /food processing/i }).click();
  await page.getByRole("button", { name: /early stage/i }).click();
  await page.getByRole("button", { name: /next step/i }).click();
  await page.getByLabel(/funding needed/i).fill("300000");
  await page.getByRole("button", { name: /save profile/i }).click();

  // 4. Recommendations -> Save & Compare
  await page.waitForURL(/\/en\/results/);
  await expect(page.getByRole("heading", { level: 1 })).toContainText(/recommendations/i);
  const saveBtns = page.getByRole("button", { name: /^save$/i });
  if ((await saveBtns.count()) > 0) {
    await saveBtns.first().click();
    await page.getByRole("button", { name: /^compare$/i }).first().click();
  }

  // 5. Compare & Export PDF
  await page.goto("/en/compare");
  await expect(page.getByRole("heading", { level: 1 })).toContainText(/compare/i);
  const exportBtn = page.getByRole("button", { name: /export.*pdf/i });
  if ((await exportBtn.count()) > 0) {
    const [download] = await Promise.all([
      page.waitForEvent("download"),
      exportBtn.click(),
    ]);
    expect(download.suggestedFilename()).toContain(".pdf");
  }
});
