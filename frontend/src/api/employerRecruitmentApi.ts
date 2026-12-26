import axios from "axios";

import api, { getSessionCsrfToken } from "./api";

export type RecruitmentHistoryItem = { stage: string; occurred_at: string };
export type EmployerApplicant = {
    submission_public_id: string;
    job_id: number;
    job_title: string;
    candidate_display_name: string;
    contact_email: string | null;
    submitted_at: string;
    submission_state: string;
    stage: string;
    stage_version: number;
    interview_at: string | null;
    interview_url: string | null;
    resume_available: boolean;
    history: RecruitmentHistoryItem[];
};
export type EmployerApplicantPage = { items: EmployerApplicant[]; next_after_case_id: number | null };

export const listEmployerApplicants = (
    organizationId: string,
    afterCaseId: number | null,
    signal?: AbortSignal,
) => api.get<EmployerApplicantPage>(`/organizations/${organizationId}/recruitment/applicants`, {
    signal,
    params: { page_size: 25, ...(afterCaseId ? { after_case_id: afterCaseId } : {}) },
}).then(({ data }) => data);

export const getEmployerApplicant = (organizationId: string, submissionId: string, signal?: AbortSignal) =>
    api.get<EmployerApplicant>(`/organizations/${organizationId}/recruitment/applicants/${submissionId}`, { signal }).then(({ data }) => data);

export const getEmployerApplicantResume = (organizationId: string, submissionId: string, signal?: AbortSignal) =>
    api.get<Blob>(`/organizations/${organizationId}/recruitment/applicants/${submissionId}/resume`, {
        signal,
        responseType: "blob",
    }).then(({ data }) => data);

export async function transitionEmployerApplicant(
    organizationId: string,
    applicant: EmployerApplicant,
    targetStage: string,
    interviewAt: string | null,
    interviewUrl: string | null,
    idempotencyKey: string,
    signal?: AbortSignal,
) {
    const { data } = await api.post<{ stage: string; stage_version: number; created: boolean }>(
        `/organizations/${organizationId}/recruitment/applicants/${applicant.submission_public_id}/transition`,
        {
            expected_stage: applicant.stage,
            expected_state_version: applicant.stage_version,
            target_stage: targetStage,
            interview_at: interviewAt,
            interview_url: interviewUrl,
            idempotency_key: idempotencyKey,
        },
        { signal, headers: { "X-CSRF-Token": await getSessionCsrfToken() } },
    );
    return data;
}

export function recruitmentError(error: unknown, fallback: string): string {
    if (!axios.isAxiosError(error)) return fallback;
    if (error.code === "ERR_CANCELED") return "";
    if ([401, 403].includes(error.response?.status ?? 0)) return "Recruitment authorization changed. Sensitive applicant data was cleared.";
    if (error.response?.status === 404) return "This applicant disclosure is no longer available.";
    if (error.response?.status === 409) return "Recruitment state changed. Reload before making another change.";
    if (error.response?.status === 422) return "Review the selected stage, time and HTTPS interview destination.";
    return fallback;
}
