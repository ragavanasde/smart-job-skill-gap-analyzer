import api, { getSessionCsrfToken } from "./api";

export type PrivacyRequestKind = "EXPORT" | "DELETE_ACCOUNT";
export type PrivacyRequestState = "REQUESTED" | "PROCESSING" | "COMPLETED" | "FAILED_REVIEW" | "CANCELLED";

export type PrivacyRequest = {
    public_id: string;
    request_kind: PrivacyRequestKind;
    state: PrivacyRequestState;
    state_version: number;
    created_at: string;
    updated_at: string;
    completed_at: string | null;
    artifact_public_id: string | null;
    artifact_state: "PENDING_WRITE" | "READY" | "CLEANUP_PENDING" | "CLEANED" | "FAILED" | "EXPIRED" | null;
    artifact_expires_at: string | null;
    receipt_digest: string | null;
};

export type PrivacyReceipt = {
    public_id: string;
    request_kind: PrivacyRequestKind;
    state: PrivacyRequestState;
    state_version: number;
    receipt_version: number | null;
    receipt_digest: string | null;
    disposition_complete: boolean;
};

export function listPrivacyRequests(signal?: AbortSignal) {
    return api.get<PrivacyRequest[]>("/privacy/requests", { signal }).then(({ data }) => data);
}

export async function createPrivacyRequest(
    request_kind: PrivacyRequestKind,
    idempotency_key: string,
    expected_version?: number | null,
    signal?: AbortSignal,
) {
    const csrf = await getSessionCsrfToken();
    const { data } = await api.post<PrivacyRequest>(
        "/privacy/requests",
        { request_kind, idempotency_key, expected_version: expected_version ?? null },
        { signal, headers: { "X-CSRF-Token": csrf } },
    );
    return data;
}

export function getPrivacyReceipt(publicId: string, signal?: AbortSignal) {
    return api.get<PrivacyReceipt>(`/privacy/requests/${encodeURIComponent(publicId)}/receipt`, { signal }).then(({ data }) => data);
}

export function downloadPrivacyArtifact(publicId: string, signal?: AbortSignal) {
    return api.get<Blob>(`/privacy/artifacts/${encodeURIComponent(publicId)}/download`, {
        signal,
        responseType: "blob",
    }).then(({ data }) => data);
}

export function newPrivacyIdempotencyKey(kind: PrivacyRequestKind) {
    return `r132-${kind.toLowerCase()}-${crypto.randomUUID()}`;
}
