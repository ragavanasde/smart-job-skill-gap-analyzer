import { appendFileSync } from "node:fs";
import { test, expect } from "../support/fixtures.js";
import { assertMainReady, executionEndpointPattern, navigateInApp } from "../support/assertions.js";

type LearningProgressDiagnostics = {
  flush: () => void;
};

function installLearningProgressDiagnostics(page: import("@playwright/test").Page): LearningProgressDiagnostics {
  if (process.env.SJSG_E2E_DIAGNOSTIC !== "1") return { flush: () => undefined };
  let requestInitiated = false;
  let responseStatus: number | null = null;
  let requestFailed = false;
  let failureClass = "none";
  const isProgressRequest = (url: string) => new URL(url).pathname.startsWith("/learning/progress/");
  page.on("request", (request) => {
    if (request.method() === "PATCH" && isProgressRequest(request.url())) requestInitiated = true;
  });
  page.on("response", (response) => {
    if (response.request().method() === "PATCH" && isProgressRequest(response.url())) responseStatus = response.status();
  });
  page.on("requestfailed", (request) => {
    if (request.method() !== "PATCH" || !isProgressRequest(request.url())) return;
    requestFailed = true;
    const errorText = request.failure()?.errorText?.toLowerCase() ?? "";
    failureClass = /abort|cancel/.test(errorText) ? "cancelled" : "network_failure";
  });
  return {
    flush: () => {
      const outcome = responseStatus === null
        ? (!requestInitiated ? "request_not_initiated" : requestFailed ? failureClass : "request_initiated_without_response")
        : responseStatus >= 400 ? "http_failure" : "none";
      const line = `[r12-diagnostic] learning_progress request_initiated=${requestInitiated} response_status=${responseStatus ?? "unknown"} request_failed=${requestFailed} failure_class=${failureClass}\n`;
      const rendered = line.replace(`failure_class=${failureClass}`, `failure_class=${outcome}`);
      process.stdout.write(rendered);
      const resultPath = process.env.SJSG_E2E_RESULT_PATH?.trim();
      if (resultPath) appendFileSync(resultPath, rendered, { encoding: "utf8" });
    },
  };
}

test("candidate overview preserves Resume to Target to Roadmap to Learning drill-downs", async ({ candidatePage }) => {
  await navigateInApp(candidatePage, "/");
  const activeTarget = candidatePage.waitForResponse((response) => (
    response.request().method() === "GET"
    && new URL(response.url()).pathname === "/targets/active"
    && response.ok()
  ));
  await candidatePage.reload();
  await activeTarget;
  await expect(candidatePage.getByRole("heading", { name: "Candidate overview" })).toBeVisible();
  for (const step of ["Resume", "Target", "Roadmap", "Learning"]) {
    await expect(candidatePage.getByText(step, { exact: true }).first()).toBeVisible();
  }
  await expect(candidatePage.getByRole("link", { name: "Open applications" })).toBeVisible();
  await candidatePage.getByRole("link", { name: "Open Analytics" }).click();
  await expect(candidatePage.getByRole("heading", { name: "Analytics Dashboard" })).toBeVisible();
  await navigateInApp(candidatePage, "/career-gps");
  await expect(candidatePage.getByRole("heading", { name: "Career GPS" })).toBeVisible();
  await navigateInApp(candidatePage, "/upload");
  const upload = candidatePage.locator('input[type="file"]');
  await expect(upload).toHaveAttribute("accept", /pdf/i);
  expect((await upload.getAttribute("accept"))?.toLowerCase()).not.toMatch(/doc/);
});

