import { test, expect } from "../support/fixtures.js";
import { assertMainReady, assertNoSeriousAxeViolations, navigateInApp } from "../support/assertions.js";
import { emitNotificationOverlayDiagnostics, installR13Diagnostics } from "../support/r13Diagnostics.js";

test.describe("R13 privacy, closure, notification and reconciliation acceptance @r13", () => {
  test("candidate privacy surface exposes bounded export/deletion controls without sensitive artifacts", async ({ candidatePage }) => {
    const diagnostics = await installR13Diagnostics(candidatePage);
    try {
      await navigateInApp(candidatePage, "/privacy");
      await assertMainReady(candidatePage);
      const page = candidatePage.getByRole("heading", { name: "Privacy and data", exact: true });
      await expect(page).toBeVisible();
      await expect(candidatePage.getByRole("button", { name: "Request private export", exact: true })).toBeVisible();
      await expect(candidatePage.getByRole("button", { name: "Request account deletion", exact: true })).toBeVisible();
      await expect(candidatePage.getByText(/never include credentials, payment instruments or raw provider secrets/i)).toBeVisible();
      await expect(candidatePage.locator("main")).not.toContainText(/BEGIN (?:PRIVATE|SECRET)|password=|token=/i);
    } finally {
      await diagnostics.flush();
    }
  });

  test("employer closure is owner-scoped and requires explicit confirmation before mutation", async ({ employerPage }) => {
    const diagnostics = await installR13Diagnostics(employerPage);
    try {
      await navigateInApp(employerPage, "/employer-organizations");
      await assertMainReady(employerPage);
      const close = employerPage.getByRole("button", { name: "Close organization", exact: true });
      await expect(close).toBeVisible();
      await close.click();
      const dialog = employerPage.getByRole("dialog", { name: "Close organization", exact: true });
      await expect(dialog).toBeVisible();
      await expect(dialog).toContainText(/immediately disables employer access, publication and current disclosures/i);
      await expect(dialog.getByRole("button", { name: "Confirm organization closure", exact: true })).toBeVisible();
      await dialog.getByRole("button", { name: "Cancel", exact: true }).click();
      await expect(dialog).toBeHidden();
    } finally {
      await diagnostics.flush();
    }
  });

  test("recipient-scoped notifications disclose only allowlisted in-app messages", async ({ candidatePage }) => {
    const diagnostics = await installR13Diagnostics(candidatePage);
    const syntheticNotifications = Array.from({ length: 100 }, (_, index) => ({
      public_id: `00000000-0000-4000-8000-${String(index + 1).padStart(12, "0")}`,
      notification_kind: "SECURITY",
      template_code: "SECURITY_NOTICE",
      parameters: { reason_code: "synthetic" },
      state: "UNREAD",
      created_at: "2026-12-24T00:00:00Z",
      expires_at: null,
    }));
    try {
      await navigateInApp(candidatePage, "/");
      await assertMainReady(candidatePage);
      const notificationsButton = candidatePage.getByRole("button", { name: /^Notifications(?:, .+ unread)?$/ });
      await expect(notificationsButton).toHaveCount(1);
      await expect(notificationsButton).toHaveAccessibleName("Notifications, 0 unread");
      let visibleCount = 0;
      let interceptedRequests = 0;
      let responseMode: "success" | "error" = "success";
      let holdResponse = false;
      let releaseHeldResponse: () => void = () => { throw new Error("notification response gate was not initialized"); };
      let resolveResponseGate: () => void = () => undefined;
      let responseGate = Promise.resolve();
      await candidatePage.route("**/notifications**", async (route) => {
        const requestUrl = new URL(route.request().url());
        if (route.request().method() !== "GET" || !requestUrl.pathname.endsWith("/notifications")) {
          await route.continue();
          return;
        }
        interceptedRequests += 1;
        if (holdResponse) {
          resolveResponseGate();
          await new Promise<void>((resolve) => { releaseHeldResponse = resolve; });
        }
        if (responseMode === "error") {
          await route.fulfill({
            status: 503,
            contentType: "application/json",
            body: JSON.stringify({ detail: "synthetic notification failure" }),
          });
          return;
        }
        await route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({
            items: syntheticNotifications.slice(0, visibleCount),
            next_cursor: null,
          }),
        });
      });
      const region = candidatePage.getByRole("region", { name: "Notifications" });
      for (const [index, [count, expectedLabel]] of [[0, [0, "Notifications, 0 unread"]], [1, [1, "Notifications, 1 unread"]], [2, [10, "Notifications, 10 unread"]], [3, [99, "Notifications, 99 unread"]], [4, [100, "Notifications, 99+ unread"]]] as const) {
        visibleCount = count;
        const response = candidatePage.waitForResponse((candidate) => {
          const responseUrl = new URL(candidate.url());
          return candidate.request().method() === "GET" && responseUrl.pathname.endsWith("/notifications");
        });
        await notificationsButton.click();
        const observed = await response;
        expect(observed.status()).toBe(200);
        expect(interceptedRequests).toBe(index + 1);
        // MUI Popover uses a modal overlay and can aria-hide the application
        // shell while it is open. Validate the visible panel first, then close
        // it through supported keyboard interaction before asserting the
        // trigger's accessible name and focus restoration.
        await emitNotificationOverlayDiagnostics(candidatePage, `open_${count}`);
        await expect(region).toBeVisible();
        if (count === 0) await expect(region.getByRole("status")).toBeVisible();
        else await expect(region.getByRole("list", { name: "Active notifications" })).toBeVisible();
        await expect(region).not.toContainText(/password|secret|resume|payment instrument|evidence url/i);
        await candidatePage.keyboard.press("Escape");
        await expect(region).toBeHidden();
        await emitNotificationOverlayDiagnostics(candidatePage, `closed_${count}`);
        await expect(notificationsButton).toBeVisible();
        await expect(notificationsButton).toHaveAccessibleName(expectedLabel);
        await expect(notificationsButton).toBeFocused();
      }
      visibleCount = 0;
      holdResponse = true;
      responseGate = new Promise<void>((resolve) => { resolveResponseGate = resolve; });
      const loadingResponse = candidatePage.waitForResponse((candidate) => {
        const responseUrl = new URL(candidate.url());
        return candidate.request().method() === "GET" && responseUrl.pathname.endsWith("/notifications");
      });
      await notificationsButton.click();
      await responseGate;
      await expect(region.getByRole("progressbar", { name: "Loading notifications" })).toBeVisible();
      holdResponse = false;
      releaseHeldResponse();
      const loadingObserved = await loadingResponse;
      expect(loadingObserved.status()).toBe(200);
      expect(interceptedRequests).toBe(6);
      await expect(region.getByRole("status")).toBeVisible();
      await candidatePage.keyboard.press("Escape");
      await expect(region).toBeHidden();

      responseMode = "error";
      const errorResponse = candidatePage.waitForResponse((candidate) => {
        const responseUrl = new URL(candidate.url());
        return candidate.request().method() === "GET" && responseUrl.pathname.endsWith("/notifications");
      });
      await notificationsButton.click();
      const errorObserved = await errorResponse;
      expect(errorObserved.status()).toBe(503);
      expect(interceptedRequests).toBe(7);
      await expect(region.getByRole("alert")).toContainText("Notifications could not be loaded.");
      await candidatePage.keyboard.press("Escape");
      await expect(region).toBeHidden();

      responseMode = "success";
      visibleCount = 0;
      const recoveryResponse = candidatePage.waitForResponse((candidate) => {
        const responseUrl = new URL(candidate.url());
        return candidate.request().method() === "GET" && responseUrl.pathname.endsWith("/notifications");
      });
      await notificationsButton.click();
      const recoveryObserved = await recoveryResponse;
      expect(recoveryObserved.status()).toBe(200);
      expect(interceptedRequests).toBe(8);
      await expect(region.getByRole("status")).toBeVisible();
      await candidatePage.keyboard.press("Escape");
      await expect(region).toBeHidden();
      await expect(notificationsButton).toHaveAccessibleName("Notifications, 0 unread");
    } finally {
      await candidatePage.unroute("**/notifications**");
      await diagnostics.flush();
    }
  });

  test("administrator reconciliation surface is accessible and exposes no unauthorised mutation to empty evidence", async ({ adminPage }) => {
    const diagnostics = await installR13Diagnostics(adminPage);
    try {
      await navigateInApp(adminPage, "/admin");
      await assertMainReady(adminPage);
      await adminPage.getByRole("tab", { name: "Payment reconciliation", exact: true }).click();
      const panel = adminPage.getByRole("tabpanel", { name: "Payment reconciliation", exact: true });
      await expect(panel).toBeVisible();
      await expect(panel.getByText(/Offline review records actor-attributed evidence only/i)).toBeVisible();
      await expect(panel.getByText(/No reconciliation-required payment evidence|Payment event \d+/i)).toBeVisible();
      await assertNoSeriousAxeViolations(adminPage);
    } finally {
      await diagnostics.flush();
    }
  });
});
