import { existsSync } from "node:fs";
import { join, resolve } from "node:path";
import { defineConfig } from "@playwright/test";

function requiredEnvironment(name: string): string {
  const value = process.env[name]?.trim();
  if (!value) throw new Error(`Required secret environment setting ${name} is missing.`);
  return value;
}

function systemBrowserPath(): string {
  const explicit = process.env.SJSG_E2E_BROWSER_PATH?.trim();
  const candidates = [
    explicit,
    process.env["ProgramFiles(x86)"]
      ? join(process.env["ProgramFiles(x86)"]!, "Microsoft", "Edge", "Application", "msedge.exe")
      : undefined,
    process.env.ProgramFiles
      ? join(process.env.ProgramFiles, "Microsoft", "Edge", "Application", "msedge.exe")
      : undefined,
    process.env.LOCALAPPDATA
      ? join(process.env.LOCALAPPDATA, "Microsoft", "Edge", "Application", "msedge.exe")
      : undefined,
    process.env.ProgramFiles
      ? join(process.env.ProgramFiles, "Google", "Chrome", "Application", "chrome.exe")
      : undefined,
    process.env["ProgramFiles(x86)"]
      ? join(process.env["ProgramFiles(x86)"]!, "Google", "Chrome", "Application", "chrome.exe")
      : undefined,
  ].filter((value): value is string => Boolean(value));
  const selected = candidates.find((value) => existsSync(value));
  if (!selected || !/^(msedge|chrome)\.exe$/i.test(selected.split(/[\\/]/).pop() ?? "")) {
    throw new Error("Installed Microsoft Edge or Google Chrome was not found.");
  }
  return selected;
}

function browserEnvironment(): Record<string, string> {
  const allowed = [
    "ALLUSERSPROFILE", "APPDATA", "CommonProgramFiles", "CommonProgramFiles(x86)",
    "CommonProgramW6432", "COMSPEC", "HOMEDRIVE", "HOMEPATH", "LOCALAPPDATA",
    "NUMBER_OF_PROCESSORS", "OS", "Path", "PATHEXT", "PROCESSOR_ARCHITECTURE",
    "ProgramData", "ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "SystemDrive",
    "SystemRoot", "TEMP", "TMP", "USERDOMAIN", "USERNAME", "USERPROFILE", "WINDIR",
  ];
  return Object.fromEntries(
    allowed.flatMap((name) => {
      const value = process.env[name];
      return value === undefined ? [] : [[name, value]];
    }),
  );
}

const runRoot = resolve(requiredEnvironment("SJSG_E2E_RUN_ROOT"));
const baseURL = process.env.SJSG_E2E_BASE_URL?.trim() || "http://127.0.0.1:5174";
let parsedBaseUrl: URL;
try {
  parsedBaseUrl = new URL(baseURL);
} catch {
  throw new Error("SJSG_E2E_BASE_URL is not a valid URL.");
}
if (parsedBaseUrl.origin !== "http://127.0.0.1:5174" || parsedBaseUrl.pathname !== "/") {
  throw new Error("SJSG_E2E_BASE_URL must use the verified loopback frontend.");
}

export default defineConfig({
  testDir: "./e2e/specs",
  outputDir: join(runRoot, "artifacts"),
  fullyParallel: false,
  workers: 1,
  retries: 0,
  forbidOnly: true,
  timeout: 90_000,
  expect: { timeout: 12_000 },
  reporter: [["./e2e/secret-safe-reporter.ts"]],
  use: {
    baseURL,
    browserName: "chromium",
    launchOptions: {
      executablePath: systemBrowserPath(),
      // E2E credentials are available to the Playwright worker only. The Edge
      // process receives a minimal OS allowlist, never backend or test secrets.
      env: browserEnvironment(),
    },
    headless: process.env.SJSG_E2E_HEADED !== "1",
    serviceWorkers: "block",
    actionTimeout: 15_000,
    navigationTimeout: 30_000,
    screenshot: "off",
    video: "off",
    trace: "off",
    locale: "en-US",
    timezoneId: "Asia/Kolkata",
  },
});