test("candidate overview exposes distinct loading, error, and empty states", async ({ candidatePage }) => {
  let releaseDashboard!: () => void;
  const delayed = new Promise<void>((resolve) => { releaseDashboard = resolve; });
  await candidatePage.route("http://127.0.0.1:8000/dashboard", async (route) => {
    await delayed;
    await route.fulfill({
      status: 500,
      contentType: "application/json",
      body: JSON.stringify({ detail: "Synthetic browser-test failure" }),
    });
  });
  await navigateInApp(candidatePage, "/dashboard");
  await expect(candidatePage.getByRole("status").filter({ hasText: "Loading your candidate overview" })).toBeVisible();
  releaseDashboard();
  await expect(candidatePage.getByText(/candidate overview is unavailable|Request failed/i)).toBeVisible();
  await expect(candidatePage.getByRole("button", { name: "Retry" })).toBeVisible();
  await candidatePage.unroute("http://127.0.0.1:8000/dashboard");

  await candidatePage.route("http://127.0.0.1:8000/dashboard", (route) => route.fulfill({
    status: 200,
    contentType: "application/json",
    body: JSON.stringify({
      total_applications: 0,
      interviews_completed: 0,
      offer: 0,
      recent: [],
    }),
  }));
  await candidatePage.reload();
  await expect(candidatePage.getByText("No applications have been tracked yet.")).toBeVisible();
  await expect(candidatePage.getByText("Explore detailed resume, learning, application and activity metrics.")).toBeVisible();
  await candidatePage.unroute("http://127.0.0.1:8000/dashboard");
});

test("owned learning progress survives refresh and is restored after verification", async ({ candidatePage }) => {
  const diagnostics = installLearningProgressDiagnostics(candidatePage);
  let title = "";
  try {
    await navigateInApp(candidatePage, "/learning");
    await assertMainReady(candidatePage);
    const start = candidatePage.getByRole("button", { name: "Start", exact: true }).first();
    await expect(start, "synthetic candidate must have an unstarted roadmap topic").toBeVisible();
    await expect(start).toBeEnabled();
    const topic = start.locator("xpath=ancestor::li");
    title = await topic.locator(".MuiListItemText-primary").innerText();
    const saved = candidatePage.waitForResponse((response) => (
      response.request().method() === "PATCH"
      && new URL(response.url()).pathname.startsWith("/learning/progress/")
    ));
    await start.click();
    const savedResponse = await saved;
    expect(savedResponse.status(), "learning progress update must be accepted by the server").toBe(200);
    await candidatePage.reload();
    await assertMainReady(candidatePage);
    const persisted = candidatePage.getByRole("listitem").filter({ hasText: title }).first();
    await expect(persisted.getByRole("button", { name: "Pause", exact: true })).toBeVisible();
  } finally {
    try {
      if (title) {
        const current = candidatePage.getByRole("listitem").filter({ hasText: title }).first();
        const pause = current.getByRole("button", { name: "Pause", exact: true });
        if (await pause.isVisible()) {
          const restored = candidatePage.waitForResponse((response) => (
            response.request().method() === "PATCH"
            && new URL(response.url()).pathname.startsWith("/learning/progress/")
          ));
          await pause.click();
          const restoredResponse = await restored;
          expect(restoredResponse.status(), "learning progress restore must be accepted by the server").toBe(200);
          await expect(current.getByRole("button", { name: "Start", exact: true })).toBeVisible();
        }
      }
    } finally {
      diagnostics.flush();
    }
  }
});

test("application mutation remains on the history surface and is transactionally restorable", async ({ candidatePage }) => {
  await navigateInApp(candidatePage, "/applications");
  await assertMainReady(candidatePage);
  const status = candidatePage.getByRole("combobox", { name: "Current status" }).first();
  await expect(status, "synthetic candidate must have an application fixture").toBeVisible();
  const original = await status.textContent();
  await status.click();
  const options = candidatePage.getByRole("option");
  const labels = await options.allTextContents();
  const replacement = labels.find((label) => label.trim() && label.trim() !== original?.trim());
  expect(replacement).toBeTruthy();
  try {
    const saved = candidatePage.waitForResponse((response) => (
      response.request().method() === "PATCH"
      && /\/applications\/\d+$/.test(new URL(response.url()).pathname)
      && response.ok()
    ));
    await candidatePage.getByRole("option", { name: replacement!, exact: true }).click();
    await saved;
    await expect(candidatePage.getByText("Application stage saved.")).toBeVisible();
  } finally {
    const restoredStatus = candidatePage.getByRole("combobox", { name: "Current status" }).first();
    if (original && await restoredStatus.textContent() !== original) {
      await restoredStatus.click();
      const restored = candidatePage.waitForResponse((response) => (
        response.request().method() === "PATCH"
        && /\/applications\/\d+$/.test(new URL(response.url()).pathname)
        && response.ok()
      ));
      await candidatePage.getByRole("option", { name: original.trim(), exact: true }).click();
      await restored;
    }
  }
});

