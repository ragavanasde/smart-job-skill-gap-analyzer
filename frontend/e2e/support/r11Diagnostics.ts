import { appendFileSync } from "node:fs";
import type { Page, Locator, Response } from "@playwright/test";

type DiagnosticRecord = {
  kind: "recommendations" | "credentials" | "admin_credentials";
  status: number | null;
  json_parse: "ok" | "failed" | "not_observed";
  target_state: "current" | "stale" | "error" | "not_applicable" | "unknown";
  item_count: number | null;
  group_count: number | null;
  schema_valid: boolean | null;
  schema_rejection: "missing_envelope" | "invalid_groups" | "invalid_group_items" | null;
};

function enabled(): boolean {
  return process.env.SJSG_E2E_DIAGNOSTIC === "1";
}

function pathKind(url: string): DiagnosticRecord["kind"] | null {
  const pathname = new URL(url).pathname;
  if (pathname === "/learning/recommendations") return "recommendations";
  if (pathname === "/credentials") return "credentials";
  if (/^\/credentials\/[^/]+$/.test(pathname)) return "credentials";
  if (/^\/admin\/credentials\/[^/]+\/(?:review|lifecycle)$/.test(pathname)) return "admin_credentials";
  return null;
}

function emit(kind: string, fields: string): void {
  const line = `[r11-diagnostic] ${kind} ${fields}`;
  process.stdout.write(`${line}\n`);
  const resultPath = process.env.SJSG_E2E_RESULT_PATH?.trim();
  if (resultPath) appendFileSync(resultPath, `${line}\n`, { encoding: "utf8" });
}

async function observe(response: Response): Promise<DiagnosticRecord> {
  const kind = pathKind(response.url())!;
  const record: DiagnosticRecord = {
    kind,
    status: response.status(),
    json_parse: "not_observed",
    target_state: kind === "recommendations" ? "unknown" : "not_applicable",
    item_count: null,
    group_count: null,
    schema_valid: null,
    schema_rejection: null,
  };
  try {
    const payload: unknown = await response.json();
    record.json_parse = "ok";
    if (kind === "recommendations") {
      if (response.status() === 409) record.target_state = "stale";
      else if (response.status() === 200) record.target_state = "current";
      else if (response.status() >= 400) record.target_state = "error";
      if (!payload || typeof payload !== "object" || !("groups" in payload)) {
        record.schema_valid = false;
        record.schema_rejection = "missing_envelope";
      } else {
        const groups = (payload as { groups?: unknown }).groups;
        record.group_count = Array.isArray(groups) ? groups.length : null;
        if (!Array.isArray(groups)) {
          record.schema_valid = false;
          record.schema_rejection = "invalid_groups";
        } else if (!groups.every((group) => group && typeof group === "object" && Array.isArray((group as { items?: unknown }).items))) {
          record.schema_valid = false;
          record.schema_rejection = "invalid_group_items";
        } else {
          record.schema_valid = true;
        }
        record.item_count = Array.isArray(groups)
          ? groups.reduce((count, group) => count + (group && typeof group === "object" && "items" in group && Array.isArray((group as { items?: unknown }).items) ? (group as { items: unknown[] }).items.length : 0), 0)
          : null;
      }
    } else if (Array.isArray(payload)) {
      record.item_count = payload.length;
    }
  } catch {
    record.json_parse = "failed";
    if (kind === "recommendations" && response.status() >= 400) record.target_state = "error";
  }
  return record;
}

