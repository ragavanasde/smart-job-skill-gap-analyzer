import { test, expect, assertNoExternalRequests, newGuardedContext } from "../support/fixtures.js";
import { assertNoCredentialStorage, assertNoSeriousAxeViolations, navigateInApp } from "../support/assertions.js";
import { loginThroughUi } from "../support/auth.js";

test("@smoke candidate authentication and role navigation are enforced", async ({ candidatePage }) => {
  await navigateInApp(candidatePage, "/");
  await expect(candidatePage.getByRole("heading", { name: "Candidate overview" })).toBeVisible();
  const navigation = candidatePage.getByRole("navigation", { name: "Candidate navigation" });
  await expect(navigation).toContainText("Resume");
  await expect(navigation).toContainText("Plan & Learn");
  await expect(navigation).toContainText("Applications");
  await expect(candidatePage.getByRole("link", { name: "Admin Dashboard" })).toHaveCount(0);
  await navigateInApp(candidatePage, "/admin", "/");
  await expect(candidatePage).toHaveURL((url) => url.pathname === "/");
  await expect(candidatePage.getByRole("heading", { name: "Candidate overview" })).toBeVisible();
  await assertNoCredentialStorage(candidatePage, [
    process.env.SJSG_E2E_CANDIDATE_EMAIL ?? "",
    process.env.SJSG_E2E_CANDIDATE_PASSWORD ?? "",
    process.env.SJSG_E2E_CANDIDATE_TOTP_SECRET ?? "",
  ]);
});

test("@smoke administrator MFA session, role separation, and protected API denial are enforced", async ({ adminPage }) => {
  await navigateInApp(adminPage, "/admin");
  await expect(adminPage.getByRole("heading", { name: "Admin Dashboard" })).toBeVisible();
  const navigation = adminPage.getByRole("navigation", { name: "Administrator navigation" });
  await expect(navigation).toContainText("Admin Dashboard");
  await expect(navigation).toContainText("MFA Security");
  await expect(navigation).not.toContainText("Upload Resume");

  const candidateResponses: number[] = [];
  adminPage.on("response", (response) => {
    if (new URL(response.url()).pathname === "/dashboard") candidateResponses.push(response.status());
  });
  await navigateInApp(adminPage, "/");
  await expect.poll(() => candidateResponses).toContain(403);
  await assertNoCredentialStorage(adminPage, [
    process.env.SJSG_E2E_ADMIN_EMAIL ?? "",
    process.env.SJSG_E2E_ADMIN_PASSWORD ?? "",
    process.env.SJSG_E2E_ADMIN_TOTP_SECRET ?? "",
  ]);
});

test("logout, expired session, and same-browser account change clear candidate state", async ({ browser, baseURL }) => {
  const { context, violations } = await newGuardedContext(browser, baseURL);
  const page = await context.newPage();
  try {
    await loginThroughUi(page, "candidate");
    await page.goto("/learning");
    await page.getByRole("button", { name: /^Open profile menu for [A-Z]$/ }).click();
    await page.getByRole("menuitem", { name: "Logout" }).click();
    await expect(page).toHaveURL(/\/login$/);
    const candidateKeys = await page.evaluate(() => Object.keys(localStorage).filter((key) => (
      key.includes("learning_plan") || key.includes("workflow")
    )));
    expect(candidateKeys).toEqual([]);

    await loginThroughUi(page, "admin");
    await expect(page.getByRole("navigation", { name: "Administrator navigation" })).toBeVisible();
    await expect(page.getByRole("link", { name: "Learning" })).toHaveCount(0);
    await assertNoCredentialStorage(page);
  } finally {
    await context.close();
    assertNoExternalRequests(violations);
  }

  const second = await newGuardedContext(browser, baseURL);
  const expiringPage = await second.context.newPage();
  try {
    await loginThroughUi(expiringPage, "candidate");
    await second.context.clearCookies();
    await expiringPage.reload();
    await expect(expiringPage).toHaveURL(/\/login$/);
  } finally {
    await second.context.close();
    assertNoExternalRequests(second.violations);
  }
});

test("login surface has no serious automated accessibility violations", async ({ publicPage }) => {
  await publicPage.goto("/login");
  await assertNoSeriousAxeViolations(publicPage);
});
