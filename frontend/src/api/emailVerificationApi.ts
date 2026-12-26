import api from "./api";

export type EmailVerificationStatus = {
    email_verified: boolean;
    verification_required: boolean;
    enforcement_active: boolean;
};

export async function requestEmailVerification(email: string): Promise<string> {
    const { data } = await api.post<{ message: string }>(
        "/auth/request-email-verification",
        { email },
    );
    return data.message;
}

export async function resendEmailVerification(): Promise<string> {
    const { data } = await api.post<{ message: string }>(
        "/auth/resend-email-verification",
    );
    return data.message;
}

export async function verifyEmail(token: string): Promise<string> {
    const { data } = await api.post<{ message: string }>("/auth/verify-email", {
        token,
    });
    return data.message;
}

export async function getEmailVerificationStatus(): Promise<EmailVerificationStatus> {
    const { data } = await api.get<EmailVerificationStatus>(
        "/auth/email-verification-status",
    );
    return data;
}
