import { test as base, expect, type BrowserContext, type Page } from "@playwright/test";
import {
  authenticatedRequestHeaders,
  loginThroughUi,
  requiredE2eSecrets,
  toAuthenticatedSession,
  type AuthenticatedSession,
} from "./auth.js";

type PageFixtures = {
  publicPage: Page;
};

type WorkerFixtures = {
  candidateAuth: AuthenticatedContext;
  candidateSession: AuthenticatedSession;
  candidateAccessToken: string;
  candidateContext: BrowserContext;
  adminContext: BrowserContext;
  candidatePage: Page;
  adminPage: Page;
  employerAuth: AuthenticatedContext;
  employerSession: AuthenticatedSession;
  employerContext: BrowserContext;
  employerPage: Page;
};

type AuthenticatedContext = {
  context: BrowserContext;
  page: Page;
  accessToken: string;
  session: AuthenticatedSession;
  violations: Set<string>;
};

const allowedOrigins = new Set([
  "http://127.0.0.1:5174",
  "http://127.0.0.1:8000",
]);

async function installNetworkGuard(context: BrowserContext): Promise<Set<string>> {
  const authNamespace = process.env.SJSG_E2E_AUTH_NAMESPACE?.trim().toLowerCase();
  if (!authNamespace || !/^[0-9a-f]{32}$/.test(authNamespace)) {
    throw new Error("The isolated E2E authentication namespace is missing or invalid.");
  }
  const violations = new Set<string>();
  await context.route("**/*", async (route) => {
    const request = route.request();
    const parsed = new URL(request.url());
    if (["data:", "blob:", "about:"].includes(parsed.protocol) || allowedOrigins.has(parsed.origin)) {
      const headers = parsed.origin === "http://127.0.0.1:8000" && parsed.pathname.startsWith("/auth/")
        ? { ...request.headers(), "x-sjsg-e2e-auth-namespace": authNamespace }
        : request.headers();
      await route.continue({ headers });
      return;
    }
    violations.add(`${request.method()} ${parsed.origin}${parsed.pathname}`);
    await route.abort("blockedbyclient");
  });
  return violations;
}

export async function newGuardedContext(
  browser: import("@playwright/test").Browser,
  baseURL: string | undefined,
): Promise<{ context: BrowserContext; violations: Set<string> }> {
  const context = await browser.newContext({
    baseURL,
    viewport: { width: 1280, height: 800 },
    serviceWorkers: "block",
    permissions: ["clipboard-read", "clipboard-write"],
  });
  return { context, violations: await installNetworkGuard(context) };
}

export function assertNoExternalRequests(violations: Set<string>): void {
  if (violations.size) {
    throw new Error(`Unexpected external network requests were blocked: ${[...violations].join(", ")}`);
  }
}

export const test = base.extend<PageFixtures, WorkerFixtures>({
  candidateAuth: [async ({ browser }, use) => {
    requiredE2eSecrets();
    const baseURL = process.env.SJSG_E2E_BASE_URL?.trim() || "http://127.0.0.1:5174";
    const { context, violations } = await newGuardedContext(browser, baseURL);
    try {
      const page = await context.newPage();
      const session = toAuthenticatedSession(await loginThroughUi(page, "candidate"), "candidate");
      const roadmapResponse = await context.request.post("http://127.0.0.1:8000/targets/active/generate-roadmap", {
        headers: authenticatedRequestHeaders(session),
      });
      if (!roadmapResponse.ok()) throw new Error("Synthetic candidate roadmap preparation failed.");
      const roadmap = await roadmapResponse.json();
      await page.evaluate(({ userId, plan }) => {
        localStorage.setItem(`learning_plan:user:${userId}`, JSON.stringify(plan));
      }, { userId: session.userId, plan: roadmap });
      await use({ context, page, accessToken: session.accessToken, session, violations });
      assertNoExternalRequests(violations);
    } finally {
      await context.close();
    }
  }, { scope: "worker" }],

  candidateAccessToken: [async ({ candidateAuth }, use) => {
    await use(candidateAuth.accessToken);
  }, { scope: "worker" }],

  candidateSession: [async ({ candidateAuth }, use) => {
    await use(candidateAuth.session);
  }, { scope: "worker" }],

  candidateContext: [async ({ candidateAuth }, use) => {
    await use(candidateAuth.context);
  }, { scope: "worker" }],

  adminContext: [async ({ browser }, use) => {
    requiredE2eSecrets();
    const baseURL = process.env.SJSG_E2E_BASE_URL?.trim() || "http://127.0.0.1:5174";
    const { context, violations } = await newGuardedContext(browser, baseURL);
    try {
      const page = await context.newPage();
      await loginThroughUi(page, "admin");
      await use(context);
      assertNoExternalRequests(violations);
    } finally {
      await context.close();
    }
  }, { scope: "worker" }],

  employerAuth: [async ({ browser }, use) => {
    requiredE2eSecrets();
    const baseURL = process.env.SJSG_E2E_BASE_URL?.trim() || "http://127.0.0.1:5174";
    const { context, violations } = await newGuardedContext(browser, baseURL);
    try {
      const page = await context.newPage();
      const session = toAuthenticatedSession(await loginThroughUi(page, "employer"), "employer");
      await use({ context, page, accessToken: session.accessToken, session, violations });
      assertNoExternalRequests(violations);
    } finally {
      await context.close();
    }
  }, { scope: "worker" }],

  employerSession: [async ({ employerAuth }, use) => {
    await use(employerAuth.session);
  }, { scope: "worker" }],

  employerContext: [async ({ employerAuth }, use) => {
    await use(employerAuth.context);
  }, { scope: "worker" }],

  candidatePage: [async ({ candidateContext }, use) => {
    const page = candidateContext.pages()[0];
    if (!page) throw new Error("Candidate worker lost its authenticated page.");
    await use(page);
  }, { scope: "worker" }],

  adminPage: [async ({ adminContext }, use) => {
    const page = adminContext.pages()[0];
    if (!page) throw new Error("Administrator worker lost its authenticated page.");
    await use(page);
  }, { scope: "worker" }],

  employerPage: [async ({ employerContext }, use) => {
    const page = employerContext.pages()[0];
    if (!page) throw new Error("Employer worker lost its authenticated page.");
    await use(page);
  }, { scope: "worker" }],

  publicPage: async ({ browser, baseURL }, use) => {
    const { context, violations } = await newGuardedContext(browser, baseURL);
    try {
      const page = await context.newPage();
      await use(page);
      assertNoExternalRequests(violations);
    } finally {
      await context.close();
    }
  },
});

export { expect };
