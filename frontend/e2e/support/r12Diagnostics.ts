import { appendFileSync } from "node:fs";
import type { Page } from "@playwright/test";

type Kind = "plans" | "candidate_entitlement" | "organization_entitlement" | "checkout" | "cancel" | "reconcile";
type Observation = { status: number; schema: "valid" | "invalid"; itemCount?: number; candidateItemCount?: number };

function enabled() {
  return process.env.SJSG_E2E_DIAGNOSTIC === "1";
}

function classify(pathname: string): Kind | null {
  if (pathname === "/subscriptions/plans") return "plans";
  if (pathname === "/subscriptions/me") return "candidate_entitlement";
  if (/^\/organizations\/[^/]+\/subscription$/.test(pathname)) return "organization_entitlement";
  if (pathname.endsWith("/checkout")) return "checkout";
  if (pathname.endsWith("/cancel")) return "cancel";
  if (pathname.endsWith("/reconcile")) return "reconcile";
  return null;
}

function emit(kind: string, status: number | "not_observed", branch: string): void {
  if (!enabled()) return;
  const line = `[r12-diagnostic] ${kind} status=${status} branch=${branch}`;
  process.stdout.write(`${line}\n`);
  const path = process.env.SJSG_E2E_RESULT_PATH?.trim();
  if (path) appendFileSync(path, `${line}\n`, { encoding: "utf8" });
}

export async function installR12Diagnostics(page: Page) {
  const observed = new Map<Kind, Observation>();
  const pending = new Set<Promise<void>>();
  if (enabled()) {
    page.on("response", (response) => {
      const kind = classify(new URL(response.url()).pathname);
      if (!kind) return;
      const check = (async () => {
        let schema: Observation["schema"];
        let itemCount: number | undefined;
        let candidateItemCount: number | undefined;
        try {
          const payload: unknown = await response.json();
          const valid = kind === "plans"
            ? Array.isArray(payload) && payload.every((item) => (
              Boolean(item) && typeof item === "object"
              && typeof (item as Record<string, unknown>).public_id === "string"
              && typeof (item as Record<string, unknown>).audience === "string"
              && typeof (item as Record<string, unknown>).tier === "string"
              && typeof (item as Record<string, unknown>).interval === "string"
              && (item as Record<string, unknown>).currency === "INR"
              && typeof (item as Record<string, unknown>).amount_minor === "number"
              && typeof (item as Record<string, unknown>).version === "number"
              && Array.isArray((item as Record<string, unknown>).feature_keys)
              && typeof (item as Record<string, unknown>).active === "boolean"
            ))
            : Boolean(payload) && typeof payload === "object"
              && typeof (payload as Record<string, unknown>).state === "string"
              && typeof (payload as Record<string, unknown>).tier === "string";
          schema = valid ? "valid" : "invalid";
          if (Array.isArray(payload)) {
            itemCount = payload.length;
            if (kind === "plans") {
              candidateItemCount = payload.filter((item) => (
                Boolean(item) && typeof item === "object"
                && (item as Record<string, unknown>).audience === "CANDIDATE"
              )).length;
            }
          }
        } catch {
          schema = "invalid";
        }
        observed.set(kind, { status: response.status(), schema, itemCount, candidateItemCount });
      })();
      pending.add(check);
      void check.finally(() => pending.delete(check));
    });
  }
  return {
    async flush() {
      if (!enabled()) return;
      await Promise.allSettled([...pending]);
      for (const kind of ["plans", "candidate_entitlement", "organization_entitlement", "checkout", "cancel", "reconcile"] as Kind[]) {
        const observation = observed.get(kind);
        emit(kind, observation?.status ?? "not_observed", `schema=${observation?.schema ?? "not_observed"} item_count=${observation?.itemCount ?? "not_applicable"} candidate_item_count=${observation?.candidateItemCount ?? "not_applicable"}`);
      }
      const ui = await page.evaluate(() => {
        const loginVisible = Boolean(document.querySelector('input[autocomplete="email"]'));
        const main = document.querySelector("main");
        // A <section aria-labelledby=...> has an implicit region role in the
        // accessibility tree, but does not necessarily carry a role attribute
        // in the DOM. Keep diagnostics aligned with the actual semantics.
        const region = document.querySelector('section[aria-labelledby="subscription-heading"], [role="region"][aria-labelledby="subscription-heading"]');
        const heading = document.getElementById("subscription-heading");
        const headingTextMatch = heading?.textContent?.trim() === "Subscription and billing";
        const regionText = region?.textContent ?? "";
        const pageAlertCount = region?.querySelectorAll('[role="alert"]').length ?? 0;
        const globalAlertCount = document.querySelectorAll('[role="alert"]').length;
        const planList = region?.querySelector('[role="list"][aria-label="candidate subscription plans"]');
        const directPlanCount = planList?.querySelectorAll(':scope > [role="listitem"]').length ?? 0;
        return {
          route: window.location.pathname === "/subscription",
          main: Boolean(main),
          auth: loginVisible ? "signed_out" : main ? "authenticated_or_loading" : "unknown",
          loading: Boolean(region?.textContent?.includes("Loading subscription and entitlement")),
          // Global alerts can be legitimate session/disclosure messages. Only
          // a page-local alert is a billing render error.
          error: pageAlertCount > 0,
          page_alert_count: pageAlertCount,
          global_alert_count: globalAlertCount,
          region: Boolean(region),
          heading: Boolean(heading),
          heading_text: headingTextMatch,
          region_name: Boolean(region && headingTextMatch),
          empty: regionText.includes("No active plans") || regionText.includes("No employer billing context"),
          populated: directPlanCount > 0,
          plan_count: directPlanCount,
        };
      });
      emit("subscription_ui", "not_observed", `route=${ui.route} main=${ui.main} auth=${ui.auth} loading=${ui.loading} error=${ui.error} page_alert_count=${ui.page_alert_count} global_alert_count=${ui.global_alert_count} region=${ui.region} heading=${ui.heading} heading_text=${ui.heading_text} region_name=${ui.region_name} empty=${ui.empty} populated=${ui.populated} plan_count=${ui.plan_count}`);
    },
  };
}
