import axios from "axios";

import api, { getSessionCsrfToken } from "./api";

export type OrganizationRole = "OWNER" | "ADMIN" | "RECRUITER" | "VIEWER";
export type OrganizationLifecycleStatus = "DRAFT" | "ACTIVE" | "SUSPENDED" | "CLOSED";
export type OrganizationVerificationStatus =
    | "UNVERIFIED"
    | "PENDING"
    | "VERIFIED"
    | "REJECTED"
    | "EXPIRED"
    | "REVOKED";

export type OrganizationSummary = {
    public_id: string;
    display_name: string;
    lifecycle_status: OrganizationLifecycleStatus;
    verification_status: OrganizationVerificationStatus;
    role: OrganizationRole;
};

export type OrganizationMembership = {
    id: number;
    user_id: number;
    role: OrganizationRole;
    status: "ACTIVE" | "SUSPENDED" | "REMOVED";
    joined_at: string;
};

export type OrganizationClosureState = {
    public_id: string;
    lifecycle_status: OrganizationLifecycleStatus;
    role: OrganizationRole;
    can_request: boolean;
    organization_version: string;
    membership_version: string;
    active_request_state: string | null;
};

export type OrganizationClosure = {
    public_id: string;
    request_kind: "CLOSE_ORGANIZATION";
    state: string;
    state_version: number;
    lifecycle_status: OrganizationLifecycleStatus;
    financial_reconciliation_required: boolean;
    organization_version: string;
    membership_version: string;
    created_at: string;
    updated_at: string;
    completed_at: string | null;
};

async function mutationHeaders() {
    return { "X-CSRF-Token": await getSessionCsrfToken() };
}

export const listOrganizations = (signal?: AbortSignal) =>
    api.get<OrganizationSummary[]>("/organizations", { signal }).then(({ data }) => data);

export const listOrganizationMemberships = (organizationId: string, signal?: AbortSignal) =>
    api.get<OrganizationMembership[]>(`/organizations/${organizationId}/memberships`, { signal })
        .then(({ data }) => data);

export const getOrganizationClosureState = (organizationId: string, signal?: AbortSignal) =>
    api.get<OrganizationClosureState>(`/organizations/${organizationId}/closure`, { signal })
        .then(({ data }) => data);

export async function requestOrganizationClosure(
    organizationId: string,
    payload: {
        idempotency_key: string;
        expected_organization_version: string;
        expected_membership_version: string;
        reason_code: string;
    },
    signal?: AbortSignal,
): Promise<OrganizationClosure> {
    const { data } = await api.post<OrganizationClosure>(
        `/organizations/${organizationId}/closure-requests`,
        payload,
        { headers: await mutationHeaders(), signal },
    );
    return data;
}

export async function inviteOrganizationMember(
    organizationId: string,
    email: string,
    role: Exclude<OrganizationRole, "OWNER">,
): Promise<{ expires_at: string }> {
    const { data } = await api.post<{ expires_at: string }>(
        `/organizations/${organizationId}/invitations`,
        { email, role },
        { headers: await mutationHeaders() },
    );
    return data;
}

export async function updateOrganizationMembership(
    organizationId: string,
    membershipId: number,
    role: Exclude<OrganizationRole, "OWNER">,
    status: OrganizationMembership["status"],
): Promise<OrganizationMembership> {
    const { data } = await api.patch<OrganizationMembership>(
        `/organizations/${organizationId}/memberships/${membershipId}`,
        { role, status },
        { headers: await mutationHeaders() },
    );
    return data;
}

export async function transferOrganizationOwnership(
    organizationId: string,
    membershipId: number,
): Promise<OrganizationMembership> {
    const { data } = await api.post<OrganizationMembership>(
        `/organizations/${organizationId}/memberships/${membershipId}/transfer-ownership`,
        null,
        { headers: await mutationHeaders() },
    );
    return data;
}

export async function submitOrganizationVerification(
    organization: OrganizationSummary,
): Promise<void> {
    await api.post(
        `/organizations/${organization.public_id}/verification/submit`,
        {
            expected_status: organization.verification_status,
            reason_code: "PORTAL_MANUAL_REVIEW_REQUESTED",
        },
        { headers: await mutationHeaders() },
    );
}

export function organizationErrorMessage(error: unknown, fallback: string): string {
    if (!axios.isAxiosError(error)) return fallback;
    if (error.response?.status === 404) {
        return "This organization is unavailable. Access may have changed or the organization may be suspended.";
    }
    if (error.response?.status === 403) {
        return "Employer organization access requires an active TOTP-authenticated session.";
    }
    if (error.response?.status === 409) {
        return "Organization state changed. Reload before trying again.";
    }
    if (error.response?.status === 422) {
        return "The requested organization change is not valid.";
    }
    return fallback;
}
