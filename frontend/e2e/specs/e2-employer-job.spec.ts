import { appendFileSync } from "node:fs";
import { test, expect } from "../support/fixtures.js";
import { authenticatedRequestHeaders } from "../support/auth.js";
import { assertMainReady, assertNoSeriousAxeViolations, navigateInApp } from "../support/assertions.js";

const organizationId = () => {
  const value = process.env.SJSG_E2E_EMPLOYER_ORGANIZATION_ID?.trim();
  if (!value) throw new Error("SJSG_E2E_EMPLOYER_ORGANIZATION_ID is missing.");
  return value;
};

function writeE2Diagnostic(message: string): void {
  if (process.env.SJSG_E2E_DIAGNOSTIC !== "1") return;
  const resultPath = process.env.SJSG_E2E_RESULT_PATH?.trim();
  if (resultPath) appendFileSync(resultPath, `[r10.5-diagnostic] e2_employer ${message}\n`, { encoding: "utf8" });
}

test.describe("@e2 E2 catalog-backed employer job drafting", () => {
  test("employer receives a deterministic catalog suggestion and persists a private draft", async ({ employerPage, employerSession, candidatePage, candidateSession }) => {
    let suggestionCsrf = false;
    let createCsrf = false;
    let catalogRequestIssued = false;
    let catalogResponseStatus = "not_received";
    let createRequestIssued = false;
    let createResponseStatus = "not_received";
    employerPage.on("request", (request) => {
      const pathname = new URL(request.url()).pathname;
      if (request.method() === "GET" && pathname === "/catalog/occupations") {
        catalogRequestIssued = true;
      }
      if (request.method() !== "POST") return;
      const csrfPresent = Boolean(request.headers()["x-csrf-token"]);
      if (pathname.endsWith("/job-draft-suggestions")) suggestionCsrf = csrfPresent;
      if (pathname.endsWith("/job-drafts")) {
        createCsrf = csrfPresent;
        createRequestIssued = true;
      }
    });
    employerPage.on("response", (response) => {
      if (response.request().method() === "GET" && new URL(response.url()).pathname === "/catalog/occupations") {
        catalogResponseStatus = String(response.status());
      }
    });

    await navigateInApp(employerPage, "/employer-jobs");
    await assertMainReady(employerPage);
    // Register before opening the editor: openCreateEditor dispatches the
    // catalog request immediately after the click and the response may arrive
    // before a listener registered afterward can observe it.
    const catalogResponse = employerPage.waitForResponse((response) => (
      response.request().method() === "GET"
      && new URL(response.url()).pathname === "/catalog/occupations"
    ));
    await employerPage.getByRole("button", { name: "Create private draft" }).click();
    const dialog = employerPage.getByRole("dialog", { name: "Create private job draft" });
    await expect(dialog).toBeVisible();
    try {
      const response = await catalogResponse;
      catalogResponseStatus = String(response.status());
      expect(response.status()).toBe(200);
    } catch (error) {
      writeE2Diagnostic(`catalog_request initiated=${catalogRequestIssued} status=${catalogResponseStatus}`);
      throw error;
    }
    writeE2Diagnostic(`catalog_request initiated=${catalogRequestIssued} status=${catalogResponseStatus}`);
    const roleSelect = dialog.getByRole("combobox", { name: "Catalog role (optional)" });
    await expect(roleSelect).toBeEnabled();
    await dialog.getByLabel("Custom skills (comma-separated)").fill("Accessibility");
    await roleSelect.click();
    const roleOption = employerPage.getByRole("option").filter({ hasNotText: "No catalog role" }).first();
    await expect(roleOption).toBeVisible();
    const suggestionResponse = employerPage.waitForResponse((response) => (
      response.request().method() === "POST"
      && new URL(response.url()).pathname.endsWith("/job-draft-suggestions")
    ));
    await roleOption.click();
    expect((await suggestionResponse).status()).toBe(200);
    await expect(dialog.getByText(/Suggested required skills:/)).toBeVisible();
    await expect(dialog.getByLabel("Job title")).toHaveValue(/.+/);
    await expect(dialog.getByLabel("Description")).toHaveValue(/approved catalog role/i);
    const expectedTitle = await dialog.getByLabel("Job title").inputValue();
    const expectedDescription = await dialog.getByLabel("Description").inputValue();

    const createResponse = employerPage.waitForResponse((response) => (
      response.request().method() === "POST"
      && new URL(response.url()).pathname.endsWith("/job-drafts")
    ));
    await dialog.getByRole("button", { name: "Save revision" }).click();
    const createdResponse = await createResponse.catch((error) => {
      writeE2Diagnostic(`draft_create initiated=${createRequestIssued} status=${createResponseStatus} schema_valid=false`);
      throw error;
    });
    createResponseStatus = String(createdResponse.status());
    expect(createdResponse.status()).toBe(201);
    const created = await createdResponse.json() as {
      public_id?: unknown;
      title?: unknown;
      description?: unknown;
      catalog_occupation_key?: unknown;
      required_skill_keys?: unknown;
      preferred_skill_keys?: unknown;
      custom_skills?: unknown;
    };
    expect(typeof created.public_id).toBe("string");
    expect(String(created.public_id)).toMatch(/^[0-9a-f-]{36}$/i);
    expect(created.title).toBe(expectedTitle);
    expect(created.description).toBe(expectedDescription);
    expect(typeof created.catalog_occupation_key).toBe("string");
    expect(Array.isArray(created.required_skill_keys)).toBe(true);
    expect(Array.isArray(created.preferred_skill_keys)).toBe(true);
    expect(created.custom_skills).toEqual(expect.arrayContaining(["Accessibility"]));
    writeE2Diagnostic(`draft_create initiated=${createRequestIssued} status=${createResponseStatus} schema_valid=${Boolean(created.public_id && created.title && created.description && created.catalog_occupation_key)}`);

    // The confirmation is emitted only after the server-backed workspace reload
    // completes; this guards against a transient success message masking a lost
    // draft or a stale tenant response.
    await expect(employerPage.getByRole("status").filter({ hasText: "Job draft created. It is not publicly visible." })).toBeVisible();
    const draftResponse = await employerPage.request.get(
      `http://127.0.0.1:8000/organizations/${organizationId()}/job-drafts`,
      { headers: authenticatedRequestHeaders(employerSession) },
    );
    expect(draftResponse.status()).toBe(200);
    const persistedDrafts = await draftResponse.json() as Array<Record<string, unknown>>;
    const persisted = persistedDrafts.find((draft) => draft.public_id === created.public_id);
    expect(persisted).toBeTruthy();
    expect(persisted?.title).toBe(expectedTitle);
    expect(persisted?.description).toBe(expectedDescription);
    expect(persisted?.custom_skills).toEqual(expect.arrayContaining(["Accessibility"]));
    writeE2Diagnostic(`draft_persistence found=${Boolean(persisted)} private=${Boolean(persisted && persisted.public_id === created.public_id)} ui_alert_count=${await employerPage.getByRole("alert").count()}`);
    const draftCard = employerPage.getByRole("region", { name: `${expectedTitle} job draft` }).filter({ hasText: expectedDescription }).first();
    await expect(draftCard).toContainText("Private draft");

    // A private draft has no public publication and must not leak through the
    // candidate-facing job listing endpoint.
    const publicQuery = new URLSearchParams({ title: expectedTitle, status: "ALL", page_size: "100" });
    const publicResponse = await candidatePage.request.get(
      `http://127.0.0.1:8000/jobs/?${publicQuery.toString()}`,
      { headers: authenticatedRequestHeaders(candidateSession) },
    );
    expect(publicResponse.status()).toBe(200);
    const publicPayload = await publicResponse.json() as { jobs?: Array<Record<string, unknown>> };
    expect(Array.isArray(publicPayload.jobs)).toBe(true);
    expect(publicPayload.jobs?.some((job) => job.title === expectedTitle)).toBe(false);

    await employerPage.reload();
    await assertMainReady(employerPage);
    const persistedCard = employerPage.getByRole("region", { name: `${expectedTitle} job draft` }).filter({ hasText: expectedDescription }).first();
    await expect(persistedCard).toBeVisible();
    await expect(persistedCard).toContainText("Private draft");
    writeE2Diagnostic(`draft_reload card_visible=${(await persistedCard.count()) > 0} success_notice=${(await employerPage.getByRole("status").count()) > 0}`);
    expect(suggestionCsrf).toBe(true);
    expect(createCsrf).toBe(true);
    await assertNoSeriousAxeViolations(employerPage);
  });

  test("candidate cannot read employer drafts across the tenant boundary", async ({ candidatePage, candidateSession }) => {
    await expect(candidatePage).toHaveURL((url) => url.pathname === "/");
    await expect(candidatePage.locator("main")).toBeVisible();
    const response = await candidatePage.request.get(
      `http://127.0.0.1:8000/organizations/${organizationId()}/job-drafts`,
      { headers: authenticatedRequestHeaders(candidateSession) },
    );
    const body = await response.text();
    writeE2Diagnostic(`candidate_job_drafts status=${response.status()} authenticated=true body_sensitive=${/legal|resume|draft/i.test(body)}`);
    expect(response.status()).toBe(403);
    const bodyDisclosesSensitiveData = /legal|resume|draft/i.test(body);
    expect(bodyDisclosesSensitiveData).toBe(false);
  });
});
