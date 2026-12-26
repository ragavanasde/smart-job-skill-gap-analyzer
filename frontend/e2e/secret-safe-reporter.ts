import type {
  FullConfig,
  FullResult,
  Reporter,
  TestCase,
  TestResult,
} from "@playwright/test/reporter";
import { appendFileSync, writeFileSync } from "node:fs";

const secretNames = [
  "SJSG_E2E_CANDIDATE_EMAIL",
  "SJSG_E2E_CANDIDATE_PASSWORD",
  "SJSG_E2E_CANDIDATE_TOTP_SECRET",
  "SJSG_E2E_ADMIN_EMAIL",
  "SJSG_E2E_ADMIN_PASSWORD",
  "SJSG_E2E_ADMIN_TOTP_SECRET",
  "PGPASSWORD",
  "JWT_SECRET_KEY",
  "AUTH_ABUSE_HMAC_KEY",
  "MFA_TOTP_KEYS",
] as const;

function sanitize(value: string): string {
  let rendered = value;
  for (const name of secretNames) {
    const secret = process.env[name];
    if (secret) rendered = rendered.split(secret).join("[REDACTED]");
  }
  return rendered
    .replace(/(readiness-card(?:%23|#))[^\s"']+/gi, "$1[REDACTED]")
    .replace(/("?(?:token|access_token|refresh_token|csrf_token)"?\s*[:=]\s*["'])[^"']+/gi, "$1[REDACTED]")
    .replace(/(authorization\s*:\s*bearer\s+)[^\s"']+/gi, "$1[REDACTED]");
}

const resultPath = process.env.SJSG_E2E_RESULT_PATH?.trim();
const listOnly = process.argv.includes("--list");

function emit(message: string, error = false): void {
  const safe = sanitize(message);
  if (error) console.error(safe); else console.log(safe);
  if (resultPath && !listOnly) appendFileSync(resultPath, `${safe}\n`, { encoding: "utf8" });
}

export default class SecretSafeReporter implements Reporter {
  onBegin(config: FullConfig, suite: { allTests(): TestCase[] }): void {
    if (resultPath && !listOnly) writeFileSync(resultPath, "", { encoding: "utf8" });
    emit(`[sjsg-e2e] ${listOnly ? "Collected" : "Running"} ${suite.allTests().length} tests with ${config.workers} worker.`);
  }

  onTestEnd(test: TestCase, result: TestResult): void {
    const label = result.status === "passed" ? "PASS" : result.status.toUpperCase();
    emit(`[sjsg-e2e] ${label}: ${test.titlePath().slice(1).join(" > ")}`);
    if (result.status !== "passed") {
      for (const error of result.errors) {
        const detail = error.stack || error.message || "Unspecified browser-test failure";
        emit(detail, true);
      }
    }
  }

  onEnd(result: FullResult): void {
    emit(`[sjsg-e2e] ${listOnly ? "Collection" : "Browser suite"} ${result.status.toUpperCase()}.`);
  }

  printsToStdio(): boolean { return true; }
}
