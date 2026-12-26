import { appendFileSync } from "node:fs";
import type { Page } from "@playwright/test";

type Kind = "privacy" | "closure" | "notifications" | "reconciliation";

function enabled(): boolean {
  return process.env.SJSG_E2E_DIAGNOSTIC === "1";
}

function kindFor(url: string): Kind | null {
  const pathname = new URL(url).pathname;
  if (pathname.startsWith("/privacy/")) return "privacy";
  if (pathname.includes("/closure")) return "closure";
  if (pathname === "/notifications" || pathname.startsWith("/notifications/")) return "notifications";
  if (pathname === "/admin/reconciliation" || pathname.startsWith("/admin/reconciliation/")) return "reconciliation";
  return null;
}

function emit(kind: Kind, fields: string): void {
  const line = `[r13-diagnostic] ${kind} ${fields}`;
  process.stdout.write(`${line}\n`);
  const resultPath = process.env.SJSG_E2E_RESULT_PATH?.trim();
  if (resultPath) appendFileSync(resultPath, `${line}\n`, { encoding: "utf8" });
}

export async function installR13Diagnostics(page: Page): Promise<{ flush: () => Promise<void> }> {
  if (!enabled()) return { flush: async () => undefined };
  const seen = new Map<Kind, { initiated: boolean; status: number | null; parsed: boolean }>();
  for (const kind of ["privacy", "closure", "notifications", "reconciliation"] as Kind[]) {
    seen.set(kind, { initiated: false, status: null, parsed: false });
  }
  page.on("request", (request) => {
    const kind = kindFor(request.url());
    if (kind) seen.get(kind)!.initiated = true;
  });
  page.on("response", async (response) => {
    const kind = kindFor(response.url());
    if (!kind) return;
    const record = seen.get(kind)!;
    record.status = response.status();
    try { await response.json(); record.parsed = true; } catch { record.parsed = false; }
  });
  return {
    flush: async () => {
      const path = new URL(page.url()).pathname;
      const branch = (await page.getByRole("status").count()) > 0 ? "status"
        : (await page.locator('[role="alert"]').count()) > 0 ? "alert" : "content";
      const region = await page.locator("main").count() > 0;
      for (const [kind, record] of seen) {
        emit(kind, `route=${path} main=${region} request_initiated=${record.initiated} status=${record.status ?? "unknown"} json_parse=${record.parsed ? "ok" : "not_observed"} render_branch=${branch}`);
      }
    },
  };
}

function classifyNotificationLabel(value: unknown): string {
  const text = typeof value === "string" ? value.trim().replace(/\s+/g, " ") : "";
  if (/^Notifications, (?:\d+|99\+) unread$/.test(text)) return "bounded_notifications_label";
  if (text === "Notifications") return "notifications_without_count";
  return text ? `redacted_length_${text.length}` : "empty";
}

/**
 * Emits only structural, sanitized evidence around the MUI notification
 * Popover. MUI's Modal implementation may aria-hide the application shell
 * while the overlay is open; this lets an owner run distinguish that expected
 * state from a missing trigger or a bad accessible name.
 */
export async function emitNotificationOverlayDiagnostics(page: Page, phase: string): Promise<void> {
  if (!enabled()) return;
  const snapshot = await page.evaluate(() => {
    const trigger = [...document.querySelectorAll("button")].find((candidate) => {
      const label = candidate.getAttribute("aria-label") || "";
      return label.startsWith("Notifications");
    }) as HTMLElement | undefined;
    const overlay = [...document.querySelectorAll('[role="presentation"], [role="dialog"], [role="region"]')]
      .find((candidate) => candidate.textContent?.includes("Notifications")) as HTMLElement | undefined;
    const hiddenByAncestor = (element: HTMLElement | undefined): boolean => {
      let current: HTMLElement | null | undefined = element;
      while (current) {
        const style = window.getComputedStyle(current);
        if (current.hidden || current.getAttribute("aria-hidden") === "true" || current.hasAttribute("inert")
          || style.display === "none" || style.visibility === "hidden") return true;
        current = current.parentElement;
      }
      return false;
    };
    const active = document.activeElement as HTMLElement | null;
    const activeLabel = active?.getAttribute("aria-label") || "";
    return {
      trigger_present: Boolean(trigger),
      trigger_visible: Boolean(trigger && trigger.getClientRects().length),
      trigger_aria_hidden: hiddenByAncestor(trigger),
      trigger_accessible: Boolean(trigger && trigger.getClientRects().length && !hiddenByAncestor(trigger)),
      trigger_label: trigger?.getAttribute("aria-label") || "",
      overlay_present: Boolean(overlay),
      overlay_role: overlay?.getAttribute("role") || "none",
      focus_owner: activeLabel.startsWith("Notifications") ? "notification_trigger" : overlay ? "notification_overlay_or_child" : "other",
    };
  });
  emit("notifications", [
    `overlay_phase=${phase}`,
    `trigger_present=${snapshot.trigger_present}`,
    `trigger_visible=${snapshot.trigger_visible}`,
    `trigger_aria_hidden=${snapshot.trigger_aria_hidden}`,
    `trigger_accessible=${snapshot.trigger_accessible}`,
    `trigger_label=${classifyNotificationLabel(snapshot.trigger_label)}`,
    `overlay_present=${snapshot.overlay_present}`,
    `overlay_role=${snapshot.overlay_role}`,
    `focus_owner=${snapshot.focus_owner}`,
  ].join(" "));
}
