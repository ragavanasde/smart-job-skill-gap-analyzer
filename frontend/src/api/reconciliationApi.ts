import api from "./api";

export type ReconciliationItem = {
    payment_event_id: number;
    subscription_public_id: string;
    event_kind: string;
    processing_state: string;
    processing_version: number;
    reason_code: string | null;
    amount_minor: number | null;
    currency: string | null;
    occurred_at: string;
    received_at: string;
};

export type ReconciliationList = { items: ReconciliationItem[]; next_cursor: string | null };
export type ReconciliationAction = "ACKNOWLEDGE" | "MARK_REVIEWED" | "KEEP_RECONCILIATION_REQUIRED" | "REJECT_EVIDENCE";
export type ReconciliationActionResult = {
    command_public_id: string;
    action_code: ReconciliationAction;
    command_state: "PENDING" | "APPLIED" | "REJECTED" | "RECONCILIATION_REQUIRED";
    payment_event_id: number;
    processing_state: string;
    processing_version: number;
    replayed: boolean;
};

export function listReconciliation(signal?: AbortSignal, cursor?: string): Promise<ReconciliationList> {
    return api.get<ReconciliationList>("/admin/reconciliation", { params: cursor ? { cursor } : undefined, signal }).then(({ data }) => data);
}

export function applyReconciliationAction(
    paymentEventId: number,
    payload: {
        action_code: ReconciliationAction;
        reason_code: string;
        expected_processing_state: string;
        expected_processing_version: number;
        idempotency_key: string;
    },
    signal?: AbortSignal,
): Promise<ReconciliationActionResult> {
    return api.post<ReconciliationActionResult>(`/admin/reconciliation/${paymentEventId}/actions`, payload, { signal }).then(({ data }) => data);
}

export function newReconciliationKey(): string {
    return `r134-${crypto.randomUUID()}`;
}
