import { test, expect } from "../support/fixtures.js";
import {
  assertMainReady,
  assertNoPageOverflow,
  assertNoSeriousAxeViolations,
  navigateInApp,
} from "../support/assertions.js";

const viewports = [
  { width: 320, height: 800 },
  { width: 768, height: 900 },
  { width: 1280, height: 900 },
] as const;

test("@smoke candidate shell is responsive, keyboard reachable, and announces routes", async ({ candidatePage }) => {
  for (const viewport of viewports) {
    await candidatePage.setViewportSize(viewport);
    await navigateInApp(candidatePage, "/dashboard");
    await assertMainReady(candidatePage);
    await assertNoPageOverflow(candidatePage);
    const profileButton = candidatePage.getByRole("button", { name: /^Open profile menu for [A-Za-z]$/ });
    await expect(profileButton).toHaveCount(1);
    await expect(profileButton).toHaveAccessibleName(/^Open profile menu for [A-Za-z]$/);

    if (viewport.width < 900) {
      const menuButton = candidatePage.getByRole("button", { name: "Open navigation menu" });
      await menuButton.focus();
      await candidatePage.keyboard.press("Enter");
      const mobile = candidatePage.getByRole("navigation", { name: "Candidate mobile navigation" });
      await expect(mobile).toBeVisible();
      await expect(mobile.getByRole("link", { name: "Dashboard" })).toHaveAttribute("aria-current", "page");
      for (const label of ["Dashboard", "Upload Resume", "Resume History", "Jobs & Target", "Company Preparation", "Roadmap", "Learning", "Career GPS", "Analytics", "Mock Interview", "Coding Practice", "Applications", "Employer Organizations", "Employer Jobs", "Recruitment Workspace", "Profile", "MFA Security"]) {
        const destination = mobile.getByRole("link", { name: label });
        await destination.scrollIntoViewIfNeeded();
        await destination.focus();
        await expect(destination).toBeFocused();
      }
      await candidatePage.keyboard.press("Escape");
      await expect(menuButton).toBeFocused();
    } else {
      const desktop = candidatePage.getByRole("navigation", { name: "Candidate navigation" });
      await expect(desktop).toBeVisible();
      await expect(desktop.getByRole("link", { name: "Dashboard" })).toHaveAttribute("aria-current", "page");
    }
  }

  await candidatePage.setViewportSize({ width: 320, height: 800 });
  await navigateInApp(candidatePage, "/");
  await candidatePage.reload({ waitUntil: "load" });
  await assertMainReady(candidatePage);
  await candidatePage.keyboard.press("Tab");
  const skipLink = candidatePage.getByRole("link", { name: "Skip to main content" });
  await expect(skipLink).toBeFocused();
  await candidatePage.keyboard.press("Enter");
  await expect(candidatePage.locator("main")).toBeFocused();

  await candidatePage.getByRole("button", { name: "Open navigation menu" }).click();
  await candidatePage.getByRole("navigation", { name: "Candidate mobile navigation" })
    .getByRole("link", { name: "Learning" }).click();
  await expect(candidatePage).toHaveURL(/\/learning$/);
  await expect(candidatePage.locator("main")).toBeFocused();
  const routeAnnouncement = candidatePage.locator(
    '[role="status"][aria-live="polite"][aria-atomic="true"]',
  );
  await expect(routeAnnouncement).toHaveText("Learning page loaded");
});

test("candidate direct routes, themes, 200 percent layout simulation, and landmarks remain accessible", async ({ candidatePage }) => {
  const routes = [
    "/", "/dashboard", "/upload", "/history", "/jobs", "/companies",
    "/roadmap", "/learning", "/career-gps", "/analytics", "/interviews",
    "/coding-practice", "/applications", "/employer-jobs", "/employer-recruitment", "/profile", "/security/mfa",
  ];
  await candidatePage.setViewportSize({ width: 1280, height: 900 });
  for (const route of routes) {
    await navigateInApp(candidatePage, route);
    await assertMainReady(candidatePage);
    await assertNoPageOverflow(candidatePage);
    await expect(candidatePage.locator("header")).toBeVisible();
    await expect(candidatePage.locator("main")).toBeVisible();
    const unsafeExternalLinks = await candidatePage.locator('a[target="_blank"]').evaluateAll((links) => (
      links.filter((link) => {
        const relationship = new Set((link.getAttribute("rel") ?? "").split(/\s+/));
        return !relationship.has("noopener") || !relationship.has("noreferrer");
      }).length
    ));
    expect(unsafeExternalLinks, `${route} must not expose an unsafe external tab`).toBe(0);
  }

  await navigateInApp(candidatePage, "/analytics");
  await assertMainReady(candidatePage);
  await expect.poll(() => candidatePage.locator("table caption").count()).toBeGreaterThan(0);
  await expect(candidatePage.locator("table caption").first()).toContainText("chart data");

  await navigateInApp(candidatePage, "/");
  await assertNoSeriousAxeViolations(candidatePage);
  const lightBackground = await candidatePage.locator("body").evaluate((element) => getComputedStyle(element).backgroundColor);
  await candidatePage.getByRole("button", { name: "Switch to dark mode" }).click();
  await expect(candidatePage.getByRole("button", { name: "Switch to light mode" })).toBeVisible();
  const darkBackground = await candidatePage.locator("body").evaluate((element) => getComputedStyle(element).backgroundColor);
  expect(darkBackground).not.toBe(lightBackground);
  await assertNoSeriousAxeViolations(candidatePage);

  // At 200% browser zoom, a 1280px display exposes a 640px CSS viewport.
  await candidatePage.setViewportSize({ width: 640, height: 450 });
  await assertNoPageOverflow(candidatePage);
  await expect(candidatePage.getByRole("button", { name: "Open navigation menu" })).toBeVisible();
});

