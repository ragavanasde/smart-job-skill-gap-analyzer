import { createHmac } from "node:crypto";
import { expect, type Page } from "@playwright/test";

export type TestRole = "candidate" | "admin" | "employer";

export type SessionPayload = { user?: { id?: unknown }; access_token?: string };
export type AuthenticatedSession = {
  role: TestRole;
  userId: number;
  accessToken: string;
};

function requiredSecret(name: string): string {
  const value = process.env[name]?.trim();
  if (!value) throw new Error(`Required secret environment setting ${name} is missing.`);
  return value;
}

const diagnosticRequestPaths = ["/", "/auth/", "/assets/", "/src/"];

function safeDiagnosticPath(url: string): string | null {
  try {
    const pathname = new URL(url).pathname;
    return diagnosticRequestPaths.some((prefix) => pathname === prefix || pathname.startsWith(prefix))
      ? pathname
      : null;
  } catch {
    return null;
  }
}

function sanitizeDiagnosticError(error: Error): string {
  const message = error.message
    .replace(/https?:\/\/[^\s]+/gi, "<url>")
    .replace(/[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}/gi, "<email>")
    .replace(/[A-Za-z0-9_-]{24,}/g, "<redacted>")
    .slice(0, 160);
  return `${error.name || "Error"}:${message}`;
}

async function loginSurfaceDiagnostics(
  page: Page,
  startedAt: number,
  navigationMs: number | null,
  responses: string[],
  failedRequests: string[],
  pageErrors: string[],
): Promise<string> {
  let state = {
    route: "unavailable",
    document: "unavailable",
    form: "unknown",
    bootstrap: "unknown",
    email: "unknown",
    password: "unknown",
  };
  try {
    state = await page.evaluate(() => {
      const form = document.querySelector<HTMLElement>("[data-auth-login-form]");
      const inspect = (selector: string) => {
        const element = document.querySelector<HTMLInputElement>(selector);
        if (!element) return "missing";
        const visible = Boolean(element.offsetWidth || element.offsetHeight || element.getClientRects().length);
        return `${visible ? "visible" : "hidden"}/${element.disabled ? "disabled" : "enabled"}/${element.readOnly ? "readonly" : "editable"}`;
      };
      return {
        route: window.location.pathname,
        document: document.readyState,
        form: form ? "present" : "missing",
        bootstrap: form?.getAttribute("data-auth-bootstrap") || "unknown",
        email: inspect('input[autocomplete="email"]'),
        password: inspect('input[autocomplete="current-password"]'),
      };
    });
  } catch {
    // Keep the original bounded diagnostics when the page itself is no longer
    // evaluable (for example, a navigation crash or closed context).
  }
  return [
    `route=${state.route}`,
    `document=${state.document}`,
    `form=${state.form}`,
    `bootstrap=${state.bootstrap}`,
    `email=${state.email}`,
    `password=${state.password}`,
    `auth_responses=${responses.length ? responses.join(",") : "none"}`,
    `failed_requests=${failedRequests.length ? failedRequests.join(",") : "none"}`,
    `frontend_errors=${pageErrors.length ? pageErrors.join("|") : "none"}`,
    `navigation_ms=${navigationMs ?? "unknown"}`,
    `init_ms=${Date.now() - startedAt}`,
  ].join(" ");
}

async function waitForLoginSurface(page: Page): Promise<void> {
  const startedAt = Date.now();
  const responses: string[] = [];
  const failedRequests: string[] = [];
  const pageErrors: string[] = [];
  let navigationMs: number | null = null;
  const responseListener = (response: import("@playwright/test").Response) => {
    const path = safeDiagnosticPath(response.url());
    if (path?.startsWith("/auth/")) responses.push(`${response.request().method()} ${path}=${response.status()}`);
  };
  const requestFailedListener = (request: import("@playwright/test").Request) => {
    const path = safeDiagnosticPath(request.url());
    if (path) failedRequests.push(`${request.method()} ${path}=failed`);
  };
  const pageErrorListener = (error: Error) => pageErrors.push(sanitizeDiagnosticError(error));
  page.on("response", responseListener);
  page.on("requestfailed", requestFailedListener);
  page.on("pageerror", pageErrorListener);
  try {
    const navigationStartedAt = Date.now();
    await page.goto("/login", { waitUntil: "domcontentloaded" });
    navigationMs = Date.now() - navigationStartedAt;
    await page.waitForFunction(
      () => document.querySelector('[data-auth-login-form][data-auth-bootstrap="ready"]') !== null,
      undefined,
      { timeout: 15_000 },
    );
    const email = page.getByRole("textbox", { name: "Email", exact: true });
    const password = page.getByRole("textbox", { name: "Password", exact: true });
    await expect(email).toBeVisible({ timeout: 5_000 });
    await expect(email).toBeEnabled({ timeout: 5_000 });
    await expect(email).toBeEditable({ timeout: 5_000 });
    await expect(password).toBeVisible({ timeout: 5_000 });
    await expect(password).toBeEnabled({ timeout: 5_000 });
    await expect(password).toBeEditable({ timeout: 5_000 });
  } catch (error) {
    const diagnostics = await loginSurfaceDiagnostics(page, startedAt, navigationMs, responses, failedRequests, pageErrors);
    throw new Error(`Login surface did not become interactive: ${diagnostics}; cause=${sanitizeDiagnosticError(error as Error)}`, { cause: error });
  } finally {
    page.off("response", responseListener);
    page.off("requestfailed", requestFailedListener);
    page.off("pageerror", pageErrorListener);
  }
}

