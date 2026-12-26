import api, { getSessionCsrfToken } from "./api";

export type CredentialKind =
    | "COURSE_CERTIFICATE"
    | "PROFESSIONAL_CERTIFICATION"
    | "PRACTICAL_PROJECT"
    | "ACADEMIC_CREDENTIAL";

export type CredentialStatus =
    | "SELF_REPORTED"
    | "PENDING_REVIEW"
    | "VERIFIED_MANUAL"
    | "REJECTED"
    | "EXPIRED"
    | "REVOKED"
    | "WITHDRAWN";

export type CredentialVerificationMode = "SELF_REPORTED" | "MANUAL_EVIDENCE_REVIEW";

export type Credential = {
    public_id: string;
    learning_resource_id: number | null;
    credential_kind: CredentialKind;
    title: string;
    issuer: string;
    skill_keys: string[];
    earned_at: string | null;
    expires_at: string | null;
    status: CredentialStatus;
    verification_mode: CredentialVerificationMode;
    state_version: number;
    supersedes_public_id: string | null;
    created_at: string;
    updated_at: string;
    evidence_url?: string | null;
    evidence_present?: boolean;
};

export type CredentialCreatePayload = {
    credential_kind: CredentialKind;
    title: string;
    issuer: string;
    skill_keys: string[];
    learning_resource_id?: number | null;
    evidence_url?: string | null;
    earned_at?: string | null;
    expires_at?: string | null;
    idempotency_key: string;
};

export type CredentialCorrectionPayload = {
    expected_version: number;
    idempotency_key: string;
    title?: string;
    issuer?: string;
    skill_keys?: string[];
    learning_resource_id?: number | null;
    evidence_url?: string | null;
    earned_at?: string | null;
    expires_at?: string | null;
};

export type CredentialReviewRequestPayload = {
    expected_version: number;
    idempotency_key: string;
    evidence_scope: ("ISSUER_PAGE" | "CERTIFICATE_METADATA" | "CANDIDATE_ATTESTATION")[];
};

export type CredentialWithdrawalPayload = {
    expected_version: number;
    idempotency_key: string;
};

export type CredentialResubmissionPayload = Omit<CredentialCreatePayload, "idempotency_key"> & {
    idempotency_key: string;
};

export type CredentialReviewDecisionPayload = {
    expected_version: number;
    idempotency_key: string;
    decision: "VERIFIED_MANUAL" | "REJECTED";
    reason_code: string;
};

export type CredentialLifecycleDecisionPayload = {
    expected_version: number;
    idempotency_key: string;
    decision: "EXPIRED" | "REVOKED";
    reason_code: string;
};

async function mutationConfig(signal?: AbortSignal) {
    return {
        signal,
        headers: { "X-CSRF-Token": await getSessionCsrfToken() },
    };
}

export function listCredentials(signal?: AbortSignal) {
    return api.get<Credential[]>("/credentials", { signal }).then(({ data }) => data);
}

export function getCredential(publicId: string, signal?: AbortSignal) {
    return api.get<Credential>(`/credentials/${encodeURIComponent(publicId)}`, { signal }).then(({ data }) => data);
}

export async function createCredential(payload: CredentialCreatePayload, signal?: AbortSignal) {
    const { data } = await api.post<Credential>("/credentials", payload, await mutationConfig(signal));
    return data;
}

export async function correctCredential(publicId: string, payload: CredentialCorrectionPayload, signal?: AbortSignal) {
    const { data } = await api.patch<Credential>(`/credentials/${encodeURIComponent(publicId)}`, payload, await mutationConfig(signal));
    return data;
}

export async function requestCredentialReview(publicId: string, payload: CredentialReviewRequestPayload, signal?: AbortSignal) {
    const { data } = await api.post<Credential>(`/credentials/${encodeURIComponent(publicId)}/request-review`, payload, await mutationConfig(signal));
    return data;
}

export async function withdrawCredential(publicId: string, payload: CredentialWithdrawalPayload, signal?: AbortSignal) {
    const { data } = await api.post<Credential>(`/credentials/${encodeURIComponent(publicId)}/withdraw`, payload, await mutationConfig(signal));
    return data;
}

export async function resubmitCredential(publicId: string, payload: CredentialResubmissionPayload, signal?: AbortSignal) {
    const { data } = await api.post<Credential>(`/credentials/${encodeURIComponent(publicId)}/resubmit`, payload, await mutationConfig(signal));
    return data;
}

export async function reviewCredential(publicId: string, payload: CredentialReviewDecisionPayload, signal?: AbortSignal) {
    const { data } = await api.post<Credential>(`/admin/credentials/${encodeURIComponent(publicId)}/review`, payload, await mutationConfig(signal));
    return data;
}

export async function transitionCredentialLifecycle(publicId: string, payload: CredentialLifecycleDecisionPayload, signal?: AbortSignal) {
    const { data } = await api.post<Credential>(`/admin/credentials/${encodeURIComponent(publicId)}/lifecycle`, payload, await mutationConfig(signal));
    return data;
}

export function newCredentialCommandKey(operation: string) {
    return `${operation}-${crypto.randomUUID()}`;
}