test("administrator tabs are named, uniquely associated, keyboard reachable, and responsive", async ({ adminPage }) => {
  for (const viewport of viewports) {
    await adminPage.setViewportSize(viewport);
    await navigateInApp(adminPage, "/admin");
    await assertMainReady(adminPage);
    await assertNoPageOverflow(adminPage);
    const tabs = adminPage.getByRole("tablist", { name: "Administrator dashboard sections" });
    await expect(tabs).toBeVisible();
    const allTabs = tabs.getByRole("tab");
    const expectedTabs = [
      { name: "Overview", id: "admin-tab-overview", panel: "admin-tabpanel-overview" },
      { name: "Users", id: "admin-tab-users", panel: "admin-tabpanel-users" },
      { name: "Companies", id: "admin-tab-companies", panel: "admin-tabpanel-companies" },
      { name: "Jobs", id: "admin-tab-jobs", panel: "admin-tabpanel-jobs" },
      { name: "Credential review", id: "admin-tab-credential-review", panel: "admin-tabpanel-credential-review" },
      { name: "Payment reconciliation", id: "admin-tab-reconciliation", panel: "admin-tabpanel-reconciliation" },
      { name: "Audit log", id: "admin-tab-audit-log", panel: "admin-tabpanel-audit-log" },
    ] as const;
    await expect(allTabs).toHaveCount(expectedTabs.length);
    const ids = await allTabs.evaluateAll((items) => items.map((item) => item.id));
    expect(new Set(ids).size).toBe(expectedTabs.length);
    const renderedTabs = await allTabs.all();
    for (const [index, expected] of expectedTabs.entries()) {
      const tab = renderedTabs[index];
      await expect(tab).toHaveAccessibleName(expected.name);
      await expect(tab).toHaveAttribute("id", expected.id);
      await expect(tab).toHaveAttribute("aria-controls", expected.panel);
      if (index === 0) await tab.focus();
      if (index > 0) await adminPage.keyboard.press("ArrowRight");
      await expect(tab).toBeFocused();
      await adminPage.keyboard.press("Enter");
      await expect(tab).toHaveAttribute("aria-selected", "true");
      const panel = adminPage.locator(`#${expected.panel}`);
      await expect(panel).toHaveAttribute("role", "tabpanel");
      await expect(panel).toHaveAttribute("aria-labelledby", expected.id);
      await expect(panel).toBeVisible();
    }
    const auditTab = adminPage.getByRole("tab", { name: "Audit log", exact: true });
    await expect(auditTab).toHaveAttribute("aria-selected", "true");
    await auditTab.scrollIntoViewIfNeeded();
    const auditBounds = await auditTab.boundingBox();
    expect(auditBounds).not.toBeNull();
    expect(auditBounds!.x).toBeGreaterThanOrEqual(0);
    expect(auditBounds!.x + auditBounds!.width).toBeLessThanOrEqual(viewport.width + 1);
    await expect(adminPage.getByRole("tabpanel").getByRole("heading", { name: "Admin audit log" })).toBeVisible();

    if (viewport.width < 900) {
      const menuButton = adminPage.getByRole("button", { name: "Open navigation menu" });
      await menuButton.click();
      const mobile = adminPage.getByRole("navigation", { name: "Administrator mobile navigation" });
      for (const label of ["Admin Dashboard", "Profile", "MFA Security"]) {
        const destination = mobile.getByRole("link", { name: label });
        await destination.scrollIntoViewIfNeeded();
        await destination.focus();
        await expect(destination).toBeFocused();
      }
      await adminPage.keyboard.press("Escape");
      await expect(menuButton).toBeFocused();
    } else {
      await expect(adminPage.getByRole("navigation", { name: "Administrator navigation" })).toBeVisible();
    }
  }
  await assertNoSeriousAxeViolations(adminPage);
});
