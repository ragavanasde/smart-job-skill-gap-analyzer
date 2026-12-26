import { test, expect } from "../support/fixtures.js";
import { assertMainReady, assertNoSeriousAxeViolations, navigateInApp } from "../support/assertions.js";

test.describe("@e1 E1 role and skill catalog acceptance", () => {
  test("authenticated candidate discovers provenance-backed roles and the catalog surface is accessible", async ({ candidatePage }) => {
    await navigateInApp(candidatePage, "/catalog");
    await assertMainReady(candidatePage);
    await expect(candidatePage.getByRole("heading", { name: "Role catalog" })).toBeVisible();
    const list = candidatePage.getByRole("list", { name: "Catalog occupations" });
    await expect(list).toBeVisible();
    const cards = list.locator(':scope > [role="listitem"]');
    await expect(cards).toHaveCount(2);
    await expect(cards.first()).toContainText(/Source esco 1\.2\.1/i);
    await expect(cards.nth(1)).toContainText(/Source esco 1\.2\.1/i);
    await expect(list.getByRole("button", { name: "Use as target" })).toHaveCount(2);
    await assertNoSeriousAxeViolations(candidatePage);
  });

  test("selecting a catalog role updates the target and skill-gap workflow", async ({ candidatePage }) => {
    await navigateInApp(candidatePage, "/catalog");
    await assertMainReady(candidatePage);
    const first = candidatePage.getByRole("list", { name: "Catalog occupations" }).locator(':scope > [role="listitem"]').first();
    const selectedOccupation = (await first.getByRole("heading").innerText()).trim();
    expect(selectedOccupation).not.toBe("");
    const targetResponse = candidatePage.waitForResponse((response) => (
      new URL(response.url()).pathname === "/targets/catalog-occupation" && response.request().method() === "POST" && response.status() === 200
    ));
    const roadmapResponse = candidatePage.waitForResponse((response) => (
      new URL(response.url()).pathname === "/targets/active/generate-roadmap" && response.request().method() === "POST" && response.status() === 200
    ));
    await first.getByRole("button", { name: "Use as target" }).click();
    await targetResponse;
    await roadmapResponse;
    await expect(candidatePage).toHaveURL(/\/roadmap$/);
    await expect(candidatePage.getByRole("heading", { name: "Job Match" })).toBeVisible();
    await navigateInApp(candidatePage, "/career-gps");
    await assertMainReady(candidatePage);
    await expect(candidatePage.getByRole("heading", { name: "Career GPS" })).toBeVisible();
    const activeTarget = candidatePage.getByRole("region", { name: "Active target" });
    await expect(activeTarget).toBeVisible();
    await expect(activeTarget).toContainText(selectedOccupation);
    const progressbars = candidatePage.getByRole("progressbar");
    expect(await progressbars.count()).toBeGreaterThan(0);
    const progressLabels = await progressbars.evaluateAll((nodes) => nodes.map((node) => node.getAttribute("aria-label") || node.getAttribute("aria-labelledby") || ""));
    expect(progressLabels.every((label) => /%/.test(label))).toBeTruthy();
    await assertNoSeriousAxeViolations(candidatePage);
  });

  test("catalog loading, empty and error states are explicit and recoverable", async ({ candidatePage }) => {
    let mode: "error" | "empty" | "success" = "error";
    await candidatePage.route("**/catalog/occupations**", async (route) => {
      if (mode === "error") {
        await route.fulfill({ status: 503, contentType: "application/json", body: JSON.stringify({ detail: "Catalog temporarily unavailable." }) });
      } else if (mode === "empty") {
        await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ items: [], total: 0, page: 1, page_size: 25 }) });
      } else {
        await route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify({ items: [{ occupation_key: "esco:e1:software-developer", label: "Software developer", category_key: null, source_key: "esco", source_version: "1.2.1" }], total: 1, page: 1, page_size: 25 }) });
      }
    });
    await navigateInApp(candidatePage, "/catalog");
    await assertMainReady(candidatePage);
    const catalogRegion = candidatePage.getByRole("region", { name: "Role catalog" });
    await expect(catalogRegion).toBeVisible();
    const catalogError = catalogRegion.getByRole("alert");
    await expect(catalogError).toHaveCount(1);
    await expect(catalogError).toContainText("Catalog temporarily unavailable. Please retry.");
    mode = "empty";
    const emptyResponse = candidatePage.waitForResponse((response) => (
      new URL(response.url()).pathname === "/catalog/occupations" && response.request().method() === "GET" && response.status() === 200
    ));
    await catalogError.getByRole("button", { name: "Retry", exact: true }).click();
    await emptyResponse;
    await expect(catalogRegion.getByRole("status")).toContainText("No approved occupations match this search.");
    mode = "success";
    const successResponse = candidatePage.waitForResponse((response) => (
      new URL(response.url()).pathname === "/catalog/occupations" && response.request().method() === "GET" && response.status() === 200
    ));
    await candidatePage.getByRole("button", { name: "Search", exact: true }).click();
    await successResponse;
    await expect(catalogRegion.getByRole("list", { name: "Catalog occupations" }).getByRole("listitem")).toHaveCount(1);
    await expect(catalogRegion.getByText(/Source esco 1\.2\.1/i)).toBeVisible();
  });

  test("catalog routes require authentication and do not leak external navigation", async ({ publicPage }) => {
    const response = await publicPage.request.get("http://127.0.0.1:8000/catalog/occupations");
    expect([401, 403]).toContain(response.status());
    await publicPage.goto("/catalog");
    await expect(publicPage).toHaveURL(/\/login$/);
  });
});
