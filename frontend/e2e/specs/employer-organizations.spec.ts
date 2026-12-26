import { appendFileSync } from "node:fs";
import type { Page } from "@playwright/test";
import { test, expect } from "../support/fixtures.js";
import { assertMainReady, assertNoSeriousAxeViolations, navigateInApp } from "../support/assertions.js";

const organizationsUrl = "http://127.0.0.1:8000/organizations";
const expectedOrganizationRoute = "/employer-organizations";
const emptyOrganizationTitle = "No available employer organization";
const emptyOrganizationDescription = "Your account has no active organization membership. Candidate workflows remain available from the main navigation.";

type OrganizationDiagnostics = { flush: () => Promise<void> };

async function installOrganizationDiagnostics(page: Page): Promise<OrganizationDiagnostics> {
  if (process.env.SJSG_E2E_DIAGNOSTIC !== "1") return { flush: async () => undefined };
  const resultPath = process.env.SJSG_E2E_RESULT_PATH?.trim();
  const initialPath = new URL(page.url()).pathname;
  let requestInitiated = false;
  let responseObserved = false;
  let requestCancelled = false;
  let responseStatus: number | null = null;
  let parseOutcome: "ok" | "unavailable" = "unavailable";
  let authorizedOrganizationCount: number | null = null;
  let authClassification = "unknown";
  let redirected = false;
  let flushed = false;
  let responseProcessing: Promise<void> | null = null;

  const emit = (message: string) => {
    const line = `[r10.5-diagnostic] employer_organizations ${message}`;
    process.stdout.write(`${line}\n`);
    if (resultPath) appendFileSync(resultPath, `${line}\n`, { encoding: "utf8" });
  };
  const pathOf = (url: string) => new URL(url).pathname;

  page.on("framenavigated", (frame) => {
    if (frame !== page.mainFrame()) return;
    const pathname = pathOf(frame.url());
    if (pathname !== expectedOrganizationRoute && pathname !== initialPath) redirected = true;
  });
  page.on("request", (request) => {
    if (request.method() === "GET" && pathOf(request.url()) === "/organizations") requestInitiated = true;
  });
  page.on("requestfailed", (request) => {
    if (request.method() !== "GET" || pathOf(request.url()) !== "/organizations") return;
    const failure = (request.failure()?.errorText ?? "").toLowerCase();
    requestCancelled = /aborted|canceled|cancelled/.test(failure);
  });
  page.on("response", (response) => {
    const request = response.request();
    if (request.method() !== "GET" || pathOf(response.url()) !== "/organizations") return;
    responseProcessing = (async () => {
      responseObserved = true;
      responseStatus = response.status();
      authClassification = responseStatus === 200
        ? "authenticated_mfa_accepted"
        : responseStatus === 401
          ? "unauthenticated"
          : responseStatus === 403
            ? "authenticated_mfa_denied"
            : "organization_api_error";
      try {
        const payload: unknown = await response.json();
        parseOutcome = "ok";
        authorizedOrganizationCount = Array.isArray(payload) ? payload.length : null;
      } catch {
        parseOutcome = "unavailable";
      }
    })();
  });

  const flush = async () => {
    if (flushed) return;
    flushed = true;
    if (responseProcessing) await responseProcessing;
    const routeReached = pathOf(page.url()) === expectedOrganizationRoute;
    const main = page.getByRole("main");
    const mainPresent = (await main.count()) > 0;
    const loading = (await page.getByRole("status").filter({ hasText: /Loading employer organizations/i }).count()) > 0;
    const expectedHeadingMatch = (await page.getByRole("heading", { name: emptyOrganizationTitle, exact: true }).count()) > 0;
    const expectedTextPresent = (await page.getByText(emptyOrganizationDescription, { exact: true }).count()) > 0;
    const headingRolePresent = expectedHeadingMatch;
    const emptyTextWithoutHeadingRole = expectedTextPresent && !headingRolePresent;
    const populated = (await page.getByText(/^Your role:/).count()) > 0;
    const alertTexts = await main.getByRole("alert").allTextContents();
    const alertIds = new Set<string>();
    for (const text of alertTexts) {
      if (text.includes("Employer organization access requires an active TOTP-authenticated session.")) alertIds.add("totp_session_denied");
      else if (text.includes("This organization is suspended. Tenant operations are disabled.")) alertIds.add("organization_suspended");
      else if (text.includes("Verification is")) alertIds.add("verification_state");
      else alertIds.add("other_allowlisted_alert");
    }
    const error = alertIds.has("totp_session_denied") || alertIds.has("other_allowlisted_alert");
    const uiBranch = error ? "error" : loading ? "loading" : expectedHeadingMatch || expectedTextPresent ? "empty" : populated ? "populated" : "unknown";
    emit([
      `expected_route_reached=${routeReached}`,
      `main_present=${mainPresent}`,
      `auth_class=${authClassification}`,
      `organization_request_initiated=${requestInitiated}`,
      `organization_response_observed=${responseObserved}`,
      `organization_status=${responseStatus ?? "unknown"}`,
      `json_parse=${parseOutcome}`,
      `authorized_organization_count=${authorizedOrganizationCount ?? "unknown"}`,
      `ui_branch=${uiBranch}`,
      `loading=${loading}`,
      `empty=${uiBranch === "empty"}`,
      `error=${error}`,
      `populated=${populated}`,
      `heading_role_present=${headingRolePresent}`,
      `expected_heading_text_match=${expectedHeadingMatch}`,
      `empty_text_without_heading_role=${emptyTextWithoutHeadingRole}`,
      `alert_count=${alertTexts.length}`,
      `alert_ids=${[...alertIds].sort().join(",") || "none"}`,
      `redirected=${redirected || !routeReached}`,
      `request_cancelled=${requestCancelled}`,
    ].join(" "));
  };
  return { flush };
}

