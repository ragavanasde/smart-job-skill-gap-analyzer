import AxeBuilder from "@axe-core/playwright";
import type { Result as AxeResult } from "axe-core";
import { appendFileSync } from "node:fs";
import { expect, type Page } from "@playwright/test";

type AxeCheck = { id?: string; data?: unknown; message?: string };

function classifyA11yText(value: unknown): string {
  const text = typeof value === "string" ? value.trim().replace(/\s+/g, " ") : "";
  if (!text) return "empty";
  if (/^[A-Z]$/.test(text)) return "avatar_initial";
  if (/^Open profile menu(?: for [A-Z])?$/.test(text)) return "profile_menu_label";
  if (/^Notifications(?:, (?:\d+|99\+) unread)?$/.test(text)) return "notifications_label";
  if (/^(Open navigation menu|Switch to (?:light|dark) mode)$/.test(text)) return "navigation_label";
  return `redacted_length_${text.length}`;
}

function classifyA11yCheck(check: AxeCheck): string {
  const id = typeof check.id === "string" ? check.id : "unknown";
  if (id === "label-content-name-mismatch") return id;
  if (id === "aria-allowed-attr" || id === "aria-valid-attr" || id === "button-name") return id;
  return "other";
}

function sanitizeA11yTarget(selector: string): string {
  const collapsed = selector.trim().replace(/\s+/g, " ");
  // Keep the structural selector useful while removing attribute values or
  // text predicates that could contain identifiers or other page content.
  const withoutAttributeValues = collapsed.replace(/\[[^\]]*\]/g, (part) => {
    const attribute = part.match(/^\[\s*([a-zA-Z0-9_-]+)/)?.[1] || "attribute";
    return `[${attribute}=<redacted>]`;
  });
  return withoutAttributeValues
    .replace(/#[A-Za-z0-9_-]+/g, "#<redacted>")
    .replace(/(["'])(?:\\.|(?!\1).)*\1/g, '"<redacted>"')
    .slice(0, 240);
}

function emitA11yDiagnostic(message: string): void {
  const line = `[r13-diagnostic] accessibility ${message}`;
  process.stdout.write(`${line}\n`);
  const resultPath = process.env.SJSG_E2E_RESULT_PATH?.trim();
  if (resultPath) {
    try {
      appendFileSync(resultPath, `${line}\n`, { encoding: "utf8" });
    } catch {
      // stdout remains the authoritative diagnostic channel if the optional
      // replay artifact is unavailable; never mask the original axe failure.
    }
  }
}

async function emitAxeNodeDiagnostics(
  page: Page,
  violation: AxeResult,
): Promise<void> {
  for (const node of violation.nodes) {
    for (const rawTarget of node.target) {
      const selector = typeof rawTarget === "string" ? rawTarget : rawTarget.join(" >> ");
      let snapshots: Array<{
        tag: string;
        role: string;
        component: string;
        visible: boolean;
        visibleText: string;
        computedName: string;
        ariaLabel: string | null;
        nameSource: string;
        navbarLabelPresent: boolean;
        labelledByPresent: boolean;
        titlePresent: boolean;
        hasAvatar: boolean;
        hasBadge: boolean;
        hasTooltipRelation: boolean;
      }>;
      try {
        snapshots = await page.locator(selector).evaluateAll((elements) => elements.map((element) => {
        const style = window.getComputedStyle(element);
        const visibleText = (element as HTMLElement).innerText || element.textContent || "";
        const ariaLabel = element.getAttribute("aria-label");
        const labelledBy = element.getAttribute("aria-labelledby");
        const labelledByText = labelledBy
          ? labelledBy.split(/\s+/).map((id) => document.getElementById(id)?.textContent || "").join(" ")
          : "";
        const title = element.getAttribute("title") || "";
        const computedName = ariaLabel || labelledByText || title || visibleText;
        const nameSource = ariaLabel
          ? "aria-label"
          : labelledByText
            ? "aria-labelledby"
            : title
              ? "title"
              : visibleText
                ? "visible-text"
                : "none";
        const navbarLabelPresent = Boolean(
          ariaLabel?.startsWith("Open profile menu")
          || visibleText.trim().startsWith("Open profile menu"),
        );
        const classes = [...element.classList];
        const component = classes.some((value) => value.includes("MuiIconButton"))
          ? "mui-icon-button"
          : classes.some((value) => value.includes("MuiAvatar"))
            ? "mui-avatar"
            : classes.some((value) => value.includes("MuiBadge"))
              ? "mui-badge"
              : "other";
        const rect = element.getBoundingClientRect();
        return {
          tag: element.tagName.toLowerCase(),
          role: element.getAttribute("role") || element.tagName.toLowerCase(),
          component,
          visible: Boolean((rect.width || rect.height) && style.visibility !== "hidden"),
          visibleText,
          computedName,
          ariaLabel,
          nameSource,
          navbarLabelPresent,
          labelledByPresent: Boolean(labelledBy),
          titlePresent: Boolean(title),
          hasAvatar: Boolean(element.querySelector(".MuiAvatar-root")),
          hasBadge: Boolean(element.querySelector(".MuiBadge-root")),
          hasTooltipRelation: Boolean(element.getAttribute("aria-describedby")),
        };
        }));
      } catch {
        emitA11yDiagnostic(`violation=${violation.id} impact=${violation.impact ?? "unknown"} target=${sanitizeA11yTarget(selector)} node_count=unavailable`);
        continue;
      }
      if (!snapshots.length) {
        emitA11yDiagnostic(`violation=${violation.id} impact=${violation.impact ?? "unknown"} target=${sanitizeA11yTarget(selector)} node_count=0`);
        continue;
      }
      for (const snapshot of snapshots) {
        const visibleText = typeof snapshot.visibleText === "string" ? snapshot.visibleText.trim().replace(/\s+/g, " ") : "";
        const computedName = typeof snapshot.computedName === "string" ? snapshot.computedName.trim().replace(/\s+/g, " ") : "";
        const checks = [...(node.any ?? []), ...(node.all ?? []), ...(node.none ?? [])].map((check) => classifyA11yCheck(check)).join(",") || "none";
        emitA11yDiagnostic([
          `violation=${violation.id}`,
          `impact=${violation.impact ?? "unknown"}`,
          `target=${sanitizeA11yTarget(selector)}`,
          `tag=${snapshot.tag}`,
          `role=${snapshot.role}`,
          `component=${snapshot.component}`,
          `visible=${snapshot.visible}`,
          `node_count=${snapshots.length}`,
          `visible_label=${classifyA11yText(visibleText)}`,
          `accessible_name=${classifyA11yText(computedName)}`,
          `accessible_name_source=${snapshot.nameSource}`,
          `navbar_label_present=${snapshot.navbarLabelPresent}`,
          `visible_text_in_name=${Boolean(visibleText && computedName.includes(visibleText))}`,
          `aria_label=${classifyA11yText(snapshot.ariaLabel)}`,
          `aria_labelledby_present=${snapshot.labelledByPresent}`,
          `title_present=${snapshot.titlePresent}`,
          `avatar_descendant=${snapshot.hasAvatar}`,
          `badge_descendant=${snapshot.hasBadge}`,
          `tooltip_relation=${snapshot.hasTooltipRelation}`,
          `checks=${checks}`,
        ].join(" "));
      }
    }
  }
}

export async function assertNoSeriousAxeViolations(page: Page): Promise<void> {
  const results = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
    .analyze();
  const violations = results.violations.filter((item) => (
    item.impact === "critical" || item.impact === "serious"
  ));
  if (violations.length) {
    if (process.env.SJSG_E2E_DIAGNOSTIC === "1") {
      for (const violation of violations) await emitAxeNodeDiagnostics(page, violation);
    }
    const summary = violations.map((item) => (
      `${item.id} (${item.impact}): ${item.nodes.map((node) => node.target.join(" ")).join(", ")}`
    )).join("; ");
    throw new Error(`Serious accessibility violations: ${summary}`);
  }
}

export async function assertNoPageOverflow(page: Page): Promise<void> {
  const dimensions = await page.evaluate(() => ({
    viewport: document.documentElement.clientWidth,
    document: document.documentElement.scrollWidth,
    body: document.body.scrollWidth,
  }));
  expect(dimensions.document, "document must not overflow horizontally").toBeLessThanOrEqual(dimensions.viewport + 1);
  expect(dimensions.body, "body must not overflow horizontally").toBeLessThanOrEqual(dimensions.viewport + 1);
}

export async function assertMainReady(page: Page): Promise<void> {
  await expect(page.locator("main")).toBeVisible();
  await expect(page.getByText("Page not found", { exact: true })).toHaveCount(0);
  await expect(page.getByRole("status", { name: /loading/i })).toHaveCount(0, { timeout: 20_000 });
}

export async function navigateInApp(page: Page, pathname: string, expectedPath = pathname): Promise<void> {
  if (new URL(page.url()).pathname === pathname && expectedPath === pathname) return;
  await page.evaluate((route) => {
    (document.activeElement as HTMLElement | null)?.blur();
    window.history.pushState(null, "", route);
    window.dispatchEvent(new PopStateEvent("popstate"));
  }, pathname);
  await expect(page).toHaveURL((url) => url.pathname === expectedPath);
  if (expectedPath === pathname) await expect(page.locator("main")).toBeFocused();
  else await expect(page.locator("main")).toBeVisible();
}

export async function assertNoCredentialStorage(page: Page, forbiddenValues: string[] = []): Promise<void> {
  const storage = await page.evaluate(() => ({
    local: Object.fromEntries(Object.entries(localStorage)),
    session: Object.fromEntries(Object.entries(sessionStorage)),
  }));
  const rendered = JSON.stringify(storage);
  for (const legacyKey of ["access_token", "refresh_token", "auth"]) {
    expect(Object.keys(storage.local)).not.toContain(legacyKey);
    expect(Object.keys(storage.session)).not.toContain(legacyKey);
  }
  for (const value of forbiddenValues.filter(Boolean)) expect(rendered).not.toContain(value);
}

export const executionEndpointPattern = /\/(?:runner-health|run|custom-test|submit-code)(?:\?|$)/;
