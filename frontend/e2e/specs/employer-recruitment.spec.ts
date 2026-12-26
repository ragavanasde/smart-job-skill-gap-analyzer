import type { Page } from "@playwright/test";
import { appendFileSync } from "node:fs";
import { test, expect } from "../support/fixtures.js";
import { assertMainReady, assertNoSeriousAxeViolations, navigateInApp } from "../support/assertions.js";

type BrowserFailureClassification = {
  outcome: "intentional_abort" | "transport_failure" | "unexpected_cancellation";
  failureClass: "browser_abort" | "browser_timeout" | "browser_network" | "browser_unknown";
};

function classifyBrowserFailure(errorText: string): BrowserFailureClassification {
  const failure = errorText.toLowerCase();
  if (/aborted|canceled|cancelled/.test(failure)) {
    return { outcome: "intentional_abort", failureClass: "browser_abort" };
  }
  if (/timeout|timed out/.test(failure)) {
    return { outcome: "transport_failure", failureClass: "browser_timeout" };
  }
  if (/failed|reset|closed|refused|dns|network|connection/.test(failure)) {
    return { outcome: "transport_failure", failureClass: "browser_network" };
  }
  return { outcome: "unexpected_cancellation", failureClass: "browser_unknown" };
}

async function installEmployerWorkspaceDiagnostics(page: Page): Promise<void> {
  if (process.env.SJSG_E2E_DIAGNOSTIC !== "1") return;
  const expectedOrganizationId = process.env.SJSG_E2E_EMPLOYER_ORGANIZATION_ID?.trim() ?? "";
  const resultPath = process.env.SJSG_E2E_RESULT_PATH?.trim();
  let draftRequestInitiated = false;
  let draftResponseObserved = false;
  let draftRequestFailed = false;
  let recruitmentListRequestInitiated = false;
  let recruitmentListResponseObserved = false;
  let recruitmentListRequestFailed = false;
  let recruitmentDetailRequestInitiated = false;
  let recruitmentDetailResponseObserved = false;
  let recruitmentDetailRequestFailed = false;
  let flushed = false;
  const emit = (message: string) => {
    const line = `[r10.5-diagnostic] ${message}`;
    process.stdout.write(`${line}\n`);
    if (resultPath) appendFileSync(resultPath, `${line}\n`, { encoding: "utf8" });
  };
  await page.exposeFunction("__sjsgSensitiveRequestDiagnostic", (scope: string, outcome: string) => {
    if (!/^recruitment_(?:list|detail)$/.test(scope)) return;
    if (!/^(?:intentional_abort|unexpected_cancellation|stale_generation_rejection)$/.test(outcome)) return;
    emit(`${scope} ${outcome}`);
  });
  const installSensitiveDiagnosticListener = () => {
    const runtime = window as typeof window & {
      __SJSG_E2E_DIAGNOSTIC__?: boolean;
      __sjsgSensitiveDiagnosticInstalled?: boolean;
      __sjsgSensitiveRequestDiagnostic?: (scope: string, outcome: string) => Promise<void>;
    };
    runtime.__SJSG_E2E_DIAGNOSTIC__ = true;
    if (runtime.__sjsgSensitiveDiagnosticInstalled) return;
    runtime.__sjsgSensitiveDiagnosticInstalled = true;
    window.addEventListener("sjsg-sensitive-request-diagnostic", (event) => {
      const detail = (event as CustomEvent<{ scope?: unknown; outcome?: unknown }>).detail;
      if (typeof detail?.scope !== "string" || typeof detail.outcome !== "string") return;
      void runtime.__sjsgSensitiveRequestDiagnostic?.(detail.scope, detail.outcome);
    });
  };
  await page.addInitScript(installSensitiveDiagnosticListener);
  await page.evaluate(installSensitiveDiagnosticListener);
  const flush = () => {
    if (flushed) return;
    flushed = true;
    if (!draftRequestFailed && !draftResponseObserved) {
      if (draftRequestInitiated) emit("job_drafts request_initiated_without_response");
      else emit("job_drafts request_not_initiated");
    }
    if (!recruitmentListRequestFailed && !recruitmentListResponseObserved) {
      if (recruitmentListRequestInitiated) emit("recruitment_list request_initiated_without_response");
      else emit("recruitment_list request_not_initiated");
    }
    if (!recruitmentDetailRequestFailed && !recruitmentDetailResponseObserved) {
      if (recruitmentDetailRequestInitiated) emit("recruitment_detail request_initiated_without_response");
      else emit("recruitment_detail request_not_initiated");
    }
  };
  const matchingPath = (url: string) => {
    const pathname = new URL(url).pathname;
    return {
      pathname,
      organizationMatch: pathname === "/organizations",
      draftsMatch: /^\/organizations\/([^/]+)\/job-drafts$/.exec(pathname),
      recruitmentListMatch: /^\/organizations\/([^/]+)\/recruitment\/applicants$/.exec(pathname),
      recruitmentDetailMatch: /^\/organizations\/([^/]+)\/recruitment\/applicants\/([^/]+)$/.exec(pathname),
    };
  };
  page.on("request", (request) => {
    if (request.method() !== "GET") return;
    const match = matchingPath(request.url());
    if (!match.organizationMatch && !match.draftsMatch && !match.recruitmentListMatch && !match.recruitmentDetailMatch) return;
    if (match.draftsMatch) draftRequestInitiated = true;
    if (match.recruitmentListMatch) recruitmentListRequestInitiated = true;
    if (match.recruitmentDetailMatch) recruitmentDetailRequestInitiated = true;
  });
  page.on("requestfailed", (request) => {
    if (request.method() !== "GET") return;
    const match = matchingPath(request.url());
    if (!match.organizationMatch && !match.draftsMatch && !match.recruitmentListMatch && !match.recruitmentDetailMatch) return;
    if (match.draftsMatch) {
      draftRequestFailed = true;
      emit("job_drafts request_failed");
    }
    if (match.recruitmentListMatch) {
      recruitmentListRequestFailed = true;
      const classification = classifyBrowserFailure(request.failure()?.errorText ?? "");
      emit(`recruitment_list ${classification.outcome} failure_class=${classification.failureClass}`);
    }
    if (match.recruitmentDetailMatch) {
      recruitmentDetailRequestFailed = true;
      const classification = classifyBrowserFailure(request.failure()?.errorText ?? "");
      emit(`recruitment_detail ${classification.outcome} failure_class=${classification.failureClass}`);
    }
  });
  page.on("response", async (response) => {
    const request = response.request();
    if (request.method() !== "GET") return;
    const { organizationMatch, draftsMatch, recruitmentListMatch, recruitmentDetailMatch } = matchingPath(response.url());
    if (!organizationMatch && !draftsMatch && !recruitmentListMatch && !recruitmentDetailMatch) {
      const pathname = new URL(response.url()).pathname;
      if (pathname.includes("/job-drafts")) emit("job_drafts unmatched_response");
      if (pathname.includes("/recruitment/applicants")) emit("recruitment unmatched_response");
      return;
    }
    if (draftsMatch) draftResponseObserved = true;
    if (recruitmentListMatch) recruitmentListResponseObserved = true;
    if (recruitmentDetailMatch) recruitmentDetailResponseObserved = true;
    let payload: unknown = null;
    let parseOutcome: "ok" | "unavailable" = "unavailable";
    try {
      payload = await response.json();
      parseOutcome = "ok";
    } catch {
      // Report only parse availability; never include a response body.
    }
    const items = Array.isArray(payload)
      ? payload
      : typeof payload === "object" && payload !== null && "items" in payload && Array.isArray(payload.items)
        ? payload.items
        : [];
    if (organizationMatch) {
      const syntheticOrganizationMatch = expectedOrganizationId
        ? items.some((item) => typeof item === "object" && item !== null && "public_id" in item && item.public_id === expectedOrganizationId)
        : false;
      emit(`organizations status=${response.status()} parse=${parseOutcome} item_count=${items.length} synthetic_org_match=${syntheticOrganizationMatch}`);
      return;
    }
    if (draftsMatch) {
      const selectedSyntheticOrganizationMatch = Boolean(expectedOrganizationId && draftsMatch[1] === expectedOrganizationId);
      const expectedTitlePresent = items.some((item) => typeof item === "object" && item !== null && "title" in item && item.title === "R10 Synthetic Backend Engineer");
      emit(`job_drafts status=${response.status()} parse=${parseOutcome} selected_synthetic_org_match=${selectedSyntheticOrganizationMatch} item_count=${items.length} expected_title_present=${expectedTitlePresent}`);
      return;
    }
    if (recruitmentListMatch) {
      const selectedSyntheticOrganizationMatch = Boolean(expectedOrganizationId && recruitmentListMatch[1] === expectedOrganizationId);
      const expectedTitlePresent = items.some((item) => typeof item === "object" && item !== null && "job_title" in item && item.job_title === "R10 Synthetic Backend Engineer");
      const outcome = response.status() >= 400 ? "http_failure" : "response";
      emit(`recruitment_list status=${response.status()} outcome=${outcome} parse=${parseOutcome} selected_synthetic_org_match=${selectedSyntheticOrganizationMatch} item_count=${items.length} expected_title_present=${expectedTitlePresent}`);
      return;
    }
    if (recruitmentDetailMatch) {
      const expectedTitlePresent = typeof payload === "object" && payload !== null && "job_title" in payload && payload.job_title === "R10 Synthetic Backend Engineer";
      const outcome = response.status() >= 400 ? "http_failure" : "response";
      emit(`recruitment_detail status=${response.status()} outcome=${outcome} parse=${parseOutcome} expected_title_present=${expectedTitlePresent}`);
    }
  });
  page.on("close", flush);
}