function expectedAccountId(role: TestRole): number {
  const name = role === "admin" ? "SJSG_E2E_ADMIN_ID" : role === "employer" ? "SJSG_E2E_EMPLOYER_ID" : "SJSG_E2E_CANDIDATE_ID";
  const raw = requiredSecret(name);
  if (!/^[1-9]\d*$/.test(raw)) throw new Error(`${name} must be a positive integer.`);
  return Number(raw);
}

function verifiedFrontendOrigin(): string {
  const origin = process.env.SJSG_E2E_BASE_URL?.trim() || "http://127.0.0.1:5174";
  let parsed: URL;
  try {
    parsed = new URL(origin);
  } catch {
    throw new Error("The isolated E2E frontend origin is invalid.");
  }
  if (parsed.origin !== "http://127.0.0.1:5174" || parsed.pathname !== "/") {
    throw new Error("Authenticated E2E requests require the verified loopback frontend origin.");
  }
  return parsed.origin;
}

async function assertSessionIdentity(
  payload: SessionPayload,
  role: TestRole,
): Promise<void> {
  if (payload.user?.id !== expectedAccountId(role)) {
    throw new Error(`Authenticated ${role} identity does not match its approved synthetic account ID.`);
  }
}

export function toAuthenticatedSession(payload: SessionPayload, role: TestRole): AuthenticatedSession {
  if (typeof payload.user?.id !== "number" || !payload.access_token?.trim()) {
    throw new Error(`Authenticated ${role} session did not expose the approved identity and bearer.`);
  }
  const expectedId = expectedAccountId(role);
  if (payload.user.id !== expectedId) {
    throw new Error(`Authenticated ${role} identity does not match its approved synthetic account ID.`);
  }
  return { role, userId: expectedId, accessToken: payload.access_token };
}

export function authenticatedRequestHeaders(session: AuthenticatedSession): Record<string, string> {
  const expectedId = expectedAccountId(session.role);
  if (session.userId !== expectedId || !session.accessToken.trim()) {
    throw new Error(`Authenticated ${session.role} request identity is not bound to its approved session.`);
  }
  return {
    Authorization: `Bearer ${session.accessToken}`,
    Origin: verifiedFrontendOrigin(),
  };
}

function decodeBase32(value: string): Buffer {
  const normalized = value.toUpperCase().replace(/[\s=-]/g, "");
  if (!/^[A-Z2-7]{32}$/.test(normalized)) {
    throw new Error("The supplied TOTP secret does not satisfy the 32-character Base32 contract.");
  }
  let bits = "";
  for (const character of normalized) {
    const index = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567".indexOf(character);
    bits += index.toString(2).padStart(5, "0");
  }
  const bytes: number[] = [];
  for (let offset = 0; offset + 8 <= bits.length; offset += 8) {
    bytes.push(Number.parseInt(bits.slice(offset, offset + 8), 2));
  }
  return Buffer.from(bytes);
}

function totp(secret: string, instant = Date.now()): string {
  const counter = Math.floor(instant / 30_000);
  const input = Buffer.alloc(8);
  input.writeBigUInt64BE(BigInt(counter));
  const digest = createHmac("sha1", decodeBase32(secret)).update(input).digest();
  const offset = digest[digest.length - 1] & 0x0f;
  const binary = (
    ((digest[offset] & 0x7f) << 24)
    | ((digest[offset + 1] & 0xff) << 16)
    | ((digest[offset + 2] & 0xff) << 8)
    | (digest[offset + 3] & 0xff)
  );
  return String(binary % 1_000_000).padStart(6, "0");
}

async function waitForNextTotpWindow(): Promise<void> {
  const remaining = 30_000 - (Date.now() % 30_000);
  await new Promise((resolve) => setTimeout(resolve, remaining + 1_000));
}

async function mfaLoginDiagnostics(
  page: Page,
  role: TestRole,
  attempt: number,
  responseStatus: number | null,
): Promise<string> {
  let state = { route: "unavailable", challenge: "unknown", proof: "unknown" };
  try {
    state = await page.evaluate(() => {
      const challenge = document.querySelector<HTMLInputElement>('input[autocomplete="one-time-code"]');
      const heading = [...document.querySelectorAll<HTMLElement>("h1,h2,h3")]
        .some((element) => element.textContent?.trim() === "Verify your sign in");
      return {
        route: window.location.pathname,
        challenge: heading ? "visible" : "absent",
        proof: challenge
          ? `${challenge.disabled ? "disabled" : "enabled"}/${challenge.getAttribute("aria-invalid") === "true" ? "invalid" : "valid"}`
          : "absent",
      };
    });
  } catch {
    // Keep diagnostics bounded if navigation or context teardown prevents DOM access.
  }
  return [
    `role=${role}`,
    `attempt=${attempt + 1}`,
    `mfa_status=${responseStatus ?? "not_received"}`,
    `route=${state.route}`,
    `challenge=${state.challenge}`,
    `proof=${state.proof}`,
  ].join(" ");
}

