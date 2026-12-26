import axios from "axios";

import api, { getSessionCsrfToken } from "./api";

export const CONSENT_POLICY_VERSION = "r10.3-v1";

export type SubmissionMaterialKind = "SELECTED_RESUME" | "BOUNDED_PROFILE";
export type CandidateSubmissionReceipt = {
    public_id: string;
    job_id: number;
    state: "ACTIVE" | "WITHDRAWN";
    state_version: number;
    consent_policy_version: string;
    consent_scopes: string[];
    material_kind: SubmissionMaterialKind;
    consented_at: string;
    withdrawn_at: string | null;
    disclosure_available: boolean;
};

export type CandidateRecruitmentStatus = {
    submission_public_id: string;
    job_title: string;
    submission_state: "ACTIVE" | "WITHDRAWN";
    withdrawn_at: string | null;
    stage: string;
    stage_version: number;
    interview_at: string | null;
    interview_url: string | null;
    history: Array<{ stage: string; occurred_at: string }>;
};

export type OwnedResume = { id: number; filename: string; uploaded_at: string };

async function mutationConfig(signal?: AbortSignal) {
    return { signal, headers: { "X-CSRF-Token": await getSessionCsrfToken() } };
}

export const listCandidateSubmissions = (signal?: AbortSignal) =>
    api.get<CandidateSubmissionReceipt[]>("/job-submissions", { signal }).then(({ data }) => data);

export const getCandidateRecruitmentStatus = (submissionId: string, signal?: AbortSignal) =>
    api.get<CandidateRecruitmentStatus>(`/job-submissions/${submissionId}/recruitment-status`, { signal }).then(({ data }) => data);

export const listOwnedResumes = (signal?: AbortSignal) =>
    api.get<OwnedResume[]>("/resume/history", { signal }).then(({ data }) => data);

export async function submitCandidateJob(
    publicationId: string,
    materialKind: SubmissionMaterialKind,
    resumeHistoryId: number | null,
    idempotencyKey: string,
    signal?: AbortSignal,
) {
    const consentScopes = materialKind === "SELECTED_RESUME"
        ? ["identity_contact", "selected_resume"]
        : ["identity_contact", "bounded_profile"];
    const { data } = await api.post<CandidateSubmissionReceipt>(
        "/job-submissions",
        {
            publication_id: publicationId,
            consent_policy_version: CONSENT_POLICY_VERSION,
            consent_scopes: consentScopes,
            material_kind: materialKind,
            resume_history_id: materialKind === "SELECTED_RESUME" ? resumeHistoryId : null,
            candidate_application_id: null,
            idempotency_key: idempotencyKey,
        },
        await mutationConfig(signal),
    );
    return data;
}

export async function withdrawCandidateSubmission(
    receipt: CandidateSubmissionReceipt,
    idempotencyKey: string,
    signal?: AbortSignal,
) {
    const { data } = await api.post<CandidateSubmissionReceipt>(
        `/job-submissions/${receipt.public_id}/withdraw`,
        { expected_state_version: receipt.state_version, idempotency_key: idempotencyKey },
        await mutationConfig(signal),
    );
    return data;
}

export function submissionError(error: unknown, fallback: string): string {
    if (!axios.isAxiosError(error)) return fallback;
    if (error.code === "ERR_CANCELED") return "";
    if ([401, 403].includes(error.response?.status ?? 0)) return "Candidate authorization changed. Sign in again before continuing.";
    if (error.response?.status === 404) return "This submission or job is no longer available.";
    if (error.response?.status === 409) return "Submission state changed. Reload before trying again.";
    if (error.response?.status === 422) return "Consent or selected material is not valid.";
    return fallback;
}