test.describe.serial("R10 employer recruitment", () => {
  test("candidate gives explicit bounded consent to the real isolated backend", async ({ candidatePage }) => {
    await navigateInApp(candidatePage, "/jobs");
    await assertMainReady(candidatePage);
    const jobCard = candidatePage.getByRole("heading", { name: "R10 Synthetic Backend Engineer" }).locator("xpath=ancestor::*[contains(@class,'MuiCard-root')]");
    await expect(jobCard).toBeVisible();
    await expect(jobCard.getByText("R10 Isolated Employer")).toBeVisible();
    await jobCard.getByRole("button", { name: "Apply with consent" }).click();
    const dialog = candidatePage.getByRole("dialog", { name: /Apply to R10 Isolated Employer/i });
    await expect(dialog.getByText(/separate from your private application tracker/i)).toBeVisible();
    const consent = dialog.getByRole("checkbox", { name: /affirmatively consent/i });
    await expect(consent).not.toBeChecked();
    await consent.check();
    const submitted = candidatePage.waitForResponse((response) => (
      response.request().method() === "POST"
      && new URL(response.url()).pathname === "/job-submissions"
    ));
    await dialog.getByRole("button", { name: "Consent and submit" }).click();
    expect((await submitted).ok()).toBe(true);
    const consentNotice = candidatePage.getByRole("alert").filter({
      hasText: /^Consented employer submission recorded\.$/,
    });
    await expect(consentNotice).toHaveCount(1);
    await expect(consentNotice).toBeVisible();

    const resumeCard = candidatePage.getByRole("heading", { name: "R10 Synthetic Platform Engineer" }).locator("xpath=ancestor::*[contains(@class,'MuiCard-root')]");
    await resumeCard.getByRole("button", { name: "Apply with consent" }).click();
    const resumeDialog = candidatePage.getByRole("dialog", { name: /Apply to R10 Isolated Employer/i });
    await resumeDialog.getByLabel("Application material").click();
    await candidatePage.getByRole("option", { name: /One selected resume/i }).click();
    await resumeDialog.getByLabel("Owned resume").click();
    await candidatePage.getByRole("option", { name: "r7-isolated-synthetic-resume.pdf" }).click();
    await resumeDialog.getByRole("checkbox", { name: /affirmatively consent/i }).check();
    const resumeSubmitted = candidatePage.waitForResponse((response) => (
      response.request().method() === "POST"
      && new URL(response.url()).pathname === "/job-submissions"
    ));
    await resumeDialog.getByRole("button", { name: "Consent and submit" }).click();
    expect((await resumeSubmitted).ok()).toBe(true);

    await navigateInApp(candidatePage, "/applications");
    const submissionPanel = candidatePage.getByRole("region", { name: "Employer submissions" });
    await expect(submissionPanel.getByRole("heading", { name: "Employer submissions" })).toBeVisible();
    await expect(submissionPanel.getByRole("heading", { name: "R10 Synthetic Backend Engineer" })).toBeVisible();
    await expect(submissionPanel.getByRole("heading", { name: "R10 Synthetic Platform Engineer" })).toBeVisible();
    const boundedReceipt = submissionPanel.getByRole("heading", { name: "R10 Synthetic Backend Engineer" }).locator("xpath=ancestor::*[contains(@class,'MuiCard-root')]");
    await expect(boundedReceipt.getByRole("button", { name: "Withdraw employer submission" })).toBeVisible();
    await boundedReceipt.getByRole("button", { name: "Withdraw employer submission" }).click();
    const withdrawalDialog = candidatePage.getByRole("dialog", { name: "Withdraw employer submission?" });
    const withdrawalWarning = withdrawalDialog.getByRole("alert").filter({
      hasText: /^Withdrawal immediately revokes future disclosure and interview-link access after commit\. Minimal consent and integrity evidence remains\.$/,
    });
    await expect(withdrawalWarning).toHaveCount(1);
    await expect(withdrawalWarning).toBeVisible();
    await candidatePage.getByRole("button", { name: "Keep active" }).click();
    await assertNoSeriousAxeViolations(candidatePage);
  });

  test("authorized employer uses real tenant job and applicant read boundaries", async ({ employerPage }) => {
    await installEmployerWorkspaceDiagnostics(employerPage);
    await navigateInApp(employerPage, "/employer-jobs");
    await assertMainReady(employerPage);
    await expect(employerPage.getByRole("heading", { name: "Employer jobs" })).toBeVisible();
    await expect(employerPage.getByRole("heading", { name: "R10 Synthetic Backend Engineer" })).toBeVisible();
    const backendJob = employerPage.getByRole("region", { name: "R10 Synthetic Backend Engineer job draft" });
    await expect(backendJob.getByText("Publication: PUBLISHED", { exact: true })).toBeVisible();

    await navigateInApp(employerPage, "/employer-recruitment");
    await assertMainReady(employerPage);
    const boundedApplicant = employerPage.getByRole("heading", { name: "R10 Synthetic Backend Engineer" }).locator("xpath=ancestor::*[contains(@class,'MuiCard-root')]");
    await boundedApplicant.getByRole("button").click();
    const backendDetail = employerPage.getByRole("region", { name: "R10 Synthetic Backend Engineer" });
    await expect(backendDetail.getByRole("heading", { name: "R10 Synthetic Backend Engineer" })).toBeVisible();
    const accessEvidence = backendDetail.getByRole("alert").filter({
      hasText: /^Access evidence records authorization and release, not proof that any person viewed this content\.$/,
    });
    await expect(accessEvidence).toHaveCount(1);
    await expect(accessEvidence).toBeVisible();
    await expect(backendDetail.getByRole("button", { name: "Download currently authorized resume" })).toHaveCount(0);
    const resumeApplicant = employerPage.getByRole("heading", { name: "R10 Synthetic Platform Engineer" }).locator("xpath=ancestor::*[contains(@class,'MuiCard-root')]");
    await resumeApplicant.getByRole("button").click();
    const resumeDetail = employerPage.getByRole("region", { name: "R10 Synthetic Platform Engineer" });
    await expect(resumeDetail.getByRole("button", { name: "Download currently authorized resume" })).toBeVisible();
    await assertNoSeriousAxeViolations(employerPage);
  });

  test("candidate cannot turn frontend navigation into employer authority", async ({ candidatePage }) => {
    await navigateInApp(candidatePage, "/employer-recruitment");
    const recruitmentPage = candidatePage.getByRole("main");
    const recruitmentDenial = recruitmentPage.getByRole("alert").filter({
      hasText: /^Recruitment authorization changed\. Sensitive applicant data was cleared\.$/,
    });
    const employerDenial = recruitmentPage.getByRole("alert").filter({
      hasText: /^Employer authorization is unavailable\. An active TOTP-authenticated organization membership is required\.$/,
    });
    // Both denials are intentional: the recruitment request is rejected and
    // the page also reports that no employer tenant is available. Exact
    // visible-text filters and the page landmark prevent a stale/global alert
    // from satisfying this security assertion.
    await expect(recruitmentDenial).toHaveCount(1);
    await expect(recruitmentDenial).toBeVisible();
    await expect(employerDenial).toHaveCount(1);
    await expect(employerDenial).toBeVisible();
    await expect(candidatePage.getByText("R7 Isolated Candidate")).toHaveCount(0);
  });
});