test("safe-rubric assessment submits deterministic feedback without execution traffic", async ({ candidatePage }) => {
  const forbiddenRequests: string[] = [];
  candidatePage.on("request", (request) => {
    if (executionEndpointPattern.test(new URL(request.url()).pathname)) forbiddenRequests.push(request.url());
  });
  await navigateInApp(candidatePage, "/coding-practice");
  await assertMainReady(candidatePage);
  await expect(candidatePage.locator(".monaco-editor")).toHaveCount(0);
  await expect(candidatePage.getByText("Code is never executed here.")).toBeVisible();
  await expect(candidatePage.getByRole("heading", { name: "Recommended for your target and skill gap" })).toBeVisible();
  await expect(candidatePage.getByText(/^Why recommended:/).first()).toBeVisible();
  const start = candidatePage.getByRole("button", { name: "Start assessment" }).first();
  await expect(start, "curated assessment fixture is required").toBeVisible();
  await start.click();
  await expect(candidatePage.getByText("Examples", { exact: true })).toBeVisible();
  await expect(candidatePage.getByText("Review hints", { exact: true })).toBeVisible();
  const answers = candidatePage.getByRole("textbox", { name: /Written solution for question/i });
  const questionButtons = candidatePage.getByRole("button", { name: /^Question \d+/ });
  const questionCount = await questionButtons.count();
  expect(questionCount).toBeGreaterThan(0);
  const answer = "Use a deterministic algorithm and a hash map data structure, validate edge cases, and keep O(n) time with O(n) space.";
  for (let index = 0; index < questionCount; index += 1) {
    await questionButtons.nth(index).click();
    await answers.fill(answer);
  }
  await candidatePage.route("**/assessments/*/submit", (route) => route.fulfill({
    status: 500,
    contentType: "application/json",
    body: JSON.stringify({ detail: "Synthetic browser-test failure" }),
  }));
  await candidatePage.getByRole("button", { name: "Submit for rubric scoring" }).click();
  await expect(candidatePage.getByText("The assessment could not be submitted. Your written answers remain on this page so you can retry.")).toBeVisible();
  for (let index = 0; index < questionCount; index += 1) {
    await questionButtons.nth(index).click();
    await expect(answers).toHaveValue(answer);
  }
  await candidatePage.unroute("**/assessments/*/submit");
  const submitted = candidatePage.waitForResponse((response) => (
    response.request().method() === "POST"
    && /\/assessments\/\d+\/submit$/.test(new URL(response.url()).pathname)
    && response.ok()
  ));
  await candidatePage.getByRole("button", { name: "Submit for rubric scoring" }).click();
  const result = await (await submitted).json() as { percentage: number; score: string; execution_mode: string };
  expect(result.execution_mode).toBe("safe-rubric");
  const feedback = candidatePage.getByRole("tabpanel", { name: "Assessments" }).getByRole("status");
  await expect(feedback).toContainText(/Assessment (passed|complete)/);
  await expect(feedback).toContainText(`${result.percentage}%`);
  await expect(feedback).toContainText(`${result.score} answers met the stored rubric`);
  await candidatePage.getByRole("tab", { name: "History" }).click();
  await expect(candidatePage.getByRole("heading", { name: "Safe-rubric assessment history" })).toBeVisible();
  await expect(candidatePage.getByText(`${result.percentage}%`, { exact: false }).first()).toBeVisible();
  await expect(candidatePage.getByText("Preserved as read-only evidence. Candidate code execution is no longer available.")).toBeVisible();
  const historicalEvidence = candidatePage.getByRole("heading", { name: "Historical execution attempts" }).locator("xpath=..");
  await expect.poll(() => historicalEvidence.locator(".MuiCard-root").count(), "synthetic fixture must retain historical execution evidence").toBeGreaterThan(0);
  await expect(candidatePage.getByRole("button", { name: /run|execute|delete historical/i })).toHaveCount(0);
  expect(forbiddenRequests).toEqual([]);
});