export async function installR11Diagnostics(page: Page): Promise<{ flush: (panel?: Locator) => Promise<void> }> {
  if (!enabled()) return { flush: async () => undefined };
  const records: DiagnosticRecord[] = [];
  const pending = new Set<Promise<void>>();
  const requestKinds = new Set<DiagnosticRecord["kind"]>();
  let flushed = false;
  page.on("request", (request) => {
    const kind = pathKind(request.url());
    if (kind) requestKinds.add(kind);
  });
  page.on("response", (response) => {
    const kind = pathKind(response.url());
    if (!kind) return;
    const task = observe(response).then((record) => { records.push(record); }).catch(() => undefined).finally(() => pending.delete(task));
    pending.add(task);
  });
  const flush = async (panel?: Locator) => {
    if (flushed) return;
    flushed = true;
    await Promise.all([...pending]);
    const recommendation = records.filter((record) => record.kind === "recommendations").at(-1);
    const recommendationRecords = records.filter((record) => record.kind === "recommendations");
    const firstRecommendation = recommendationRecords[0];
    const credential = records.filter((record) => record.kind === "credentials").at(-1);
    const admin = records.filter((record) => record.kind === "admin_credentials").at(-1);
    let rendered = "unknown";
    let loading = false;
    let error = false;
    let info = false;
    let alertCount = 0;
    let itemCount: number | null = null;
    let metadataCount: number | null = null;
    let uiRejection = "unknown";
    let credentialPath = "unknown";
    let credentialMainPresent = false;
    let credentialLoading = false;
    let credentialError = false;
    let credentialCardCount: number | null = null;
    let credentialSelectedState = "none";
    let credentialAuthorizedActionCount: number | null = null;
    let credentialRenderedActionCount: number | null = null;
    let credentialUiBranch = "unknown";
    let dialogPresent = false;
    let dialogType = "none";
    let dialogSubmitPresent = false;
    let dialogSubmitEnabled = false;
    if (panel) {
      const items = panel.getByTestId("learning-recommendation-item");
      itemCount = await items.count();
      metadataCount = await panel.getByText(/^Learning: (?:FREE|PAID|UNKNOWN) · Certificate: (?:FREE|PAID|UNKNOWN)$/).count();
      loading = (await panel.getByRole("status").count()) > 0;
      const alerts = panel.locator('[role="alert"]');
      alertCount = await alerts.count();
      error = await alerts.evaluateAll((elements) => elements.some((element) => element.classList.contains("MuiAlert-colorError")));
      info = alertCount > 0 && !error;
      rendered = error ? "error" : loading ? "loading" : itemCount > 0 ? "populated" : info ? "empty" : "empty";
      if (error) uiRejection = recommendation?.target_state === "stale" ? "target_stale" : recommendation?.target_state === "error" ? "api_error" : "frontend_error";
      else if (loading) uiRejection = "loading";
      else if (itemCount === 0 && info) uiRejection = "empty_result";
      else if (itemCount !== null && itemCount > 0) uiRejection = "none";
    }
    const currentPath = new URL(page.url()).pathname;
    if (requestKinds.has("credentials") || currentPath === "/credentials") {
      credentialPath = currentPath === "/credentials"
        ? "credentials"
        : /^\/credentials\/[^/]+$/.test(currentPath)
          ? "credential-detail"
          : "other";
      credentialMainPresent = (await page.locator("main").count()) > 0;
      credentialLoading = (await page.getByRole("status", { name: /loading/i }).count()) > 0;
      credentialError = (await page.locator('[role="alert"].MuiAlert-colorError').count()) > 0;
      const credentialCards = page.locator("article");
      credentialCardCount = await credentialCards.count();
      const detailsDialog = page.getByRole("dialog", { name: "Credential details" });
      credentialSelectedState = (await detailsDialog.count()) > 0 && (await detailsDialog.isVisible()) ? "details" : "none";
      const actionSnapshot = await credentialCards.evaluateAll((articles) => {
        const actions = new Set(["Correct claim", "Request review", "Withdraw", "Resubmit"]);
        let rendered = 0;
        let authorized = 0;
        for (const article of articles) {
          const text = (article.textContent || "").toUpperCase();
          const labels = Array.from(article.querySelectorAll("button"))
            .map((button) => (button.textContent || "").trim())
            .filter((label) => actions.has(label));
          rendered += labels.length;
          if (text.includes("SELF REPORTED")) authorized += 3;
          else if (text.includes("REJECTED") || text.includes("EXPIRED") || text.includes("REVOKED") || text.includes("WITHDRAWN")) authorized += 1;
          else if (text.includes("VERIFIED MANUAL") || text.includes("PENDING REVIEW")) authorized += 1;
        }
        return { rendered, authorized };
      });
      credentialRenderedActionCount = actionSnapshot.rendered;
      credentialAuthorizedActionCount = actionSnapshot.authorized;
      credentialUiBranch = credentialLoading ? "loading" : credentialError ? "error" : credentialCardCount > 0 ? "populated" : "empty";
    }
    if (currentPath === "/credentials" || currentPath === "/admin" || requestKinds.has("credentials") || requestKinds.has("admin_credentials")) {
      const snapshot = await page.locator('[role="dialog"]').evaluateAll((dialogs) => {
        const visible = dialogs.filter((element) => {
          const style = window.getComputedStyle(element);
          const rect = (element as HTMLElement).getBoundingClientRect();
          return style.display !== "none" && style.visibility !== "hidden" && rect.width > 0 && rect.height > 0;
        });
        const dialog = visible[0];
        if (!dialog) return { present: false, type: "none", submitPresent: false, submitEnabled: false };
        const text = (dialog.textContent || "").toUpperCase();
        const type = text.includes("ADD CREDENTIAL CLAIM") ? "create"
          : text.includes("CORRECT SELF-REPORTED CREDENTIAL") ? "correct"
          : text.includes("RESUBMIT CREDENTIAL CLAIM") ? "resubmit"
          : text.includes("REQUEST MANUAL REVIEW") ? "review"
          : text.includes("WITHDRAW CREDENTIAL CLAIM") ? "withdraw"
          : text.includes("CREDENTIAL DETAILS") ? "details"
          : text.includes("ADDITIONAL AUTHENTICATION REQUIRED") ? "step_up"
          : "other";
        const submitLabels = new Set(["Save", "Request review", "Withdraw", "Verify and continue", "Start verification"]);
        const submit = Array.from(dialog.querySelectorAll("button")).find((button) => {
          const label = (button.textContent || "").trim();
          return submitLabels.has(label) || label.startsWith("Saving");
        });
        return {
          present: true,
          type,
          submitPresent: Boolean(submit),
          submitEnabled: Boolean(submit && !(submit as HTMLButtonElement).disabled),
        };
      });
      dialogPresent = snapshot.present;
      dialogType = snapshot.type;
      dialogSubmitPresent = snapshot.submitPresent;
      dialogSubmitEnabled = snapshot.submitEnabled;
    }
    emit("recommendations", [
      `request_initiated=${requestKinds.has("recommendations")}`,
      `status=${recommendation?.status ?? "unknown"}`,
      `target_state=${recommendation?.target_state ?? "unknown"}`,
      `json_parse=${recommendation?.json_parse ?? "not_observed"}`,
      `schema_valid=${recommendation?.schema_valid ?? "unknown"}`,
      `group_count=${recommendation?.group_count ?? "unknown"}`,
      `response_item_count=${recommendation?.item_count ?? "unknown"}`,
      `response_count=${recommendationRecords.length}`,
      `first_response_item_count=${firstRecommendation?.item_count ?? "unknown"}`,
      `schema_rejection=${recommendation?.schema_rejection ?? "none"}`,
      `ui_rejection=${uiRejection}`,
      `rendered_branch=${rendered}`,
      `rendered_item_count=${itemCount ?? "unknown"}`,
      `metadata_count=${metadataCount ?? "unknown"}`,
      `loading=${loading}`,
      `error=${error}`,
      `info_alert=${info}`,
      `alert_count=${alertCount}`,
    ].join(" "));
    emit("credentials", [
      `request_initiated=${requestKinds.has("credentials")}`,
      `status=${credential?.status ?? "unknown"}`,
      `json_parse=${credential?.json_parse ?? "not_observed"}`,
      `item_count=${credential?.item_count ?? "unknown"}`,
      `navigation_path=${credentialPath}`,
      `main_present=${credentialMainPresent}`,
      `ui_branch=${credentialUiBranch}`,
      `loading=${credentialLoading}`,
      `error=${credentialError}`,
      `card_count=${credentialCardCount ?? "unknown"}`,
      `selected_state=${credentialSelectedState}`,
      `authorized_action_count=${credentialAuthorizedActionCount ?? "unknown"}`,
      `rendered_action_count=${credentialRenderedActionCount ?? "unknown"}`,
      `dialog_present=${dialogPresent}`,
      `dialog_type=${dialogType}`,
      `dialog_submit_present=${dialogSubmitPresent}`,
      `dialog_submit_enabled=${dialogSubmitEnabled}`,
    ].join(" "));
    emit("admin_credentials", [
      `request_initiated=${requestKinds.has("admin_credentials")}`,
      `status=${admin?.status ?? "unknown"}`,
      `json_parse=${admin?.json_parse ?? "not_observed"}`,
      `item_count=${admin?.item_count ?? "unknown"}`,
      `dialog_present=${dialogPresent}`,
      `dialog_type=${dialogType}`,
      `dialog_submit_present=${dialogSubmitPresent}`,
      `dialog_submit_enabled=${dialogSubmitEnabled}`,
    ].join(" "));
  };
  return { flush };
}
