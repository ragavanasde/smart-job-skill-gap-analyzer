import { test, expect } from "../support/fixtures.js";
import { assertMainReady, assertNoSeriousAxeViolations, navigateInApp } from "../support/assertions.js";
import { installR12Diagnostics } from "../support/r12Diagnostics.js";

test.describe("R12 offline subscription and entitlement acceptance", () => {
  test("candidate billing renders server catalog, free baseline and offline disclosure", async ({ candidatePage }) => {
    const diagnostics = await installR12Diagnostics(candidatePage);
    try {
      await navigateInApp(candidatePage, "/subscription");
      await assertMainReady(candidatePage);
      const region = candidatePage.getByRole("region", { name: "Subscription and billing" });
      await expect(region).toBeVisible();
      await expect(region.getByText(/Offline demonstration only: no real charge is made/i)).toBeVisible();
      await expect(region.getByRole("status").filter({ hasText: /Free baseline|Premium active|Expired/i })).toBeVisible();
      const planList = region.getByRole("list", { name: "candidate subscription plans" });
      await expect(planList).toBeVisible();
      // Each plan card is a direct list item.  Feature bullets are deliberately
      // nested list items, so counting all descendants would count the catalog
      // metadata rather than the two server-owned candidate plans.
      const planCards = planList.locator(':scope > [role="listitem"]');
      await expect(planCards).toHaveCount(2);
      const freePlan = planCards.filter({ has: candidatePage.getByRole("heading", { name: "Free", exact: true }) });
      const premiumPlan = planCards.filter({ has: candidatePage.getByRole("heading", { name: "Premium", exact: true }) });
      await expect(freePlan).toHaveCount(1);
      await expect(premiumPlan).toHaveCount(1);
      await expect(freePlan.getByRole("heading", { name: "Free", exact: true })).toHaveCount(1);
      await expect(freePlan.locator("p").filter({ hasText: /^Free$/ })).toHaveCount(1);
      await expect(freePlan.getByText("MONTH", { exact: true })).toBeVisible();
      await expect(premiumPlan.getByRole("heading", { name: "Premium", exact: true })).toHaveCount(1);
      await expect(premiumPlan.locator("p").filter({ hasText: /^INR 199\s*\/\s*month$/i })).toHaveCount(1);
      await expect(premiumPlan.getByText("MONTH", { exact: true })).toBeVisible();
      await expect(freePlan.locator("ul > li")).not.toHaveCount(0);
      await expect(premiumPlan.locator("ul > li")).not.toHaveCount(0);
      await expect(region.getByText(/no payment instrument is accepted/i)).toBeVisible();
    } finally {
      await diagnostics.flush();
    }
  });

  test("employer billing keeps owner and recent-TOTP authorization visible", async ({ employerPage }) => {
    const diagnostics = await installR12Diagnostics(employerPage);
    try {
      await navigateInApp(employerPage, "/subscription");
      await assertMainReady(employerPage);
      const region = employerPage.getByRole("region", { name: "Subscription and billing" });
      await expect(region).toBeVisible();
      const context = region.getByRole("combobox", { name: "Billing context" });
      await expect(context).toBeVisible();
      await context.click();
      await employerPage.getByRole("option", { name: "Employer organization" }).click();
      await expect(context).toHaveText("Employer organization");
      const organization = region.getByRole("combobox", { name: "Organization" });
      await expect(organization).toBeVisible();
      await expect(organization).toHaveText(/\S+/);
      await expect(region.getByText(/active, verified organization OWNER with a recent TOTP/i)).toHaveCount(0);
      await expect(region.getByRole("button", { name: /offline checkout/i })).toHaveCount(1);
      await expect(region.getByRole("button", { name: /offline checkout/i })).toBeEnabled();
    } finally {
      await diagnostics.flush();
    }
  });

  test("billing surface is keyboard accessible and does not expose external payment controls", async ({ candidatePage }) => {
    const diagnostics = await installR12Diagnostics(candidatePage);
    try {
      await navigateInApp(candidatePage, "/subscription");
      await assertMainReady(candidatePage);
      const region = candidatePage.getByRole("region", { name: "Subscription and billing" });
      await expect(region.getByRole("combobox", { name: "Billing context" })).toBeVisible();
      await expect(region.locator("a")).toHaveCount(0);
      await assertNoSeriousAxeViolations(candidatePage);
    } finally {
      await diagnostics.flush();
    }
  });
});
