import axios from "axios";

import api, { getSessionCsrfToken, type SessionResponse } from "./api";

export type MfaStatus = {
    enabled: boolean;
    pending_enrollment: boolean;
    pending_expires_at: string | null;
    recovery_codes_remaining: number;
};

export type EnrollmentMaterial = {
    factor_id?: number;
    expires_at: string;
    secret: string;
    provisioning_uri: string;
};

export type RestrictedEnrollmentMaterial = EnrollmentMaterial & {
    csrf_token: string;
};

export type RecoveryCodesResponse = {
    recovery_codes: string[];
    fresh_authentication_required?: boolean;
};

export type FactorProof = {
    current_password: string;
    totp_code?: string;
    recovery_code?: string;
};

export type MfaLoginProof =
    | { totp_code: string; recovery_code?: never }
    | { recovery_code: string; totp_code?: never };

function challengeHeaders(csrfToken: string) {
    return { "X-CSRF-Token": csrfToken };
}

async function sessionMutationHeaders() {
    return challengeHeaders(await getSessionCsrfToken());
}

export async function verifyMfaLogin(
    proof: MfaLoginProof,
    csrfToken: string,
): Promise<SessionResponse> {
    const { data } = await api.post<SessionResponse>("/auth/mfa/verify", proof, {
        headers: challengeHeaders(csrfToken),
    });
    return data;
}

export const getMfaStatus = () =>
    api.get<MfaStatus>("/auth/mfa").then(({ data }) => data);

export async function beginMfaEnrollment(proof: FactorProof): Promise<EnrollmentMaterial> {
    const { data } = await api.post<EnrollmentMaterial>("/auth/mfa/enrollment", proof, {
        headers: await sessionMutationHeaders(),
    });
    return data;
}

export async function confirmMfaEnrollment(code: string): Promise<RecoveryCodesResponse> {
    const { data } = await api.post<RecoveryCodesResponse>(
        "/auth/mfa/enrollment/confirm",
        { code },
        { headers: await sessionMutationHeaders() },
    );
    return data;
}

export async function replaceRecoveryCodes(proof: FactorProof): Promise<RecoveryCodesResponse> {
    const { data } = await api.post<RecoveryCodesResponse>(
        "/auth/mfa/recovery-codes/replace",
        proof,
        { headers: await sessionMutationHeaders() },
    );
    return data;
}

export async function removeMfaFactor(proof: FactorProof): Promise<void> {
    await api.delete("/auth/mfa", {
        data: proof,
        headers: await sessionMutationHeaders(),
    });
}

export async function beginStepUp(): Promise<{ expires_in: number; csrf_token: string }> {
    const { data } = await api.post<{ expires_in: number; csrf_token: string }>(
        "/auth/mfa/step-up",
        {},
        { headers: await sessionMutationHeaders() },
    );
    return data;
}

export async function verifyStepUp(totpCode: string, csrfToken: string): Promise<void> {
    await api.post(
        "/auth/mfa/step-up/verify",
        { totp_code: totpCode },
        { headers: challengeHeaders(csrfToken) },
    );
}

export async function beginLostFactorRecovery(input: {
    email: string;
    current_password: string;
    recovery_code: string;
}): Promise<RestrictedEnrollmentMaterial> {
    const { data } = await api.post<RestrictedEnrollmentMaterial>("/auth/mfa/recovery", input);
    return data;
}

export async function confirmLostFactorRecovery(
    totpCode: string,
    csrfToken: string,
): Promise<RecoveryCodesResponse> {
    const { data } = await api.post<RecoveryCodesResponse>(
        "/auth/mfa/recovery/confirm",
        { totp_code: totpCode },
        { headers: challengeHeaders(csrfToken) },
    );
    return data;
}

export async function beginAdministratorBootstrap(
    credential: string,
): Promise<RestrictedEnrollmentMaterial> {
    const { data } = await api.post<RestrictedEnrollmentMaterial>(
        "/auth/mfa/bootstrap",
        { credential },
    );
    return data;
}

export async function confirmAdministratorBootstrap(
    totpCode: string,
    csrfToken: string,
): Promise<RecoveryCodesResponse> {
    const { data } = await api.post<RecoveryCodesResponse>(
        "/auth/mfa/bootstrap/confirm",
        { totp_code: totpCode },
        { headers: challengeHeaders(csrfToken) },
    );
    return data;
}

export function isRecentMfaRequired(error: unknown): boolean {
    return axios.isAxiosError(error)
        && error.response?.status === 403
        && error.response?.data?.detail === "Recent TOTP authentication is required";
}

export function mfaErrorMessage(error: unknown, fallback: string): string {
    if (!axios.isAxiosError(error)) return fallback;
    switch (error.response?.status) {
        case 401:
            return "The proof is invalid, expired, or already used.";
        case 403:
            return "Additional authentication is required for this operation.";
        case 409:
            return "The security state changed. Reload and try again.";
        case 429:
            return "Too many attempts. Wait before trying again.";
        case 503:
            return "MFA is temporarily unavailable.";
        default:
            return fallback;
    }
}