async function submitTotp(page: Page, secret: string, role: TestRole): Promise<SessionPayload> {
  const proof = page.locator('input[autocomplete="one-time-code"]');
  const submit = page.getByRole("button", { name: "Verify and sign in" });
  for (let attempt = 0; attempt < 2; attempt += 1) {
    let responseStatus: number | null = null;
    await proof.fill(totp(secret));
    const verified = page.waitForResponse((response) => (
      response.request().method() === "POST"
      && new URL(response.url()).pathname === "/auth/mfa/verify"
    ));
    await submit.click();
    try {
      const response = await verified;
      responseStatus = response.status();
      if (!response.ok()) throw new Error("MFA proof was rejected.");
      const payload = await response.json() as SessionPayload;
      await assertSessionIdentity(payload, role);
      await page.waitForURL((url) => url.pathname !== "/login", { timeout: 8_000 });
      return payload;
    } catch {
      const rejected = page.getByText("The proof is invalid, expired, or already used.");
      if (attempt === 0 && await rejected.isVisible()) {
        await waitForNextTotpWindow();
        continue;
      }
      const diagnostics = await mfaLoginDiagnostics(page, role, attempt, responseStatus);
      throw new Error(`MFA login did not produce an authenticated session: ${diagnostics}`);
    }
  }
  throw new Error("MFA login did not produce an authenticated session.");
}

export async function loginThroughUi(page: Page, role: TestRole): Promise<SessionPayload> {
  const prefix = role === "admin" ? "SJSG_E2E_ADMIN" : role === "employer" ? "SJSG_E2E_EMPLOYER" : "SJSG_E2E_CANDIDATE";
  const email = requiredSecret(`${prefix}_EMAIL`);
  const password = requiredSecret(`${prefix}_PASSWORD`);
  const totpSecret = process.env[`${prefix}_TOTP_SECRET`]?.trim();

  await waitForLoginSurface(page);
  await page.getByRole("textbox", { name: "Email", exact: true }).fill(email);
  await page.getByRole("textbox", { name: "Password", exact: true }).fill(password);
  const loginCompleted = page.waitForResponse((response) => (
    response.request().method() === "POST"
    && new URL(response.url()).pathname === "/auth/login"
  ));
  await page.getByRole("button", { name: "Login" }).click();
  const loginResponse = await loginCompleted;
  if (!loginResponse.ok()) {
    throw new Error(`${role} password authentication failed (HTTP ${loginResponse.status()}).`);
  }
  const loginPayload = await loginResponse.json() as SessionPayload & { mfa_required?: boolean };
  let authenticatedPayload: SessionPayload = loginPayload;
  await page.waitForFunction(() => (
    window.location.pathname !== "/login"
    || document.body.textContent?.includes("Verify your sign in")
  ));

  const challenge = page.getByRole("heading", { name: "Verify your sign in" });
  if (await challenge.isVisible()) {
    if (!totpSecret) throw new Error(`${prefix}_TOTP_SECRET is required for this enrolled account.`);
    authenticatedPayload = await submitTotp(page, totpSecret, role);
  } else if (role === "admin" || role === "employer") {
    throw new Error(`${role} login did not enforce MFA.`);
  } else {
    await assertSessionIdentity(loginPayload, role);
  }

  const expectedPath = role === "admin" ? "/admin" : "/";
  await expect(page).toHaveURL((url) => url.pathname === expectedPath);
  await expect(page.locator("main")).toBeVisible();
  return authenticatedPayload;
}

export function requiredE2eSecrets(): void {
  for (const name of [
    "SJSG_E2E_CANDIDATE_EMAIL",
    "SJSG_E2E_CANDIDATE_PASSWORD",
    "SJSG_E2E_CANDIDATE_ID",
    "SJSG_E2E_ADMIN_EMAIL",
    "SJSG_E2E_ADMIN_PASSWORD",
    "SJSG_E2E_ADMIN_TOTP_SECRET",
    "SJSG_E2E_ADMIN_ID",
    "SJSG_E2E_EMPLOYER_EMAIL",
    "SJSG_E2E_EMPLOYER_PASSWORD",
    "SJSG_E2E_EMPLOYER_TOTP_SECRET",
    "SJSG_E2E_EMPLOYER_ID",
    "SJSG_E2E_EMPLOYER_ORGANIZATION_ID",
    "SJSG_E2E_EMPLOYER_PUBLICATION_ID",
  ]) requiredSecret(name);
}
