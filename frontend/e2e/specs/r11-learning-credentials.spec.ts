import { test, expect } from "../support/fixtures.js";
import type { Locator, Page } from "@playwright/test";
import { assertMainReady, assertNoSeriousAxeViolations, navigateInApp } from "../support/assertions.js";
import { installR11Diagnostics } from "../support/r11Diagnostics.js";

async function openCredentials(page: Page): Promise<void> {
  // Candidate pages are worker-scoped. Reloading an already-open credentials
  // route clears dialogs and starts a fresh server-authorized list request;
  // it does not reuse a prior test's DOM or selected credential state.
  if (new URL(page.url()).pathname === "/credentials") await page.reload();
  else await navigateInApp(page, "/credentials");
  await assertMainReady(page);
}

test.describe("R11 learning and credential acceptance", () => {
  test("server-ranked recommendations expose safe metadata and bounded pagination", async ({ candidatePage }) => {
    const diagnostics = await installR11Diagnostics(candidatePage);
    let panel: Locator | undefined;
    try {
      await navigateInApp(candidatePage, "/learning");
      await assertMainReady(candidatePage);
      panel = candidatePage.getByRole("region", { name: "Curated recommendations" });
      await expect(panel).toBeVisible();
      await expect(panel.getByText(/Server-ranked resources for the missing skills/i)).toBeVisible();

      const items = panel.getByTestId("learning-recommendation-item");
      await expect(items).not.toHaveCount(0);
      const metadata = panel.getByText(/^Learning: (?:FREE|PAID|UNKNOWN) · Certificate: (?:FREE|PAID|UNKNOWN)$/);
      await expect(metadata).toHaveCount(await items.count());
      for (const item of await items.all()) {
        await expect(item).not.toContainText(/premium|commission|hiring signal/i);
      }
      await expect(panel.getByText(/Recommendations never use premium, commission or hiring signals\./i)).toBeVisible();

      const links = panel.locator("a[target='_blank']");
      for (const link of await links.all()) {
        await expect(link).toHaveAttribute("rel", /noopener/);
        await expect(link).toHaveAttribute("href", /^https:\/\//);
      }
      const next = panel.getByRole("button", { name: /Next recommendation page/i });
      if (await next.isVisible()) {
        const before = await panel.locator("a[target='_blank']").allTextContents();
        await next.click();
        await expect(panel.getByRole("status").or(panel.getByRole("button", { name: /Next recommendation page/i }))).toBeVisible();
        const after = await panel.locator("a[target='_blank']").allTextContents();
        expect(after).not.toEqual(before);
      }
    } finally {
      await diagnostics.flush(panel);
    }
  });

  test("candidate credential surface is owner-scoped and accurately labels review state", async ({ candidatePage }) => {
    const diagnostics = await installR11Diagnostics(candidatePage);
    try {
      await openCredentials(candidatePage);
      await expect(candidatePage.getByRole("heading", { name: "My credentials" })).toBeVisible();
      await expect(candidatePage.getByText(/without exposing them to employers/i)).toBeVisible();

      const cards = candidatePage.locator("article");
      await expect(cards.filter({ hasText: "R11 Synthetic Python Credential" })).toHaveCount(1);
      for (const card of await cards.all()) {
        await expect(card).toContainText(/SELF REPORTED|PENDING REVIEW|VERIFIED MANUAL|REJECTED|EXPIRED|REVOKED|WITHDRAWN/i);
        await expect(card).not.toContainText(/issuer-confirmed/i);
      }
      const detail = cards.filter({ hasText: "R11 Synthetic Python Credential" }).getByRole("button", { name: "View details" });
      await expect(detail).toHaveCount(1);
      await detail.click();
      const dialog = candidatePage.getByRole("dialog", { name: "Credential details" });
      await expect(dialog).toBeVisible();
      await expect(dialog).toContainText(/Verification mode:/i);
      await expect(dialog).not.toContainText(/issuer-confirmed/i);
      await assertNoSeriousAxeViolations(candidatePage);
    } finally {
      // The candidate page is worker-scoped. Close the details dialog so the
      // next test does not inherit an inert/aria-hidden credential card tree.
      const detailsDialog = candidatePage.getByRole("dialog", { name: "Credential details" });
      if (await detailsDialog.isVisible()) {
        await detailsDialog.getByRole("button", { name: "Close", exact: true }).click();
        await expect(detailsDialog).toBeHidden();
      }
      await diagnostics.flush();
    }
  });

  test("credential lifecycle controls expose only server-authorized next actions", async ({ candidatePage }) => {
    const diagnostics = await installR11Diagnostics(candidatePage);
    try {
      await openCredentials(candidatePage);
      await expect(candidatePage.locator("article").filter({ hasText: "R11 Synthetic Python Credential" })).toHaveCount(1);
      const cards = candidatePage.locator("article");
      const syntheticCard = cards.filter({ hasText: "R11 Synthetic Python Credential" });
      await expect(syntheticCard).toHaveCount(1);
      await expect(syntheticCard).toBeVisible();
      for (const card of await cards.all()) {
        await expect(card).toBeVisible();
        const text = (await card.innerText()).toUpperCase();
        if (text.includes("SELF REPORTED")) {
          await expect(card.getByRole("button", { name: "Correct claim", exact: true })).toHaveCount(1);
          await expect(card.getByRole("button", { name: "Request review", exact: true })).toHaveCount(1);
          await expect(card.getByRole("button", { name: "Withdraw", exact: true })).toHaveCount(1);
          await expect(card.getByRole("button", { name: "Resubmit", exact: true })).toHaveCount(0);
        } else if (text.includes("REJECTED") || text.includes("EXPIRED") || text.includes("REVOKED") || text.includes("WITHDRAWN")) {
          await expect(card.getByRole("button", { name: "Resubmit", exact: true })).toHaveCount(1);
          await expect(card.getByRole("button", { name: "Correct claim", exact: true })).toHaveCount(0);
          await expect(card.getByRole("button", { name: "Request review", exact: true })).toHaveCount(0);
          await expect(card.getByRole("button", { name: "Withdraw", exact: true })).toHaveCount(0);
        } else if (text.includes("VERIFIED MANUAL")) {
          await expect(card).toContainText("NOT CONFIRMED");
          await expect(card.getByRole("button", { name: "Withdraw", exact: true })).toHaveCount(1);
          await expect(card.getByRole("button", { name: "Correct claim", exact: true })).toHaveCount(0);
          await expect(card.getByRole("button", { name: "Request review", exact: true })).toHaveCount(0);
          await expect(card.getByRole("button", { name: "Resubmit", exact: true })).toHaveCount(0);
        } else if (text.includes("PENDING REVIEW")) {
          await expect(card).toContainText("NOT VERIFIED YET");
          await expect(card.getByRole("button", { name: "Withdraw", exact: true })).toHaveCount(1);
          await expect(card.getByRole("button", { name: "Correct claim", exact: true })).toHaveCount(0);
          await expect(card.getByRole("button", { name: "Request review", exact: true })).toHaveCount(0);
          await expect(card.getByRole("button", { name: "Resubmit", exact: true })).toHaveCount(0);
        }
      }
      await expect(candidatePage.getByText(/employers/i)).toBeVisible();
    } finally {
      await diagnostics.flush();
    }
  });

  test("candidate mutation dialogs preserve bounded fields and command semantics", async ({ candidatePage }) => {
    const diagnostics = await installR11Diagnostics(candidatePage);
    try {
      await openCredentials(candidatePage);
      await expect(candidatePage.locator("article").filter({ hasText: "R11 Synthetic Python Credential" })).toHaveCount(1);
      const add = candidatePage.getByRole("button", { name: "Add credential claim", exact: true });
      await add.click();
      const editor = candidatePage.getByRole("dialog", { name: /Add credential claim/i });
      await expect(editor).toBeVisible();
      await expect(editor.getByLabel("Credential title")).toHaveAttribute("maxlength", "200");
      await expect(editor.getByLabel("Issuer")).toHaveAttribute("maxlength", "200");
      await expect(editor.getByLabel("Evidence URL (approved HTTPS only)")).toHaveAttribute("maxlength", "500");
      // CredentialEditor intentionally uses the bounded generic submit label
      // "Save" for create, correction and resubmission.  Keep this exact
      // semantic control check aligned with the rendered JSX rather than
      // inventing a label that the API-backed dialog does not expose.
      const save = editor.getByRole("button", { name: "Save", exact: true });
      await expect(save).toBeVisible();
      await expect(save).toBeEnabled();
      await editor.getByRole("button", { name: "Cancel", exact: true }).click();

      const selfReported = candidatePage.locator("article").filter({ hasText: "SELF REPORTED" });
      await expect(selfReported).toHaveCount(1);
      await selfReported.getByRole("button", { name: "Request review", exact: true }).click();
      const review = candidatePage.getByRole("dialog", { name: "Request manual review" });
      await expect(review).toBeVisible();
      const requestReview = review.getByRole("button", { name: "Request review", exact: true });
      await expect(requestReview).toBeVisible();
      await expect(requestReview).toBeEnabled();
      await review.getByRole("button", { name: "Cancel", exact: true }).click();
    } finally {
      try {
        // Flush before cleanup so a failed assertion still records the
        // sanitized dialog type and submit-control state that was rendered.
        await diagnostics.flush();
      } finally {
        const openDialog = candidatePage.getByRole("dialog");
        if (await openDialog.isVisible()) {
          const cancel = openDialog.getByRole("button", { name: "Cancel", exact: true });
          if (await cancel.isVisible()) {
            await cancel.click();
            await expect(openDialog).toBeHidden();
          }
        }
      }
    }
  });

  test("admin review surface remains explicit and guarded by recent TOTP", async ({ adminPage }) => {
    const diagnostics = await installR11Diagnostics(adminPage);
    try {
      await navigateInApp(adminPage, "/admin");
      await assertMainReady(adminPage);
      const reviewTab = adminPage.getByRole("tab", { name: "Credential review", exact: true });
      await expect(reviewTab).toBeVisible();
      await reviewTab.click();
      await expect(reviewTab).toHaveAttribute("aria-selected", "true");
      const panel = adminPage.getByRole("tabpanel", { name: "Credential review", exact: true });
      await expect(panel).toBeVisible();
      await expect(panel.getByRole("heading", { name: "Credential manual review", exact: true })).toBeVisible();
      await expect(panel).toContainText(/active administrator with recent TOTP/i);
      await expect(panel).toContainText(/Issuer-confirmed verification and automatic credential creation remain disabled/i);
      await expect(panel.getByRole("button", { name: "Review claim", exact: true })).toBeVisible();
      await expect(panel.getByRole("button", { name: "Review claim", exact: true })).toBeDisabled();
      await expect(panel.getByRole("button", { name: "Expire or revoke", exact: true })).toBeDisabled();
    } finally {
      await diagnostics.flush();
    }
  });
});