test("candidate-only account receives a non-disclosing employer access state", async ({ candidatePage }) => {
  const diagnostics = await installOrganizationDiagnostics(candidatePage);
  try {
    const organizationsResponse = candidatePage.waitForResponse((response) => (
      response.request().method() === "GET"
      && new URL(response.url()).pathname === "/organizations"
    ));
    await navigateInApp(candidatePage, "/employer-organizations");
    await assertMainReady(candidatePage);
    expect((await organizationsResponse).status()).toBe(403);
    const employerDenial = candidatePage.getByRole("main").getByRole("alert").filter({
      hasText: /Employer organization access requires an active TOTP-authenticated session\./,
    });
    await expect(employerDenial).toHaveCount(1);
    await expect(employerDenial).toBeVisible();
    await expect(candidatePage.getByRole("heading", { name: "No available employer organization" })).toHaveCount(0);
    await expect(candidatePage.getByText(/legal identifier/i)).toHaveCount(0);
    await expect(candidatePage.getByRole("link", { name: "Applications" })).toBeVisible();
  } finally {
    await diagnostics.flush();
  }
});

test("organization profile presents suspended and revoked states without legal identity", async ({ candidatePage }) => {
  const publicId = "53e392bc-a905-4ec3-8ae3-e173bc690f81";
  // The candidate page is worker-scoped and the preceding test leaves this
  // route mounted. Move away so returning below remounts the page and issues
  // the request that this presentation-only synthetic response must satisfy.
  await navigateInApp(candidatePage, "/");
  let syntheticResponseServed = false;
  await candidatePage.route(organizationsUrl, async (route) => {
    expect(route.request().method()).toBe("GET");
    syntheticResponseServed = true;
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify([{
        public_id: publicId,
        display_name: "Synthetic Browser Organization",
        lifecycle_status: "SUSPENDED",
        verification_status: "REVOKED",
        role: "OWNER",
      }]),
    });
  });
  try {
    await navigateInApp(candidatePage, "/employer-organizations");
    await expect.poll(() => syntheticResponseServed).toBe(true);
    await expect(candidatePage.getByRole("heading", { name: "Synthetic Browser Organization" })).toBeVisible();
    await expect(candidatePage.getByText("Lifecycle: SUSPENDED")).toBeVisible();
    await expect(candidatePage.getByText("Verification: REVOKED")).toBeVisible();
    const lifecycleDenial = candidatePage.getByRole("main").getByRole("alert").filter({
      hasText: /^This organization is suspended\. Tenant operations are disabled\.$/,
    });
    await expect(lifecycleDenial).toHaveCount(1);
    await expect(lifecycleDenial).toBeVisible();
    await expect(candidatePage.getByRole("heading", { name: "Membership administration" })).toHaveCount(0);
    await expect(candidatePage.getByText(/legal identifier/i)).toHaveCount(0);
    await assertNoSeriousAxeViolations(candidatePage);
  } finally {
    await candidatePage.unroute(organizationsUrl);
  }
});
