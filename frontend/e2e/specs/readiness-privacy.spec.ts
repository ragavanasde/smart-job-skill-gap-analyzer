import { test, expect } from "../support/fixtures.js";
import { assertNoCredentialStorage, navigateInApp } from "../support/assertions.js";

test("readiness disclosure uses a fragment, redacts browser state, and makes invalid tokens indistinguishable", async ({ candidatePage, publicPage }) => {
  await navigateInApp(candidatePage, "/career-gps");
  await candidatePage.getByRole("button", { name: "Share Readiness Card" }).click();
  const dialog = candidatePage.getByRole("dialog", { name: "Share your readiness summary?" });
  for (const disclosure of ["Display name", "Readiness score and learning progress", "Up to five resume skills", "Target role and target company", "Experience points and career path"]) {
    await expect(dialog.getByText(disclosure, { exact: true })).toBeVisible();
  }
  const issuedResponse = candidatePage.waitForResponse((response) => (
    response.request().method() === "POST"
    && new URL(response.url()).pathname === "/career-gps/share-token"
    && response.ok()
  ));
  await dialog.getByRole("button", { name: "Create and copy link" }).click();
  const issued = await (await issuedResponse).json() as { token: string };
  expect(issued.token).toBeTruthy();

  let publicRequestUrl = "";
  let publicReferrer = "";
  let tokenWasSentOnlyInBody = false;
  const observedRequestUrls: string[] = [];
  publicPage.on("request", (request) => {
    observedRequestUrls.push(request.url());
    if (new URL(request.url()).pathname === "/career-gps/readiness-card") {
      publicRequestUrl = request.url();
      publicReferrer = request.headers().referer ?? "";
      const payload = request.postDataJSON() as { token?: unknown } | null;
      tokenWasSentOnlyInBody = payload?.token === issued.token;
    }
  });
  const cardResponse = publicPage.waitForResponse((response) => (
    new URL(response.url()).pathname === "/career-gps/readiness-card"
  ));
  await publicPage.goto(`/readiness-card#${encodeURIComponent(issued.token)}`);
  const response = await cardResponse;
  await expect(publicPage).toHaveURL(/\/readiness-card$/);
  await expect(publicPage.getByRole("heading", { name: "Shared readiness summary" })).toBeVisible();
  expect(publicRequestUrl).not.toContain(issued.token);
  expect(observedRequestUrls.every((url) => !url.includes(issued.token))).toBe(true);
  expect(tokenWasSentOnlyInBody).toBe(true);
  expect(publicReferrer).toBe("");
  expect(response.headers()["cache-control"]).toContain("no-store");
  expect(response.headers()["referrer-policy"]).toBe("no-referrer");
  await assertNoCredentialStorage(publicPage, [issued.token]);

  await publicPage.goto("/readiness-card#unknown-e2e-token-one");
  await expect(publicPage.getByText("This readiness card is unavailable or has expired.")).toBeVisible();
  await publicPage.goto("/readiness-card#unknown-e2e-token-two");
  await expect(publicPage.getByText("This readiness card is unavailable or has expired.")).toBeVisible();
});
