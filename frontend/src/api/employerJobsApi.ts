import axios from "axios";

import api, { getSessionCsrfToken } from "./api";

export type EmployerJobDraft = {
    public_id: string;
    version: number;
    content_hash: string;
    created_by_user_id: number;
    revision_created_by_user_id: number;
    created_at: string;
    updated_at: string;
    title: string;
    location: string;
    description: string;
    department: string | null;
    employment_type: string | null;
    application_url: string | null;
    catalog_occupation_key: string | null;
    catalog_source_key: string | null;
    catalog_source_version: string | null;
    required_skill_keys: string[];
    preferred_skill_keys: string[];
    custom_skills: string[];
};

export type EmployerJobRevision = Omit<EmployerJobDraft, "public_id" | "created_by_user_id" | "revision_created_by_user_id" | "updated_at"> & {
    created_by_user_id: number;
};

export type EmployerJobPublication = {
    public_id: string;
    draft_public_id: string;
    job_id: number;
    draft_version: number;
    state: "PUBLISHED" | "CLOSED" | "ELIGIBILITY_WITHHELD";
    state_version: number;
    published_at: string;
    updated_at: string;
    title: string;
    location: string;
    description: string;
    department: string | null;
    employment_type: string | null;
    application_url: string;
};

export type EmployerJobContent = Pick<EmployerJobDraft, "title" | "location" | "description" | "department" | "employment_type" | "application_url" | "catalog_occupation_key" | "catalog_source_key" | "catalog_source_version" | "required_skill_keys" | "preferred_skill_keys" | "custom_skills">;

export type EmployerJobDraftSuggestion = EmployerJobContent & {
    suggested_required_skill_keys: string[];
    suggested_preferred_skill_keys: string[];
    suggested_required_skill_labels: string[];
    suggested_preferred_skill_labels: string[];
};

export type CatalogOccupationOption = {
    occupation_key: string;
    label: string;
    category_key: string | null;
    source_key: string;
    source_version: string;
};

async function mutationConfig(signal?: AbortSignal) {
    return { signal, headers: { "X-CSRF-Token": await getSessionCsrfToken() } };
}

export const listEmployerDrafts = (organizationId: string, signal?: AbortSignal) =>
    api.get<EmployerJobDraft[]>(`/organizations/${organizationId}/job-drafts`, { signal }).then(({ data }) => data);

export const suggestEmployerDraft = async (
    organizationId: string,
    occupationKey: string,
    customSkills: string[] = [],
    signal?: AbortSignal,
) => api.post<EmployerJobDraftSuggestion>(
    `/organizations/${organizationId}/job-draft-suggestions`,
    { occupation_key: occupationKey, custom_skills: customSkills },
    await mutationConfig(signal),
).then(({ data }) => data);

export const listEmployerPublications = (organizationId: string, signal?: AbortSignal) =>
    api.get<EmployerJobPublication[]>(`/organizations/${organizationId}/job-publications`, { signal }).then(({ data }) => data);

export const listEmployerDraftRevisions = (organizationId: string, draftId: string, signal?: AbortSignal) =>
    api.get<EmployerJobRevision[]>(`/organizations/${organizationId}/job-drafts/${draftId}/revisions`, { signal }).then(({ data }) => data);

export async function createEmployerDraft(
    organizationId: string,
    content: EmployerJobContent,
    idempotencyKey: string,
    signal?: AbortSignal,
) {
    const { data } = await api.post<EmployerJobDraft>(
        `/organizations/${organizationId}/job-drafts`,
        { ...content, idempotency_key: idempotencyKey },
        await mutationConfig(signal),
    );
    return data;
}

export async function reviseEmployerDraft(
    organizationId: string,
    draftId: string,
    content: EmployerJobContent,
    expectedVersion: number,
    idempotencyKey: string,
    signal?: AbortSignal,
) {
    const { data } = await api.patch<EmployerJobDraft>(
        `/organizations/${organizationId}/job-drafts/${draftId}`,
        { ...content, expected_version: expectedVersion, idempotency_key: idempotencyKey },
        await mutationConfig(signal),
    );
    return data;
}

export async function publishEmployerDraft(
    organizationId: string,
    draftId: string,
    expectedDraftVersion: number,
    idempotencyKey: string,
    signal?: AbortSignal,
) {
    const { data } = await api.post<EmployerJobPublication>(
        `/organizations/${organizationId}/job-drafts/${draftId}/publish`,
        { expected_draft_version: expectedDraftVersion, idempotency_key: idempotencyKey },
        await mutationConfig(signal),
    );
    return data;
}

export async function updateEmployerPublication(
    organizationId: string,
    publication: EmployerJobPublication,
    expectedDraftVersion: number,
    idempotencyKey: string,
    signal?: AbortSignal,
) {
    const { data } = await api.patch<EmployerJobPublication>(
        `/organizations/${organizationId}/job-publications/${publication.public_id}`,
        {
            expected_draft_version: expectedDraftVersion,
            expected_state_version: publication.state_version,
            idempotency_key: idempotencyKey,
        },
        await mutationConfig(signal),
    );
    return data;
}

export async function transitionEmployerPublication(
    organizationId: string,
    publication: EmployerJobPublication,
    action: "close" | "reactivate",
    expectedDraftVersion: number,
    idempotencyKey: string,
    signal?: AbortSignal,
) {
    const { data } = await api.post<EmployerJobPublication>(
        `/organizations/${organizationId}/job-publications/${publication.public_id}/${action}`,
        {
            expected_draft_version: expectedDraftVersion,
            expected_state_version: publication.state_version,
            idempotency_key: idempotencyKey,
            reason_code: action === "close" ? "EMPLOYER_CLOSED" : "EMPLOYER_REACTIVATED",
        },
        await mutationConfig(signal),
    );
    return data;
}

export function employerJobError(error: unknown, fallback: string): string {
    if (!axios.isAxiosError(error)) return fallback;
    if (error.code === "ERR_CANCELED") return "";
    if (error.response?.status === 401 || error.response?.status === 403) return "Employer authorization changed. Sign in again or request current access.";
    if (error.response?.status === 404) return "This employer resource is no longer available.";
    if (error.response?.status === 409) return "Job state changed. Reload before making another change.";
    if (error.response?.status === 422) return "Review the bounded content and HTTPS destination.";
    return fallback;
}
